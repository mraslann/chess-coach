"""Disjoint partitioning, snapshot bounds & single-pool rating bucketing (FR-002, FR-005)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

TimeClassFilter = Literal["all", "rapid", "blitz", "bullet", "daily"]
SpecificTimeClass = Literal["rapid", "blitz", "bullet", "daily"]
ColorFilter = Literal["both", "white", "black"]
RatedScope = Literal["rated_only", "all"]
WindowType = Literal["last_30_games", "last_50_games", "last_30_days", "last_90_days"]
WindowSlice = Literal["overall", "recent", "baseline"]

TIME_CLASS_TIE_ORDER: tuple[SpecificTimeClass, ...] = ("rapid", "blitz", "bullet", "daily")
MAX_RAW_RATING_POINTS = 120
TARGET_BUCKETS_TOTAL = 60


@dataclass(frozen=True)
class PartitionBounds:
    """Immutable snapshot & disjoint Recent/Prior Baseline boundary metadata (FR-002)."""

    computed_at: datetime
    window: WindowType
    snapshot_max_played_at: datetime | None
    snapshot_max_game_id: int | None
    recent_min_played_at: datetime | None
    recent_min_game_id: int | None
    cutoff_played_at: datetime | None


@dataclass(frozen=True)
class RatingGameSample:
    """Chronological single-pool rating point before bucketing."""

    game_id: int
    played_at: datetime
    rating: int
    partition: Literal["baseline", "recent"]


@dataclass(frozen=True)
class RatingSeriesPoint:
    """Output rating trajectory point (raw or chronologically bucketed)."""

    played_at: datetime
    rating: int
    partition: Literal["baseline", "recent"]
    game_id: int
    bucket_games: int
    min_rating: int
    max_rating: int


@dataclass(frozen=True)
class RatingTrajectoryResult:
    """Single-pool rating trajectory output preserving full-archive exact extrema (FR-005)."""

    active_time_class: SpecificTimeClass | None
    available_pools: list[dict[str, object]]
    current_rating: int | None
    period_high: int | None
    period_low: int | None
    recent_net_change: int | None
    total_rated_games: int
    recent_rated_games: int
    baseline_rated_games: int
    recent_boundary_index: int | None
    recent_boundary_played_at: datetime | None
    bucketed: bool
    points: list[RatingSeriesPoint]


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def partition_rows[T](
    rows_newest_first: list[T],
    *,
    window: WindowType,
    computed_at: datetime,
) -> tuple[list[T], list[T], PartitionBounds]:
    """Partition newest-first rows (played_at DESC, id DESC) into disjoint Recent & Baseline.

    Rows must expose `.played_at` (UTC datetime) and `.id` (int).
    """
    now_utc = ensure_utc(computed_at)
    if not rows_newest_first:
        cutoff = _calendar_cutoff(window, now_utc)
        return (
            [],
            [],
            PartitionBounds(
                computed_at=now_utc,
                window=window,
                snapshot_max_played_at=None,
                snapshot_max_game_id=None,
                recent_min_played_at=None,
                recent_min_game_id=None,
                cutoff_played_at=cutoff,
            ),
        )

    newest = rows_newest_first[0]
    snapshot_max_played_at = ensure_utc(newest.played_at)
    snapshot_max_game_id = int(newest.id)

    if window in ("last_30_games", "last_50_games"):
        limit = 30 if window == "last_30_games" else 50
        recent = rows_newest_first[:limit]
        baseline = rows_newest_first[limit:]
        oldest_recent = recent[-1]
        bounds = PartitionBounds(
            computed_at=now_utc,
            window=window,
            snapshot_max_played_at=snapshot_max_played_at,
            snapshot_max_game_id=snapshot_max_game_id,
            recent_min_played_at=ensure_utc(oldest_recent.played_at),
            recent_min_game_id=int(oldest_recent.id),
            cutoff_played_at=None,
        )
        return recent, baseline, bounds

    cutoff = _calendar_cutoff(window, now_utc)
    assert cutoff is not None
    recent = [r for r in rows_newest_first if ensure_utc(r.played_at) >= cutoff]
    baseline = [r for r in rows_newest_first if ensure_utc(r.played_at) < cutoff]
    bounds = PartitionBounds(
        computed_at=now_utc,
        window=window,
        snapshot_max_played_at=snapshot_max_played_at,
        snapshot_max_game_id=snapshot_max_game_id,
        recent_min_played_at=None,
        recent_min_game_id=None,
        cutoff_played_at=cutoff,
    )
    return recent, baseline, bounds


def _calendar_cutoff(window: WindowType, now_utc: datetime) -> datetime | None:
    if window == "last_30_days":
        return now_utc - timedelta(days=30)
    if window == "last_90_days":
        return now_utc - timedelta(days=90)
    return None


def build_drilldown_descriptor(
    *,
    label: str,
    expected_count: int,
    bounds: PartitionBounds,
    time_class: SpecificTimeClass | None,
    color: Literal["white", "black"] | None,
    rated_scope: RatedScope,
    platform: Literal["chesscom", "lichess", "pgn"] | None = None,
    window_slice: WindowSlice = "overall",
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
    endgame_type: Literal["Rook", "Pawn", "Minor-piece", "Rook+Minor", "Queen"] | None = None,
    endgame_conversion_bucket: Literal["winning_unconverted"] | None = None,
    tilt_bucket: Literal["after_2_plus_losses", "non_tilt"] | None = None,
    session_bucket: Literal["game_6_plus", "games_1_to_3"] | None = None,
) -> dict[str, object]:
    """Build a canonical GameDrilldownDescriptor matching GET /api/games 1:1 (FR-014)."""
    window_min_played_at: datetime | None = None
    window_min_game_id: int | None = None
    window_before_played_at: datetime | None = None
    window_before_game_id: int | None = None
    played_from: datetime | None = None
    played_before: datetime | None = None

    if bounds.window in ("last_30_games", "last_50_games"):
        if window_slice == "recent":
            window_min_played_at = bounds.recent_min_played_at
            window_min_game_id = bounds.recent_min_game_id
        elif window_slice == "baseline":
            window_before_played_at = bounds.recent_min_played_at
            window_before_game_id = bounds.recent_min_game_id
    else:
        if window_slice == "recent":
            played_from = bounds.cutoff_played_at
        elif window_slice == "baseline":
            played_before = bounds.cutoff_played_at

    return {
        "label": label,
        "expected_count": expected_count,
        "platform": platform,
        "time_class": time_class,
        "color": color,
        "rated": True if rated_scope == "rated_only" else None,
        "window_slice": window_slice,
        "snapshot_max_played_at": bounds.snapshot_max_played_at,
        "snapshot_max_game_id": bounds.snapshot_max_game_id,
        "window_min_played_at": window_min_played_at,
        "window_min_game_id": window_min_game_id,
        "window_before_played_at": window_before_played_at,
        "window_before_game_id": window_before_game_id,
        "played_from": played_from,
        "played_before": played_before,
        "opening_family": opening_family,
        "result": result,
        "termination_category": termination_category,
        "analyzed_only": analyzed_only,
        "has_player_moves": has_player_moves,
        "phase_present": phase_present,
        "conversion_bucket": conversion_bucket,
        "defense_bucket": defense_bucket,
        "time_trouble_only": time_trouble_only,
        "error_nature": error_nature,
        "strategic_motif": strategic_motif,
        "tactical_motif": tactical_motif,
        "endgame_type": endgame_type,
        "endgame_conversion_bucket": endgame_conversion_bucket,
        "tilt_bucket": tilt_bucket,
        "session_bucket": session_bucket,
    }


def _bucket_segment(
    samples: list[RatingGameSample],
    max_buckets: int,
) -> list[RatingSeriesPoint]:
    """Deterministically bucket a chronological segment preserving start, end, and extrema."""
    n = len(samples)
    if n == 0:
        return []
    if n <= max_buckets:
        return [
            RatingSeriesPoint(
                played_at=s.played_at,
                rating=s.rating,
                partition=s.partition,
                game_id=s.game_id,
                bucket_games=1,
                min_rating=s.rating,
                max_rating=s.rating,
            )
            for s in samples
        ]

    # Always preserve first and last points verbatim, and emit chronological min/max per bucket
    points: list[RatingSeriesPoint] = []
    bucket_count = max(1, max_buckets // 2)
    for idx in range(bucket_count):
        start = (idx * n) // bucket_count
        end = ((idx + 1) * n) // bucket_count
        chunk = samples[start:end]
        if not chunk:
            continue

        min_idx = min(range(len(chunk)), key=lambda i: (chunk[i].rating, i))
        max_idx = max(range(len(chunk)), key=lambda i: (chunk[i].rating, -i))
        bucket_min = chunk[min_idx].rating
        bucket_max = chunk[max_idx].rating

        chosen_indices: list[int] = []
        if idx == 0:
            chosen_indices.append(0)
        for ci in sorted({min_idx, max_idx}):
            if ci not in chosen_indices:
                chosen_indices.append(ci)
        if idx == bucket_count - 1 and (len(chunk) - 1) not in chosen_indices:
            chosen_indices.append(len(chunk) - 1)
        chosen_indices.sort()

        for ci in chosen_indices:
            sample = chunk[ci]
            points.append(
                RatingSeriesPoint(
                    played_at=sample.played_at,
                    rating=sample.rating,
                    partition=sample.partition,
                    game_id=sample.game_id,
                    bucket_games=len(chunk),
                    min_rating=bucket_min,
                    max_rating=bucket_max,
                )
            )
    return points


def build_rating_trajectory(
    *,
    samples_by_pool: dict[SpecificTimeClass, list[RatingGameSample]],
    selected_time_class_filter: TimeClassFilter,
    rating_time_class_override: SpecificTimeClass | None,
) -> RatingTrajectoryResult:
    """Build single-pool chronological Rating Trajectory preserving exact extrema (FR-005)."""
    # Build available pools sorted by rated count DESC, tie-break rapid -> blitz -> bullet -> daily
    tie_rank = {tc: idx for idx, tc in enumerate(TIME_CLASS_TIE_ORDER)}
    non_empty_pools: list[tuple[SpecificTimeClass, list[RatingGameSample]]] = [
        (tc, pts) for tc, pts in samples_by_pool.items() if pts
    ]
    non_empty_pools.sort(key=lambda item: (-len(item[1]), tie_rank[item[0]]))

    available_pools: list[dict[str, object]] = [
        {
            "time_class": tc,
            "rated_games_count": len(pts),
            "current_rating": pts[-1].rating,
        }
        for tc, pts in non_empty_pools
    ]

    active_pool: SpecificTimeClass | None = None
    if selected_time_class_filter != "all":
        active_pool = selected_time_class_filter
    elif rating_time_class_override is not None and samples_by_pool.get(rating_time_class_override):
        active_pool = rating_time_class_override
    elif non_empty_pools:
        active_pool = non_empty_pools[0][0]

    pool_samples = samples_by_pool.get(active_pool, []) if active_pool is not None else []
    if not pool_samples:
        return RatingTrajectoryResult(
            active_time_class=active_pool,
            available_pools=available_pools,
            current_rating=None,
            period_high=None,
            period_low=None,
            recent_net_change=None,
            total_rated_games=0,
            recent_rated_games=0,
            baseline_rated_games=0,
            recent_boundary_index=None,
            recent_boundary_played_at=None,
            bucketed=False,
            points=[],
        )

    baseline_samples = [s for s in pool_samples if s.partition == "baseline"]
    recent_samples = [s for s in pool_samples if s.partition == "recent"]

    current_rating = pool_samples[-1].rating
    period_high = max(s.rating for s in pool_samples)
    period_low = min(s.rating for s in pool_samples)

    recent_net_change: int | None
    if recent_samples and baseline_samples:
        recent_net_change = recent_samples[-1].rating - baseline_samples[-1].rating
    elif len(recent_samples) >= 2:
        recent_net_change = recent_samples[-1].rating - recent_samples[0].rating
    else:
        recent_net_change = None

    total = len(pool_samples)
    bucketed = total > MAX_RAW_RATING_POINTS

    if not bucketed:
        baseline_points = _bucket_segment(baseline_samples, len(baseline_samples) + 1)
        recent_points = _bucket_segment(recent_samples, len(recent_samples) + 1)
    else:
        # Bucket baseline and recent separately so the Recent boundary is never blurred
        if baseline_samples and recent_samples:
            recent_budget = max(
                12, min(48, round((len(recent_samples) / total) * TARGET_BUCKETS_TOTAL))
            )
            baseline_budget = max(12, TARGET_BUCKETS_TOTAL - recent_budget)
        elif baseline_samples:
            baseline_budget = TARGET_BUCKETS_TOTAL
            recent_budget = 0
        else:
            baseline_budget = 0
            recent_budget = TARGET_BUCKETS_TOTAL

        baseline_points = _bucket_segment(baseline_samples, baseline_budget)
        recent_points = _bucket_segment(recent_samples, recent_budget)

    combined_points = baseline_points + recent_points
    recent_boundary_index = len(baseline_points) if (baseline_points and recent_points) else None
    recent_boundary_played_at = (
        recent_samples[0].played_at if (baseline_samples and recent_samples) else None
    )

    return RatingTrajectoryResult(
        active_time_class=active_pool,
        available_pools=available_pools,
        current_rating=current_rating,
        period_high=period_high,
        period_low=period_low,
        recent_net_change=recent_net_change,
        total_rated_games=total,
        recent_rated_games=len(recent_samples),
        baseline_rated_games=len(baseline_samples),
        recent_boundary_index=recent_boundary_index,
        recent_boundary_played_at=recent_boundary_played_at,
        bucketed=bucketed,
        points=combined_points,
    )
