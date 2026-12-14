"""Personalized Study Hub, drill-down parity & non-catalog opening fallback (Spec 007)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

import chess
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.analytics.endgame_playbook import (
    ERROR_NATURE_CATALOG,
    STRATEGIC_MOTIF_CATALOG,
    TACTICAL_MOTIF_CATALOG,
)
from app.analytics.openings import (
    UNCLASSIFIED_DISPLAY,
    UNCLASSIFIED_KEY,
    display_name_for_family_key,
)
from app.coaching.opening_book import OpeningCatalogEntry, get_opening_book_catalog
from app.coaching.rating_profile import BAND_LABELS, CoachingBand, resolve_coaching_level_profile
from app.coaching.step_visualizer import build_step_visuals
from app.coaching.study_catalog import (
    PhaseStudyGuide,
    StudyGuideCategory,
    get_study_guide_catalog,
)
from app.models import Game, GameAnalysisSummary, GameErrorPattern, GamePly
from app.schemas import (
    CuratedOpeningLibraryItemRead,
    GameDrilldownDescriptor,
    LevelFocusMap,
    OpeningCounterLineRead,
    OpeningPlayerStatsRead,
    OpeningResponseLineRead,
    OpeningSidePlayerStatsRead,
    OpeningStudyGuideRead,
    PhaseStudyGuideRead,
    PlayedOpeningStudyItemRead,
    StudyGuideSummaryRead,
    StudyHubResponse,
    StudyRecommendationItemRead,
    StudyScenarioRead,
)

_FALLBACK_OPENING_LEVEL_FOCUS: dict[CoachingBand, str] = {
    "beginner": (
        "Control the center with pawns, develop both knights and bishops early, and castle "
        "your king before launching side attacks."
    ),
    "improver": (
        "Focus on healthy piece development, king safety, and spotting immediate opponent "
        "threats rather than memorizing deep move orders."
    ),
    "club": (
        "Identify the key central pawn break and ideal squares for your minor pieces, then "
        "review your own games to see where your middlegame plans stalled."
    ),
    "advanced": (
        "Test concrete move-order nuances and opponent replies directly on the board with "
        "local Stockfish, focusing on structural imbalances and prophylaxis."
    ),
}


STUDY_RECENT_WINDOW = 50


@dataclass(frozen=True)
class _ArchivePatternCounts:
    analyzed_games: int
    recent_window_games: int
    tactical_motifs: dict[str, int]
    strategic_motifs: dict[str, int]
    error_natures: dict[str, int]
    endgame_types: dict[str, int]
    recent_tactical_motifs: dict[str, int]
    recent_strategic_motifs: dict[str, int]
    recent_error_natures: dict[str, int]
    recent_endgame_types: dict[str, int]


def _friendly_opening_name(family_key: str) -> str:
    if family_key == UNCLASSIFIED_KEY:
        return UNCLASSIFIED_DISPLAY
    resolved = display_name_for_family_key(family_key)
    if resolved == UNCLASSIFIED_DISPLAY:
        return family_key.replace("-", " ").title()
    return resolved


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count:,} {word}"


def _fetch_archive_pattern_counts(db: Session, user_id: int) -> _ArchivePatternCounts:
    """Indexed aggregate counts over all analyzed games (`rated = None`, zero ply scans)."""
    analyzed_games = int(
        db.scalar(
            select(func.count(Game.id))
            .select_from(Game)
            .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
            .where(
                Game.user_id == user_id,
                Game.analysis_status == "analyzed",
                Game.ply_count >= 1,
            )
        )
        or 0
    )
    if analyzed_games == 0:
        return _ArchivePatternCounts(0, 0, {}, {}, {}, {}, {}, {}, {}, {})

    pattern_rows = db.execute(
        select(
            GameErrorPattern.pattern_kind,
            GameErrorPattern.pattern_key,
            func.count(func.distinct(GameErrorPattern.game_id)).label("distinct_games"),
        )
        .select_from(GameErrorPattern)
        .join(Game, GameErrorPattern.game_id == Game.id)
        .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(
            GameErrorPattern.user_id == user_id,
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
        )
        .group_by(GameErrorPattern.pattern_kind, GameErrorPattern.pattern_key)
    ).all()

    tactical: dict[str, int] = {}
    strategic: dict[str, int] = {}
    error_natures: dict[str, int] = {}
    for kind, key, cnt in pattern_rows:
        n = int(cnt or 0)
        if kind == "tactical_motif":
            tactical[str(key)] = n
        elif kind == "strategic_motif":
            strategic[str(key)] = n
        elif kind == "error_nature":
            error_natures[str(key)] = n

    endgame_rows = db.execute(
        select(
            GameAnalysisSummary.endgame_entry_type,
            func.count(Game.id).label("distinct_games"),
        )
        .select_from(Game)
        .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
            GameAnalysisSummary.endgame_entry_type.is_not(None),
            GameAnalysisSummary.endgame_entry_type != "Non-endgame",
        )
        .group_by(GameAnalysisSummary.endgame_entry_type)
    ).all()
    endgames = {str(eg): int(cnt or 0) for eg, cnt in endgame_rows if eg}

    # Recent window (<= 50 newest analyzed games) so Study adapts as habits change over time
    recent_ids = [
        int(gid)
        for gid in db.scalars(
            select(Game.id)
            .select_from(Game)
            .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
            .where(
                Game.user_id == user_id,
                Game.analysis_status == "analyzed",
                Game.ply_count >= 1,
            )
            .order_by(Game.played_at.desc(), Game.id.desc())
            .limit(STUDY_RECENT_WINDOW)
        ).all()
    ]

    r_tactical: dict[str, int] = {}
    r_strategic: dict[str, int] = {}
    r_error_natures: dict[str, int] = {}
    r_endgames: dict[str, int] = {}
    if recent_ids:
        r_pattern_rows = db.execute(
            select(
                GameErrorPattern.pattern_kind,
                GameErrorPattern.pattern_key,
                func.count(func.distinct(GameErrorPattern.game_id)).label("distinct_games"),
            )
            .where(
                GameErrorPattern.user_id == user_id,
                GameErrorPattern.game_id.in_(recent_ids),
            )
            .group_by(GameErrorPattern.pattern_kind, GameErrorPattern.pattern_key)
        ).all()
        for kind, key, cnt in r_pattern_rows:
            n = int(cnt or 0)
            if kind == "tactical_motif":
                r_tactical[str(key)] = n
            elif kind == "strategic_motif":
                r_strategic[str(key)] = n
            elif kind == "error_nature":
                r_error_natures[str(key)] = n

        r_eg_rows = db.execute(
            select(
                GameAnalysisSummary.endgame_entry_type,
                func.count(GameAnalysisSummary.game_id).label("distinct_games"),
            )
            .where(
                GameAnalysisSummary.game_id.in_(recent_ids),
                GameAnalysisSummary.endgame_entry_type.is_not(None),
                GameAnalysisSummary.endgame_entry_type != "Non-endgame",
            )
            .group_by(GameAnalysisSummary.endgame_entry_type)
        ).all()
        r_endgames = {str(eg): int(cnt or 0) for eg, cnt in r_eg_rows if eg}

    return _ArchivePatternCounts(
        analyzed_games=analyzed_games,
        recent_window_games=len(recent_ids),
        tactical_motifs=tactical,
        strategic_motifs=strategic,
        error_natures=error_natures,
        endgame_types=endgames,
        recent_tactical_motifs=r_tactical,
        recent_strategic_motifs=r_strategic,
        recent_error_natures=r_error_natures,
        recent_endgame_types=r_endgames,
    )


def _format_recent_reason(
    recent_cnt: int,
    lifetime_cnt: int,
    recent_window: int,
    *,
    is_endgame: bool = False,
) -> str:
    if recent_cnt > 0 and recent_window > 0:
        if is_endgame:
            return f"Reached in {recent_cnt} of last {recent_window}"
        return f"{recent_cnt} of your last {recent_window} games"
    if lifetime_cnt > 0 and recent_window >= 15:
        return f"0 in last {recent_window} · {lifetime_cnt:,} all-time"
    if is_endgame:
        return f"Reached in {_plural(lifetime_cnt, 'game')}"
    return f"Appeared in {_plural(lifetime_cnt, 'game')}"


def _resolve_single_filter_drilldown(
    guide: PhaseStudyGuide,
    counts: _ArchivePatternCounts,
) -> tuple[int, int, GameDrilldownDescriptor | None, str | None]:
    """Deterministic single-filter drill-down prioritized by recent activity (100% parity).

    Evaluates each linked scalar filter over all analyzed games (`rated = None`,
    `analyzed_only = True`), picks the single filter with the highest recent count first
    (then highest lifetime count, then `tactical_motif -> strategic_motif -> endgame_type ->
    error_nature`), and guarantees `matching_games_count == drilldown.expected_count`.
    """
    # Specific candidates (tactical/strategic motifs & endgame types) always take precedence
    # over broad error-nature fallbacks so concrete leaks aren't drowned out by generic errors.
    # Tuple: (recent_cnt, lifetime_cnt, priority_rank, decl_idx, descriptor, reason_label)
    specific_candidates: list[tuple[int, int, int, int, GameDrilldownDescriptor, str]] = []
    fallback_candidates: list[tuple[int, int, int, int, GameDrilldownDescriptor, str]] = []
    rw = counts.recent_window_games

    for idx, t_key in enumerate(guide.linked_tactical_motifs):
        cnt = counts.tactical_motifs.get(t_key, 0)
        if cnt <= 0:
            continue
        rcnt = counts.recent_tactical_motifs.get(t_key, 0)
        meta = TACTICAL_MOTIF_CATALOG.get(t_key)
        title = meta.title if meta else t_key
        dd = GameDrilldownDescriptor(
            label=f"{_plural(cnt, 'game')}: {title}",
            expected_count=cnt,
            rated=None,
            analyzed_only=True,
            tactical_motif=t_key,
        )
        specific_candidates.append((rcnt, cnt, 0, idx, dd, _format_recent_reason(rcnt, cnt, rw)))

    for idx, s_key in enumerate(guide.linked_strategic_motifs):
        cnt = counts.strategic_motifs.get(s_key, 0)
        if cnt <= 0:
            continue
        rcnt = counts.recent_strategic_motifs.get(s_key, 0)
        meta = STRATEGIC_MOTIF_CATALOG.get(s_key)
        title = meta.title if meta else s_key
        dd = GameDrilldownDescriptor(
            label=f"{_plural(cnt, 'game')}: {title}",
            expected_count=cnt,
            rated=None,
            analyzed_only=True,
            strategic_motif=s_key,
        )
        specific_candidates.append((rcnt, cnt, 1, idx, dd, _format_recent_reason(rcnt, cnt, rw)))

    if guide.linked_endgame_type is not None:
        eg = guide.linked_endgame_type
        cnt = counts.endgame_types.get(eg, 0)
        if cnt > 0:
            rcnt = counts.recent_endgame_types.get(eg, 0)
            dd = GameDrilldownDescriptor(
                label=f"{_plural(cnt, f'{eg} endgame')}",
                expected_count=cnt,
                rated=None,
                analyzed_only=True,
                endgame_type=eg,
            )
            specific_candidates.append(
                (rcnt, cnt, 2, 0, dd, _format_recent_reason(rcnt, cnt, rw, is_endgame=True))
            )

    for idx, en_key in enumerate(guide.linked_error_natures):
        cnt = counts.error_natures.get(en_key, 0)
        if cnt <= 0:
            continue
        rcnt = counts.recent_error_natures.get(en_key, 0)
        meta = ERROR_NATURE_CATALOG.get(en_key)
        title = meta.label if meta else en_key
        dd = GameDrilldownDescriptor(
            label=f"{_plural(cnt, 'game')}: {title}",
            expected_count=cnt,
            rated=None,
            analyzed_only=True,
            error_nature=en_key,
        )
        fallback_candidates.append((rcnt, cnt, 3, idx, dd, _format_recent_reason(rcnt, cnt, rw)))

    pool = specific_candidates if specific_candidates else fallback_candidates
    if not pool:
        return 0, 0, None, None

    pool.sort(key=lambda item: (-item[0], -item[1], item[2], item[3]))
    best_rcnt, best_cnt, _, _, best_dd, best_reason = pool[0]
    return best_cnt, best_rcnt, best_dd, best_reason


def _fetch_opening_archive_stats(
    db: Session,
    user_id: int,
) -> dict[tuple[str, Literal["white", "black"]], dict[str, object]]:
    """Aggregate all-archive W/D/L counts per `(opening_family_key, player_color)` cleanly."""
    rows = db.execute(
        select(
            Game.opening_family_key,
            Game.player_color,
            func.count(Game.id).label("total_games"),
            func.sum(case((Game.player_result == "win", 1), else_=0)).label("wins"),
            func.sum(case((Game.player_result == "draw", 1), else_=0)).label("draws"),
            func.sum(case((Game.player_result == "loss", 1), else_=0)).label("losses"),
            func.max(Game.eco_code).label("eco"),
        )
        .where(Game.user_id == user_id)
        .group_by(Game.opening_family_key, Game.player_color)
    ).all()

    recent_opening_counts: dict[tuple[str, Literal["white", "black"]], int] = defaultdict(int)
    recent_opening_rows = db.execute(
        select(Game.opening_family_key, Game.player_color)
        .where(Game.user_id == user_id)
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(STUDY_RECENT_WINDOW)
    ).all()
    for fk_r, col_r in recent_opening_rows:
        key_r = str(fk_r or UNCLASSIFIED_KEY)
        c_r: Literal["white", "black"] = "black" if col_r == "black" else "white"
        recent_opening_counts[(key_r, c_r)] += 1

    stats: dict[tuple[str, Literal["white", "black"]], dict[str, object]] = {}
    for fk, color_raw, total, wins, draws, losses, eco in rows:
        key = str(fk or UNCLASSIFIED_KEY)
        col: Literal["white", "black"] = "black" if color_raw == "black" else "white"
        t = int(total or 0)
        w = int(wins or 0)
        d = int(draws or 0)
        lo = int(losses or 0)
        score = round(((w + 0.5 * d) / t) * 100.0, 1) if t > 0 else 0.0
        stats[(key, col)] = {
            "total_games": t,
            "recent_games": recent_opening_counts.get((key, col), 0),
            "wins": w,
            "draws": d,
            "losses": lo,
            "score_pct": score,
            "eco": str(eco) if eco else None,
        }
    return stats


def _build_guide_summary(
    guide: PhaseStudyGuide,
    *,
    active_band: CoachingBand,
    counts: _ArchivePatternCounts,
) -> StudyGuideSummaryRead:
    match_cnt, recent_cnt, drilldown, archive_reason = _resolve_single_filter_drilldown(
        guide, counts
    )
    is_band_match = active_band in guide.recommended_bands
    band_short = BAND_LABELS[active_band].split(" ")[0]
    reason = archive_reason or (f"Core foundation for {band_short}" if is_band_match else None)
    return StudyGuideSummaryRead(
        slug=guide.slug,
        category=guide.category,
        title=guide.title,
        subtitle=guide.subtitle,
        recommended_bands=list(guide.recommended_bands),
        is_band_match=is_band_match,
        scenario_count=len(guide.scenarios),
        matching_games_count=match_cnt,
        recent_matching_games=recent_cnt,
        recent_window_games=counts.recent_window_games,
        recommendation_reason=reason,
        drilldown=drilldown,
    )


def get_study_hub(
    db: Session,
    *,
    user_id: int,
    category: Literal["all", "openings", "tactics_checkmates", "middlegame", "endgame"] = "all",
) -> StudyHubResponse:
    """Build personalized Study Hub response ranked by active band + real archive leaks."""
    profile = resolve_coaching_level_profile(db, user_id)
    active_band = profile.active_band
    counts = _fetch_archive_pattern_counts(db, user_id)
    phase_catalog = get_study_guide_catalog()
    opening_catalog = get_opening_book_catalog()
    opening_stats = _fetch_opening_archive_stats(db, user_id)

    def _guide_sort_key(
        pair: tuple[PhaseStudyGuide, StudyGuideSummaryRead],
    ) -> tuple[int, int, int, int, int, str]:
        g, s = pair
        dd = s.drilldown
        has_specific_link = dd is not None and (
            dd.tactical_motif is not None
            or dd.strategic_motif is not None
            or dd.endgame_type is not None
        )
        # Tier 0: concrete recent motif/endgame in last 50 games
        # Tier 1: broad recent error_nature fallback in last 50 games
        # Tier 2: cured (0 recent) or general band foundation
        if s.recent_matching_games > 0 and has_specific_link:
            tier = 0
        elif s.recent_matching_games > 0:
            tier = 1
        else:
            tier = 2
        return (
            tier,
            0 if s.is_band_match else 1,
            -s.recent_matching_games,
            g.band_priority[active_band],
            -s.matching_games_count,
            g.slug,
        )

    def _ranked_category(cat: StudyGuideCategory) -> list[StudyGuideSummaryRead]:
        guides = list(phase_catalog.by_category(cat))
        built = [
            (
                g,
                _build_guide_summary(g, active_band=active_band, counts=counts),
            )
            for g in guides
        ]
        built.sort(key=_guide_sort_key)
        return [item for _, item in built]

    tactics_items = (
        _ranked_category("tactics_checkmates")
        if category in ("all", "tactics_checkmates")
        else []
    )
    middlegame_items = (
        _ranked_category("middlegame") if category in ("all", "middlegame") else []
    )
    endgame_items = _ranked_category("endgame") if category in ("all", "endgame") else []

    # Build top 4 "Recommended for you" driven by recent 50-game habits + band relevance
    all_guides_built: list[tuple[PhaseStudyGuide, StudyGuideSummaryRead]] = [
        (g, _build_guide_summary(g, active_band=active_band, counts=counts))
        for g in phase_catalog.guides
    ]
    all_guides_built.sort(key=_guide_sort_key)
    recommended: list[StudyRecommendationItemRead] = []
    seen_cats: set[str] = set()
    seen_specific_keys: set[tuple[str | None, str | None, str | None]] = set()
    band_short = BAND_LABELS[active_band].split(" ")[0]

    def _specific_signal_key(
        summary: StudyGuideSummaryRead,
    ) -> tuple[str | None, str | None, str | None] | None:
        dd = summary.drilldown
        if dd is None:
            return None
        if dd.tactical_motif or dd.strategic_motif or dd.endgame_type:
            return (dd.tactical_motif, dd.strategic_motif, dd.endgame_type)
        return None

    # First pick top guide from distinct categories for balanced 3-phase coverage
    for guide, summary in all_guides_built:
        if len(recommended) >= 4:
            break
        if len(seen_cats) < 3 and guide.category in seen_cats:
            continue
        sig_key = _specific_signal_key(summary)
        if sig_key is not None and sig_key in seen_specific_keys:
            continue
        seen_cats.add(guide.category)
        if sig_key is not None:
            seen_specific_keys.add(sig_key)
        recommended.append(
            StudyRecommendationItemRead(
                guide_type=guide.category,
                slug=guide.slug,
                title=guide.title,
                subtitle=guide.subtitle,
                category=guide.category,
                recommendation_reason=(
                    summary.recommendation_reason or f"Recommended for {band_short}"
                ),
                matching_games_count=summary.matching_games_count,
                recent_matching_games=summary.recent_matching_games,
                recent_window_games=summary.recent_window_games,
                drilldown=summary.drilldown,
            )
        )
    # Fill remaining slots (preferring distinct concrete leaks first)
    for allow_dup_signal in (False, True):
        for guide, summary in all_guides_built:
            if len(recommended) >= 4:
                break
            if any(r.slug == guide.slug for r in recommended):
                continue
            sig_key = _specific_signal_key(summary)
            if not allow_dup_signal and sig_key is not None and sig_key in seen_specific_keys:
                continue
            if sig_key is not None:
                seen_specific_keys.add(sig_key)
            recommended.append(
                StudyRecommendationItemRead(
                    guide_type=guide.category,
                    slug=guide.slug,
                    title=guide.title,
                    subtitle=guide.subtitle,
                    category=guide.category,
                    recommendation_reason=(
                        summary.recommendation_reason or f"Recommended for {band_short}"
                    ),
                    matching_games_count=summary.matching_games_count,
                    recent_matching_games=summary.recent_matching_games,
                    recent_window_games=summary.recent_window_games,
                    drilldown=summary.drilldown,
                )
            )

    played_openings: list[PlayedOpeningStudyItemRead] = []
    curated_openings: list[CuratedOpeningLibraryItemRead] = []

    if category in ("all", "openings"):
        for (fk, col), st in opening_stats.items():
            if fk == UNCLASSIFIED_KEY:
                continue
            total = int(st["total_games"])  # type: ignore[arg-type]
            if total <= 0:
                continue
            recent_g = int(st["recent_games"])  # type: ignore[arg-type]
            entry = opening_catalog.get_by_family_key(fk)
            display_name = entry.name if entry is not None else _friendly_opening_name(fk)
            side_label = "White" if col == "white" else "Black"
            played_openings.append(
                PlayedOpeningStudyItemRead(
                    family_key=fk,
                    display_name=display_name,
                    eco=entry.eco if entry is not None else (st["eco"] if st["eco"] else None),  # type: ignore[arg-type]
                    color=col,
                    is_curated=entry is not None,
                    total_games=total,
                    recent_games=recent_g,
                    score_pct=float(st["score_pct"]),  # type: ignore[arg-type]
                    response_count=len(entry.responses) if entry is not None else 0,
                    drilldown=GameDrilldownDescriptor(
                        label=f"{_plural(total, f'{display_name} game')} as {side_label}",
                        expected_count=total,
                        color=col,
                        rated=None,
                        opening_family=fk,
                    ),
                )
            )
        played_openings.sort(
            key=lambda r: (-r.recent_games, -r.total_games, r.family_key, r.color)
        )

        for entry in opening_catalog.entries:
            w_games = int(opening_stats.get((entry.family_key, "white"), {}).get("total_games", 0))  # type: ignore[arg-type]
            b_games = int(opening_stats.get((entry.family_key, "black"), {}).get("total_games", 0))  # type: ignore[arg-type]
            curated_openings.append(
                CuratedOpeningLibraryItemRead(
                    family_key=entry.family_key,
                    name=entry.name,
                    eco=entry.eco,
                    initiator=entry.initiator,
                    recommended_side=entry.recommended_side,
                    style_tags=list(entry.style_tags),
                    description=entry.description,
                    response_count=len(entry.responses),
                    played_games_white=w_games,
                    played_games_black=b_games,
                )
            )

    return StudyHubResponse(
        profile=profile.to_schema(),
        analyzed_games=counts.analyzed_games,
        recent_window_games=counts.recent_window_games,
        recommended=recommended,
        tactics_checkmates=tactics_items,
        middlegame=middlegame_items,
        endgame=endgame_items,
        played_openings=played_openings,
        curated_openings=curated_openings,
    )


def get_phase_study_guide(
    db: Session,
    *,
    user_id: int,
    slug: str,
) -> PhaseStudyGuideRead | None:
    """Return full interactive PhaseStudyGuideRead for one of the 18 curated guides (or None)."""
    guide = get_study_guide_catalog().get_by_slug(slug)
    if guide is None:
        return None
    profile = resolve_coaching_level_profile(db, user_id)
    active_band = profile.active_band
    counts = _fetch_archive_pattern_counts(db, user_id)
    match_cnt, _recent_cnt, drilldown, _ = _resolve_single_filter_drilldown(guide, counts)

    return PhaseStudyGuideRead(
        slug=guide.slug,
        category=guide.category,
        title=guide.title,
        subtitle=guide.subtitle,
        active_band=active_band,
        recommended_bands=list(guide.recommended_bands),
        goal=guide.goal,
        checklist=list(guide.checklist),
        pawn_structure=guide.pawn_structure,
        pitfall=guide.pitfall,
        level_focus=LevelFocusMap(**guide.level_focus),
        active_level_focus=guide.level_focus[active_band],
        matching_games_count=match_cnt,
        drilldown=drilldown,
        scenarios=[
            StudyScenarioRead(
                id=sc.id,
                label=sc.label,
                kind=sc.kind,
                fen=sc.fen,
                orientation=sc.orientation,
                san_moves=list(sc.san_moves),
                uci_moves=list(sc.uci_moves),
                explanation=sc.explanation,
                key_idea=sc.key_idea,
                step_visuals=build_step_visuals(
                    root_fen=sc.fen,
                    san_moves=list(sc.san_moves),
                    is_opening=False,
                    scenario_kind=sc.kind,
                    summary_hint=sc.explanation,
                    key_takeaway=sc.key_idea,
                ),
            )
            for sc in guide.scenarios
        ],
    )


def _build_opening_player_stats(
    db: Session,
    *,
    user_id: int,
    family_key: str,
    display_name: str,
) -> OpeningPlayerStatsRead:
    rows = db.execute(
        select(
            Game.player_color,
            func.count(Game.id).label("total_games"),
            func.sum(case((Game.player_result == "win", 1), else_=0)).label("wins"),
            func.sum(case((Game.player_result == "draw", 1), else_=0)).label("draws"),
            func.sum(case((Game.player_result == "loss", 1), else_=0)).label("losses"),
        )
        .where(Game.user_id == user_id, Game.opening_family_key == family_key)
        .group_by(Game.player_color)
    ).all()

    as_white: OpeningSidePlayerStatsRead | None = None
    as_black: OpeningSidePlayerStatsRead | None = None
    for color_raw, total, wins, draws, losses in rows:
        t = int(total or 0)
        if t <= 0:
            continue
        w = int(wins or 0)
        d = int(draws or 0)
        lo = int(losses or 0)
        score = round(((w + 0.5 * d) / t) * 100.0, 1)
        col: Literal["white", "black"] = "black" if color_raw == "black" else "white"
        side_label = "White" if col == "white" else "Black"
        side_stats = OpeningSidePlayerStatsRead(
            total_games=t,
            wins=w,
            draws=d,
            losses=lo,
            score_pct=score,
            drilldown=GameDrilldownDescriptor(
                label=f"{_plural(t, f'{display_name} game')} as {side_label}",
                expected_count=t,
                color=col,
                rated=None,
                opening_family=family_key,
            ),
        )
        if col == "white":
            as_white = side_stats
        else:
            as_black = side_stats

    return OpeningPlayerStatsRead(as_white=as_white, as_black=as_black)


def _extract_bounded_fallback_lines(
    db: Session,
    *,
    user_id: int,
    family_key: str,
) -> tuple[str | None, list[OpeningResponseLineRead]]:
    """Strictly bounded 2-step indexed extraction for non-catalog opening fallbacks (P1-3).

    Step 1: `LIMIT 6` recent standard-start games via `ix_games_user_opening_family`.
    Step 2: `game_plies` strictly for those `<= 6` game IDs and `ply_number <= 10`
    via `uq_game_plies_game_ply_number` (zero PGN parsing, zero full-archive scans).
    """
    recent_games = db.execute(
        select(Game.id, Game.player_color, Game.eco_code)
        .where(
            Game.user_id == user_id,
            Game.opening_family_key == family_key,
            Game.initial_fen.is_(None),
            Game.ply_count >= 4,
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(6)
    ).all()
    if not recent_games:
        return None, []

    game_ids = [int(g.id) for g in recent_games]
    first_eco = next((str(g.eco_code) for g in recent_games if g.eco_code), None)
    color_by_id = {
        int(g.id): ("black" if g.player_color == "black" else "white")
        for g in recent_games
    }

    ply_rows = db.execute(
        select(GamePly.game_id, GamePly.ply_number, GamePly.san, GamePly.uci)
        .where(GamePly.game_id.in_(game_ids), GamePly.ply_number <= 10)
        .order_by(GamePly.game_id.asc(), GamePly.ply_number.asc())
    ).all()

    plies_by_game: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for gid, _pnum, san, uci in ply_rows:
        plies_by_game[int(gid)].append((str(san), str(uci)))

    lines: list[OpeningResponseLineRead] = []
    seen_prefixes: set[tuple[str, ...]] = set()
    for gid in game_ids:
        raw_moves = plies_by_game.get(gid, [])
        if len(raw_moves) < 4:
            continue
        board = chess.Board()
        verified_san: list[str] = []
        verified_uci: list[str] = []
        valid = True
        for _san_tok, uci_tok in raw_moves[:10]:
            try:
                mv = chess.Move.from_uci(uci_tok.strip().lower())
                if mv not in board.legal_moves:
                    valid = False
                    break
                verified_san.append(board.san(mv))
                verified_uci.append(mv.uci())
                board.push(mv)
            except ValueError:
                valid = False
                break
        if not valid or len(verified_san) < 4:
            continue
        prefix_key = tuple(verified_uci[:6])
        if prefix_key in seen_prefixes:
            continue
        seen_prefixes.add(prefix_key)
        col = color_by_id[gid]
        side_label = "White" if col == "white" else "Black"
        idx = len(lines) + 1
        lines.append(
            OpeningResponseLineRead(
                id=f"archive-line-{idx}",
                label=(
                    f"Your recent line as {side_label}"
                    if idx == 1
                    else f"Recent game line #{idx}"
                ),
                opponent_move_hint="Pulled directly from your recent games in this opening family.",
                san_moves=verified_san,
                uci_moves=verified_uci,
                plan=(
                    "Step through this opening sequence from your games, then drag alternative "
                    "moves on the board to compare ideas with local Stockfish."
                ),
                key_break="Test central pawn breaks and early piece coordination.",
                step_visuals=build_step_visuals(
                    root_fen=chess.STARTING_FEN,
                    san_moves=verified_san,
                    is_opening=True,
                ),
            )
        )
        if len(lines) >= 2:
            break

    return first_eco, lines


def get_opening_study_guide(
    db: Session,
    *,
    user_id: int,
    family_key: str,
    preferred_color: Literal["white", "black"] | None = None,
) -> OpeningStudyGuideRead:
    """Return curated multi-response OpeningStudyGuideRead or graceful non-catalog fallback."""
    cleaned_key = family_key.strip().lower()
    profile = resolve_coaching_level_profile(db, user_id)
    active_band = profile.active_band
    catalog = get_opening_book_catalog()
    entry: OpeningCatalogEntry | None = catalog.get_by_family_key(cleaned_key)

    if entry is not None:
        player_stats = _build_opening_player_stats(
            db, user_id=user_id, family_key=entry.family_key, display_name=entry.name
        )
        default_orientation: Literal["white", "black"] = (
            preferred_color if preferred_color is not None else entry.recommended_side
        )
        level_map = entry.level_focus or _FALLBACK_OPENING_LEVEL_FOCUS
        return OpeningStudyGuideRead(
            family_key=entry.family_key,
            name=entry.name,
            eco=entry.eco,
            is_curated=True,
            fallback_note=None,
            initiator=entry.initiator,
            recommended_side=entry.recommended_side,
            default_orientation=default_orientation,
            active_band=active_band,
            style_tags=list(entry.style_tags),
            description=entry.description,
            goal=entry.goal or entry.description,
            pawn_structure=entry.pawn_structure,
            piece_squares=entry.piece_squares,
            pitfall=entry.pitfall,
            level_focus=LevelFocusMap(**level_map),
            active_level_focus=level_map[active_band],
            starter_line_san=list(entry.san_moves),
            responses=[
                OpeningResponseLineRead(
                    id=r.id,
                    label=r.label,
                    opponent_move_hint=r.opponent_move_hint,
                    san_moves=list(r.san_moves),
                    uci_moves=list(r.uci_moves),
                    plan=r.plan,
                    key_break=r.key_break,
                    step_visuals=build_step_visuals(
                        root_fen=chess.STARTING_FEN,
                        san_moves=list(r.san_moves),
                        is_opening=True,
                        summary_hint=r.plan,
                        key_takeaway=r.key_break,
                    ),
                )
                for r in entry.responses
            ],
            counter_lines=[
                OpeningCounterLineRead(
                    for_side=cl.for_side,
                    label=cl.label,
                    eco=cl.eco,
                    san_moves=list(cl.san_moves),
                    uci_moves=list(cl.uci_moves),
                    idea=cl.idea,
                )
                for cl in entry.counter_lines
            ],
            player_stats=player_stats,
        )

    # Graceful non-catalog opening fallback (NEVER 404 for a valid opening family slug!)
    display_name = _friendly_opening_name(cleaned_key)
    initiator = catalog.initiator_for_family(cleaned_key)
    recommended_side: Literal["white", "black"] = "black" if initiator == "black" else "white"
    default_orientation = preferred_color if preferred_color is not None else recommended_side
    player_stats = _build_opening_player_stats(
        db, user_id=user_id, family_key=cleaned_key, display_name=display_name
    )
    fallback_eco, fallback_lines = _extract_bounded_fallback_lines(
        db, user_id=user_id, family_key=cleaned_key
    )
    starter_san = fallback_lines[0].san_moves if fallback_lines else []

    return OpeningStudyGuideRead(
        family_key=cleaned_key,
        name=display_name,
        eco=fallback_eco,
        is_curated=False,
        fallback_note=(
            "This opening family does not have a curated multi-response guide yet. "
            "Explore a representative line on the board below or ask the coach for tailored plans."
        ),
        initiator=initiator,
        recommended_side=recommended_side,
        default_orientation=default_orientation,
        active_band=active_band,
        style_tags=[],
        description=(
            f"Practical study view for {display_name} with live board exploration and "
            "direct AI Coach handoff."
        ),
        goal=(
            "Develop your minor pieces harmoniously toward the center, get your king castled "
            "safely, and prepare a timely pawn break before launching wing attacks."
        ),
        pawn_structure=(
            "Keep your central pawns flexible and look for pawn breaks that open lines for your "
            "better-developed pieces."
        ),
        piece_squares=(
            "Place knights where they control central squares, bishops on open diagonals, and "
            "rooks on central or half-open files once castled."
        ),
        pitfall=(
            "Moving the same piece repeatedly or pushing flank pawns before completing minor-piece "
            "development and castling."
        ),
        level_focus=LevelFocusMap(**_FALLBACK_OPENING_LEVEL_FOCUS),
        active_level_focus=_FALLBACK_OPENING_LEVEL_FOCUS[active_band],
        starter_line_san=starter_san,
        responses=fallback_lines,
        counter_lines=[],
        player_stats=player_stats,
    )
