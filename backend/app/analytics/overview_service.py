"""Archive-Wide & Engine-Backed Player Overview service (FR-001..FR-014, NFR-001)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.confidence import (
    ConfidenceLevel,
    build_metric_comparison,
    evaluate_game_delta_confidence,
    evaluate_persistent_game_confidence,
    evaluate_tt_delta_confidence,
    evaluate_within_slice_tt_confidence,
    round_opt,
)
from app.analytics.openings import display_name_for_family_key, format_eco_range
from app.analytics.partitioning import (
    TIME_CLASS_TIE_ORDER,
    ColorFilter,
    RatedScope,
    RatingGameSample,
    SpecificTimeClass,
    TimeClassFilter,
    WindowSlice,
    WindowType,
    build_drilldown_descriptor,
    build_rating_trajectory,
    ensure_utc,
    partition_rows,
)
from app.analytics.signals import (
    SignalCandidate,
    make_chronic_game_candidate,
    make_chronic_tt_penalty_candidate,
    make_delta_candidate,
    select_and_rank_key_signals,
)
from app.analytics.terminations import (
    DECISIVE_CATEGORY_ORDER,
    DRAW_CATEGORY_ORDER,
    TERMINATION_LABELS,
    TerminationCategory,
    map_termination_category,
)
from app.models import Game, GameAnalysisSummary, utc_now
from app.schemas import OverviewResponse, PlatformFilter, SpecificPlatform

PLATFORM_TIE_ORDER: tuple[str, ...] = ("chesscom", "lichess", "pgn")

WINNING_CONVERSION_THRESHOLD = 85.0
WORSE_DEFENSE_THRESHOLD = 20.0

WINDOW_LABELS: dict[WindowType, str] = {
    "last_30_games": "last 30 games",
    "last_50_games": "last 50 games",
    "last_30_days": "last 30 days",
    "last_90_days": "last 90 days",
}


@dataclass(frozen=True)
class OverviewGameRow:
    """Compact scalar projection of Game + GameAnalysisSummary (no PGN, no GamePly scan)."""

    id: int
    played_at: datetime
    time_class: str
    rated: bool
    player_color: str
    white_rating: int | None
    black_rating: int | None
    player_result: str
    termination: str
    eco_code: str | None
    opening_name: str | None
    opening_family_key: str
    ply_count: int
    analysis_status: str

    # GameAnalysisSummary scalar fields (None when unanalyzed)
    has_summary: bool
    player_accuracy: float | None
    opening_accuracy: float | None
    middlegame_accuracy: float | None
    endgame_accuracy: float | None
    player_acpl: float | None
    best_count: int
    good_count: int
    inaccuracy_count: int
    mistake_count: int
    blunder_count: int
    missed_opportunity_count: int
    time_trouble_moves_count: int | None
    tt_blunder_count: int | None
    tt_mistake_count: int | None
    tt_accuracy_sum: float | None
    normal_clock_moves_count: int | None
    normal_clock_blunder_count: int | None
    normal_clock_mistake_count: int | None
    normal_clock_accuracy_sum: float | None
    peak_win_prob: float | None
    worst_win_prob: float | None
    platform: str = "chesscom"

    @property
    def player_rating(self) -> int | None:
        return self.white_rating if self.player_color == "white" else self.black_rating

    @property
    def is_analyzed_eligible(self) -> bool:
        return self.analysis_status == "analyzed" and self.ply_count >= 1 and self.has_summary

    @property
    def has_player_moves(self) -> bool:
        return self.is_analyzed_eligible and self.player_accuracy is not None

    @property
    def total_player_moves(self) -> int:
        return (
            self.best_count
            + self.good_count
            + self.inaccuracy_count
            + self.mistake_count
            + self.blunder_count
            + self.missed_opportunity_count
        )


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count:,} {word}"


def _record_split(rows: list[OverviewGameRow]) -> dict[str, object]:
    wins = 0
    draws = 0
    losses = 0
    for r in rows:
        if r.player_result == "win":
            wins += 1
        elif r.player_result == "loss":
            losses += 1
        else:
            draws += 1
    total = wins + draws + losses
    score_pct = ((wins + 0.5 * draws) / total) * 100.0 if total > 0 else None
    return {
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "total": total,
        "score_pct": round_opt(score_pct, 2),
        "_raw_score_pct": score_pct,
    }


def _strip_internal(split: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in split.items() if not k.startswith("_")}


def _mean_opt(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _compute_conversion_stats(rows: list[OverviewGameRow]) -> dict[str, object]:
    winning = [
        r
        for r in rows
        if r.is_analyzed_eligible
        and r.peak_win_prob is not None
        and r.peak_win_prob >= WINNING_CONVERSION_THRESHOLD
    ]
    converted = sum(1 for r in winning if r.player_result == "win")
    drawn = sum(1 for r in winning if r.player_result == "draw")
    lost = sum(1 for r in winning if r.player_result == "loss")
    unconverted = drawn + lost
    total = len(winning)
    rate = (converted / total) * 100.0 if total > 0 else None
    return {
        "winning_games": total,
        "converted": converted,
        "unconverted": unconverted,
        "drawn": drawn,
        "lost": lost,
        "rate_pct": round_opt(rate, 2),
        "_raw_rate": rate,
    }


def _compute_defense_stats(rows: list[OverviewGameRow]) -> dict[str, object]:
    worse = [
        r
        for r in rows
        if r.is_analyzed_eligible
        and r.worst_win_prob is not None
        and r.worst_win_prob <= WORSE_DEFENSE_THRESHOLD
    ]
    won = sum(1 for r in worse if r.player_result == "win")
    drawn = sum(1 for r in worse if r.player_result == "draw")
    lost = sum(1 for r in worse if r.player_result == "loss")
    saved = won + drawn
    total = len(worse)
    rate = (saved / total) * 100.0 if total > 0 else None
    return {
        "worse_games": total,
        "saved": saved,
        "won": won,
        "drawn": drawn,
        "lost": lost,
        "rate_pct": round_opt(rate, 2),
        "_raw_rate": rate,
    }


def _compute_tt_window_metrics(
    rows: list[OverviewGameRow],
    *,
    is_daily: bool,
) -> dict[str, object]:
    if is_daily:
        return {
            "clocked_analyzed_games": 0,
            "games_with_time_trouble": 0,
            "time_trouble_game_rate_pct": None,
            "tt_moves": 0,
            "tt_games": 0,
            "tt_blunder_rate_per_100": None,
            "tt_error_rate_per_100": None,
            "tt_accuracy": None,
            "normal_moves": 0,
            "normal_games": 0,
            "normal_blunder_rate_per_100": None,
            "normal_error_rate_per_100": None,
            "normal_accuracy": None,
            "penalty_error_rate_delta": None,
            "penalty_accuracy_delta": None,
            "within_slice_confidence": "insufficient",
            "within_slice_status": "not_applicable",
            "_raw_game_rate": None,
            "_raw_tt_error_rate": None,
            "_raw_normal_error_rate": None,
        }

    clocked_games = [
        r
        for r in rows
        if r.is_analyzed_eligible
        and r.time_class != "daily"
        and r.time_trouble_moves_count is not None
    ]
    clocked_count = len(clocked_games)
    tt_game_count = sum(1 for r in clocked_games if (r.time_trouble_moves_count or 0) > 0)
    game_rate = (tt_game_count / clocked_count) * 100.0 if clocked_count > 0 else None

    tt_moves = 0
    tt_games = 0
    tt_blunders = 0
    tt_mistakes = 0
    tt_acc_sum = 0.0

    normal_moves = 0
    normal_games = 0
    normal_blunders = 0
    normal_mistakes = 0
    normal_acc_sum = 0.0

    for r in clocked_games:
        if r.normal_clock_moves_count is None or r.tt_accuracy_sum is None:
            continue
        t_m = r.time_trouble_moves_count or 0
        if t_m > 0:
            tt_moves += t_m
            tt_games += 1
            tt_blunders += r.tt_blunder_count or 0
            tt_mistakes += r.tt_mistake_count or 0
            tt_acc_sum += r.tt_accuracy_sum or 0.0

        n_m = r.normal_clock_moves_count or 0
        if n_m > 0:
            normal_moves += n_m
            normal_games += 1
            normal_blunders += r.normal_clock_blunder_count or 0
            normal_mistakes += r.normal_clock_mistake_count or 0
            normal_acc_sum += r.normal_clock_accuracy_sum or 0.0

    tt_blunder_rate = (tt_blunders / tt_moves) * 100.0 if tt_moves > 0 else None
    tt_error_rate = ((tt_blunders + tt_mistakes) / tt_moves) * 100.0 if tt_moves > 0 else None
    tt_acc = (tt_acc_sum / tt_moves) if tt_moves > 0 else None

    normal_blunder_rate = (normal_blunders / normal_moves) * 100.0 if normal_moves > 0 else None
    normal_error_rate = (
        ((normal_blunders + normal_mistakes) / normal_moves) * 100.0 if normal_moves > 0 else None
    )
    normal_acc = (normal_acc_sum / normal_moves) if normal_moves > 0 else None

    within_conf = evaluate_within_slice_tt_confidence(
        tt_moves=tt_moves,
        tt_games=tt_games,
        normal_moves=normal_moves,
        normal_games=normal_games,
    )
    penalty_err = (
        tt_error_rate - normal_error_rate
        if tt_error_rate is not None and normal_error_rate is not None
        else None
    )
    penalty_acc = tt_acc - normal_acc if tt_acc is not None and normal_acc is not None else None

    return {
        "clocked_analyzed_games": clocked_count,
        "games_with_time_trouble": tt_game_count,
        "time_trouble_game_rate_pct": round_opt(game_rate, 2),
        "tt_moves": tt_moves,
        "tt_games": tt_games,
        "tt_blunder_rate_per_100": round_opt(tt_blunder_rate, 2),
        "tt_error_rate_per_100": round_opt(tt_error_rate, 2),
        "tt_accuracy": round_opt(tt_acc, 2),
        "normal_moves": normal_moves,
        "normal_games": normal_games,
        "normal_blunder_rate_per_100": round_opt(normal_blunder_rate, 2),
        "normal_error_rate_per_100": round_opt(normal_error_rate, 2),
        "normal_accuracy": round_opt(normal_acc, 2),
        "penalty_error_rate_delta": round_opt(penalty_err, 2),
        "penalty_accuracy_delta": round_opt(penalty_acc, 2),
        "within_slice_confidence": within_conf,
        "within_slice_status": "ok" if within_conf != "insufficient" else "insufficient_data",
        "_raw_game_rate": game_rate,
        "_raw_tt_error_rate": tt_error_rate,
        "_raw_normal_error_rate": normal_error_rate,
    }


def _fetch_overview_rows(
    db: Session,
    *,
    user_id: int,
    time_class: TimeClassFilter,
    color: ColorFilter,
    rated: RatedScope,
    platform: PlatformFilter = "all",
) -> tuple[list[OverviewGameRow], int, int, list[str]]:
    """Fetch slim scalar Game + GameAnalysisSummary projection in one indexed query."""
    total_archive_games = int(
        db.scalar(select(func.count(Game.id)).where(Game.user_id == user_id)) or 0
    )
    raw_platforms = set(
        db.scalars(select(Game.platform).where(Game.user_id == user_id).distinct()).all()
    )
    available_platforms = [p for p in PLATFORM_TIE_ORDER if p in raw_platforms]

    base_filters = [Game.user_id == user_id]
    if platform != "all":
        base_filters.append(Game.platform == platform)
    if time_class != "all":
        base_filters.append(Game.time_class == time_class)
    if color != "both":
        base_filters.append(Game.player_color == color)

    unrated_games_in_slice = 0
    if rated == "rated_only":
        unrated_games_in_slice = int(
            db.scalar(select(func.count(Game.id)).where(*base_filters, Game.rated.is_(False))) or 0
        )
        slice_filters = [*base_filters, Game.rated.is_(True)]
    else:
        slice_filters = base_filters

    stmt = (
        select(
            Game.id,
            Game.platform,
            Game.played_at,
            Game.time_class,
            Game.rated,
            Game.player_color,
            Game.white_rating,
            Game.black_rating,
            Game.player_result,
            Game.termination,
            Game.eco_code,
            Game.opening_name,
            Game.opening_family_key,
            Game.ply_count,
            Game.analysis_status,
            GameAnalysisSummary.id.label("summary_id"),
            GameAnalysisSummary.player_accuracy,
            GameAnalysisSummary.opening_accuracy,
            GameAnalysisSummary.middlegame_accuracy,
            GameAnalysisSummary.endgame_accuracy,
            GameAnalysisSummary.player_acpl,
            GameAnalysisSummary.best_count,
            GameAnalysisSummary.good_count,
            GameAnalysisSummary.inaccuracy_count,
            GameAnalysisSummary.mistake_count,
            GameAnalysisSummary.blunder_count,
            GameAnalysisSummary.missed_opportunity_count,
            GameAnalysisSummary.time_trouble_moves_count,
            GameAnalysisSummary.tt_blunder_count,
            GameAnalysisSummary.tt_mistake_count,
            GameAnalysisSummary.tt_accuracy_sum,
            GameAnalysisSummary.normal_clock_moves_count,
            GameAnalysisSummary.normal_clock_blunder_count,
            GameAnalysisSummary.normal_clock_mistake_count,
            GameAnalysisSummary.normal_clock_accuracy_sum,
            GameAnalysisSummary.peak_win_prob,
            GameAnalysisSummary.worst_win_prob,
        )
        .select_from(Game)
        .outerjoin(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(*slice_filters)
        .order_by(Game.played_at.desc(), Game.id.desc())
    )

    raw_rows = db.execute(stmt).all()
    rows = [
        OverviewGameRow(
            id=int(r.id),
            played_at=ensure_utc(r.played_at),
            time_class=str(r.time_class),
            rated=bool(r.rated),
            player_color=str(r.player_color),
            white_rating=r.white_rating,
            black_rating=r.black_rating,
            player_result=str(r.player_result),
            termination=str(r.termination),
            eco_code=r.eco_code,
            opening_name=r.opening_name,
            opening_family_key=str(r.opening_family_key),
            ply_count=int(r.ply_count),
            analysis_status=str(r.analysis_status),
            has_summary=r.summary_id is not None,
            player_accuracy=r.player_accuracy,
            opening_accuracy=r.opening_accuracy,
            middlegame_accuracy=r.middlegame_accuracy,
            endgame_accuracy=r.endgame_accuracy,
            player_acpl=r.player_acpl,
            best_count=int(r.best_count or 0),
            good_count=int(r.good_count or 0),
            inaccuracy_count=int(r.inaccuracy_count or 0),
            mistake_count=int(r.mistake_count or 0),
            blunder_count=int(r.blunder_count or 0),
            missed_opportunity_count=int(r.missed_opportunity_count or 0),
            time_trouble_moves_count=r.time_trouble_moves_count,
            tt_blunder_count=r.tt_blunder_count,
            tt_mistake_count=r.tt_mistake_count,
            tt_accuracy_sum=r.tt_accuracy_sum,
            normal_clock_moves_count=r.normal_clock_moves_count,
            normal_clock_blunder_count=r.normal_clock_blunder_count,
            normal_clock_mistake_count=r.normal_clock_mistake_count,
            normal_clock_accuracy_sum=r.normal_clock_accuracy_sum,
            peak_win_prob=r.peak_win_prob,
            worst_win_prob=r.worst_win_prob,
            platform=str(r.platform or "chesscom"),
        )
        for r in raw_rows
    ]
    return rows, total_archive_games, unrated_games_in_slice, available_platforms


def compute_overview_from_rows(
    rows_newest_first: list[OverviewGameRow],
    *,
    time_class: TimeClassFilter,
    color: ColorFilter,
    rated: RatedScope,
    window: WindowType,
    rating_time_class: SpecificTimeClass | None,
    computed_at: datetime,
    total_archive_games: int,
    unrated_games_in_slice: int,
    platform: PlatformFilter = "all",
    available_platforms: list[str] | None = None,
) -> OverviewResponse:
    """Pure deterministic computation of full OverviewResponse from projected rows."""
    recent_rows, baseline_rows, bounds = partition_rows(
        rows_newest_first,
        window=window,
        computed_at=computed_at,
    )
    overall_rows = rows_newest_first

    base_tc: SpecificTimeClass | None = None if time_class == "all" else time_class
    base_color: Literal["white", "black"] | None = None if color == "both" else color
    base_platform: SpecificPlatform | None = None if platform == "all" else platform
    window_label = WINDOW_LABELS[window]

    def make_dd(
        *,
        label: str,
        expected_count: int,
        window_slice: WindowSlice = "overall",
        tc: SpecificTimeClass | None = base_tc,
        col: Literal["white", "black"] | None = base_color,
        opening_family: str | None = None,
        result: Literal["win", "loss", "draw"] | None = None,
        termination_category: str | None = None,
        analyzed_only: bool = False,
        has_player_moves: bool = False,
        phase_present: Literal["opening", "middlegame", "endgame"] | None = None,
        conversion_bucket: Literal["winning_all", "winning_converted", "winning_unconverted"]
        | None = None,
        defense_bucket: Literal["worse_all", "worse_saved", "worse_lost"] | None = None,
        time_trouble_only: bool = False,
    ) -> dict[str, object]:
        return build_drilldown_descriptor(
            label=label,
            expected_count=expected_count,
            bounds=bounds,
            platform=base_platform,
            time_class=tc,
            color=col,
            rated_scope=rated,
            window_slice=window_slice,
            opening_family=opening_family,
            result=result,
            termination_category=termination_category,
            analyzed_only=analyzed_only,
            has_player_moves=has_player_moves,
            phase_present=phase_present,
            conversion_bucket=conversion_bucket,
            defense_bucket=defense_bucket,
            time_trouble_only=time_trouble_only,
        )

    # ------------------------------------------------------------------
    # Partition & Analyzed Coverage Counts (FR-002, FR-003)
    # ------------------------------------------------------------------
    overall_analyzed_rows = [r for r in overall_rows if r.is_analyzed_eligible]
    recent_analyzed_rows = [r for r in recent_rows if r.is_analyzed_eligible]
    baseline_analyzed_rows = [r for r in baseline_rows if r.is_analyzed_eligible]

    partition_payload = {
        "computed_at": bounds.computed_at,
        "window": bounds.window,
        "snapshot_max_played_at": bounds.snapshot_max_played_at,
        "snapshot_max_game_id": bounds.snapshot_max_game_id,
        "recent_min_played_at": bounds.recent_min_played_at,
        "recent_min_game_id": bounds.recent_min_game_id,
        "cutoff_played_at": bounds.cutoff_played_at,
        "overall_games": len(overall_rows),
        "recent_games": len(recent_rows),
        "baseline_games": len(baseline_rows),
        "overall_analyzed": len(overall_analyzed_rows),
        "recent_analyzed": len(recent_analyzed_rows),
        "baseline_analyzed": len(baseline_analyzed_rows),
        "total_archive_games": total_archive_games,
        "unrated_games_in_slice": unrated_games_in_slice,
    }

    # ------------------------------------------------------------------
    # Archive-Wide Layer (FR-004, FR-005, FR-006, FR-007)
    # ------------------------------------------------------------------
    rec_overall = _record_split(overall_rows)
    rec_recent = _record_split(recent_rows)
    rec_baseline = _record_split(baseline_rows)
    overall_score_cmp = build_metric_comparison(
        overall=rec_overall["_raw_score_pct"],  # type: ignore[arg-type]
        recent=rec_recent["_raw_score_pct"],  # type: ignore[arg-type]
        baseline=rec_baseline["_raw_score_pct"],  # type: ignore[arg-type]
        sample_overall=int(rec_overall["total"]),  # type: ignore[arg-type]
        sample_recent=int(rec_recent["total"]),  # type: ignore[arg-type]
        sample_baseline=int(rec_baseline["total"]),  # type: ignore[arg-type]
        kind="general",
    )

    archive_record = {
        "overall": _strip_internal(rec_overall),
        "recent": _strip_internal(rec_recent),
        "baseline": _strip_internal(rec_baseline),
        "score_comparison": overall_score_cmp,
        "recent_drilldown": make_dd(
            label=f"{_plural(len(recent_rows), 'recent game')}",
            expected_count=len(recent_rows),
            window_slice="recent",
        ),
        "overall_drilldown": make_dd(
            label=f"{_plural(len(overall_rows), 'matching game')}",
            expected_count=len(overall_rows),
            window_slice="overall",
        ),
    }

    # Color breakdown
    color_breakdown: list[dict[str, object]] = []
    for side in ("white", "black"):
        if color != "both" and color != side:
            continue
        c_ov = [r for r in overall_rows if r.player_color == side]
        c_re = [r for r in recent_rows if r.player_color == side]
        c_ba = [r for r in baseline_rows if r.player_color == side]
        sp_ov, sp_re, sp_ba = _record_split(c_ov), _record_split(c_re), _record_split(c_ba)
        side_label = "White" if side == "white" else "Black"
        color_breakdown.append(
            {
                "color": side,
                "overall": _strip_internal(sp_ov),
                "recent": _strip_internal(sp_re),
                "baseline": _strip_internal(sp_ba),
                "score_comparison": build_metric_comparison(
                    overall=sp_ov["_raw_score_pct"],  # type: ignore[arg-type]
                    recent=sp_re["_raw_score_pct"],  # type: ignore[arg-type]
                    baseline=sp_ba["_raw_score_pct"],  # type: ignore[arg-type]
                    sample_overall=len(c_ov),
                    sample_recent=len(c_re),
                    sample_baseline=len(c_ba),
                    kind="general",
                ),
                "drilldown": make_dd(
                    label=f"{_plural(len(c_ov), f'{side_label} game')}",
                    expected_count=len(c_ov),
                    col=side,
                ),
            }
        )

    # Time control breakdown
    tc_breakdown: list[dict[str, object]] = []
    for tc in TIME_CLASS_TIE_ORDER:
        if time_class != "all" and time_class != tc:
            continue
        t_ov = [r for r in overall_rows if r.time_class == tc]
        if not t_ov:
            continue
        t_re = [r for r in recent_rows if r.time_class == tc]
        t_ba = [r for r in baseline_rows if r.time_class == tc]
        sp_ov, sp_re, sp_ba = _record_split(t_ov), _record_split(t_re), _record_split(t_ba)
        tc_breakdown.append(
            {
                "time_class": tc,
                "overall": _strip_internal(sp_ov),
                "recent": _strip_internal(sp_re),
                "baseline": _strip_internal(sp_ba),
                "score_comparison": build_metric_comparison(
                    overall=sp_ov["_raw_score_pct"],  # type: ignore[arg-type]
                    recent=sp_re["_raw_score_pct"],  # type: ignore[arg-type]
                    baseline=sp_ba["_raw_score_pct"],  # type: ignore[arg-type]
                    sample_overall=len(t_ov),
                    sample_recent=len(t_re),
                    sample_baseline=len(t_ba),
                    kind="general",
                ),
                "drilldown": make_dd(
                    label=f"{_plural(len(t_ov), f'{tc.capitalize()} game')}",
                    expected_count=len(t_ov),
                    tc=tc,
                ),
            }
        )

    # Single-pool Rating Trajectory (FR-005) — never mix rating scales across platforms
    recent_ids = {r.id for r in recent_rows}
    samples_by_pool: dict[SpecificTimeClass, list[RatingGameSample]] = {
        "rapid": [],
        "blitz": [],
        "bullet": [],
        "daily": [],
    }
    rated_counts_by_platform: dict[str, int] = defaultdict(int)
    for r in overall_rows:
        if r.player_rating is not None and r.time_class in samples_by_pool:
            rated_counts_by_platform[r.platform] += 1

    chosen_rating_platform: str | None = None
    if rated_counts_by_platform:
        if platform != "all":
            chosen_rating_platform = (
                platform if rated_counts_by_platform.get(platform, 0) > 0 else None
            )
        else:
            chosen_rating_platform = max(
                rated_counts_by_platform.keys(),
                key=lambda p: (
                    rated_counts_by_platform[p],
                    -(PLATFORM_TIE_ORDER.index(p) if p in PLATFORM_TIE_ORDER else 99),
                ),
            )

    # Iterate chronologically oldest-first: reverse of rows_newest_first
    for r in reversed(overall_rows):
        if r.player_rating is None or r.time_class not in samples_by_pool:
            continue
        if chosen_rating_platform is not None and r.platform != chosen_rating_platform:
            continue
        tc_key: SpecificTimeClass = r.time_class  # type: ignore[assignment]
        samples_by_pool[tc_key].append(
            RatingGameSample(
                game_id=r.id,
                played_at=r.played_at,
                rating=r.player_rating,
                partition="recent" if r.id in recent_ids else "baseline",
            )
        )

    rating_traj = build_rating_trajectory(
        samples_by_pool=samples_by_pool,
        selected_time_class_filter=time_class,
        rating_time_class_override=rating_time_class,
    )
    rating_trajectory_payload = {
        "active_time_class": rating_traj.active_time_class,
        "rating_platform": chosen_rating_platform if rating_traj.total_rated_games > 0 else None,
        "available_pools": rating_traj.available_pools,
        "current_rating": rating_traj.current_rating,
        "period_high": rating_traj.period_high,
        "period_low": rating_traj.period_low,
        "recent_net_change": rating_traj.recent_net_change,
        "total_rated_games": rating_traj.total_rated_games,
        "recent_rated_games": rating_traj.recent_rated_games,
        "baseline_rated_games": rating_traj.baseline_rated_games,
        "recent_boundary_index": rating_traj.recent_boundary_index,
        "recent_boundary_played_at": rating_traj.recent_boundary_played_at,
        "bucketed": rating_traj.bucketed,
        "points": [
            {
                "played_at": pt.played_at,
                "rating": pt.rating,
                "partition": pt.partition,
                "game_id": pt.game_id,
                "bucket_games": pt.bucket_games,
                "min_rating": pt.min_rating,
                "max_rating": pt.max_rating,
            }
            for pt in rating_traj.points
        ],
    }

    # Termination Profile (FR-006)
    win_counts_ov: dict[TerminationCategory, int] = defaultdict(int)
    win_counts_re: dict[TerminationCategory, int] = defaultdict(int)
    win_counts_ba: dict[TerminationCategory, int] = defaultdict(int)
    loss_counts_ov: dict[TerminationCategory, int] = defaultdict(int)
    loss_counts_re: dict[TerminationCategory, int] = defaultdict(int)
    loss_counts_ba: dict[TerminationCategory, int] = defaultdict(int)
    draw_counts_ov: dict[TerminationCategory, int] = defaultdict(int)
    draw_counts_re: dict[TerminationCategory, int] = defaultdict(int)
    draw_counts_ba: dict[TerminationCategory, int] = defaultdict(int)

    for r in overall_rows:
        cat = map_termination_category(r.player_result, r.termination)
        in_recent = r.id in recent_ids
        if r.player_result == "win":
            win_counts_ov[cat] += 1
            if in_recent:
                win_counts_re[cat] += 1
            else:
                win_counts_ba[cat] += 1
        elif r.player_result == "loss":
            loss_counts_ov[cat] += 1
            if in_recent:
                loss_counts_re[cat] += 1
            else:
                loss_counts_ba[cat] += 1
        else:
            draw_counts_ov[cat] += 1
            if in_recent:
                draw_counts_re[cat] += 1
            else:
                draw_counts_ba[cat] += 1

    wins_ov = int(rec_overall["wins"])  # type: ignore[arg-type]
    wins_re = int(rec_recent["wins"])  # type: ignore[arg-type]
    wins_ba = int(rec_baseline["wins"])  # type: ignore[arg-type]
    losses_ov = int(rec_overall["losses"])  # type: ignore[arg-type]
    losses_re = int(rec_recent["losses"])  # type: ignore[arg-type]
    losses_ba = int(rec_baseline["losses"])  # type: ignore[arg-type]
    draws_ov = int(rec_overall["draws"])  # type: ignore[arg-type]
    draws_re = int(rec_recent["draws"])  # type: ignore[arg-type]
    draws_ba = int(rec_baseline["draws"])  # type: ignore[arg-type]

    def _build_term_items(
        order: tuple[TerminationCategory, ...],
        result_key: Literal["win", "loss", "draw"],
        noun_singular: str,
        noun_plural: str,
        c_ov: dict[TerminationCategory, int],
        c_re: dict[TerminationCategory, int],
        c_ba: dict[TerminationCategory, int],
        denom_ov: int,
        denom_re: int,
        denom_ba: int,
    ) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for cat in order:
            cnt_ov = c_ov[cat]
            cnt_re = c_re[cat]
            cnt_ba = c_ba[cat]
            pct_ov = (cnt_ov / denom_ov) * 100.0 if denom_ov > 0 else None
            pct_re = (cnt_re / denom_re) * 100.0 if denom_re > 0 else None
            pct_ba = (cnt_ba / denom_ba) * 100.0 if denom_ba > 0 else None
            label_name = TERMINATION_LABELS[cat].lower()
            items.append(
                {
                    "category": cat,
                    "label": TERMINATION_LABELS[cat],
                    "count_overall": cnt_ov,
                    "count_recent": cnt_re,
                    "count_baseline": cnt_ba,
                    "share": build_metric_comparison(
                        overall=pct_ov,
                        recent=pct_re,
                        baseline=pct_ba,
                        sample_overall=denom_ov,
                        sample_recent=denom_re,
                        sample_baseline=denom_ba,
                        kind="general",
                    ),
                    "drilldown": make_dd(
                        label=f"{_plural(cnt_ov, noun_singular, noun_plural)} by {label_name}",
                        expected_count=cnt_ov,
                        result=result_key,
                        termination_category=cat,
                    ),
                }
            )
        return items

    draw_rate_cmp = build_metric_comparison(
        overall=(draws_ov / len(overall_rows)) * 100.0 if overall_rows else None,
        recent=(draws_re / len(recent_rows)) * 100.0 if recent_rows else None,
        baseline=(draws_ba / len(baseline_rows)) * 100.0 if baseline_rows else None,
        sample_overall=len(overall_rows),
        sample_recent=len(recent_rows),
        sample_baseline=len(baseline_rows),
        kind="general",
    )

    win_categories = _build_term_items(
        DECISIVE_CATEGORY_ORDER,
        "win",
        "win",
        "wins",
        win_counts_ov,
        win_counts_re,
        win_counts_ba,
        wins_ov,
        wins_re,
        wins_ba,
    )
    loss_categories = _build_term_items(
        DECISIVE_CATEGORY_ORDER,
        "loss",
        "loss",
        "losses",
        loss_counts_ov,
        loss_counts_re,
        loss_counts_ba,
        losses_ov,
        losses_re,
        losses_ba,
    )
    draw_categories = _build_term_items(
        DRAW_CATEGORY_ORDER,
        "draw",
        "draw",
        "draws",
        draw_counts_ov,
        draw_counts_re,
        draw_counts_ba,
        draws_ov,
        draws_re,
        draws_ba,
    )

    terminations_payload = {
        "wins_total": {"overall": wins_ov, "recent": wins_re, "baseline": wins_ba},
        "losses_total": {"overall": losses_ov, "recent": losses_re, "baseline": losses_ba},
        "draws_total": {"overall": draws_ov, "recent": draws_re, "baseline": draws_ba},
        "draw_rate": draw_rate_cmp,
        "win_categories": win_categories,
        "loss_categories": loss_categories,
        "draw_categories": draw_categories,
    }

    # Opening Repertoire Performance (FR-007)
    opening_groups: dict[tuple[Literal["white", "black"], str], list[OverviewGameRow]] = (
        defaultdict(list)
    )
    for r in overall_rows:
        side_key: Literal["white", "black"] = "white" if r.player_color == "white" else "black"
        opening_groups[(side_key, r.opening_family_key)].append(r)

    openings_by_color: dict[str, list[dict[str, object]]] = {"white": [], "black": []}
    opening_raw_records: list[dict[str, object]] = []

    for (side_key, family_key), group_rows in opening_groups.items():
        g_recent = [r for r in group_rows if r.id in recent_ids]
        g_baseline = [r for r in group_rows if r.id not in recent_ids]

        sp_ov = _record_split(group_rows)
        sp_re = _record_split(g_recent)
        sp_ba = _record_split(g_baseline)

        sample_row = group_rows[0]
        display_name = display_name_for_family_key(
            family_key, sample_row.opening_name, sample_row.eco_code
        )
        eco_range = format_eco_range({r.eco_code for r in group_rows if r.eco_code})
        conf = evaluate_game_delta_confidence(len(g_recent), len(g_baseline), "opening")
        raw_re = sp_re["_raw_score_pct"]
        raw_ba = sp_ba["_raw_score_pct"]
        raw_ov = sp_ov["_raw_score_pct"]
        delta_score = (
            round(float(raw_re) - float(raw_ba), 2)
            if raw_re is not None and raw_ba is not None
            else None
        )
        side_label = "White" if side_key == "white" else "Black"

        entry = {
            "color": side_key,
            "family_key": family_key,
            "display_name": display_name,
            "eco_range": eco_range,
            "total_games": len(group_rows),
            "wins": sp_ov["wins"],
            "draws": sp_ov["draws"],
            "losses": sp_ov["losses"],
            "overall_score_pct": round(float(raw_ov or 0.0), 2),
            "recent_games": len(g_recent),
            "recent_score_pct": sp_re["score_pct"],
            "baseline_games": len(g_baseline),
            "baseline_score_pct": sp_ba["score_pct"],
            "delta_score_pct": delta_score,
            "confidence": conf,
            "drilldown": make_dd(
                label=f"{_plural(len(group_rows), f'{display_name} game')} as {side_label}",
                expected_count=len(group_rows),
                col=side_key,
                opening_family=family_key,
            ),
        }
        openings_by_color[side_key].append(entry)
        opening_raw_records.append(
            {
                "color": side_key,
                "side_label": side_label,
                "family_key": family_key,
                "display_name": display_name,
                "total_games": len(group_rows),
                "recent_games": len(g_recent),
                "baseline_games": len(g_baseline),
                "raw_overall_score": raw_ov,
                "raw_recent_score": raw_re,
                "raw_baseline_score": raw_ba,
                "delta_confidence": conf,
            }
        )

    for side_key in ("white", "black"):
        openings_by_color[side_key].sort(
            key=lambda item: (-int(item["total_games"]), str(item["family_key"]))  # type: ignore[arg-type]
        )

    # ------------------------------------------------------------------
    # Engine-Backed Layer (FR-008, FR-009, FR-010, FR-011)
    # ------------------------------------------------------------------
    pm_ov = [r for r in overall_analyzed_rows if r.has_player_moves]
    pm_re = [r for r in recent_analyzed_rows if r.has_player_moves]
    pm_ba = [r for r in baseline_analyzed_rows if r.has_player_moves]

    acc_ov = _mean_opt([r.player_accuracy for r in pm_ov if r.player_accuracy is not None])
    acc_re = _mean_opt([r.player_accuracy for r in pm_re if r.player_accuracy is not None])
    acc_ba = _mean_opt([r.player_accuracy for r in pm_ba if r.player_accuracy is not None])
    overall_accuracy_cmp = build_metric_comparison(
        overall=acc_ov,
        recent=acc_re,
        baseline=acc_ba,
        sample_overall=len(pm_ov),
        sample_recent=len(pm_re),
        sample_baseline=len(pm_ba),
        kind="general",
    )

    acpl_ov = _mean_opt([r.player_acpl for r in pm_ov if r.player_acpl is not None])
    acpl_re = _mean_opt([r.player_acpl for r in pm_re if r.player_acpl is not None])
    acpl_ba = _mean_opt([r.player_acpl for r in pm_ba if r.player_acpl is not None])
    player_acpl_cmp = build_metric_comparison(
        overall=acpl_ov,
        recent=acpl_re,
        baseline=acpl_ba,
        sample_overall=len(pm_ov),
        sample_recent=len(pm_re),
        sample_baseline=len(pm_ba),
        kind="general",
    )

    # Per-phase accuracies (strictly non-null games per phase)
    phase_data: dict[Literal["opening", "middlegame", "endgame"], dict[str, object]] = {}
    phase_raw: dict[
        Literal["opening", "middlegame", "endgame"],
        tuple[float | None, float | None, float | None, int, int, int],
    ] = {}
    phase_labels = {"opening": "an opening", "middlegame": "a middlegame", "endgame": "an endgame"}
    for phase_name in ("opening", "middlegame", "endgame"):
        attr = f"{phase_name}_accuracy"
        vals_ov = [getattr(r, attr) for r in overall_analyzed_rows if getattr(r, attr) is not None]
        vals_re = [getattr(r, attr) for r in recent_analyzed_rows if getattr(r, attr) is not None]
        vals_ba = [getattr(r, attr) for r in baseline_analyzed_rows if getattr(r, attr) is not None]
        m_ov, m_re, m_ba = _mean_opt(vals_ov), _mean_opt(vals_re), _mean_opt(vals_ba)
        phase_raw[phase_name] = (m_ov, m_re, m_ba, len(vals_ov), len(vals_re), len(vals_ba))
        phase_data[phase_name] = {
            "accuracy": build_metric_comparison(
                overall=m_ov,
                recent=m_re,
                baseline=m_ba,
                sample_overall=len(vals_ov),
                sample_recent=len(vals_re),
                sample_baseline=len(vals_ba),
                kind="general",
            ),
            "drilldown": make_dd(
                label=(
                    f"{_plural(len(vals_ov), 'analyzed game')} reaching "
                    f"{phase_labels[phase_name]}"
                ),
                expected_count=len(vals_ov),
                analyzed_only=True,
                phase_present=phase_name,
            ),
        }

    # Error profile (per game & per 100 moves across player-move eligible games)
    moves_ov = sum(r.total_player_moves for r in pm_ov)
    moves_re = sum(r.total_player_moves for r in pm_re)
    moves_ba = sum(r.total_player_moves for r in pm_ba)

    def _error_rates(
        attr_names: tuple[str, ...],
    ) -> tuple[
        dict[str, object],
        dict[str, object],
        float | None,
        float | None,
        float | None,
        float | None,
        float | None,
        float | None,
    ]:
        cnt_ov = sum(sum(getattr(r, a) for a in attr_names) for r in pm_ov)
        cnt_re = sum(sum(getattr(r, a) for a in attr_names) for r in pm_re)
        cnt_ba = sum(sum(getattr(r, a) for a in attr_names) for r in pm_ba)

        pg_ov = cnt_ov / len(pm_ov) if pm_ov else None
        pg_re = cnt_re / len(pm_re) if pm_re else None
        pg_ba = cnt_ba / len(pm_ba) if pm_ba else None

        p100_ov = (cnt_ov / moves_ov) * 100.0 if moves_ov > 0 else None
        p100_re = (cnt_re / moves_re) * 100.0 if moves_re > 0 else None
        p100_ba = (cnt_ba / moves_ba) * 100.0 if moves_ba > 0 else None

        cmp_pg = build_metric_comparison(
            overall=pg_ov,
            recent=pg_re,
            baseline=pg_ba,
            sample_overall=len(pm_ov),
            sample_recent=len(pm_re),
            sample_baseline=len(pm_ba),
            kind="general",
        )
        cmp_p100 = build_metric_comparison(
            overall=p100_ov,
            recent=p100_re,
            baseline=p100_ba,
            sample_overall=len(pm_ov),
            sample_recent=len(pm_re),
            sample_baseline=len(pm_ba),
            kind="general",
        )
        return cmp_pg, cmp_p100, pg_ov, pg_re, pg_ba, p100_ov, p100_re, p100_ba

    bl_pg, bl_p100, bl_pg_ov, bl_pg_re, bl_pg_ba, _, _, _ = _error_rates(("blunder_count",))
    mi_pg, mi_p100, _, _, _, _, _, _ = _error_rates(("mistake_count",))
    in_pg, in_p100, _, _, _, _, _, _ = _error_rates(("inaccuracy_count",))
    mo_pg, mo_p100, _, _, _, _, _, _ = _error_rates(("missed_opportunity_count",))
    _, bm_p100, _, _, _, bm_p100_ov, bm_p100_re, bm_p100_ba = _error_rates(
        ("blunder_count", "mistake_count")
    )

    analyzed_pm_dd = make_dd(
        label=f"{_plural(len(pm_ov), 'analyzed game')}",
        expected_count=len(pm_ov),
        analyzed_only=True,
        has_player_moves=True,
    )

    errors_payload = {
        "total_player_moves_overall": moves_ov,
        "total_player_moves_recent": moves_re,
        "total_player_moves_baseline": moves_ba,
        "blunders_per_game": bl_pg,
        "blunders_per_100": bl_p100,
        "mistakes_per_game": mi_pg,
        "mistakes_per_100": mi_p100,
        "inaccuracies_per_game": in_pg,
        "inaccuracies_per_100": in_p100,
        "missed_opportunities_per_game": mo_pg,
        "missed_opportunities_per_100": mo_p100,
        "blunders_mistakes_per_100": bm_p100,
        "drilldown": analyzed_pm_dd,
    }

    # Winning-Position Conversion (FR-009)
    conv_ov = _compute_conversion_stats(overall_analyzed_rows)
    conv_re = _compute_conversion_stats(recent_analyzed_rows)
    conv_ba = _compute_conversion_stats(baseline_analyzed_rows)
    conv_cmp = build_metric_comparison(
        overall=conv_ov["_raw_rate"],  # type: ignore[arg-type]
        recent=conv_re["_raw_rate"],  # type: ignore[arg-type]
        baseline=conv_ba["_raw_rate"],  # type: ignore[arg-type]
        sample_overall=int(conv_ov["winning_games"]),  # type: ignore[arg-type]
        sample_recent=int(conv_re["winning_games"]),  # type: ignore[arg-type]
        sample_baseline=int(conv_ba["winning_games"]),  # type: ignore[arg-type]
        kind="conversion_defense",
    )
    conversion_payload = {
        "overall": _strip_internal(conv_ov),
        "recent": _strip_internal(conv_re),
        "baseline": _strip_internal(conv_ba),
        "comparison": conv_cmp,
        "converted_drilldown": make_dd(
            label=f"{_plural(int(conv_ov['converted']), 'converted winning game')}",  # type: ignore[arg-type]
            expected_count=int(conv_ov["converted"]),  # type: ignore[arg-type]
            analyzed_only=True,
            conversion_bucket="winning_converted",
        ),
        "unconverted_drilldown": make_dd(
            label=f"{_plural(int(conv_ov['unconverted']), 'unconverted winning game')}",  # type: ignore[arg-type]
            expected_count=int(conv_ov["unconverted"]),  # type: ignore[arg-type]
            analyzed_only=True,
            conversion_bucket="winning_unconverted",
        ),
        "all_drilldown": make_dd(
            label=f"{_plural(int(conv_ov['winning_games']), 'winning-position game')}",  # type: ignore[arg-type]
            expected_count=int(conv_ov["winning_games"]),  # type: ignore[arg-type]
            analyzed_only=True,
            conversion_bucket="winning_all",
        ),
    }

    # Defensive Resilience (FR-010)
    def_ov = _compute_defense_stats(overall_analyzed_rows)
    def_re = _compute_defense_stats(recent_analyzed_rows)
    def_ba = _compute_defense_stats(baseline_analyzed_rows)
    def_cmp = build_metric_comparison(
        overall=def_ov["_raw_rate"],  # type: ignore[arg-type]
        recent=def_re["_raw_rate"],  # type: ignore[arg-type]
        baseline=def_ba["_raw_rate"],  # type: ignore[arg-type]
        sample_overall=int(def_ov["worse_games"]),  # type: ignore[arg-type]
        sample_recent=int(def_re["worse_games"]),  # type: ignore[arg-type]
        sample_baseline=int(def_ba["worse_games"]),  # type: ignore[arg-type]
        kind="conversion_defense",
    )
    defense_payload = {
        "overall": _strip_internal(def_ov),
        "recent": _strip_internal(def_re),
        "baseline": _strip_internal(def_ba),
        "comparison": def_cmp,
        "saved_drilldown": make_dd(
            label=f"{_plural(int(def_ov['saved']), 'saved worse-position game')}",  # type: ignore[arg-type]
            expected_count=int(def_ov["saved"]),  # type: ignore[arg-type]
            analyzed_only=True,
            defense_bucket="worse_saved",
        ),
        "lost_drilldown": make_dd(
            label=f"{_plural(int(def_ov['lost']), 'lost worse-position game')}",  # type: ignore[arg-type]
            expected_count=int(def_ov["lost"]),  # type: ignore[arg-type]
            analyzed_only=True,
            defense_bucket="worse_lost",
        ),
        "all_drilldown": make_dd(
            label=f"{_plural(int(def_ov['worse_games']), 'worse-position game')}",  # type: ignore[arg-type]
            expected_count=int(def_ov["worse_games"]),  # type: ignore[arg-type]
            analyzed_only=True,
            defense_bucket="worse_all",
        ),
    }

    # Time Management & Time-Trouble Impact (FR-011)
    is_daily_slice = time_class == "daily"
    tt_ov = _compute_tt_window_metrics(overall_analyzed_rows, is_daily=is_daily_slice)
    tt_re = _compute_tt_window_metrics(recent_analyzed_rows, is_daily=is_daily_slice)
    tt_ba = _compute_tt_window_metrics(baseline_analyzed_rows, is_daily=is_daily_slice)

    tt_game_rate_cmp = build_metric_comparison(
        overall=tt_ov["_raw_game_rate"],  # type: ignore[arg-type]
        recent=tt_re["_raw_game_rate"],  # type: ignore[arg-type]
        baseline=tt_ba["_raw_game_rate"],  # type: ignore[arg-type]
        sample_overall=int(tt_ov["clocked_analyzed_games"]),  # type: ignore[arg-type]
        sample_recent=int(tt_re["clocked_analyzed_games"]),  # type: ignore[arg-type]
        sample_baseline=int(tt_ba["clocked_analyzed_games"]),  # type: ignore[arg-type]
        kind="general",
        not_applicable=is_daily_slice,
    )

    if is_daily_slice:
        tt_err_cmp: dict[str, object] = {
            "overall": None,
            "recent": None,
            "baseline": None,
            "delta": None,
            "sample_overall": 0,
            "sample_recent": 0,
            "sample_baseline": 0,
            "min_sample_required": 20,
            "confidence": "insufficient",
            "status": "not_applicable",
        }
        tt_section_status: Literal["ok", "insufficient_data", "not_applicable"] = "not_applicable"
        tt_na_reason: str | None = "Time-trouble metrics apply to live time controls only."
    else:
        tt_delta_conf = evaluate_tt_delta_confidence(
            tt_moves_recent=int(tt_re["tt_moves"]),  # type: ignore[arg-type]
            tt_games_recent=int(tt_re["tt_games"]),  # type: ignore[arg-type]
            tt_moves_baseline=int(tt_ba["tt_moves"]),  # type: ignore[arg-type]
            tt_games_baseline=int(tt_ba["tt_games"]),  # type: ignore[arg-type]
        )
        raw_re_err = tt_re["_raw_tt_error_rate"]
        raw_ba_err = tt_ba["_raw_tt_error_rate"]
        err_delta = (
            round(float(raw_re_err) - float(raw_ba_err), 2)
            if raw_re_err is not None and raw_ba_err is not None
            else None
        )
        tt_err_cmp = {
            "overall": round_opt(tt_ov["_raw_tt_error_rate"], 2),  # type: ignore[arg-type]
            "recent": round_opt(raw_re_err, 2),  # type: ignore[arg-type]
            "baseline": round_opt(raw_ba_err, 2),  # type: ignore[arg-type]
            "delta": err_delta,
            "sample_overall": int(tt_ov["tt_moves"]),  # type: ignore[arg-type]
            "sample_recent": int(tt_re["tt_moves"]),  # type: ignore[arg-type]
            "sample_baseline": int(tt_ba["tt_moves"]),  # type: ignore[arg-type]
            "min_sample_required": 20,
            "confidence": tt_delta_conf if err_delta is not None else "insufficient",
            "status": (
                "ok"
                if tt_delta_conf != "insufficient" and err_delta is not None
                else "insufficient_data"
            ),
        }
        tt_section_status = (
            "ok"
            if int(tt_ov["clocked_analyzed_games"]) > 0  # type: ignore[arg-type]
            else "insufficient_data"
        )
        tt_na_reason = None

    time_management_payload = {
        "status": tt_section_status,
        "not_applicable_reason": tt_na_reason,
        "overall": _strip_internal(tt_ov),
        "recent": _strip_internal(tt_re),
        "baseline": _strip_internal(tt_ba),
        "game_rate_comparison": tt_game_rate_cmp,
        "tt_error_rate_comparison": tt_err_cmp,
        "drilldown": make_dd(
            label=f"{_plural(int(tt_ov['games_with_time_trouble']), 'game')} with time trouble",  # type: ignore[arg-type]
            expected_count=int(tt_ov["games_with_time_trouble"]),  # type: ignore[arg-type]
            analyzed_only=True,
            time_trouble_only=True,
        ),
    }

    has_sufficient_engine_coverage = len(pm_re) >= 10 and len(pm_ba) >= 10
    coverage_payload = {
        "total_matching_games": len(overall_rows),
        "analyzed_matching_games": len(overall_analyzed_rows),
        "recent_total_games": len(recent_rows),
        "recent_analyzed_games": len(recent_analyzed_rows),
        "baseline_total_games": len(baseline_rows),
        "baseline_analyzed_games": len(baseline_analyzed_rows),
        "eligible_player_move_games_overall": len(pm_ov),
        "eligible_player_move_games_recent": len(pm_re),
        "eligible_player_move_games_baseline": len(pm_ba),
        "has_sufficient_comparison_coverage": has_sufficient_engine_coverage,
    }

    # ------------------------------------------------------------------
    # Deterministic Key Signals Generation (FR-013)
    # ------------------------------------------------------------------
    candidates: list[SignalCandidate] = []

    def _add(cand: SignalCandidate | None) -> None:
        if cand is not None:
            candidates.append(cand)

    # 1. Overall Score %
    _add(
        make_delta_candidate(
            signal_id="delta:overall_score_pct",
            category="results",
            metric_key="overall_score_pct",
            confidence=overall_score_cmp["confidence"],  # type: ignore[arg-type]
            recent_value=rec_recent["_raw_score_pct"],  # type: ignore[arg-type]
            baseline_value=rec_baseline["_raw_score_pct"],  # type: ignore[arg-type]
            overall_value=rec_overall["_raw_score_pct"],  # type: ignore[arg-type]
            sample_recent=len(recent_rows),
            sample_baseline=len(baseline_rows),
            sample_overall=len(overall_rows),
            unit="pp",
            headline_fn=lambda d, _r, _b, dl: (
                f"Overall score rose {abs(dl):.1f}%"
                if d == "improvement"
                else f"Overall score fell {abs(dl):.1f}%"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r:.1f}% ({_plural(len(recent_rows), 'game')}) vs. prior {b:.1f}% "
                f"({_plural(len(baseline_rows), 'game')}) across {window_label}."
            ),
            drilldown=make_dd(
                label=f"{_plural(len(recent_rows), 'recent game')}",
                expected_count=len(recent_rows),
                window_slice="recent",
            ),
        )
    )

    # 2. Overall Accuracy & ACPL
    recent_pm_dd = make_dd(
        label=f"{_plural(len(pm_re), 'recent analyzed game')}",
        expected_count=len(pm_re),
        window_slice="recent",
        analyzed_only=True,
        has_player_moves=True,
    )
    _add(
        make_delta_candidate(
            signal_id="delta:overall_accuracy",
            category="accuracy",
            metric_key="overall_accuracy",
            confidence=overall_accuracy_cmp["confidence"],  # type: ignore[arg-type]
            recent_value=acc_re,
            baseline_value=acc_ba,
            overall_value=acc_ov,
            sample_recent=len(pm_re),
            sample_baseline=len(pm_ba),
            sample_overall=len(pm_ov),
            unit="pp",
            headline_fn=lambda d, _r, _b, dl: (
                f"Overall accuracy improved by {abs(dl):.1f}%"
                if d == "improvement"
                else f"Overall accuracy dropped by {abs(dl):.1f}%"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r:.1f}% ({_plural(len(pm_re), 'analyzed game')}) vs. prior {b:.1f}% "
                f"({_plural(len(pm_ba), 'analyzed game')}) in {window_label}."
            ),
            drilldown=recent_pm_dd,
        )
    )

    _add(
        make_delta_candidate(
            signal_id="delta:player_acpl",
            category="accuracy",
            metric_key="player_acpl",
            confidence=player_acpl_cmp["confidence"],  # type: ignore[arg-type]
            recent_value=acpl_re,
            baseline_value=acpl_ba,
            overall_value=acpl_ov,
            sample_recent=len(pm_re),
            sample_baseline=len(pm_ba),
            sample_overall=len(pm_ov),
            unit="cp",
            headline_fn=lambda d, _r, _b, dl: (
                f"Average pawn loss improved by {abs(dl) / 100.0:.2f} pawns/move"
                if d == "improvement"
                else f"Average pawn loss rose by {abs(dl) / 100.0:.2f} pawns/move"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r / 100.0:.2f} pawns/move ({_plural(len(pm_re), 'analyzed game')}) "
                f"vs. prior {b / 100.0:.2f} pawns/move "
                f"({_plural(len(pm_ba), 'analyzed game')}) in {window_label}."
            ),
            drilldown=recent_pm_dd,
        )
    )

    # 3. Phase accuracies
    phase_titles = {"opening": "Opening", "middlegame": "Middlegame", "endgame": "Endgame"}
    for phase_name in ("opening", "middlegame", "endgame"):
        m_ov, m_re, m_ba, n_ov, n_re, n_ba = phase_raw[phase_name]
        p_conf: ConfidenceLevel = phase_data[phase_name]["accuracy"]["confidence"]  # type: ignore[index]
        title = phase_titles[phase_name]
        _add(
            make_delta_candidate(
                signal_id=f"delta:{phase_name}_accuracy",
                category="phase",
                metric_key=f"{phase_name}_accuracy",
                confidence=p_conf,
                recent_value=m_re,
                baseline_value=m_ba,
                overall_value=m_ov,
                sample_recent=n_re,
                sample_baseline=n_ba,
                sample_overall=n_ov,
                unit="pp",
                headline_fn=lambda d, _r, _b, dl, t=title: (
                    f"{t} accuracy improved by {abs(dl):.1f}%"
                    if d == "improvement"
                    else f"{t} accuracy dropped by {abs(dl):.1f}%"
                ),
                detail_fn=lambda _d, r, b, _dl, nr=n_re, nb=n_ba: (
                    f"Recent {r:.1f}% ({_plural(nr, 'game')}) vs. prior {b:.1f}% "
                    f"({_plural(nb, 'game')}) in {window_label}."
                ),
                drilldown=make_dd(
                    label=f"{_plural(n_re, 'recent game')} reaching {phase_labels[phase_name]}",
                    expected_count=n_re,
                    window_slice="recent",
                    analyzed_only=True,
                    phase_present=phase_name,
                ),
            )
        )

    # 4. Error rates (blunders+mistakes per 100 moves & blunders per game)
    _add(
        make_delta_candidate(
            signal_id="delta:blunders_mistakes_per_100",
            category="errors",
            metric_key="blunders_mistakes_per_100",
            confidence=bm_p100["confidence"],  # type: ignore[arg-type]
            recent_value=bm_p100_re,
            baseline_value=bm_p100_ba,
            overall_value=bm_p100_ov,
            sample_recent=len(pm_re),
            sample_baseline=len(pm_ba),
            sample_overall=len(pm_ov),
            unit="per_100_moves",
            headline_fn=lambda d, _r, _b, dl: (
                f"Blunders and mistakes fell by {abs(dl):.1f} per 100 moves"
                if d == "improvement"
                else f"Blunders and mistakes rose by {abs(dl):.1f} per 100 moves"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r:.1f} per 100 moves ({_plural(len(pm_re), 'game')}) vs. prior "
                f"{b:.1f} ({_plural(len(pm_ba), 'game')}) in {window_label}."
            ),
            drilldown=recent_pm_dd,
        )
    )
    _add(
        make_delta_candidate(
            signal_id="delta:blunders_per_game",
            category="errors",
            metric_key="blunders_per_game",
            confidence=bl_pg["confidence"],  # type: ignore[arg-type]
            recent_value=bl_pg_re,
            baseline_value=bl_pg_ba,
            overall_value=bl_pg_ov,
            sample_recent=len(pm_re),
            sample_baseline=len(pm_ba),
            sample_overall=len(pm_ov),
            unit="per_game",
            headline_fn=lambda d, _r, _b, dl: (
                f"Blunders dropped by {abs(dl):.2f} per game"
                if d == "improvement"
                else f"Blunders rose by {abs(dl):.2f} per game"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r:.2f} per game ({_plural(len(pm_re), 'game')}) vs. prior "
                f"{b:.2f} ({_plural(len(pm_ba), 'game')}) in {window_label}."
            ),
            drilldown=recent_pm_dd,
        )
    )

    # 5. Winning-Position Conversion (delta + chronic persistent pattern)
    _add(
        make_delta_candidate(
            signal_id="delta:winning_conversion_pct",
            category="conversion",
            metric_key="winning_conversion_pct",
            confidence=conv_cmp["confidence"],  # type: ignore[arg-type]
            recent_value=conv_re["_raw_rate"],  # type: ignore[arg-type]
            baseline_value=conv_ba["_raw_rate"],  # type: ignore[arg-type]
            overall_value=conv_ov["_raw_rate"],  # type: ignore[arg-type]
            sample_recent=int(conv_re["winning_games"]),  # type: ignore[arg-type]
            sample_baseline=int(conv_ba["winning_games"]),  # type: ignore[arg-type]
            sample_overall=int(conv_ov["winning_games"]),  # type: ignore[arg-type]
            unit="pp",
            headline_fn=lambda d, _r, _b, dl: (
                f"Winning conversion improved by {abs(dl):.1f}%"
                if d == "improvement"
                else f"Winning conversion dropped by {abs(dl):.1f}%"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r:.1f}% ({conv_re['converted']} of {conv_re['winning_games']} "
                f"winning games) vs. prior {b:.1f}% "
                f"({conv_ba['converted']} of {conv_ba['winning_games']})."
            ),
            drilldown=make_dd(
                label=f"{_plural(int(conv_re['winning_games']), 'recent winning-position game')}",  # type: ignore[arg-type]
                expected_count=int(conv_re["winning_games"]),  # type: ignore[arg-type]
                window_slice="recent",
                analyzed_only=True,
                conversion_bucket="winning_all",
            ),
        )
    )
    chronic_conv_conf = evaluate_persistent_game_confidence(
        int(conv_ov["winning_games"]),
        "chronic_conversion",  # type: ignore[arg-type]
    )
    _add(
        make_chronic_game_candidate(
            signal_id="chronic:winning_conversion",
            category="conversion",
            metric_key="chronic_low_conversion",
            confidence=chronic_conv_conf,
            overall_value=conv_ov["_raw_rate"],  # type: ignore[arg-type]
            sample_overall=int(conv_ov["winning_games"]),  # type: ignore[arg-type]
            headline=(
                f"Winning positions converted {float(conv_ov['_raw_rate'] or 0.0):.1f}% "
                f"of the time"
            ),
            detail=(
                f"{conv_ov['converted']} of {conv_ov['winning_games']} clear winning positions "
                f"converted ({conv_ov['unconverted']} slipped: {conv_ov['drawn']} drawn, "
                f"{conv_ov['lost']} lost)."
            ),
            drilldown=make_dd(
                label=f"{_plural(int(conv_ov['unconverted']), 'unconverted winning game')}",  # type: ignore[arg-type]
                expected_count=int(conv_ov["unconverted"]),  # type: ignore[arg-type]
                analyzed_only=True,
                conversion_bucket="winning_unconverted",
            ),
        )
    )

    # 6. Defensive Resilience delta
    _add(
        make_delta_candidate(
            signal_id="delta:defensive_save_pct",
            category="defense",
            metric_key="defensive_save_pct",
            confidence=def_cmp["confidence"],  # type: ignore[arg-type]
            recent_value=def_re["_raw_rate"],  # type: ignore[arg-type]
            baseline_value=def_ba["_raw_rate"],  # type: ignore[arg-type]
            overall_value=def_ov["_raw_rate"],  # type: ignore[arg-type]
            sample_recent=int(def_re["worse_games"]),  # type: ignore[arg-type]
            sample_baseline=int(def_ba["worse_games"]),  # type: ignore[arg-type]
            sample_overall=int(def_ov["worse_games"]),  # type: ignore[arg-type]
            unit="pp",
            headline_fn=lambda d, _r, _b, dl: (
                f"Defensive save rate rose by {abs(dl):.1f}%"
                if d == "improvement"
                else f"Defensive save rate fell by {abs(dl):.1f}%"
            ),
            detail_fn=lambda _d, r, b, _dl: (
                f"Recent {r:.1f}% ({def_re['saved']} of {def_re['worse_games']} "
                f"worse positions saved) vs. prior {b:.1f}% "
                f"({def_ba['saved']} of {def_ba['worse_games']})."
            ),
            drilldown=make_dd(
                label=f"{_plural(int(def_re['worse_games']), 'recent worse-position game')}",  # type: ignore[arg-type]
                expected_count=int(def_re["worse_games"]),  # type: ignore[arg-type]
                window_slice="recent",
                analyzed_only=True,
                defense_bucket="worse_all",
            ),
        )
    )

    # 7. Time Management (delta game rate + chronic TT penalty)
    if not is_daily_slice:
        _add(
            make_delta_candidate(
                signal_id="delta:time_trouble_game_rate_pct",
                category="time_management",
                metric_key="time_trouble_game_rate_pct",
                confidence=tt_game_rate_cmp["confidence"],  # type: ignore[arg-type]
                recent_value=tt_re["_raw_game_rate"],  # type: ignore[arg-type]
                baseline_value=tt_ba["_raw_game_rate"],  # type: ignore[arg-type]
                overall_value=tt_ov["_raw_game_rate"],  # type: ignore[arg-type]
                sample_recent=int(tt_re["clocked_analyzed_games"]),  # type: ignore[arg-type]
                sample_baseline=int(tt_ba["clocked_analyzed_games"]),  # type: ignore[arg-type]
                sample_overall=int(tt_ov["clocked_analyzed_games"]),  # type: ignore[arg-type]
                unit="pp",
                headline_fn=lambda d, _r, _b, dl: (
                    f"Time-trouble games fell by {abs(dl):.1f}%"
                    if d == "improvement"
                    else f"Time-trouble games rose by {abs(dl):.1f}%"
                ),
                detail_fn=lambda _d, r, b, _dl: (
                    f"Recent {r:.1f}% ({tt_re['games_with_time_trouble']} of "
                    f"{tt_re['clocked_analyzed_games']} live games) vs. prior {b:.1f}% "
                    f"({tt_ba['games_with_time_trouble']} of {tt_ba['clocked_analyzed_games']})."
                ),
                drilldown=make_dd(
                    label=(
                        f"{_plural(int(tt_re['games_with_time_trouble']), 'recent game')} "  # type: ignore[arg-type]
                        f"with time trouble"
                    ),
                    expected_count=int(tt_re["games_with_time_trouble"]),  # type: ignore[arg-type]
                    window_slice="recent",
                    analyzed_only=True,
                    time_trouble_only=True,
                ),
            )
        )

        _add(
            make_chronic_tt_penalty_candidate(
                confidence=tt_ov["within_slice_confidence"],  # type: ignore[arg-type]
                tt_error_rate=tt_ov["_raw_tt_error_rate"],  # type: ignore[arg-type]
                normal_error_rate=tt_ov["_raw_normal_error_rate"],  # type: ignore[arg-type]
                tt_moves=int(tt_ov["tt_moves"]),  # type: ignore[arg-type]
                normal_moves=int(tt_ov["normal_moves"]),  # type: ignore[arg-type]
                tt_games=int(tt_ov["tt_games"]),  # type: ignore[arg-type]
                headline=(
                    f"Error rate jumps +{float(tt_ov['penalty_error_rate_delta'] or 0.0):.1f} "
                    f"per 100 moves in time trouble"
                ),
                detail=(
                    f"{float(tt_ov['tt_error_rate_per_100'] or 0.0):.1f}% blunder + mistake rate "
                    f"across {int(tt_ov['tt_moves']):,} low-clock moves "  # type: ignore[arg-type]
                    f"({_plural(int(tt_ov['tt_games']), 'game')}) vs. "  # type: ignore[arg-type]
                    f"{float(tt_ov['normal_error_rate_per_100'] or 0.0):.1f}% across "
                    f"{int(tt_ov['normal_moves']):,} normal-clock moves."  # type: ignore[arg-type]
                ),
                drilldown=make_dd(
                    label=(
                        f"{_plural(int(tt_ov['games_with_time_trouble']), 'game')} "  # type: ignore[arg-type]
                        f"with time trouble"
                    ),
                    expected_count=int(tt_ov["games_with_time_trouble"]),  # type: ignore[arg-type]
                    analyzed_only=True,
                    time_trouble_only=True,
                ),
            )
        )

    # 8. Timeout loss share delta
    timeout_loss_item = next(
        (item for item in loss_categories if item["category"] == "timeout"), None
    )
    if timeout_loss_item is not None:
        t_share = timeout_loss_item["share"]
        re_timeout_cnt = int(timeout_loss_item["count_recent"])  # type: ignore[arg-type]
        ba_timeout_cnt = int(timeout_loss_item["count_baseline"])  # type: ignore[arg-type]
        raw_re_to = (re_timeout_cnt / losses_re) * 100.0 if losses_re > 0 else None
        raw_ba_to = (ba_timeout_cnt / losses_ba) * 100.0 if losses_ba > 0 else None
        raw_ov_to = (
            (int(timeout_loss_item["count_overall"]) / losses_ov) * 100.0  # type: ignore[arg-type]
            if losses_ov > 0
            else None
        )
        _add(
            make_delta_candidate(
                signal_id="delta:timeout_loss_share_pct",
                category="termination",
                metric_key="timeout_loss_share_pct",
                confidence=t_share["confidence"],  # type: ignore[index]
                recent_value=raw_re_to,
                baseline_value=raw_ba_to,
                overall_value=raw_ov_to,
                sample_recent=losses_re,
                sample_baseline=losses_ba,
                sample_overall=losses_ov,
                unit="pp",
                headline_fn=lambda d, _r, _b, dl: (
                    f"Timeout share of losses fell by {abs(dl):.1f}%"
                    if d == "improvement"
                    else f"Timeout share of losses rose by {abs(dl):.1f}%"
                ),
                detail_fn=lambda _d, r, b, _dl: (
                    f"Recent {r:.1f}% ({re_timeout_cnt} of "
                    f"{_plural(losses_re, 'loss', 'losses')}) vs. prior {b:.1f}% "
                    f"({ba_timeout_cnt} of {_plural(losses_ba, 'loss', 'losses')})."
                ),
                drilldown=make_dd(
                    label=(
                        f"{_plural(re_timeout_cnt, 'recent timeout loss', 'recent timeout losses')}"
                    ),
                    expected_count=re_timeout_cnt,
                    window_slice="recent",
                    result="loss",
                    termination_category="timeout",
                ),
            )
        )

    # 9. Opening Family signals (deltas + chronic weak openings)
    for op in opening_raw_records:
        side_key = op["color"]  # type: ignore[assignment]
        side_label = str(op["side_label"])
        family_key = str(op["family_key"])
        display_name = str(op["display_name"])
        n_ov = int(op["total_games"])  # type: ignore[arg-type]
        n_re = int(op["recent_games"])  # type: ignore[arg-type]
        n_ba = int(op["baseline_games"])  # type: ignore[arg-type]
        identity = (str(side_key), family_key)

        _add(
            make_delta_candidate(
                signal_id=f"delta:opening:{side_key}:{family_key}",
                category="opening",
                metric_key="opening_score_pct",
                confidence=op["delta_confidence"],  # type: ignore[arg-type]
                recent_value=op["raw_recent_score"],  # type: ignore[arg-type]
                baseline_value=op["raw_baseline_score"],  # type: ignore[arg-type]
                overall_value=op["raw_overall_score"],  # type: ignore[arg-type]
                sample_recent=n_re,
                sample_baseline=n_ba,
                sample_overall=n_ov,
                unit="pp",
                headline_fn=lambda d, _r, _b, dl, dn=display_name, sl=side_label: (
                    f"{dn} ({sl}) score rose {abs(dl):.1f}%"
                    if d == "improvement"
                    else f"{dn} ({sl}) score fell {abs(dl):.1f}%"
                ),
                detail_fn=lambda _d, r, b, _dl, nr=n_re, nb=n_ba: (
                    f"Recent {r:.1f}% ({_plural(nr, 'game')}) vs. prior {b:.1f}% "
                    f"({_plural(nb, 'game')}) in {window_label}."
                ),
                drilldown=make_dd(
                    label=f"{_plural(n_re, f'recent {display_name} game')} as {side_label}",
                    expected_count=n_re,
                    window_slice="recent",
                    col=side_key,  # type: ignore[arg-type]
                    opening_family=family_key,
                ),
                opening_identity=identity,
            )
        )

        chronic_op_conf = evaluate_persistent_game_confidence(n_ov, "chronic_opening")
        _add(
            make_chronic_game_candidate(
                signal_id=f"chronic:opening:{side_key}:{family_key}",
                category="opening",
                metric_key="chronic_weak_opening",
                confidence=chronic_op_conf,
                overall_value=op["raw_overall_score"],  # type: ignore[arg-type]
                sample_overall=n_ov,
                headline=(
                    f"{display_name} ({side_label}) scoring "
                    f"{float(op['raw_overall_score'] or 0.0):.1f}% overall"
                ),
                detail=(
                    f"Persistent struggle across {_plural(n_ov, 'game')} as {side_label} "
                    f"in this filter."
                ),
                drilldown=make_dd(
                    label=f"{_plural(n_ov, f'{display_name} game')} as {side_label}",
                    expected_count=n_ov,
                    col=side_key,  # type: ignore[arg-type]
                    opening_family=family_key,
                ),
                opening_identity=identity,
            )
        )

    eligible_acc_delta: float | None = None
    if (
        overall_accuracy_cmp["confidence"] != "insufficient"
        and acc_re is not None
        and acc_ba is not None
    ):
        eligible_acc_delta = acc_re - acc_ba

    ranked_signals = select_and_rank_key_signals(
        candidates,
        eligible_overall_accuracy_delta=eligible_acc_delta,
    )

    resolved_available_platforms = (
        available_platforms
        if available_platforms is not None
        else [p for p in PLATFORM_TIE_ORDER if any(r.platform == p for r in overall_rows)]
    )

    payload = {
        "filters": {
            "time_class": time_class,
            "color": color,
            "rated": rated,
            "window": window,
            "rating_time_class": rating_time_class,
            "platform": platform,
        },
        "partition": partition_payload,
        "key_signals": [s.to_dict() for s in ranked_signals],
        "archive": {
            "record": archive_record,
            "color_breakdown": color_breakdown,
            "time_control_breakdown": tc_breakdown,
            "rating_trajectory": rating_trajectory_payload,
            "terminations": terminations_payload,
            "openings": openings_by_color,
        },
        "engine": {
            "coverage": coverage_payload,
            "overall_accuracy": overall_accuracy_cmp,
            "overall_accuracy_drilldown": analyzed_pm_dd,
            "player_acpl": player_acpl_cmp,
            "phases": phase_data,
            "errors": errors_payload,
            "conversion": conversion_payload,
            "defense": defense_payload,
            "time_management": time_management_payload,
        },
        "available_platforms": resolved_available_platforms,
    }
    return OverviewResponse.model_validate(payload)


def get_player_overview(
    db: Session,
    *,
    user_id: int,
    time_class: TimeClassFilter = "all",
    color: ColorFilter = "both",
    rated: RatedScope = "rated_only",
    window: WindowType = "last_30_games",
    rating_time_class: SpecificTimeClass | None = None,
    platform: PlatformFilter = "all",
    computed_at: datetime | None = None,
) -> OverviewResponse:
    """Query the database once and compute the complete deterministic OverviewResponse."""
    rows, total_archive_games, unrated_games_in_slice, available_platforms = _fetch_overview_rows(
        db,
        user_id=user_id,
        time_class=time_class,
        color=color,
        rated=rated,
        platform=platform,
    )
    return compute_overview_from_rows(
        rows,
        time_class=time_class,
        color=color,
        rated=rated,
        window=window,
        rating_time_class=rating_time_class,
        computed_at=computed_at or utc_now(),
        total_archive_games=total_archive_games,
        unrated_games_in_slice=unrated_games_in_slice,
        platform=platform,
        available_platforms=available_platforms,
    )
