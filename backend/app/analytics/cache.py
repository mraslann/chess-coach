"""Thread-safe, archive-versioned in-memory LRU cache for heavy read analytics."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import AnalysisSettings, Game, GameAnalysisSummary, LinkedAccount, TrainingAttempt

_MAX_ENTRIES = 64
_LOCK = threading.Lock()
_CACHE: OrderedDict[tuple[object, ...], object] = OrderedDict()


def clear_analytics_cache() -> None:
    """Clear all cached analytics payloads (useful in tests)."""
    with _LOCK:
        _CACHE.clear()


def _db_bind_token(db: Session) -> int:
    """Scope cache keys by engine/bind identity so isolated test DBs never collide."""
    bind = db.get_bind()
    return id(bind) if bind is not None else 0


def archive_state_version(db: Session, user_id: int) -> tuple[object, ...]:
    """Compute a fast fingerprint that changes on archive, analysis, or settings updates."""
    game_row = db.execute(
        select(
            func.count(Game.id),
            func.coalesce(func.max(Game.id), 0),
            func.coalesce(
                func.sum(case((Game.analysis_status == "analyzed", 1), else_=0)),
                0,
            ),
        ).where(Game.user_id == user_id)
    ).one()

    summary_max_id = int(
        db.scalar(
            select(func.coalesce(func.max(GameAnalysisSummary.id), 0))
            .join(Game, Game.id == GameAnalysisSummary.game_id)
            .where(Game.user_id == user_id)
        )
        or 0
    )

    acc_row = db.execute(
        select(
            func.count(LinkedAccount.id),
            func.coalesce(func.max(LinkedAccount.id), 0),
        ).where(LinkedAccount.user_id == user_id)
    ).one()

    coaching_level = (
        db.scalar(
            select(AnalysisSettings.coaching_level).where(
                AnalysisSettings.user_id == user_id
            )
        )
        or "auto"
    )

    return (
        _db_bind_token(db),
        user_id,
        int(game_row[0] or 0),
        int(game_row[1] or 0),
        int(game_row[2] or 0),
        summary_max_id,
        int(acc_row[0] or 0),
        int(acc_row[1] or 0),
        str(coaching_level),
    )


_IMPACT_CACHE_VERSION = 2


def training_state_version(db: Session, user_id: int) -> tuple[object, ...]:
    """Archive version plus training attempt watermark for live-game impact caching."""
    base = archive_state_version(db, user_id)
    attempt_row = db.execute(
        select(
            func.count(TrainingAttempt.id),
            func.coalesce(func.max(TrainingAttempt.id), 0),
        ).where(TrainingAttempt.user_id == user_id)
    ).one()
    return (*base, _IMPACT_CACHE_VERSION, int(attempt_row[0] or 0), int(attempt_row[1] or 0))


def get_or_compute_cached[T](
    key: tuple[object, ...],
    compute: Callable[[], T],
) -> T:
    """Thread-safe bounded LRU lookup/populate."""
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None:
            _CACHE.move_to_end(key)
            return hit  # type: ignore[return-value]

    value = compute()

    with _LOCK:
        _CACHE[key] = value
        _CACHE.move_to_end(key)
        while len(_CACHE) > _MAX_ENTRIES:
            _CACHE.popitem(last=False)

    return value
