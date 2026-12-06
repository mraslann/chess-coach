"""Unit tests for FR-002 disjoint partitioning & FR-005 single-pool rating trajectory."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.analytics.partitioning import (
    RatingGameSample,
    build_rating_trajectory,
    partition_rows,
)


@dataclass(frozen=True)
class _Row:
    id: int
    played_at: datetime


def test_count_partition_disjoint_with_tied_timestamps() -> None:
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    same_ts = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    # 40 rows ordered newest-first by (played_at DESC, id DESC), all sharing same timestamp
    rows = [_Row(id=i, played_at=same_ts) for i in range(40, 0, -1)]

    recent, baseline, bounds = partition_rows(rows, window="last_30_games", computed_at=now)
    assert len(recent) == 30
    assert len(baseline) == 10
    assert {r.id for r in recent}.isdisjoint({r.id for r in baseline})
    assert len(recent) + len(baseline) == len(rows)

    assert bounds.snapshot_max_played_at == same_ts
    assert bounds.snapshot_max_game_id == 40
    assert bounds.recent_min_played_at == same_ts
    assert bounds.recent_min_game_id == 11
    assert bounds.cutoff_played_at is None
    assert all(r.id >= 11 for r in recent)
    assert all(r.id < 11 for r in baseline)


def test_calendar_partition_strict_exclusive_baseline() -> None:
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    cutoff = now - timedelta(days=30)
    rows = [
        _Row(id=3, played_at=cutoff + timedelta(seconds=1)),
        _Row(id=2, played_at=cutoff),  # exactly on cutoff -> Recent
        _Row(id=1, played_at=cutoff - timedelta(microseconds=1)),  # strictly before -> Baseline
    ]

    recent, baseline, bounds = partition_rows(rows, window="last_30_days", computed_at=now)
    assert [r.id for r in recent] == [3, 2]
    assert [r.id for r in baseline] == [1]
    assert bounds.cutoff_played_at == cutoff
    assert bounds.recent_min_played_at is None
    assert bounds.recent_min_game_id is None


def test_archive_smaller_than_window() -> None:
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    rows = [_Row(id=i, played_at=now - timedelta(hours=10 - i)) for i in range(10, 0, -1)]
    recent, baseline, bounds = partition_rows(rows, window="last_30_games", computed_at=now)
    assert len(recent) == 10
    assert len(baseline) == 0
    assert bounds.recent_min_game_id == 1


def test_rating_trajectory_never_mixes_pools_and_tie_breaks_deterministically() -> None:
    t0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)
    rapid = [
        RatingGameSample(game_id=1, played_at=t0, rating=1450, partition="baseline"),
        RatingGameSample(
            game_id=2, played_at=t0 + timedelta(days=1), rating=1480, partition="recent"
        ),
    ]
    blitz = [
        RatingGameSample(game_id=3, played_at=t0, rating=1310, partition="baseline"),
        RatingGameSample(
            game_id=4, played_at=t0 + timedelta(days=1), rating=1340, partition="recent"
        ),
    ]

    # Equal counts -> deterministic tie-break prefers rapid over blitz
    traj = build_rating_trajectory(
        samples_by_pool={"rapid": rapid, "blitz": blitz, "bullet": [], "daily": []},
        selected_time_class_filter="all",
        rating_time_class_override=None,
    )
    assert traj.active_time_class == "rapid"
    assert traj.current_rating == 1480
    assert traj.recent_net_change == 30
    assert [p.rating for p in traj.points] == [1450, 1480]
    assert traj.recent_boundary_index == 1

    # Explicit override switches cleanly to blitz without mixing rapid points
    traj_blitz = build_rating_trajectory(
        samples_by_pool={"rapid": rapid, "blitz": blitz, "bullet": [], "daily": []},
        selected_time_class_filter="all",
        rating_time_class_override="blitz",
    )
    assert traj_blitz.active_time_class == "blitz"
    assert [p.rating for p in traj_blitz.points] == [1310, 1340]


def test_rating_trajectory_net_change_when_only_recent_exists() -> None:
    t0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
    single = [RatingGameSample(game_id=1, played_at=t0, rating=1500, partition="recent")]
    res1 = build_rating_trajectory(
        samples_by_pool={"rapid": single, "blitz": [], "bullet": [], "daily": []},
        selected_time_class_filter="rapid",
        rating_time_class_override=None,
    )
    assert res1.recent_net_change is None

    two = [
        RatingGameSample(game_id=1, played_at=t0, rating=1500, partition="recent"),
        RatingGameSample(
            game_id=2, played_at=t0 + timedelta(hours=1), rating=1525, partition="recent"
        ),
    ]
    res2 = build_rating_trajectory(
        samples_by_pool={"rapid": two, "blitz": [], "bullet": [], "daily": []},
        selected_time_class_filter="rapid",
        rating_time_class_override=None,
    )
    assert res2.recent_net_change == 25


def test_rating_trajectory_large_archive_bucketing_preserves_extrema_and_boundary() -> None:
    t0 = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
    samples: list[RatingGameSample] = []
    for i in range(1, 5001):
        rating = 1400 + (i % 70)
        if i == 1234:
            rating = 1712  # global peak in baseline
        if i == 2500:
            rating = 1205  # global low in baseline
        partition = "recent" if i > 4950 else "baseline"
        samples.append(
            RatingGameSample(
                game_id=i,
                played_at=t0 + timedelta(hours=i),
                rating=rating,
                partition=partition,
            )
        )

    traj = build_rating_trajectory(
        samples_by_pool={"rapid": samples, "blitz": [], "bullet": [], "daily": []},
        selected_time_class_filter="rapid",
        rating_time_class_override=None,
    )
    assert traj.bucketed is True
    assert len(traj.points) <= 160
    assert traj.period_high == 1712
    assert traj.period_low == 1205
    assert max(p.rating for p in traj.points) == 1712
    assert min(p.rating for p in traj.points) == 1205
    assert traj.points[0].game_id == 1
    assert traj.points[-1].game_id == 5000
    assert traj.recent_boundary_index is not None
    assert traj.points[traj.recent_boundary_index - 1].partition == "baseline"
    assert traj.points[traj.recent_boundary_index].partition == "recent"
