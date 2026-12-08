"""Deterministic live-session grouping, tilt & fatigue engine (FR-006, P0-3).

Shared 1:1 between `habits_service.py` and `GET /api/games` (`tilt_bucket` / `session_bucket`)
to guarantee 100% count parity without storing brittle mutable session columns on `games`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import Game

SESSION_GAP_SECONDS = 1800.0  # 30 minutes
SESSION_GAP_MINUTES = 30


@dataclass(frozen=True)
class LiveSessionGameInput:
    """Minimal scalar projection for one live (`time_class != 'daily'`) game."""

    id: int
    linked_account_id: int
    started_at: datetime | None
    played_at: datetime
    time_class: str
    rated: bool
    player_color: str
    white_rating: int | None
    black_rating: int | None
    player_result: str

    @property
    def player_rating(self) -> int | None:
        return self.white_rating if self.player_color == "white" else self.black_rating


@dataclass(frozen=True)
class LiveGameSessionMeta:
    """Intrinsic chronological live-session metadata computed BEFORE slice filtering."""

    game_id: int
    session_id: int
    session_game_index: int
    prior_session_loss_streak: int
    pool_rating_delta: int | None


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_live_session_metadata(
    live_games_chronological: list[LiveSessionGameInput],
) -> dict[int, LiveGameSessionMeta]:
    """Compute per-live-game session index, prior session loss streak, and pool rating delta.

    Rules (FR-006, P0-3):
    - Excludes `daily` games defensively if present.
    - Groups strictly per `linked_account_id` in `(played_at ASC, id ASC)` order.
    - True inter-game break: `gap = max(0, g[i].started_at - g[i-1].played_at)` when
      `g[i].started_at` is present, falling back to `g[i].played_at - g[i-1].played_at`.
    - Same session iff `gap <= 1800.0` seconds (30 minutes).
    - `prior_session_loss_streak` resets to `0` on any new session boundary OR after a win/draw.
    - `pool_rating_delta` compares strictly against the previous rated game in the same
      `(linked_account_id, time_class)` rating pool.
    """
    filtered = [g for g in live_games_chronological if g.time_class != "daily"]
    filtered.sort(key=lambda g: (_ensure_utc(g.played_at), g.id))

    result: dict[int, LiveGameSessionMeta] = {}
    prev_game_by_account: dict[int, LiveSessionGameInput] = {}
    session_id_by_account: dict[int, int] = {}
    session_idx_by_account: dict[int, int] = {}
    loss_streak_by_account: dict[int, int] = {}
    prev_rated_rating_by_pool: dict[tuple[int, str], int] = {}
    next_global_session_id = 1

    for game in filtered:
        acc_id = game.linked_account_id
        prev_game = prev_game_by_account.get(acc_id)
        played_utc = _ensure_utc(game.played_at)

        if prev_game is None:
            session_id = next_global_session_id
            next_global_session_id += 1
            session_game_index = 1
            prior_loss_streak = 0
        else:
            prev_played_utc = _ensure_utc(prev_game.played_at)
            if game.started_at is not None:
                started_utc = _ensure_utc(game.started_at)
                gap_sec = max(0.0, (started_utc - prev_played_utc).total_seconds())
            else:
                gap_sec = (played_utc - prev_played_utc).total_seconds()

            if gap_sec <= SESSION_GAP_SECONDS:
                session_id = session_id_by_account[acc_id]
                session_game_index = session_idx_by_account[acc_id] + 1
                prior_loss_streak = loss_streak_by_account[acc_id]
            else:
                session_id = next_global_session_id
                next_global_session_id += 1
                session_game_index = 1
                prior_loss_streak = 0

        # Pool-consistent rating delta strictly within (linked_account_id, time_class)
        pool_rating_delta: int | None = None
        if game.rated and game.player_rating is not None:
            pool_key = (acc_id, game.time_class)
            prev_rating = prev_rated_rating_by_pool.get(pool_key)
            if prev_rating is not None:
                pool_rating_delta = game.player_rating - prev_rating
            prev_rated_rating_by_pool[pool_key] = game.player_rating

        result[game.id] = LiveGameSessionMeta(
            game_id=game.id,
            session_id=session_id,
            session_game_index=session_game_index,
            prior_session_loss_streak=prior_loss_streak,
            pool_rating_delta=pool_rating_delta,
        )

        # Update rolling state for the next chronological live game in this account
        prev_game_by_account[acc_id] = game
        session_id_by_account[acc_id] = session_id
        session_idx_by_account[acc_id] = session_game_index
        if game.player_result == "loss":
            loss_streak_by_account[acc_id] = prior_loss_streak + 1
        else:
            loss_streak_by_account[acc_id] = 0

    return result


def fetch_live_session_metadata(
    db: Session,
    *,
    user_id: int,
    snapshot_max_played_at: datetime | None = None,
    snapshot_max_game_id: int | None = None,
) -> dict[int, LiveGameSessionMeta]:
    """Fetch slim live-game scalar columns and compute chronological session metadata."""
    filters = [Game.user_id == user_id, Game.time_class != "daily"]
    if snapshot_max_played_at is not None:
        snap_ts = _ensure_utc(snapshot_max_played_at)
        if snapshot_max_game_id is not None:
            filters.append(
                and_(
                    Game.played_at <= snap_ts,
                    or_(Game.played_at < snap_ts, Game.id <= snapshot_max_game_id),
                )
            )
        else:
            filters.append(Game.played_at <= snap_ts)

    rows = db.execute(
        select(
            Game.id,
            Game.linked_account_id,
            Game.started_at,
            Game.played_at,
            Game.time_class,
            Game.rated,
            Game.player_color,
            Game.white_rating,
            Game.black_rating,
            Game.player_result,
        )
        .where(*filters)
        .order_by(Game.played_at.asc(), Game.id.asc())
    ).all()

    inputs = [
        LiveSessionGameInput(
            id=int(r.id),
            linked_account_id=int(r.linked_account_id),
            started_at=_ensure_utc(r.started_at) if r.started_at is not None else None,
            played_at=_ensure_utc(r.played_at),
            time_class=str(r.time_class),
            rated=bool(r.rated),
            player_color=str(r.player_color),
            white_rating=r.white_rating,
            black_rating=r.black_rating,
            player_result=str(r.player_result),
        )
        for r in rows
    ]
    return compute_live_session_metadata(inputs)


def matching_session_game_ids(
    session_meta: dict[int, LiveGameSessionMeta],
    *,
    tilt_bucket: str | None = None,
    session_bucket: str | None = None,
) -> set[int]:
    """Return the exact set of live game IDs matching optional tilt_bucket / session_bucket."""
    matched: set[int] = set()
    for game_id, meta in session_meta.items():
        if tilt_bucket == "after_2_plus_losses" and meta.prior_session_loss_streak < 2:
            continue
        if tilt_bucket == "non_tilt" and meta.prior_session_loss_streak >= 2:
            continue
        if session_bucket == "game_6_plus" and meta.session_game_index < 6:
            continue
        if session_bucket == "games_1_to_3" and meta.session_game_index > 3:
            continue
        matched.add(game_id)
    return matched
