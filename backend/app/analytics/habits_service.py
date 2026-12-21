"""Slice-consistent Habits analytics service: Strategic Leaks, Endgame Playbook & Tilt (Spec 006).

Strictly obeys:
- Zero `game_plies` scans at request time (reads `games`, `game_analysis_summaries`,
  and `game_error_patterns` via `JOIN games` — NEVER unbounded `IN (...)`, P0-4).
- Largest-remainder 0.1% rounding for 100.0% error-nature shares & exact denominators (P2-2).
- Strict recurrence guard (`>= 3` distinct games) for strategic leaks (FR-003).
- Strict `n >= 10` in both groups for Tilt & Session Fatigue (FR-006).
"""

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
    round_opt,
)
from app.analytics.endgame_playbook import (
    ENDGAME_PLAYBOOK,
    ERROR_NATURE_CATALOG,
    ERROR_NATURE_ORDER,
    REACHABLE_ENDGAME_ORDER,
    STRATEGIC_MOTIF_CATALOG,
    TACTICAL_MOTIF_CATALOG,
    TACTICAL_MOTIF_ORDER,
    ReachableEndgameType,
)
from app.analytics.overview_service import (
    WINNING_CONVERSION_THRESHOLD,
    WORSE_DEFENSE_THRESHOLD,
)
from app.analytics.partitioning import (
    ColorFilter,
    RatedScope,
    SpecificTimeClass,
    TimeClassFilter,
    WindowSlice,
    WindowType,
    build_drilldown_descriptor,
    ensure_utc,
    partition_rows,
)
from app.analytics.sessions import (
    SESSION_GAP_MINUTES,
    LiveGameSessionMeta,
    fetch_live_session_metadata,
)
from app.models import Game, GameAnalysisSummary, GameErrorPattern, utc_now
from app.schemas import OverviewHabitsResponse, PlatformFilter, SpecificPlatform

MIN_RECURRING_STRATEGIC_GAMES = 3
MIN_ENDGAME_CONVERSION_GAMES = 8
MIN_SESSION_COMPARISON_GAMES = 10


@dataclass(frozen=True)
class HabitsGameRow:
    """Compact scalar projection of Game + GameAnalysisSummary for Habits computation."""

    id: int
    played_at: datetime
    time_class: str
    rated: bool
    player_color: str
    player_result: str
    ply_count: int
    analysis_status: str

    has_summary: bool
    player_accuracy: float | None
    endgame_accuracy: float | None
    endgame_entry_type: str | None
    endgame_final_type: str | None
    endgame_entry_ply: int | None
    endgame_peak_wp: float | None
    endgame_worst_wp: float | None
    tactical_oversight_count: int | None
    positional_leak_count: int | None
    calculation_error_count: int | None

    @property
    def is_analyzed_eligible(self) -> bool:
        return self.analysis_status == "analyzed" and self.ply_count >= 1 and self.has_summary

    @property
    def has_player_moves(self) -> bool:
        return self.is_analyzed_eligible and self.player_accuracy is not None


@dataclass(frozen=True)
class PatternSampleRow:
    """Compact scalar row from `game_error_patterns JOIN games`."""

    game_id: int
    pattern_kind: str
    pattern_key: str
    win_prob_loss: float
    classification: str | None = None


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count:,} {word}"


def _largest_remainder_shares(counts: list[int]) -> list[float | None]:
    """Round counts to 0.1% shares summing strictly to 100.0% via largest-remainder (P2-2)."""
    total = sum(counts)
    if total <= 0:
        return [None for _ in counts]

    raw_tenths = [(c * 1000.0) / total for c in counts]
    floors = [int(x) for x in raw_tenths]
    remainder = 1000 - sum(floors)
    ranked_indices = sorted(
        range(len(counts)),
        key=lambda i: (-(raw_tenths[i] - floors[i]), i),
    )
    for idx in ranked_indices[:remainder]:
        floors[idx] += 1
    return [round(f / 10.0, 1) for f in floors]


def _recurring_motif_confidence(distinct_games: int) -> Literal["low", "moderate", "high"]:
    if distinct_games >= 12:
        return "high"
    if distinct_games >= 6:
        return "moderate"
    return "low"


def _session_group_confidence(n_target: int, n_baseline: int) -> ConfidenceLevel:
    if n_target < MIN_SESSION_COMPARISON_GAMES or n_baseline < MIN_SESSION_COMPARISON_GAMES:
        return "insufficient"
    n_eff = min(n_target, n_baseline)
    if n_eff >= 50:
        return "high"
    if n_eff >= 20:
        return "moderate"
    return "low"


