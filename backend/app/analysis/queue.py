"""Relational PostgreSQL/SQLite job queue, settings, status & lease recovery (FR-003..FR-006)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from app.analysis.pipeline import GameAnalysisSnapshot, PlySnapshot
from app.coaching.rating_profile import (
    VALID_COACHING_LEVELS,
    resolve_active_coaching_band_fast,
)
from app.config import Settings
from app.models import AnalysisJob, AnalysisSettings, Game, GameAnalysisSummary, User, utc_now
from app.schemas import (
    AnalysisStatusResponse,
    BatchEnqueueResponse,
    DepthPreset,
    EnqueueGameAnalysisResponse,
)

NORMAL_PRIORITY = 0
HIGH_PRIORITY = 10
ACTIVE_JOB_STATUSES = ("queued", "running")
_MAX_ERROR_MESSAGE_LEN = 500
_MIN_ALLOWED_DEPTH = 8
_MAX_ALLOWED_DEPTH = 26
_DEEP_PRESET_THRESHOLD = 18


class QueueCapExceededError(RuntimeError):
    """Raised when a non-admin member exceeds their active analysis queue cap."""


def _member_active_queue_cap(db: Session, user_id: int, settings: Settings) -> int | None:
    if settings.auth_mode != "multiuser":
        return None
    user = db.get(User, user_id)
    if user is not None and user.role == "admin":
        return None
    return int(settings.member_max_queued_jobs)


def _count_active_jobs_for_user(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(AnalysisJob.id)).where(
                AnalysisJob.user_id == user_id,
                AnalysisJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        )
        or 0
    )


def _normalize_preset(raw: str | None) -> DepthPreset:
    return "deep" if raw == "deep" else "standard"


def _preset_for_depth(target_depth: int) -> DepthPreset:
    return "deep" if target_depth >= _DEEP_PRESET_THRESHOLD else "standard"


def _validate_depth(depth: int) -> int:
    if not (_MIN_ALLOWED_DEPTH <= depth <= _MAX_ALLOWED_DEPTH):
        raise ValueError(
            f"Analysis depth must be between {_MIN_ALLOWED_DEPTH} and {_MAX_ALLOWED_DEPTH}."
        )
    return depth


def _resolve_target_depth(
    *,
    target_depth: int | None,
    depth_preset: DepthPreset | None,
    default_depth: int,
    settings: Settings,
) -> tuple[int, DepthPreset]:
    if target_depth is not None:
        resolved_depth = _validate_depth(target_depth)
    elif depth_preset is not None:
        resolved_depth = _validate_depth(settings.depth_for_preset(depth_preset))
    else:
        resolved_depth = _validate_depth(default_depth)
    return resolved_depth, _preset_for_depth(resolved_depth)


def get_or_create_analysis_settings(
    db: Session,
    user_id: int,
    *,
    default_depth: int = 14,
    now_fn: Callable[[], datetime] = utc_now,
) -> AnalysisSettings:
    """Fetch or lazily auto-provision persistent user-scoped AnalysisSettings."""
    prefs = db.scalar(select(AnalysisSettings).where(AnalysisSettings.user_id == user_id))
    if prefs is not None:
        return prefs

    prefs = AnalysisSettings(
        user_id=user_id,
        background_paused=False,
        default_depth=_validate_depth(default_depth),
        coaching_level="auto",
        updated_at=now_fn(),
    )
    db.add(prefs)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(AnalysisSettings).where(AnalysisSettings.user_id == user_id))
        if existing is not None:
            return existing
        raise
    db.refresh(prefs)
    return prefs


def update_analysis_settings(
    db: Session,
    user_id: int,
    *,
    settings: Settings | None = None,
    background_paused: bool | None = None,
    default_depth: int | None = None,
    default_depth_preset: DepthPreset | None = None,
    coaching_level: str | None = None,
    now_fn: Callable[[], datetime] = utc_now,
) -> AnalysisSettings:
    """Update persistent pause state, default depth, and/or coaching_level for `user_id`."""
    fallback_default = settings.stockfish_standard_depth if settings is not None else 14
    prefs = get_or_create_analysis_settings(
        db, user_id, default_depth=fallback_default, now_fn=now_fn
    )
    changed = False
    if background_paused is not None:
        prefs.background_paused = background_paused
        changed = True
    if default_depth is not None:
        prefs.default_depth = _validate_depth(default_depth)
        changed = True
    elif default_depth_preset is not None:
        mapped_depth = (
            settings.depth_for_preset(default_depth_preset)
            if settings is not None
            else (20 if default_depth_preset == "deep" else 14)
        )
        prefs.default_depth = _validate_depth(mapped_depth)
        changed = True
    if coaching_level is not None:
        cleaned_level = coaching_level.strip().lower()
        if cleaned_level not in VALID_COACHING_LEVELS:
            raise ValueError(
                "coaching_level must be one of: auto, beginner, improver, club, advanced."
            )
        prefs.coaching_level = cleaned_level
        changed = True
    if changed:
        prefs.updated_at = now_fn()
        db.commit()
        db.refresh(prefs)
    return prefs


def get_analysis_status(
    db: Session,
    user_id: int,
    *,
    settings: Settings,
    now_fn: Callable[[], datetime] = utc_now,
) -> AnalysisStatusResponse:
    """Aggregate game analysis coverage counts, pause/depth preferences, and active game."""
    prefs = get_or_create_analysis_settings(
        db, user_id, default_depth=settings.stockfish_standard_depth, now_fn=now_fn
    )

    rows = db.execute(
        select(Game.analysis_status, func.count(Game.id))
        .where(Game.user_id == user_id)
        .group_by(Game.analysis_status)
    ).all()
    counts = {str(status_val): int(cnt) for status_val, cnt in rows}

    analyzed_games = counts.get("analyzed", 0)
    queued_games = counts.get("queued", 0)
    running_games = counts.get("running", 0)
    pending_games = counts.get("pending", 0)
    failed_games = counts.get("failed", 0)
    total_games = sum(counts.values())

    active_game_id = db.scalar(
        select(AnalysisJob.game_id)
        .where(AnalysisJob.user_id == user_id, AnalysisJob.status == "running")
        .order_by(AnalysisJob.started_at.desc(), AnalysisJob.id.desc())
        .limit(1)
    )

    # P2-3: short-circuit rating detection when user set a manual coaching_level override
    resolved_level, active_band = resolve_active_coaching_band_fast(
        db, user_id, persisted_level=prefs.coaching_level
    )

    return AnalysisStatusResponse(
        total_games=total_games,
        analyzed_games=analyzed_games,
        queued_games=queued_games,
        running_games=running_games,
        pending_games=pending_games,
        failed_games=failed_games,
        background_paused=prefs.background_paused,
        default_depth=prefs.default_depth,
        min_depth=settings.analysis_min_depth,
        max_depth=settings.analysis_max_depth,
        default_depth_preset=_preset_for_depth(prefs.default_depth),
        standard_depth=settings.stockfish_standard_depth,
        deep_depth=settings.stockfish_deep_depth,
        active_game_id=active_game_id,
        coaching_level=resolved_level,
        active_coaching_band=active_band,
    )


def _find_active_job(db: Session, game_id: int) -> AnalysisJob | None:
    return db.scalar(
        select(AnalysisJob)
        .where(
            AnalysisJob.game_id == game_id,
            AnalysisJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .order_by(AnalysisJob.id.desc())
        .limit(1)
    )


def _build_queued_job(
    *,
    user_id: int,
    game_id: int,
    priority: int,
    depth_preset: DepthPreset,
    target_depth: int,
    max_attempts: int,
    created_at: datetime,
) -> AnalysisJob:
    return AnalysisJob(
        user_id=user_id,
        game_id=game_id,
        priority=priority,
        depth_preset=depth_preset,
        target_depth=target_depth,
        status="queued",
        attempts=0,
        max_attempts=max_attempts,
        created_at=created_at,
    )


def _resolve_active_job_response(
    db: Session,
    *,
    game: Game,
    active: AnalysisJob,
    priority: int,
    resolved_preset: DepthPreset,
    target_depth: int,
    running_analysis_status: str,
    sync_game_status: bool,
) -> EnqueueGameAnalysisResponse:
    if active.status == "running":
        return EnqueueGameAnalysisResponse(
            game_id=game.id,
            analysis_status=running_analysis_status,
            job_id=active.id,
            priority=active.priority,
            depth_preset=_normalize_preset(active.depth_preset),
            target_depth=active.target_depth,
            action="already_running",
        )

    # Promote queued job priority and upgrade depth if strictly deeper
    if priority > active.priority:
        active.priority = priority
    if target_depth > active.target_depth:
        active.target_depth = target_depth
        active.depth_preset = resolved_preset
    if sync_game_status:
        game.analysis_status = "queued"
    db.commit()
    db.refresh(active)
    return EnqueueGameAnalysisResponse(
        game_id=game.id,
        analysis_status="queued",
        job_id=active.id,
        priority=active.priority,
        depth_preset=_normalize_preset(active.depth_preset),
        target_depth=active.target_depth,
        action="promoted",
    )


def _apply_failure_transition(
    db: Session,
    job: AnalysisJob,
    game: Game | None,
    *,
    requeued_error: str,
    failed_error: str,
    now_fn: Callable[[], datetime],
) -> Literal["requeued", "failed"]:
    if job.attempts < job.max_attempts:
        job.status = "queued"
        job.locked_at = None
        job.error_message = requeued_error
        if game is not None:
            game.analysis_status = "queued"
        return "requeued"

    job.status = "failed"
    job.locked_at = None
    job.finished_at = now_fn()
    job.error_message = failed_error
    if game is not None:
        # Preserve valid prior analysis if a Deep upgrade / forced re-analysis fails
        has_prior_summary = (
            db.scalar(
                select(GameAnalysisSummary.id).where(GameAnalysisSummary.game_id == game.id)
            )
            is not None
        )
        game.analysis_status = "analyzed" if has_prior_summary else "failed"
    return "failed"


def enqueue_game_analysis(
    db: Session,
    user_id: int,
    game_id: int,
    *,
    settings: Settings,
    target_depth: int | None = None,
    depth_preset: DepthPreset | None = None,
    force: bool = False,
    priority: int = HIGH_PRIORITY,
    now_fn: Callable[[], datetime] = utc_now,
) -> EnqueueGameAnalysisResponse:
    """Enqueue or promote a single game with strict single-flight enforcement (FR-004)."""
    game = db.scalar(
        select(Game)
        .options(selectinload(Game.analysis_summary))
        .where(Game.id == game_id, Game.user_id == user_id)
    )
    if game is None:
        raise LookupError("Game not found.")

    prefs = get_or_create_analysis_settings(
        db, user_id, default_depth=settings.stockfish_standard_depth, now_fn=now_fn
    )
    resolved_depth, resolved_preset = _resolve_target_depth(
        target_depth=target_depth,
        depth_preset=depth_preset,
        default_depth=prefs.default_depth,
        settings=settings,
    )

    active = _find_active_job(db, game.id)
    if active is not None:
        return _resolve_active_job_response(
            db,
            game=game,
            active=active,
            priority=priority,
            resolved_preset=resolved_preset,
            target_depth=resolved_depth,
            running_analysis_status=game.analysis_status,
            sync_game_status=True,
        )

    if game.analysis_status == "analyzed":
        existing_depth = (
            game.analysis_summary.analysis_depth if game.analysis_summary is not None else 0
        )
        is_depth_change = game.ply_count >= 1 and resolved_depth != existing_depth
        if not force and not is_depth_change:
            return EnqueueGameAnalysisResponse(
                game_id=game.id,
                analysis_status="analyzed",
                job_id=None,
                priority=None,
                depth_preset=None,
                target_depth=existing_depth,
                action="already_analyzed",
            )

    active_cap = _member_active_queue_cap(db, user_id, settings)
    if active_cap is not None and _count_active_jobs_for_user(db, user_id) >= active_cap:
        raise QueueCapExceededError(
            f"You already have {active_cap} games queued for analysis. "
            "Wait for a few to finish before queuing more."
        )

    job = _build_queued_job(
        user_id=user_id,
        game_id=game.id,
        priority=priority,
        depth_preset=resolved_preset,
        target_depth=resolved_depth,
        max_attempts=settings.analysis_max_attempts,
        created_at=now_fn(),
    )
    db.add(job)
    # Preserve any existing summary/ply data until atomic replacement on commit
    game.analysis_status = "queued"

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_active_job(db, game.id)
        if existing is not None:
            return _resolve_active_job_response(
                db,
                game=game,
                active=existing,
                priority=priority,
                resolved_preset=resolved_preset,
                target_depth=resolved_depth,
                running_analysis_status="running",
                sync_game_status=False,
            )
        raise

    db.refresh(job)
    return EnqueueGameAnalysisResponse(
        game_id=game.id,
        analysis_status="queued",
        job_id=job.id,
        priority=job.priority,
        depth_preset=_normalize_preset(job.depth_preset),
        target_depth=job.target_depth,
        action="enqueued",
    )


def enqueue_batch_analysis(
    db: Session,
    user_id: int,
    *,
    settings: Settings,
    scope: Literal["latest_50", "all_remaining"],
    target_depth: int | None = None,
    depth_preset: DepthPreset | None = None,
    now_fn: Callable[[], datetime] = utc_now,
) -> BatchEnqueueResponse:
    """Enqueue newest unanalyzed (pending/failed) games at normal priority (FR-005)."""
    prefs = get_or_create_analysis_settings(
        db, user_id, default_depth=settings.stockfish_standard_depth, now_fn=now_fn
    )
    resolved_depth, resolved_preset = _resolve_target_depth(
        target_depth=target_depth,
        depth_preset=depth_preset,
        default_depth=prefs.default_depth,
        settings=settings,
    )
    target_depth = resolved_depth

    active_game_ids = set(
        db.scalars(
            select(AnalysisJob.game_id).where(
                AnalysisJob.user_id == user_id,
                AnalysisJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        ).all()
    )

    stmt = (
        select(Game)
        .where(
            Game.user_id == user_id,
            Game.analysis_status.in_(("pending", "failed")),
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
    )
    if scope == "latest_50":
        stmt = stmt.limit(50)

    candidates = list(db.scalars(stmt).all())
    active_cap = _member_active_queue_cap(db, user_id, settings)
    remaining_slots = (
        max(0, active_cap - len(active_game_ids)) if active_cap is not None else None
    )
    enqueued_count = 0
    already_queued_count = 0
    now = now_fn()

    for game in candidates:
        if game.id in active_game_ids:
            already_queued_count += 1
            continue
        if remaining_slots is not None and enqueued_count >= remaining_slots:
            break
        try:
            with db.begin_nested():
                db.add(
                    _build_queued_job(
                        user_id=user_id,
                        game_id=game.id,
                        priority=NORMAL_PRIORITY,
                        depth_preset=resolved_preset,
                        target_depth=target_depth,
                        max_attempts=settings.analysis_max_attempts,
                        created_at=now,
                    )
                )
                game.analysis_status = "queued"
                db.flush()
        except IntegrityError:
            already_queued_count += 1
            active_game_ids.add(game.id)
            continue
        active_game_ids.add(game.id)
        enqueued_count += 1

    if enqueued_count > 0:
        db.commit()

    status = get_analysis_status(db, user_id, settings=settings, now_fn=now_fn)
    return BatchEnqueueResponse(
        enqueued_count=enqueued_count,
        already_queued_count=already_queued_count,
        depth_preset=resolved_preset,
        target_depth=target_depth,
        status=status,
    )


def auto_enqueue_imported_games(
    db: Session,
    user_id: int,
    game_ids: Sequence[int],
    *,
    settings: Settings,
    now_fn: Callable[[], datetime] = utc_now,
) -> int:
    """Smart auto-enqueue newest newly-imported unanalyzed games up to configured cap (FR-003)."""
    limit = settings.auto_analyze_initial_limit
    if limit <= 0 or not game_ids:
        return 0

    unique_ids = list(dict.fromkeys(game_ids))
    prefs = get_or_create_analysis_settings(
        db, user_id, default_depth=settings.stockfish_standard_depth, now_fn=now_fn
    )
    target_depth = _validate_depth(prefs.default_depth)
    resolved_preset = _preset_for_depth(target_depth)

    active_game_ids = set(
        db.scalars(
            select(AnalysisJob.game_id).where(
                AnalysisJob.user_id == user_id,
                AnalysisJob.game_id.in_(unique_ids),
                AnalysisJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        ).all()
    )

    candidates = list(
        db.scalars(
            select(Game)
            .where(
                Game.user_id == user_id,
                Game.id.in_(unique_ids),
                Game.analysis_status == "pending",
            )
            .order_by(Game.played_at.desc(), Game.id.desc())
            .limit(limit)
        ).all()
    )

    active_cap = _member_active_queue_cap(db, user_id, settings)
    remaining_slots = (
        max(0, active_cap - _count_active_jobs_for_user(db, user_id))
        if active_cap is not None
        else None
    )
    if remaining_slots is not None and remaining_slots <= 0:
        return 0

    enqueued = 0
    now = now_fn()
    for game in candidates:
        if game.id in active_game_ids:
            continue
        if remaining_slots is not None and enqueued >= remaining_slots:
            break
        try:
            with db.begin_nested():
                db.add(
                    _build_queued_job(
                        user_id=user_id,
                        game_id=game.id,
                        priority=NORMAL_PRIORITY,
                        depth_preset=resolved_preset,
                        target_depth=target_depth,
                        max_attempts=settings.analysis_max_attempts,
                        created_at=now,
                    )
                )
                game.analysis_status = "queued"
                db.flush()
        except IntegrityError:
            active_game_ids.add(game.id)
            continue
        active_game_ids.add(game.id)
        enqueued += 1

    if enqueued > 0:
        db.commit()

    return enqueued


def recover_stale_analysis_jobs(
    db: Session,
    *,
    lease_timeout_sec: int,
    now_fn: Callable[[], datetime] = utc_now,
) -> tuple[int, int]:
    """Recover expired running jobs, synchronizing AnalysisJob.status & Game.analysis_status.

    Returns `(requeued_count, failed_count)`.
    """
    now = now_fn()
    cutoff = now - timedelta(seconds=lease_timeout_sec)

    stale_jobs = list(
        db.scalars(
            select(AnalysisJob).where(
                AnalysisJob.status == "running",
                or_(AnalysisJob.locked_at.is_(None), AnalysisJob.locked_at <= cutoff),
            )
        ).all()
    )
    if not stale_jobs:
        return 0, 0

    requeued = 0
    failed = 0
    for job in stale_jobs:
        game = db.get(Game, job.game_id)
        outcome = _apply_failure_transition(
            db,
            job,
            game,
            requeued_error=(
                "Analysis lease expired after worker interruption; re-queued automatically."
            ),
            failed_error=(
                "Analysis failed after maximum retry attempts (worker lease expired)."
            ),
            now_fn=lambda: now,
        )
        if outcome == "requeued":
            requeued += 1
        else:
            failed += 1

    db.commit()
    return requeued, failed


def claim_next_analysis_job(
    db: Session,
    *,
    now_fn: Callable[[], datetime] = utc_now,
) -> GameAnalysisSnapshot | None:
    """Claim the highest-priority oldest eligible queued job using FOR UPDATE SKIP LOCKED.

    Honors user-scoped `AnalysisSettings.background_paused`: when paused, only
    on-demand high-priority jobs (`priority > 0`) are eligible.
    """
    paused_user_exists = (
        select(AnalysisSettings.id)
        .where(
            AnalysisSettings.user_id == AnalysisJob.user_id,
            AnalysisSettings.background_paused.is_(True),
        )
        .exists()
    )

    eligible_filter = (
        AnalysisJob.status == "queued",
        or_(AnalysisJob.priority > 0, ~paused_user_exists),
    )

    # Round-robin fairness across distinct users with eligible queued jobs:
    # pick the user whose most recent analysis job started longest ago (or never),
    # then claim their highest-priority oldest queued job.
    eligible_user_ids = list(
        db.scalars(select(AnalysisJob.user_id).where(*eligible_filter).distinct()).all()
    )
    if not eligible_user_ids:
        return None

    target_user_id: int | None = None
    if len(eligible_user_ids) > 1:
        last_started_rows = db.execute(
            select(AnalysisJob.user_id, func.max(AnalysisJob.started_at))
            .where(AnalysisJob.user_id.in_(eligible_user_ids))
            .group_by(AnalysisJob.user_id)
        ).all()
        epoch = datetime(1970, 1, 1, tzinfo=UTC)
        last_started_by_uid: dict[int, datetime] = {}
        for uid, ts in last_started_rows:
            if ts is None:
                last_started_by_uid[int(uid)] = epoch
            else:
                last_started_by_uid[int(uid)] = (
                    ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)
                )
        eligible_user_ids.sort(key=lambda uid: (last_started_by_uid.get(int(uid), epoch), int(uid)))
        target_user_id = int(eligible_user_ids[0])

    stmt = select(AnalysisJob).where(*eligible_filter)
    if target_user_id is not None:
        stmt = stmt.where(AnalysisJob.user_id == target_user_id)
    stmt = (
        stmt.order_by(
            AnalysisJob.priority.desc(),
            AnalysisJob.created_at.asc(),
            AnalysisJob.id.asc(),
        )
        .limit(1)
        .with_for_update(skip_locked=True)
    )

    job = db.scalar(stmt)
    if job is None and target_user_id is not None:
        # Fallback if another worker grabbed target_user_id's last job concurrently
        job = db.scalar(
            select(AnalysisJob)
            .where(*eligible_filter)
            .order_by(
                AnalysisJob.priority.desc(),
                AnalysisJob.created_at.asc(),
                AnalysisJob.id.asc(),
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        )
    if job is None:
        return None

    game = db.scalar(
        select(Game).options(selectinload(Game.plies)).where(Game.id == job.game_id)
    )
    if game is None:
        db.delete(job)
        db.commit()
        return None

    now = now_fn()
    job.status = "running"
    job.attempts += 1
    job.locked_at = now
    if job.started_at is None:
        job.started_at = now
    job.error_message = None
    game.analysis_status = "running"

    ordered_plies = sorted(game.plies, key=lambda p: p.ply_number)
    snapshot = GameAnalysisSnapshot(
        game_id=game.id,
        job_id=job.id,
        user_id=job.user_id,
        initial_fen=game.initial_fen,
        player_color=game.player_color,
        time_class=game.time_class,
        time_control=game.time_control,
        target_depth=job.target_depth,
        depth_preset=_normalize_preset(job.depth_preset),
        plies=tuple(
            PlySnapshot(
                ply_number=ply.ply_number,
                side_to_move=ply.side_to_move,
                san=ply.san,
                uci=ply.uci,
                clock_remaining_sec=ply.clock_remaining_sec,
                time_spent_sec=ply.time_spent_sec,
            )
            for ply in ordered_plies
        ),
    )

    db.commit()
    return snapshot


def refresh_job_heartbeat(
    db: Session,
    job_id: int,
    *,
    now_fn: Callable[[], datetime] = utc_now,
) -> bool:
    """Refresh `locked_at` lease timestamp for an actively running job."""
    job = db.get(AnalysisJob, job_id)
    if job is None or job.status != "running":
        return False
    job.locked_at = now_fn()
    db.commit()
    return True


def record_job_failure(
    db: Session,
    *,
    game_id: int,
    job_id: int,
    error_message: str,
    now_fn: Callable[[], datetime] = utc_now,
) -> Literal["requeued", "failed", "deleted"]:
    """Record a bounded retry or terminal failure for an errored running job."""
    job = db.get(AnalysisJob, job_id)
    game = db.scalar(select(Game).where(Game.id == game_id).with_for_update())
    if job is None or game is None:
        db.rollback()
        return "deleted"

    concise = (error_message or "Unexpected analysis error.").strip()[:_MAX_ERROR_MESSAGE_LEN]
    outcome = _apply_failure_transition(
        db,
        job,
        game,
        requeued_error=concise,
        failed_error=concise,
        now_fn=now_fn,
    )
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        if db.get(Game, game_id) is None or db.get(AnalysisJob, job_id) is None:
            return "deleted"
        raise
    return outcome
