"""Deterministic tests for true inter-game live sessions, tilt & fatigue (T009, P0-3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.analytics.sessions import (
    LiveSessionGameInput,
    compute_live_session_metadata,
    matching_session_game_ids,
)
from app.ingestion.pgn_parser import extract_pgn_started_at


def _live_game(
    gid: int,
    *,
    played_at: datetime,
    started_at: datetime | None = None,
    result: str = "loss",
    time_class: str = "rapid",
    color: str = "white",
    rated: bool = True,
    rating: int | None = 1500,
    account_id: int = 1,
) -> LiveSessionGameInput:
    return LiveSessionGameInput(
        id=gid,
        linked_account_id=account_id,
        started_at=started_at,
        played_at=played_at,
        time_class=time_class,
        rated=rated,
        player_color=color,
        white_rating=rating if color == "white" else 1500,
        black_rating=rating if color == "black" else 1500,
        player_result=result,
    )


def test_p0_3_extract_pgn_started_at_standard_midnight_rollover_and_invalid() -> None:
    """UTCDate/StartTime parsing handles midnight rollover, daily exclusion & invalid durations."""
    # Standard live game
    pgn = (
        '[Event "Live Chess"]\n[UTCDate "2026.12.01"]\n'
        '[StartTime "14:00:00"]\n[EndTime "14:18:30"]\n\n1. e4 e5 1-0'
    )
    played = datetime(2026, 12, 1, 14, 18, 30, tzinfo=UTC)
    assert extract_pgn_started_at(pgn, played, time_class="rapid") == datetime(
        2026, 12, 1, 14, 0, 0, tzinfo=UTC
    )

    # UTC midnight rollover: started 23:52 UTC Nov 30, ended 00:08 UTC Dec 1
    pgn_roll = (
        '[UTCDate "2026.12.01"]\n[StartTime "23:52:00"]\n'
        '[EndDate "2026.12.01"]\n[EndTime "00:08:00"]\n'
    )
    played_roll = datetime(2026, 12, 1, 0, 8, 0, tzinfo=UTC)
    assert extract_pgn_started_at(pgn_roll, played_roll, time_class="blitz") == datetime(
        2026, 11, 30, 23, 52, 0, tzinfo=UTC
    )

    # Daily games return None
    assert extract_pgn_started_at(pgn, played, time_class="daily") is None

    # Implausible > 24h duration rejected
    played_old = datetime(2026, 12, 5, 14, 0, 0, tzinfo=UTC)
    assert extract_pgn_started_at(pgn, played_old, time_class="rapid") is None


def test_p0_3_long_rapid_games_back_to_back_stay_in_same_session() -> None:
    """35-minute Rapid games with 2-minute inter-game breaks stay in ONE session via started_at."""
    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    games: list[LiveSessionGameInput] = []
    cur_start = t0
    for idx in range(1, 7):
        cur_end = cur_start + timedelta(minutes=35)
        games.append(
            _live_game(
                idx,
                started_at=cur_start,
                played_at=cur_end,
                result="loss" if idx <= 3 else "win",
                time_class="rapid",
                color="white" if idx % 2 == 1 else "black",
                rating=1500 - idx * 8,
            )
        )
        # 2-minute break between consecutive 35-minute games
        cur_start = cur_end + timedelta(minutes=2)

    meta = compute_live_session_metadata(games)
    # All 6 games must share the exact same session_id and increment 1..6!
    assert len({meta[i].session_id for i in range(1, 7)}) == 1
    assert [meta[i].session_game_index for i in range(1, 7)] == [1, 2, 3, 4, 5, 6]
    # Game 3 (White) followed Loss(White) + Loss(Black) -> prior_session_loss_streak == 2!
    assert meta[3].prior_session_loss_streak == 2
    assert meta[4].prior_session_loss_streak == 3
    # Game 4 was a win -> Game 5 resets loss streak to 0!
    assert meta[5].prior_session_loss_streak == 0
    assert meta[6].session_game_index == 6


def test_session_boundary_exact_30min_fallback_draw_reset_and_pools() -> None:
    """1800s keeps session; 1801s splits & resets streak; draw resets; pools stay isolated."""
    base = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)
    games = [
        # No started_at -> falls back cleanly to played_at delta
        _live_game(1, played_at=base, result="loss", time_class="blitz", rating=1450),
        _live_game(
            2,
            played_at=base + timedelta(seconds=1800),  # exact 30m -> same session
            result="loss",
            time_class="blitz",
            rating=1442,
        ),
        _live_game(
            3,
            played_at=base + timedelta(seconds=2400),
            result="draw",  # draw resets streak after this game
            time_class="rapid",  # separate pool -> pool_rating_delta is None
            rating=1520,
        ),
        _live_game(
            4,
            played_at=base + timedelta(seconds=3000),
            result="loss",
            time_class="blitz",  # delta against game 2 (1442 -> 1433 = -9)
            rating=1433,
        ),
        _live_game(
            5,
            played_at=base + timedelta(seconds=3000 + 1801),  # 30m01s -> NEW session!
            result="loss",
            time_class="blitz",
            rating=1425,
        ),
        # Daily game ignored completely
        _live_game(6, played_at=base + timedelta(seconds=3100), result="loss", time_class="daily"),
    ]

    meta = compute_live_session_metadata(games)
    assert 6 not in meta
    assert meta[1].session_game_index == 1
    assert meta[1].pool_rating_delta is None
    assert meta[2].session_game_index == 2
    assert meta[2].prior_session_loss_streak == 1
    assert meta[2].pool_rating_delta == -8
    assert meta[3].session_game_index == 3
    assert meta[3].prior_session_loss_streak == 2
    assert meta[3].pool_rating_delta is None  # Rapid pool separate from Blitz!
    assert meta[4].session_game_index == 4
    assert meta[4].prior_session_loss_streak == 0  # Reset by Game 3 draw!
    assert meta[4].pool_rating_delta == -9  # 1433 - 1442
    assert meta[5].session_id != meta[4].session_id
    assert meta[5].session_game_index == 1
    assert meta[5].prior_session_loss_streak == 0  # Reset by new session!

    assert matching_session_game_ids(meta, tilt_bucket="after_2_plus_losses") == {3}
    assert matching_session_game_ids(meta, tilt_bucket="non_tilt") == {1, 2, 4, 5}
    assert matching_session_game_ids(meta, session_bucket="games_1_to_3") == {1, 2, 3, 5}
    assert matching_session_game_ids(meta, session_bucket="game_6_plus") == set()