def _mean_opt(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _compute_session_group_metrics(
    rows: list[HabitsGameRow],
    session_meta: dict[int, LiveGameSessionMeta],
) -> dict[str, object]:
    wins = 0
    draws = 0
    losses = 0
    rating_delta_sum = 0
    rated_delta_games = 0
    accuracies: list[float] = []

    for r in rows:
        if r.player_result == "win":
            wins += 1
        elif r.player_result == "loss":
            losses += 1
        else:
            draws += 1
        meta = session_meta.get(r.id)
        if meta is not None and meta.pool_rating_delta is not None:
            rating_delta_sum += meta.pool_rating_delta
            rated_delta_games += 1
        # P2-2: strictly count games with player_accuracy is not None
        if r.has_player_moves and r.player_accuracy is not None:
            accuracies.append(r.player_accuracy)

    total = wins + draws + losses
    score_pct = ((wins + 0.5 * draws) / total) * 100.0 if total > 0 else None
    avg_acc = _mean_opt(accuracies)
    return {
        "games": total,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "score_pct": round_opt(score_pct, 1),
        "rating_net_change": rating_delta_sum if rated_delta_games > 0 else None,
        "rated_delta_games": rated_delta_games,
        "analyzed_games": len(accuracies),
        "avg_accuracy": round_opt(avg_acc, 1),
        "_raw_score_pct": score_pct,
        "_raw_avg_accuracy": avg_acc,
    }


def _strip_internal(d: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def _fetch_habits_rows_and_patterns(
    db: Session,
    *,
    user_id: int,
    time_class: TimeClassFilter,
    color: ColorFilter,
    rated: RatedScope,
    platform: PlatformFilter = "all",
) -> tuple[list[HabitsGameRow], list[PatternSampleRow], int, int]:
    """Fetch scalar Game+Summary rows and pattern samples via JOIN games (zero unbounded IN)."""
    total_archive_games = int(
        db.scalar(select(func.count(Game.id)).where(Game.user_id == user_id)) or 0
    )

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

    games_stmt = (
        select(
            Game.id,
            Game.played_at,
            Game.time_class,
            Game.rated,
            Game.player_color,
            Game.player_result,
            Game.ply_count,
            Game.analysis_status,
            GameAnalysisSummary.id.label("summary_id"),
            GameAnalysisSummary.player_accuracy,
            GameAnalysisSummary.endgame_accuracy,
            GameAnalysisSummary.endgame_entry_type,
            GameAnalysisSummary.endgame_final_type,
            GameAnalysisSummary.endgame_entry_ply,
            GameAnalysisSummary.endgame_peak_wp,
            GameAnalysisSummary.endgame_worst_wp,
            GameAnalysisSummary.tactical_oversight_count,
            GameAnalysisSummary.positional_leak_count,
            GameAnalysisSummary.calculation_error_count,
        )
        .select_from(Game)
        .outerjoin(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(*slice_filters)
        .order_by(Game.played_at.desc(), Game.id.desc())
    )

    raw_rows = db.execute(games_stmt).all()
    rows = [
        HabitsGameRow(
            id=int(r.id),
            played_at=ensure_utc(r.played_at),
            time_class=str(r.time_class),
            rated=bool(r.rated),
            player_color=str(r.player_color),
            player_result=str(r.player_result),
            ply_count=int(r.ply_count),
            analysis_status=str(r.analysis_status),
            has_summary=r.summary_id is not None,
            player_accuracy=r.player_accuracy,
            endgame_accuracy=r.endgame_accuracy,
            endgame_entry_type=r.endgame_entry_type,
            endgame_final_type=r.endgame_final_type,
            endgame_entry_ply=r.endgame_entry_ply,
            endgame_peak_wp=r.endgame_peak_wp,
            endgame_worst_wp=r.endgame_worst_wp,
            tactical_oversight_count=r.tactical_oversight_count,
            positional_leak_count=r.positional_leak_count,
            calculation_error_count=r.calculation_error_count,
        )
        for r in raw_rows
    ]

    # P0-4: strictly JOIN games with indexed slice filters (NEVER IN (analyzed_slice_ids))
    patterns_stmt = (
        select(
            GameErrorPattern.game_id,
            GameErrorPattern.pattern_kind,
            GameErrorPattern.pattern_key,
            GameErrorPattern.win_prob_loss,
            GameErrorPattern.classification,
        )
        .select_from(GameErrorPattern)
        .join(Game, GameErrorPattern.game_id == Game.id)
        .where(
            GameErrorPattern.user_id == user_id,
            *slice_filters,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
        )
    )
    raw_patterns = db.execute(patterns_stmt).all()
    patterns = [
        PatternSampleRow(
            game_id=int(p.game_id),
            pattern_kind=str(p.pattern_kind),
            pattern_key=str(p.pattern_key),
            win_prob_loss=float(p.win_prob_loss),
            classification=str(p.classification) if p.classification is not None else None,
        )
        for p in raw_patterns
    ]

    return rows, patterns, total_archive_games, unrated_games_in_slice


def compute_habits_from_rows(
    rows_newest_first: list[HabitsGameRow],
    patterns: list[PatternSampleRow],
    session_meta: dict[int, LiveGameSessionMeta],
    *,
    time_class: TimeClassFilter,
    color: ColorFilter,
    rated: RatedScope,
    window: WindowType,
    computed_at: datetime,
    total_archive_games: int,
    unrated_games_in_slice: int,
    platform: PlatformFilter = "all",
) -> OverviewHabitsResponse:
    """Pure deterministic computation of OverviewHabitsResponse from projected rows."""
    recent_rows, baseline_rows, bounds = partition_rows(
        rows_newest_first,
        window=window,
        computed_at=computed_at,
    )
    overall_rows = rows_newest_first
    recent_ids = {r.id for r in recent_rows}

    base_tc: SpecificTimeClass | None = None if time_class == "all" else time_class
    base_color: Literal["white", "black"] | None = None if color == "both" else color
    base_platform: SpecificPlatform | None = None if platform == "all" else platform

    def make_dd(
        *,
        label: str,
        expected_count: int,
        window_slice: WindowSlice = "overall",
        analyzed_only: bool = False,
        has_player_moves: bool = False,
        error_nature: Literal[
            "one_move_tactical_oversight",
            "quiet_positional_leak",
            "deeper_calculation_error",
        ]
        | None = None,
        strategic_motif: Literal[
            "gave_up_bishop_pair_open",
            "weakened_castled_king",
            "traded_down_when_behind",
            "avoided_simplification_when_ahead",
            "bad_endgame_transition",
            "delayed_development_or_castling",
        ]
        | None = None,
        tactical_motif: Literal[
            "missed_or_allowed_mate",
            "back_rank_weakness",
            "hung_piece",
            "fork_or_double_attack",
        ]
        | None = None,
        endgame_type: ReachableEndgameType | None = None,
        endgame_conversion_bucket: Literal["winning_unconverted"] | None = None,
        tilt_bucket: Literal["after_2_plus_losses", "non_tilt"] | None = None,
        session_bucket: Literal["game_6_plus", "games_1_to_3"] | None = None,
    ) -> dict[str, object]:
        return build_drilldown_descriptor(
            label=label,
            expected_count=expected_count,
            bounds=bounds,
            platform=base_platform,
            time_class=base_tc,
            color=base_color,
            rated_scope=rated,
            window_slice=window_slice,
            analyzed_only=analyzed_only,
            has_player_moves=has_player_moves,
            error_nature=error_nature,
            strategic_motif=strategic_motif,
            tactical_motif=tactical_motif,
            endgame_type=endgame_type,
            endgame_conversion_bucket=endgame_conversion_bucket,
            tilt_bucket=tilt_bucket,
            session_bucket=session_bucket,
        )

    overall_analyzed_rows = [r for r in overall_rows if r.is_analyzed_eligible]
    recent_analyzed_rows = [r for r in recent_rows if r.is_analyzed_eligible]
    baseline_analyzed_rows = [r for r in baseline_rows if r.is_analyzed_eligible]
    analyzed_game_ids = {r.id for r in overall_analyzed_rows}

    # Games with player moves (`player_accuracy is not None`, P2-2)
    pm_overall = [r for r in overall_analyzed_rows if r.has_player_moves]
    pm_recent = [r for r in recent_analyzed_rows if r.has_player_moves]
    pm_baseline = [r for r in baseline_analyzed_rows if r.has_player_moves]
    pm_overall_ids = {r.id for r in pm_overall}
    pm_recent_ids = {r.id for r in pm_recent}
    pm_baseline_ids = {r.id for r in pm_baseline}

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
    # 1. Tactical vs. Positional Split & Recurring Strategic Leaks
    # ------------------------------------------------------------------
    nature_counts_ov: dict[str, int] = defaultdict(int)
    nature_counts_re: dict[str, int] = defaultdict(int)
    nature_counts_ba: dict[str, int] = defaultdict(int)
    nature_games_ov: dict[str, set[int]] = defaultdict(set)

    motif_games_ov: dict[str, set[int]] = defaultdict(set)
    motif_games_re: dict[str, set[int]] = defaultdict(set)
    motif_games_ba: dict[str, set[int]] = defaultdict(set)
    motif_occurrences: dict[str, int] = defaultdict(int)
    motif_wp_loss_sum: dict[str, float] = defaultdict(float)
    motif_blunders: dict[str, int] = defaultdict(int)
    motif_mistakes: dict[str, int] = defaultdict(int)
    motif_missed_opps: dict[str, int] = defaultdict(int)

    tactical_games_ov: dict[str, set[int]] = defaultdict(set)
    tactical_games_re: dict[str, set[int]] = defaultdict(set)
    tactical_games_ba: dict[str, set[int]] = defaultdict(set)
    tactical_occurrences: dict[str, int] = defaultdict(int)
    tactical_wp_loss_sum: dict[str, float] = defaultdict(float)

    for pat in patterns:
        if pat.game_id not in analyzed_game_ids:
            continue
        if pat.pattern_kind == "error_nature":
            nature_counts_ov[pat.pattern_key] += 1
            nature_games_ov[pat.pattern_key].add(pat.game_id)
            if pat.game_id in pm_recent_ids:
                nature_counts_re[pat.pattern_key] += 1
            elif pat.game_id in pm_baseline_ids:
                nature_counts_ba[pat.pattern_key] += 1
        elif pat.pattern_kind == "strategic_motif":
            motif_games_ov[pat.pattern_key].add(pat.game_id)
            motif_occurrences[pat.pattern_key] += 1
            motif_wp_loss_sum[pat.pattern_key] += pat.win_prob_loss
            if pat.classification == "blunder":
                motif_blunders[pat.pattern_key] += 1
            elif pat.classification == "mistake":
                motif_mistakes[pat.pattern_key] += 1
            elif pat.classification == "missed_opportunity":
                motif_missed_opps[pat.pattern_key] += 1
            if pat.game_id in recent_ids:
                motif_games_re[pat.pattern_key].add(pat.game_id)
            else:
                motif_games_ba[pat.pattern_key].add(pat.game_id)
        elif pat.pattern_kind == "tactical_motif":
            tactical_games_ov[pat.pattern_key].add(pat.game_id)
            tactical_occurrences[pat.pattern_key] += 1
            tactical_wp_loss_sum[pat.pattern_key] += pat.win_prob_loss
            if pat.game_id in recent_ids:
                tactical_games_re[pat.pattern_key].add(pat.game_id)
            else:
                tactical_games_ba[pat.pattern_key].add(pat.game_id)

    overall_nature_totals = [nature_counts_ov[k] for k in ERROR_NATURE_ORDER]
    total_classified_errors = sum(overall_nature_totals)
    rounded_shares_ov = _largest_remainder_shares(overall_nature_totals)

    recent_nature_total = sum(nature_counts_re[k] for k in ERROR_NATURE_ORDER)
    baseline_nature_total = sum(nature_counts_ba[k] for k in ERROR_NATURE_ORDER)

    n_pm_ov = len(pm_overall_ids)
    n_pm_re = len(pm_recent_ids)
    n_pm_ba = len(pm_baseline_ids)

    nature_items: list[dict[str, object]] = []
    for idx, key in enumerate(ERROR_NATURE_ORDER):
        meta = ERROR_NATURE_CATALOG[key]
        cnt_ov = nature_counts_ov[key]
        cnt_re = nature_counts_re[key]
        cnt_ba = nature_counts_ba[key]
        distinct_g = len(nature_games_ov[key])

        share_ov_raw = (
            (cnt_ov / total_classified_errors) * 100.0 if total_classified_errors > 0 else None
        )
        share_re_raw = (cnt_re / recent_nature_total) * 100.0 if recent_nature_total > 0 else None
        share_ba_raw = (
            (cnt_ba / baseline_nature_total) * 100.0 if baseline_nature_total > 0 else None
        )

        share_cmp = build_metric_comparison(
            overall=rounded_shares_ov[idx] if rounded_shares_ov[idx] is not None else share_ov_raw,
            recent=share_re_raw,
            baseline=share_ba_raw,
            sample_overall=n_pm_ov,
            sample_recent=n_pm_re,
            sample_baseline=n_pm_ba,
            kind="general",
            digits=1,
        )

        # Keep per-game rates strictly over games with player moves (P2-2)
        cnt_ov_pm = cnt_re + cnt_ba
        pg_ov = cnt_ov_pm / n_pm_ov if n_pm_ov > 0 else None
        pg_re = cnt_re / n_pm_re if n_pm_re > 0 else None
        pg_ba = cnt_ba / n_pm_ba if n_pm_ba > 0 else None
        per_game_cmp = build_metric_comparison(
            overall=pg_ov,
            recent=pg_re,
            baseline=pg_ba,
            sample_overall=n_pm_ov,
            sample_recent=n_pm_re,
            sample_baseline=n_pm_ba,
            kind="general",
            digits=2,
        )

        nature_items.append(
            {
                "key": key,
                "label": meta.label,
                "description": meta.description,
                "count_overall": cnt_ov,
                "distinct_games": distinct_g,
                "share_pct": rounded_shares_ov[idx],
                "share_comparison": share_cmp,
                "per_game": per_game_cmp,
                "drilldown": make_dd(
                    label=f"{_plural(distinct_g, 'game')} with {meta.label.lower()}",
                    expected_count=distinct_g,
                    analyzed_only=True,
                    error_nature=key,  # type: ignore[arg-type]
                ),
            }
        )

    n_an_ov = len(overall_analyzed_rows)
    n_an_re = len(recent_analyzed_rows)
    n_an_ba = len(baseline_analyzed_rows)

    def _build_motif_rate_comparison(
        d_ov: int, d_re: int, d_ba: int
    ) -> dict[str, object]:
        return build_metric_comparison(
            overall=(d_ov / n_an_ov) * 100.0 if n_an_ov > 0 else None,
            recent=(d_re / n_an_re) * 100.0 if n_an_re > 0 else None,
            baseline=(d_ba / n_an_ba) * 100.0 if n_an_ba > 0 else None,
            sample_overall=n_an_ov,
            sample_recent=n_an_re,
            sample_baseline=n_an_ba,
            kind="general",
            digits=1,
        )

    # Strict Recurrence Gating (>= 3 distinct games, FR-003)
    recurring_leaks: list[dict[str, object]] = []
    below_threshold_count = 0
    for motif_key, meta in STRATEGIC_MOTIF_CATALOG.items():
        g_set = motif_games_ov.get(motif_key, set())
        d_games = len(g_set)
        if d_games == 0:
            continue
        if d_games < MIN_RECURRING_STRATEGIC_GAMES:
            below_threshold_count += 1
            continue
        occ = motif_occurrences[motif_key]
        total_loss = motif_wp_loss_sum[motif_key]
        avg_loss = total_loss / occ if occ > 0 else 0.0
        re_games = len(motif_games_re.get(motif_key, set()))
        ba_games = len(motif_games_ba.get(motif_key, set()))
        recurring_leaks.append(
            {
                "motif_key": motif_key,
                "title": meta.title,
                "description": meta.description,
                "coaching_cue": meta.coaching_cue,
                "distinct_games": d_games,
                "occurrences": occ,
                "recent_games": re_games,
                "baseline_games": ba_games,
                "avg_win_prob_loss": round(avg_loss, 1),
                "total_win_prob_loss": round(total_loss, 1),
                "blunder_count": motif_blunders[motif_key],
                "mistake_count": motif_mistakes[motif_key],
                "missed_opportunity_count": motif_missed_opps[motif_key],
                "confidence": _recurring_motif_confidence(d_games),
                "study_guide_slug": meta.study_guide_slug,
                "rate_comparison": _build_motif_rate_comparison(d_games, re_games, ba_games),
                "drilldown": make_dd(
                    label=f"{_plural(d_games, 'game')}: {meta.title}",
                    expected_count=d_games,
                    analyzed_only=True,
                    strategic_motif=motif_key,  # type: ignore[arg-type]
                ),
                "recent_drilldown": (
                    make_dd(
                        label=f"{_plural(re_games, 'recent game')}: {meta.title}",
                        expected_count=re_games,
                        window_slice="recent",
                        analyzed_only=True,
                        strategic_motif=motif_key,  # type: ignore[arg-type]
                    )
                    if re_games > 0
                    else None
                ),
            }
        )

    recurring_leaks.sort(
        key=lambda item: (
            -float(item["total_win_prob_loss"]),  # type: ignore[arg-type]
            -int(item["distinct_games"]),  # type: ignore[arg-type]
            str(item["motif_key"]),
        )
    )

    # Tactical & checkmate pattern breakdown (Spec 007: >= 1 distinct game surfaced honestly)
    tactical_order_rank = {k: i for i, k in enumerate(TACTICAL_MOTIF_ORDER)}
    tactical_breakdown_items: list[dict[str, object]] = []
    for t_key in TACTICAL_MOTIF_ORDER:
        t_meta = TACTICAL_MOTIF_CATALOG[t_key]
        t_games = len(tactical_games_ov.get(t_key, set()))
        if t_games == 0:
            continue
        t_occ = tactical_occurrences[t_key]
        t_total_loss = tactical_wp_loss_sum[t_key]
        t_avg_loss = t_total_loss / t_occ if t_occ > 0 else 0.0
        t_re = len(tactical_games_re.get(t_key, set()))
        t_ba = len(tactical_games_ba.get(t_key, set()))
        tactical_breakdown_items.append(
            {
                "motif_key": t_key,
                "title": t_meta.title,
                "description": t_meta.description,
                "coaching_cue": t_meta.coaching_cue,
                "distinct_games": t_games,
                "occurrences": t_occ,
                "recent_games": t_re,
                "baseline_games": t_ba,
                "avg_win_prob_loss": round(t_avg_loss, 1),
                "total_win_prob_loss": round(t_total_loss, 1),
                "study_guide_slug": t_meta.study_guide_slug,
                "rate_comparison": _build_motif_rate_comparison(t_games, t_re, t_ba),
                "drilldown": make_dd(
                    label=f"{_plural(t_games, 'game')}: {t_meta.title}",
                    expected_count=t_games,
                    analyzed_only=True,
                    tactical_motif=t_key,  # type: ignore[arg-type]
                ),
                "recent_drilldown": (
                    make_dd(
                        label=f"{_plural(t_re, 'recent game')}: {t_meta.title}",
                        expected_count=t_re,
                        window_slice="recent",
                        analyzed_only=True,
                        tactical_motif=t_key,  # type: ignore[arg-type]
                    )
                    if t_re > 0
                    else None
                ),
            }
        )

    tactical_breakdown_items.sort(
        key=lambda item: (
            -float(item["total_win_prob_loss"]),  # type: ignore[arg-type]
            -int(item["distinct_games"]),  # type: ignore[arg-type]
            tactical_order_rank[str(item["motif_key"])],
        )
    )

    # ------------------------------------------------------------------
    # 2. Endgame Playbook by Entry Endgame Type (FR-004, P2-2)
    # ------------------------------------------------------------------
    eg_rows_by_type: dict[ReachableEndgameType, list[HabitsGameRow]] = {
        eg: [] for eg in REACHABLE_ENDGAME_ORDER
    }
    for r in overall_analyzed_rows:
        if r.endgame_entry_type in eg_rows_by_type:
            eg_rows_by_type[r.endgame_entry_type].append(r)  # type: ignore[index]

    total_endgame_games = sum(len(v) for v in eg_rows_by_type.values())
    type_tie_rank = {eg: idx for idx, eg in enumerate(REACHABLE_ENDGAME_ORDER)}

    endgame_items: list[dict[str, object]] = []
    for eg_type in REACHABLE_ENDGAME_ORDER:
        pb = ENDGAME_PLAYBOOK[eg_type]
        eg_ov = eg_rows_by_type[eg_type]
        eg_re = [r for r in eg_ov if r.id in recent_ids]
        eg_ba = [r for r in eg_ov if r.id not in recent_ids]

        wins = sum(1 for r in eg_ov if r.player_result == "win")
        draws = sum(1 for r in eg_ov if r.player_result == "draw")
        losses = sum(1 for r in eg_ov if r.player_result == "loss")
        n_reached = len(eg_ov)
        score_pct = ((wins + 0.5 * draws) / n_reached) * 100.0 if n_reached > 0 else None

        # P2-2: accuracy sample counts strictly use endgame_accuracy is not None
        acc_ov_vals = [r.endgame_accuracy for r in eg_ov if r.endgame_accuracy is not None]
        acc_re_vals = [r.endgame_accuracy for r in eg_re if r.endgame_accuracy is not None]
        acc_ba_vals = [r.endgame_accuracy for r in eg_ba if r.endgame_accuracy is not None]
        acc_cmp = build_metric_comparison(
            overall=_mean_opt(acc_ov_vals),
            recent=_mean_opt(acc_re_vals),
            baseline=_mean_opt(acc_ba_vals),
            sample_overall=len(acc_ov_vals),
            sample_recent=len(acc_re_vals),
            sample_baseline=len(acc_ba_vals),
            kind="general",
            digits=1,
        )

        # Endgame-phase winning conversion (>= 85% at or after endgame entry)
        winning_eg = [
            r
            for r in eg_ov
            if r.endgame_peak_wp is not None and r.endgame_peak_wp >= WINNING_CONVERSION_THRESHOLD
        ]
        win_conv = sum(1 for r in winning_eg if r.player_result == "win")
        win_unconv = len(winning_eg) - win_conv
        win_rate = (win_conv / len(winning_eg)) * 100.0 if winning_eg else None
        win_status = (
            "ok" if len(winning_eg) >= MIN_ENDGAME_CONVERSION_GAMES else "insufficient_data"
        )

        # Endgame-phase defensive save rate (<= 20% at or after endgame entry)
        worse_eg = [
            r
            for r in eg_ov
            if r.endgame_worst_wp is not None and r.endgame_worst_wp <= WORSE_DEFENSE_THRESHOLD
        ]
        worse_saved = sum(1 for r in worse_eg if r.player_result in ("win", "draw"))
        worse_lost = len(worse_eg) - worse_saved
        def_rate = (worse_saved / len(worse_eg)) * 100.0 if worse_eg else None
        def_status = "ok" if len(worse_eg) >= MIN_ENDGAME_CONVERSION_GAMES else "insufficient_data"

        endgame_items.append(
            {
                "endgame_type": eg_type,
                "label": pb.label,
                "games_reached": n_reached,
                "wins": wins,
                "draws": draws,
                "losses": losses,
                "score_pct": round_opt(score_pct, 1),
                "accuracy": acc_cmp,
                "winning_games": len(winning_eg),
                "winning_converted": win_conv,
                "winning_unconverted": win_unconv,
                "winning_conversion_pct": round_opt(win_rate, 1),
                "winning_conversion_status": win_status,
                "worse_games": len(worse_eg),
                "worse_saved": worse_saved,
                "worse_lost": worse_lost,
                "defensive_save_pct": round_opt(def_rate, 1),
                "defensive_save_status": def_status,
                "golden_rules": list(pb.golden_rules),
                "typical_pitfalls": list(pb.typical_pitfalls),
                "study_guide_slug": pb.study_guide_slug,
                "drilldown": make_dd(
                    label=f"{_plural(n_reached, f'{eg_type} endgame')}",
                    expected_count=n_reached,
                    analyzed_only=True,
                    endgame_type=eg_type,
                ),
                "unconverted_drilldown": make_dd(
                    label=f"{_plural(win_unconv, f'unconverted winning {eg_type} endgame')}",
                    expected_count=win_unconv,
                    analyzed_only=True,
                    endgame_type=eg_type,
                    endgame_conversion_bucket="winning_unconverted",
                ),
            }
        )

    endgame_items.sort(
        key=lambda item: (
            -int(item["games_reached"]),  # type: ignore[arg-type]
            type_tie_rank[item["endgame_type"]],  # type: ignore[index]
        )
    )

    # ------------------------------------------------------------------
    # 3. Tilt & Session Fatigue (Archive-Wide Live + Engine Accuracy)
    # ------------------------------------------------------------------
    daily_excluded = sum(1 for r in overall_rows if r.time_class == "daily")
    live_rows = [r for r in overall_rows if r.time_class != "daily"]

    if time_class == "daily":
        tilt_payload: dict[str, object] = {
            "status": "not_applicable",
            "not_applicable_reason": (
                "Tilt and session fatigue diagnostics apply to live time controls only "
                "(Bullet, Blitz, and Rapid)."
            ),
            "session_gap_minutes": SESSION_GAP_MINUTES,
            "daily_games_excluded": daily_excluded,
            "total_live_games": 0,
            "total_sessions": 0,
            "longest_session_games": 0,
            "tilt": None,
            "session_fatigue": None,
        }
    elif not live_rows:
        tilt_payload = {
            "status": "not_applicable",
            "not_applicable_reason": "No live games match the active filters yet.",
            "session_gap_minutes": SESSION_GAP_MINUTES,
            "daily_games_excluded": daily_excluded,
            "total_live_games": 0,
            "total_sessions": 0,
            "longest_session_games": 0,
            "tilt": None,
            "session_fatigue": None,
        }
    else:
        slice_session_ids: set[int] = set()
        longest_session = 0
        tilt_target_rows: list[HabitsGameRow] = []
        tilt_baseline_rows: list[HabitsGameRow] = []
        fatigue_target_rows: list[HabitsGameRow] = []
        fatigue_baseline_rows: list[HabitsGameRow] = []

        for r in live_rows:
            meta = session_meta.get(r.id)
            if meta is None:
                continue
            slice_session_ids.add(meta.session_id)
            if meta.session_game_index > longest_session:
                longest_session = meta.session_game_index

            if meta.prior_session_loss_streak >= 2:
                tilt_target_rows.append(r)
            else:
                tilt_baseline_rows.append(r)

            if meta.session_game_index >= 6:
                fatigue_target_rows.append(r)
            elif meta.session_game_index <= 3:
                fatigue_baseline_rows.append(r)

        def _build_session_comparison(
            *,
            label: str,
            comparison_label: str,
            target_rows: list[HabitsGameRow],
            baseline_rows_grp: list[HabitsGameRow],
            target_dd: dict[str, object],
            baseline_dd: dict[str, object],
        ) -> dict[str, object]:
            t_m = _compute_session_group_metrics(target_rows, session_meta)
            b_m = _compute_session_group_metrics(baseline_rows_grp, session_meta)
            n_t = int(t_m["games"])  # type: ignore[arg-type]
            n_b = int(b_m["games"])  # type: ignore[arg-type]
            score_conf = _session_group_confidence(n_t, n_b)
            t_sc = t_m["_raw_score_pct"]
            b_sc = b_m["_raw_score_pct"]
            score_delta = (
                round(float(t_sc) - float(b_sc), 1)
                if t_sc is not None and b_sc is not None
                else None
            )
            score_status = (
                "ok"
                if score_conf != "insufficient" and score_delta is not None
                else "insufficient_data"
            )

            n_t_an = int(t_m["analyzed_games"])  # type: ignore[arg-type]
            n_b_an = int(b_m["analyzed_games"])  # type: ignore[arg-type]
            acc_conf = _session_group_confidence(n_t_an, n_b_an)
            t_ac = t_m["_raw_avg_accuracy"]
            b_ac = b_m["_raw_avg_accuracy"]
            acc_delta = (
                round(float(t_ac) - float(b_ac), 1)
                if t_ac is not None and b_ac is not None
                else None
            )
            acc_status = (
                "ok"
                if acc_conf != "insufficient" and acc_delta is not None
                else "insufficient_data"
            )

            return {
                "label": label,
                "comparison_label": comparison_label,
                "min_sample_required": MIN_SESSION_COMPARISON_GAMES,
                "target": _strip_internal(t_m),
                "baseline": _strip_internal(b_m),
                "score_delta_pct": score_delta,
                "score_confidence": score_conf if score_status == "ok" else "insufficient",
                "score_status": score_status,
                "accuracy_delta_pct": acc_delta,
                "accuracy_confidence": acc_conf if acc_status == "ok" else "insufficient",
                "accuracy_status": acc_status,
                "drilldown": target_dd,
                "comparison_drilldown": baseline_dd,
            }

        tilt_diag = _build_session_comparison(
            label="After 2+ consecutive losses",
            comparison_label="Non-tilt games",
            target_rows=tilt_target_rows,
            baseline_rows_grp=tilt_baseline_rows,
            target_dd=make_dd(
                label=f"{_plural(len(tilt_target_rows), 'game')} after 2+ consecutive losses",
                expected_count=len(tilt_target_rows),
                tilt_bucket="after_2_plus_losses",
            ),
            baseline_dd=make_dd(
                label=f"{_plural(len(tilt_baseline_rows), 'non-tilt live game')}",
                expected_count=len(tilt_baseline_rows),
                tilt_bucket="non_tilt",
            ),
        )
        fatigue_diag = _build_session_comparison(
            label="Game 6+ in a session",
            comparison_label="Games 1–3 in a session",
            target_rows=fatigue_target_rows,
            baseline_rows_grp=fatigue_baseline_rows,
            target_dd=make_dd(
                label=f"{_plural(len(fatigue_target_rows), 'game')} at game 6+ in a session",
                expected_count=len(fatigue_target_rows),
                session_bucket="game_6_plus",
            ),
            baseline_dd=make_dd(
                label=f"{_plural(len(fatigue_baseline_rows), 'early-session game')} (games 1–3)",
                expected_count=len(fatigue_baseline_rows),
                session_bucket="games_1_to_3",
            ),
        )

        overall_tilt_status = (
            "ok"
            if tilt_diag["score_status"] == "ok" or fatigue_diag["score_status"] == "ok"
            else "insufficient_data"
        )
        tilt_payload = {
            "status": overall_tilt_status,
            "not_applicable_reason": None,
            "session_gap_minutes": SESSION_GAP_MINUTES,
            "daily_games_excluded": daily_excluded,
            "total_live_games": len(live_rows),
            "total_sessions": len(slice_session_ids),
            "longest_session_games": longest_session,
            "tilt": tilt_diag,
            "session_fatigue": fatigue_diag,
        }

    payload = {
        "filters": {
            "time_class": time_class,
            "color": color,
            "rated": rated,
            "window": window,
            "rating_time_class": None,
            "platform": platform,
        },
        "partition": partition_payload,
        "tactical_vs_positional": {
            "analyzed_games": len(overall_analyzed_rows),
            "total_classified_errors": total_classified_errors,
            "items": nature_items,
        },
        "tactical_breakdown": {
            "analyzed_games": len(overall_analyzed_rows),
            "total_tactical_oversights": nature_counts_ov["one_move_tactical_oversight"],
            "items": tactical_breakdown_items,
        },
        "strategic_leaks": {
            "analyzed_games": len(overall_analyzed_rows),
            "min_recurring_games": MIN_RECURRING_STRATEGIC_GAMES,
            "below_threshold_count": below_threshold_count,
            "items": recurring_leaks,
        },
        "endgame_playbook": {
            "analyzed_games": len(overall_analyzed_rows),
            "total_endgame_games": total_endgame_games,
            "items": endgame_items,
        },
        "tilt_and_fatigue": tilt_payload,
    }
    return OverviewHabitsResponse.model_validate(payload)


def get_player_habits(
    db: Session,
    *,
    user_id: int,
    time_class: TimeClassFilter = "all",
    color: ColorFilter = "both",
    rated: RatedScope = "rated_only",
    window: WindowType = "last_30_games",
    platform: PlatformFilter = "all",
    computed_at: datetime | None = None,
) -> OverviewHabitsResponse:
    """Query DB cleanly (zero ply scans, zero unbounded IN) and compute OverviewHabitsResponse."""
    now = computed_at or utc_now()
    rows, patterns, total_archive_games, unrated_in_slice = _fetch_habits_rows_and_patterns(
        db,
        user_id=user_id,
        time_class=time_class,
        color=color,
        rated=rated,
        platform=platform,
    )

    snapshot_max_played_at = rows[0].played_at if rows else None
    snapshot_max_game_id = rows[0].id if rows else None
    session_meta = (
        fetch_live_session_metadata(
            db,
            user_id=user_id,
            snapshot_max_played_at=snapshot_max_played_at,
            snapshot_max_game_id=snapshot_max_game_id,
        )
        if time_class != "daily" and rows
        else {}
    )

    return compute_habits_from_rows(
        rows,
        patterns,
        session_meta,
        time_class=time_class,
        color=color,
        rated=rated,
        window=window,
        computed_at=now,
        total_archive_games=total_archive_games,
        unrated_games_in_slice=unrated_in_slice,
        platform=platform,
    )
