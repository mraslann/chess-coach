"""Deterministic auto-calibrated rating-band profile & manual override resolver (Spec 007)."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models import AnalysisSettings, Game
from app.schemas import CoachingLevelProfileRead

CoachingBand = Literal["beginner", "improver", "club", "advanced"]
CoachingLevelSetting = Literal["auto", "beginner", "improver", "club", "advanced"]
RatingSource = Literal["live_pool", "daily_fallback", "unrated_default"]
PoolTimeClass = Literal["rapid", "blitz", "bullet", "daily"]

VALID_COACHING_LEVELS: frozenset[str] = frozenset(
    {"auto", "beginner", "improver", "club", "advanced"}
)
LIVE_POOL_TIE_ORDER: tuple[Literal["rapid", "blitz", "bullet"], ...] = (
    "rapid",
    "blitz",
    "bullet",
)
LIVE_LOOKBACK_LIMIT = 30
MEDIAN_SAMPLE_LIMIT = 10

BAND_LABELS: dict[CoachingBand, str] = {
    "beginner": "Beginner (<900)",
    "improver": "Improver (900–1399)",
    "club": "Club (1400–1799)",
    "advanced": "Advanced (1800+)",
}

BAND_SUMMARIES: dict[CoachingBand, str] = {
    "beginner": (
        "Focus on checkmate awareness, keeping pieces defended, basic trades, "
        "and safe opening development."
    ),
    "improver": (
        "Build pre-move blunder checks, core tactical patterns, opening plans, "
        "and fundamental endgames."
    ),
    "club": (
        "Sharpen recurring strategic habits, 5-factor position evaluation, "
        "pawn breaks, and practical endgame technique."
    ),
    "advanced": (
        "Refine concrete calculation, prophylaxis, subtle structural imbalances, "
        "and technical endgame precision."
    ),
}


@dataclass(frozen=True)
class CoachingLevelProfile:
    coaching_level: CoachingLevelSetting
    active_band: CoachingBand
    detected_band: CoachingBand
    detected_rating: int | None
    rating_source: RatingSource
    source_time_class: PoolTimeClass | None
    sample_games: int
    is_override: bool
    band_label: str
    band_summary: str

    def to_schema(self) -> CoachingLevelProfileRead:
        return CoachingLevelProfileRead(
            coaching_level=self.coaching_level,
            active_band=self.active_band,
            detected_band=self.detected_band,
            detected_rating=self.detected_rating,
            rating_source=self.rating_source,
            source_time_class=self.source_time_class,
            sample_games=self.sample_games,
            is_override=self.is_override,
            band_label=self.band_label,
            band_summary=self.band_summary,
        )


def classify_rating_band(rating: int | None) -> CoachingBand:
    """Deterministic non-overlapping rating band thresholds (FR-001)."""
    if rating is None:
        return "improver"
    if rating < 900:
        return "beginner"
    if rating <= 1399:
        return "improver"
    if rating <= 1799:
        return "club"
    return "advanced"


def normalize_coaching_level(raw: str | None) -> CoachingLevelSetting:
    cleaned = (raw or "auto").strip().lower()
    if cleaned in VALID_COACHING_LEVELS:
        return cleaned  # type: ignore[return-value]
    return "auto"


def detect_player_rating_band(
    db: Session,
    user_id: int,
) -> tuple[CoachingBand, int | None, RatingSource, PoolTimeClass | None, int]:
    """Deterministically derive (detected_band, median_rating, rating_source, pool, sample_n).

    Filters strictly in SQL for non-null positive player ratings (`> 0`) BEFORE applying
    `LIMIT 30` (live pools) or `LIMIT 10` (daily fallback), selects the primary live pool
    by highest count with tie-break `rapid -> blitz -> bullet`, and computes
    `int(round(statistics.median(ratings)))` over up to 10 most recent games in that pool.
    """
    player_rating_expr = case(
        (Game.player_color == "white", Game.white_rating),
        else_=Game.black_rating,
    )

    live_rows = db.execute(
        select(Game.time_class, player_rating_expr.label("player_rating"))
        .where(
            Game.user_id == user_id,
            Game.rated.is_(True),
            Game.time_class.in_(LIVE_POOL_TIE_ORDER),
            player_rating_expr.is_not(None),
            player_rating_expr > 0,
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(LIVE_LOOKBACK_LIMIT)
    ).all()

    if live_rows:
        by_pool: dict[Literal["rapid", "blitz", "bullet"], list[int]] = {
            "rapid": [],
            "blitz": [],
            "bullet": [],
        }
        for tc, rating in live_rows:
            if tc in by_pool and rating is not None and int(rating) > 0:
                by_pool[tc].append(int(rating))  # type: ignore[index]

        tie_rank = {tc: idx for idx, tc in enumerate(LIVE_POOL_TIE_ORDER)}
        non_empty = [(tc, vals) for tc, vals in by_pool.items() if vals]
        if non_empty:
            non_empty.sort(key=lambda item: (-len(item[1]), tie_rank[item[0]]))
            chosen_pool, pool_ratings = non_empty[0]
            sample = pool_ratings[:MEDIAN_SAMPLE_LIMIT]
            median_rating = int(round(statistics.median(sample)))
            return (
                classify_rating_band(median_rating),
                median_rating,
                "live_pool",
                chosen_pool,
                len(sample),
            )

    daily_rows = db.execute(
        select(player_rating_expr.label("player_rating"))
        .where(
            Game.user_id == user_id,
            Game.rated.is_(True),
            Game.time_class == "daily",
            player_rating_expr.is_not(None),
            player_rating_expr > 0,
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(MEDIAN_SAMPLE_LIMIT)
    ).all()

    daily_ratings = [
        int(r.player_rating)
        for r in daily_rows
        if r.player_rating and int(r.player_rating) > 0
    ]
    if daily_ratings:
        median_rating = int(round(statistics.median(daily_ratings)))
        return (
            classify_rating_band(median_rating),
            median_rating,
            "daily_fallback",
            "daily",
            len(daily_ratings),
        )

    return "improver", None, "unrated_default", None, 0


def resolve_coaching_level_profile(
    db: Session,
    user_id: int,
    *,
    coaching_level_override: CoachingLevelSetting | None = None,
) -> CoachingLevelProfile:
    """Resolve full CoachingLevelProfile combining persisted preference & deterministic band."""
    if coaching_level_override is not None:
        pref = normalize_coaching_level(coaching_level_override)
    else:
        raw_pref = db.scalar(
            select(AnalysisSettings.coaching_level).where(AnalysisSettings.user_id == user_id)
        )
        pref = normalize_coaching_level(raw_pref)

    detected_band, detected_rating, rating_source, source_tc, sample_n = (
        detect_player_rating_band(db, user_id)
    )
    is_override = pref != "auto"
    active_band: CoachingBand = detected_band if pref == "auto" else pref  # type: ignore[assignment]

    return CoachingLevelProfile(
        coaching_level=pref,
        active_band=active_band,
        detected_band=detected_band,
        detected_rating=detected_rating,
        rating_source=rating_source,
        source_time_class=source_tc,
        sample_games=sample_n,
        is_override=is_override,
        band_label=BAND_LABELS[active_band],
        band_summary=BAND_SUMMARIES[active_band],
    )


def resolve_active_coaching_band_fast(
    db: Session,
    user_id: int,
    *,
    persisted_level: str | None = None,
) -> tuple[CoachingLevelSetting, CoachingBand]:
    """Fast active-band lookup; short-circuits rating queries when overridden (P2-3)."""
    if persisted_level is None:
        raw_pref = db.scalar(
            select(AnalysisSettings.coaching_level).where(AnalysisSettings.user_id == user_id)
        )
        pref = normalize_coaching_level(raw_pref)
    else:
        pref = normalize_coaching_level(persisted_level)

    if pref != "auto":
        return pref, pref  # type: ignore[return-value]

    detected_band, _, _, _, _ = detect_player_rating_band(db, user_id)
    return "auto", detected_band
