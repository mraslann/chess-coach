"""Background Chess.com sync orchestrator with closed-month skip, checkpointing & single-flight."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.ingestion.base import ArchiveInfo, PlatformAdapter
from app.ingestion.lichess import LichessAdapter
from app.ingestion.lichess_parser import parse_lichess_game
from app.ingestion.pgn_parser import parse_chesscom_game
from app.models import ArchiveSyncState, Game, GamePly, LinkedAccount, SyncRun, User, utc_now

logger = logging.getLogger(__name__)

ACTIVE_SYNC_STATUSES = ("queued", "running")


@dataclass(frozen=True)
class _AccountSnapshot:
    id: int
    user_id: int
    platform: str
    normalized_username: str
    is_member_capped: bool = False


@dataclass(frozen=True)
class ArchiveStateSnapshot:
    etag: str | None
    last_modified: str | None
    last_synced_at: datetime | None


def _extract_external_game_id(raw_game: dict[str, Any]) -> str:
    return str(raw_game.get("uuid") or "").strip() or str(raw_game.get("url") or "").strip()


def previous_utc_year_month(now: datetime) -> tuple[int, int]:
    """Return the (year, month) immediately preceding `now` in UTC."""
    utc_dt = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    if utc_dt.month == 1:
        return (utc_dt.year - 1, 12)
    return (utc_dt.year, utc_dt.month - 1)


def is_closed_historical_month(archive: ArchiveInfo, now: datetime) -> bool:
    """Return True iff archive (year, month) is strictly older than previous UTC month."""
    return (archive.year, archive.month) < previous_utc_year_month(now)


def reconcile_stale_sync_runs(
    db: Session,
    *,
    now_fn: Callable[[], datetime] = utc_now,
) -> int:
    """Transition any stale queued/running runs left after a crash to partial/failed."""
    stale_runs = list(
        db.scalars(select(SyncRun).where(SyncRun.status.in_(ACTIVE_SYNC_STATUSES))).all()
    )
    if not stale_runs:
        return 0

    now = now_fn()
    for run in stale_runs:
        run.status = "partial" if run.archives_processed > 0 else "failed"
        run.finished_at = now
        if not run.error_message:
            run.error_message = (
                "Sync was interrupted by a service restart. Trigger Sync Now to resume."
            )
    db.commit()
    return len(stale_runs)


class SyncManager:
    """In-process single-flight background sync runner backed by relational SyncRun rows."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        adapter_factory: Callable[[], PlatformAdapter],
        lichess_adapter_factory: Callable[[], LichessAdapter] | None = None,
        now_fn: Callable[[], datetime] = utc_now,
        on_games_imported: Callable[[Session, int, list[int]], int] | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._adapter_factory = adapter_factory
        self._lichess_adapter_factory = lichess_adapter_factory
        self._now_fn = now_fn
        self._on_games_imported = on_games_imported
        self._settings = settings
        self._state_lock = threading.Lock()
        self._active_tasks: dict[int, asyncio.Task[None]] = {}

    def _has_active_task_unlocked(self, linked_account_id: int) -> bool:
        task = self._active_tasks.get(linked_account_id)
        return task is not None and not task.done()

    def has_active_task(self, linked_account_id: int) -> bool:
        with self._state_lock:
            return self._has_active_task_unlocked(linked_account_id)

    def get_active_sync_run(self, db: Session, linked_account_id: int) -> SyncRun | None:
        return db.scalar(
            select(SyncRun)
            .where(
                SyncRun.linked_account_id == linked_account_id,
                SyncRun.status.in_(ACTIVE_SYNC_STATUSES),
            )
            .order_by(SyncRun.id.desc())
        )

    def is_account_syncing(self, db: Session, linked_account_id: int) -> bool:
        if self.has_active_task(linked_account_id):
            return True
        return self.get_active_sync_run(db, linked_account_id) is not None

    def start_sync(
        self,
        db: Session,
        *,
        user_id: int,
        linked_account_id: int,
        mode: str = "incremental",
    ) -> tuple[SyncRun, bool]:
        """Queue and launch a single-flight background sync for a linked account.

        Returns `(sync_run, already_running)`.
        """
        with self._state_lock:
            existing = self.get_active_sync_run(db, linked_account_id)
            if existing is not None:
                return existing, True

            sync_run = SyncRun(
                user_id=user_id,
                linked_account_id=linked_account_id,
                mode=mode,
                status="queued",
                started_at=self._now_fn(),
            )
            db.add(sync_run)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                existing = self.get_active_sync_run(db, linked_account_id)
                if existing is not None:
                    return existing, True
                if db.get(LinkedAccount, linked_account_id) is None:
                    raise LookupError("Linked account not found.") from None
                raise
            db.refresh(sync_run)

            task = asyncio.create_task(
                self._run_background(sync_run.id, linked_account_id),
                name=f"sync-account-{linked_account_id}-run-{sync_run.id}",
            )
            self._active_tasks[linked_account_id] = task
            task.add_done_callback(
                lambda _t, acc_id=linked_account_id: self._cleanup_task(acc_id, _t)
            )
            return sync_run, False

    def delete_account_if_idle(self, db: Session, account: LinkedAccount) -> bool:
        """Atomically verify account is not syncing and delete it under the state lock."""
        with self._state_lock:
            if self._has_active_task_unlocked(account.id) or (
                self.get_active_sync_run(db, account.id) is not None
            ):
                return False
            db.delete(account)
            db.commit()
            return True

    def _cleanup_task(self, linked_account_id: int, task: asyncio.Task[None]) -> None:
        with self._state_lock:
            if self._active_tasks.get(linked_account_id) is task:
                self._active_tasks.pop(linked_account_id, None)

    async def wait_for_account(self, linked_account_id: int) -> None:
        """Await any active background task for `linked_account_id` (useful in tests/shutdown)."""
        with self._state_lock:
            task = self._active_tasks.get(linked_account_id)
        if task is not None:
            await task

    async def cancel_account_sync(self, linked_account_id: int) -> None:
        """Cancel and await any active sync task for a single linked account."""
        with self._state_lock:
            task = self._active_tasks.get(linked_account_id)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def cancel_all(self) -> None:
        """Cancel and await any active tasks during application shutdown."""
        with self._state_lock:
            tasks = list(self._active_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_background(self, sync_run_id: int, linked_account_id: int) -> None:
        current = asyncio.current_task()
        try:
            await self.execute_sync_run(sync_run_id)
        except asyncio.CancelledError:
            logger.info("Sync run %s for account %s cancelled.", sync_run_id, linked_account_id)
            raise
        except Exception:
            logger.exception("Unhandled error in sync run %s", sync_run_id)
        finally:
            if current is not None:
                self._cleanup_task(linked_account_id, current)

    def _load_sync_run(self, sync_run_id: int) -> SyncRun | None:
        with self._session_factory() as db:
            return db.get(SyncRun, sync_run_id)

    def _begin_sync_run(
        self, sync_run_id: int
    ) -> tuple[_AccountSnapshot, str, dict[str, ArchiveStateSnapshot]] | None:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None:
                logger.warning("SyncRun %s no longer exists; aborting.", sync_run_id)
                return None

            account = db.get(LinkedAccount, sync_run.linked_account_id)
            if account is None:
                sync_run.status = "failed"
                sync_run.finished_at = self._now_fn()
                sync_run.error_message = "Linked account no longer exists."
                db.commit()
                return None

            sync_run.status = "running"
            db.commit()

            user_obj = db.get(User, account.user_id)
            is_member_capped = bool(
                self._settings is not None
                and self._settings.auth_mode == "multiuser"
                and (user_obj is None or user_obj.role != "admin")
            )
            account_snapshot = _AccountSnapshot(
                id=account.id,
                user_id=account.user_id,
                platform=account.platform,
                normalized_username=account.normalized_username,
                is_member_capped=is_member_capped,
            )
            states_by_url = {
                state.archive_url: ArchiveStateSnapshot(
                    etag=state.etag,
                    last_modified=state.last_modified,
                    last_synced_at=state.last_synced_at,
                )
                for state in db.scalars(
                    select(ArchiveSyncState).where(ArchiveSyncState.linked_account_id == account.id)
                ).all()
            }
            return account_snapshot, sync_run.mode, states_by_url

    def _record_archives_total(self, sync_run_id: int, total: int) -> None:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None:
                return
            sync_run.archives_total = total
            db.commit()

    def _count_user_games(self, user_id: int) -> int:
        with self._session_factory() as db:
            return int(db.scalar(select(func.count(Game.id)).where(Game.user_id == user_id)) or 0)

    def _latest_game_played_at_ms(self, linked_account_id: int) -> int | None:
        with self._session_factory() as db:
            latest = db.scalar(
                select(func.max(Game.played_at)).where(
                    Game.linked_account_id == linked_account_id
                )
            )
            if latest is None:
                return None
            utc_dt = latest.replace(tzinfo=UTC) if latest.tzinfo is None else latest.astimezone(UTC)
            return int(utc_dt.timestamp() * 1000)

    def _persist_lichess_games(
        self,
        sync_run_id: int,
        account: _AccountSnapshot,
        raw_games: list[dict[str, Any]],
        checked_at: datetime,
    ) -> list[int]:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None or db.get(LinkedAccount, account.id) is None:
                return []

            raw_ids = [
                str(g.get("id") or "").strip()
                for g in raw_games
                if isinstance(g, dict) and str(g.get("id") or "").strip()
            ]
            existing_ids: set[str] = set()
            if raw_ids:
                existing_ids = set(
                    db.scalars(
                        select(Game.external_game_id).where(
                            Game.user_id == account.user_id,
                            Game.platform == "lichess",
                            Game.external_game_id.in_(raw_ids),
                        )
                    ).all()
                )

            remaining_cap: int | None = None
            if account.is_member_capped and self._settings is not None:
                cur_total = int(
                    db.scalar(select(func.count(Game.id)).where(Game.user_id == account.user_id))
                    or 0
                )
                remaining_cap = max(0, self._settings.member_max_sync_games - cur_total)

            seen_in_batch: set[str] = set()
            new_rows: list[Game] = []
            for raw_game in raw_games:
                if remaining_cap is not None and len(new_rows) >= remaining_cap:
                    break
                if not isinstance(raw_game, dict):
                    sync_run.games_failed += 1
                    continue
                ext_id = str(raw_game.get("id") or "").strip()
                if ext_id and (ext_id in seen_in_batch or ext_id in existing_ids):
                    sync_run.games_skipped_duplicate += 1
                    continue
                outcome = parse_lichess_game(
                    raw_game,
                    normalized_username=account.normalized_username,
                )
                if outcome.status == "skipped_variant":
                    sync_run.games_skipped_variant += 1
                    continue
                if outcome.status == "failed" or outcome.game is None:
                    sync_run.games_failed += 1
                    continue

                parsed = outcome.game
                seen_in_batch.add(parsed.external_game_id)
                existing_ids.add(parsed.external_game_id)
                game_row = Game(
                    user_id=account.user_id,
                    linked_account_id=account.id,
                    platform=parsed.platform,
                    external_game_id=parsed.external_game_id,
                    external_url=parsed.external_url,
                    started_at=parsed.started_at,
                    played_at=parsed.played_at,
                    time_class=parsed.time_class,
                    time_control=parsed.time_control,
                    rated=parsed.rated,
                    rules=parsed.rules,
                    initial_fen=parsed.initial_fen,
                    player_color=parsed.player_color,
                    white_username=parsed.white_username,
                    white_rating=parsed.white_rating,
                    black_username=parsed.black_username,
                    black_rating=parsed.black_rating,
                    player_result=parsed.player_result,
                    termination=parsed.termination,
                    eco_code=parsed.eco_code,
                    opening_name=parsed.opening_name,
                    opening_family_key=parsed.opening_family_key,
                    ply_count=parsed.ply_count,
                    pgn=parsed.pgn,
                    analysis_status="pending",
                    created_at=checked_at,
                )
                game_row.plies = [
                    GamePly(
                        ply_number=ply.ply_number,
                        side_to_move=ply.side_to_move,
                        san=ply.san,
                        uci=ply.uci,
                        fen=ply.fen,
                        clock_remaining_sec=ply.clock_remaining_sec,
                        time_spent_sec=ply.time_spent_sec,
                    )
                    for ply in parsed.plies
                ]
                db.add(game_row)
                new_rows.append(game_row)
                sync_run.games_imported += 1

            if new_rows:
                db.flush()
            sync_run.archives_total = 1
            sync_run.archives_processed = 1
            db.commit()
            return [row.id for row in new_rows]

    async def _execute_lichess_sync_run(
        self,
        sync_run_id: int,
        account_snapshot: _AccountSnapshot,
        mode: str,
    ) -> SyncRun | None:
        if self._lichess_adapter_factory is None:
            if self._settings is None:
                return await asyncio.to_thread(
                    self._finalize_sync_run_error,
                    sync_run_id,
                    "Lichess adapter is not configured.",
                    [],
                )
            adapter = LichessAdapter(self._settings)
        else:
            adapter = self._lichess_adapter_factory()

        imported_game_ids: list[int] = []
        try:
            since_ms: int | None = None
            if mode == "incremental":
                latest_ms = await asyncio.to_thread(
                    self._latest_game_played_at_ms, account_snapshot.id
                )
                if latest_ms is not None:
                    since_ms = latest_ms + 1

            max_games: int | None = None
            if account_snapshot.is_member_capped and self._settings is not None:
                cur_games = await asyncio.to_thread(
                    self._count_user_games, account_snapshot.user_id
                )
                remaining = max(0, self._settings.member_max_sync_games - cur_games)
                if remaining <= 0:
                    return await asyncio.to_thread(
                        self._finalize_sync_run_success, sync_run_id, []
                    )
                max_games = remaining

            async with adapter:
                raw_games = await adapter.fetch_games_ndjson(
                    account_snapshot.normalized_username,
                    since_ms=since_ms,
                    max_games=max_games,
                )
            imported_game_ids = await asyncio.to_thread(
                self._persist_lichess_games,
                sync_run_id,
                account_snapshot,
                raw_games,
                self._now_fn(),
            )
            return await asyncio.to_thread(
                self._finalize_sync_run_success, sync_run_id, imported_game_ids
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Lichess sync run %s failed: %s", sync_run_id, exc)
            return await asyncio.to_thread(
                self._finalize_sync_run_error,
                sync_run_id,
                str(exc),
                imported_game_ids,
            )

    def _increment_archives_unchanged(self, sync_run_id: int, delta: int) -> None:
        if delta <= 0:
            return
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None:
                return
            sync_run.archives_unchanged += delta
            db.commit()

    def _record_archive_not_modified(
        self,
        sync_run_id: int,
        linked_account_id: int,
        archive: ArchiveInfo,
        etag: str | None,
        last_modified: str | None,
        checked_at: datetime,
    ) -> ArchiveStateSnapshot:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None or db.get(LinkedAccount, linked_account_id) is None:
                return ArchiveStateSnapshot(
                    etag=etag,
                    last_modified=last_modified,
                    last_synced_at=checked_at,
                )

            state = db.scalar(
                select(ArchiveSyncState).where(
                    ArchiveSyncState.linked_account_id == linked_account_id,
                    ArchiveSyncState.archive_url == archive.archive_url,
                )
            )
            if state is None:
                state = ArchiveSyncState(
                    linked_account_id=linked_account_id,
                    archive_url=archive.archive_url,
                    year=archive.year,
                    month=archive.month,
                    games_count=0,
                )
                db.add(state)

            state.last_checked_at = checked_at
            if etag is not None:
                state.etag = etag
            if last_modified is not None:
                state.last_modified = last_modified
            if state.last_synced_at is None:
                state.last_synced_at = checked_at

            sync_run.archives_unchanged += 1
            db.commit()
            return ArchiveStateSnapshot(
                etag=state.etag,
                last_modified=state.last_modified,
                last_synced_at=state.last_synced_at,
            )

    def _ingest_archive_games(
        self,
        db: Session,
        *,
        account: _AccountSnapshot,
        sync_run: SyncRun,
        archive_url: str,
        raw_games: list[dict[str, Any]],
        checked_at: datetime,
    ) -> tuple[int, list[int]]:
        """Parse, deduplicate, and persist games for a single archive.

        Returns `(unique_standard_games_in_archive, newly_imported_game_ids)`.
        """
        non_empty_ids = [
            ext_id
            for g in raw_games
            if isinstance(g, dict) and (ext_id := _extract_external_game_id(g))
        ]
        existing_ids: set[str] = set()
        if non_empty_ids:
            existing_ids = set(
                db.scalars(
                    select(Game.external_game_id).where(
                        Game.user_id == account.user_id,
                        Game.platform == account.platform,
                        Game.external_game_id.in_(non_empty_ids),
                    )
                ).all()
            )

        seen_in_batch: set[str] = set()
        standard_games_in_archive = 0
        new_game_rows: list[Game] = []
        remaining_game_cap: int | None = None
        if account.is_member_capped and self._settings is not None:
            existing_total = int(
                db.scalar(select(func.count(Game.id)).where(Game.user_id == account.user_id)) or 0
            )
            remaining_game_cap = max(0, self._settings.member_max_sync_games - existing_total)

        for raw_game in raw_games:
            if remaining_game_cap is not None and len(new_game_rows) >= remaining_game_cap:
                break
            if not isinstance(raw_game, dict):
                sync_run.games_failed += 1
                continue

            rules = str(raw_game.get("rules") or "chess").strip().lower()
            if rules != "chess":
                sync_run.games_skipped_variant += 1
                continue

            ext_id = _extract_external_game_id(raw_game)
            if ext_id and (ext_id in seen_in_batch or ext_id in existing_ids):
                if ext_id not in seen_in_batch:
                    seen_in_batch.add(ext_id)
                    standard_games_in_archive += 1
                sync_run.games_skipped_duplicate += 1
                continue

            outcome = parse_chesscom_game(
                raw_game,
                normalized_username=account.normalized_username,
                platform=account.platform,
            )
            if outcome.status == "failed" or outcome.game is None:
                sync_run.games_failed += 1
                logger.warning("Skipped failed game in %s: %s", archive_url, outcome.reason)
                continue

            parsed = outcome.game
            seen_in_batch.add(parsed.external_game_id)
            existing_ids.add(parsed.external_game_id)
            standard_games_in_archive += 1

            game_row = Game(
                user_id=account.user_id,
                linked_account_id=account.id,
                platform=parsed.platform,
                external_game_id=parsed.external_game_id,
                external_url=parsed.external_url,
                started_at=parsed.started_at,
                played_at=parsed.played_at,
                time_class=parsed.time_class,
                time_control=parsed.time_control,
                rated=parsed.rated,
                rules=parsed.rules,
                initial_fen=parsed.initial_fen,
                player_color=parsed.player_color,
                white_username=parsed.white_username,
                white_rating=parsed.white_rating,
                black_username=parsed.black_username,
                black_rating=parsed.black_rating,
                player_result=parsed.player_result,
                termination=parsed.termination,
                eco_code=parsed.eco_code,
                opening_name=parsed.opening_name,
                opening_family_key=parsed.opening_family_key,
                ply_count=parsed.ply_count,
                pgn=parsed.pgn,
                analysis_status="pending",
                created_at=checked_at,
            )
            game_row.plies = [
                GamePly(
                    ply_number=ply.ply_number,
                    side_to_move=ply.side_to_move,
                    san=ply.san,
                    uci=ply.uci,
                    fen=ply.fen,
                    clock_remaining_sec=ply.clock_remaining_sec,
                    time_spent_sec=ply.time_spent_sec,
                )
                for ply in parsed.plies
            ]
            db.add(game_row)
            new_game_rows.append(game_row)
            sync_run.games_imported += 1

        if new_game_rows:
            db.flush()

        return standard_games_in_archive, [row.id for row in new_game_rows]

    def _parse_and_persist_archive(
        self,
        sync_run_id: int,
        account: _AccountSnapshot,
        archive: ArchiveInfo,
        raw_games: list[dict[str, Any]],
        etag: str | None,
        last_modified: str | None,
        checked_at: datetime,
    ) -> tuple[ArchiveStateSnapshot, list[int]]:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None or db.get(LinkedAccount, account.id) is None:
                return (
                    ArchiveStateSnapshot(
                        etag=etag,
                        last_modified=last_modified,
                        last_synced_at=checked_at,
                    ),
                    [],
                )

            state = db.scalar(
                select(ArchiveSyncState).where(
                    ArchiveSyncState.linked_account_id == account.id,
                    ArchiveSyncState.archive_url == archive.archive_url,
                )
            )
            if state is None:
                state = ArchiveSyncState(
                    linked_account_id=account.id,
                    archive_url=archive.archive_url,
                    year=archive.year,
                    month=archive.month,
                    games_count=0,
                )
                db.add(state)

            state.last_checked_at = checked_at
            if etag is not None:
                state.etag = etag
            if last_modified is not None:
                state.last_modified = last_modified

            standard_games_in_archive, newly_imported_ids = self._ingest_archive_games(
                db,
                account=account,
                sync_run=sync_run,
                archive_url=archive.archive_url,
                raw_games=raw_games,
                checked_at=checked_at,
            )

            state.last_synced_at = checked_at
            state.games_count = standard_games_in_archive
            sync_run.archives_processed += 1
            # Checkpoint commit per archive so mid-sync failures keep completed archives
            db.commit()
            return (
                ArchiveStateSnapshot(
                    etag=state.etag,
                    last_modified=state.last_modified,
                    last_synced_at=state.last_synced_at,
                ),
                newly_imported_ids,
            )

    def _run_auto_enqueue_hook(
        self, db: Session, user_id: int, imported_game_ids: list[int]
    ) -> None:
        if self._on_games_imported is None or not imported_game_ids:
            return
        try:
            enqueued = self._on_games_imported(db, user_id, imported_game_ids)
            logger.info(
                "Auto-enqueued %s of %s newly imported game(s) for user %s.",
                enqueued,
                len(imported_game_ids),
                user_id,
            )
        except Exception:
            db.rollback()
            logger.exception(
                "Auto-enqueue hook failed for user %s after sync; games remain pending.",
                user_id,
            )

    def _finalize_sync_run_success(
        self, sync_run_id: int, imported_game_ids: list[int]
    ) -> SyncRun | None:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None:
                return None

            account = db.get(LinkedAccount, sync_run.linked_account_id)
            finished_at = self._now_fn()
            sync_run.status = "completed"
            sync_run.finished_at = finished_at
            if account is not None:
                account.last_synced_at = finished_at
                account.updated_at = finished_at
            db.commit()
            user_id = sync_run.user_id
            self._run_auto_enqueue_hook(db, user_id, imported_game_ids)
            db.refresh(sync_run)
            return sync_run

    def _finalize_sync_run_error(
        self, sync_run_id: int, error_message: str, imported_game_ids: list[int]
    ) -> SyncRun | None:
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None:
                return None

            account = db.get(LinkedAccount, sync_run.linked_account_id)
            finished_at = self._now_fn()
            is_partial = sync_run.archives_processed > 0
            sync_run.status = "partial" if is_partial else "failed"
            sync_run.finished_at = finished_at
            sync_run.error_message = error_message
            if is_partial and account is not None:
                account.last_synced_at = finished_at
                account.updated_at = finished_at
            db.commit()
            user_id = sync_run.user_id
            if is_partial:
                self._run_auto_enqueue_hook(db, user_id, imported_game_ids)
            db.refresh(sync_run)
            return sync_run

    async def execute_sync_run(self, sync_run_id: int) -> SyncRun | None:
        """Execute a queued SyncRun end-to-end without holding DB sessions across awaits."""
        begin_result = await asyncio.to_thread(self._begin_sync_run, sync_run_id)
        if begin_result is None:
            return await asyncio.to_thread(self._load_sync_run, sync_run_id)

        account_snapshot, mode, states_by_url = begin_result
        if account_snapshot.platform == "lichess":
            return await self._execute_lichess_sync_run(sync_run_id, account_snapshot, mode)

        adapter = self._adapter_factory()
        now_at_start = self._now_fn()
        imported_game_ids: list[int] = []

        try:
            async with adapter:
                archives = await adapter.list_archives(account_snapshot.normalized_username)
                if account_snapshot.is_member_capped and self._settings is not None:
                    archives = archives[: self._settings.member_max_sync_archives]
                await asyncio.to_thread(self._record_archives_total, sync_run_id, len(archives))

                pending_unchanged = 0
                for archive in archives:
                    if account_snapshot.is_member_capped and self._settings is not None:
                        cur_games = await asyncio.to_thread(
                            self._count_user_games, account_snapshot.user_id
                        )
                        if cur_games >= self._settings.member_max_sync_games:
                            break
                    state = states_by_url.get(archive.archive_url)

                    # Routine incremental sync skips already-synced closed historical months
                    if (
                        mode == "incremental"
                        and state is not None
                        and state.last_synced_at is not None
                        and is_closed_historical_month(archive, now_at_start)
                    ):
                        pending_unchanged += 1
                        continue

                    if pending_unchanged > 0:
                        await asyncio.to_thread(
                            self._increment_archives_unchanged, sync_run_id, pending_unchanged
                        )
                        pending_unchanged = 0

                    fetch_result = await adapter.fetch_archive(
                        archive.archive_url,
                        etag=state.etag if state is not None else None,
                        last_modified=state.last_modified if state is not None else None,
                    )

                    checked_at = self._now_fn()
                    if fetch_result.not_modified:
                        states_by_url[archive.archive_url] = await asyncio.to_thread(
                            self._record_archive_not_modified,
                            sync_run_id,
                            account_snapshot.id,
                            archive,
                            fetch_result.etag,
                            fetch_result.last_modified,
                            checked_at,
                        )
                        continue

                    state_snapshot, archive_new_ids = await asyncio.to_thread(
                        self._parse_and_persist_archive,
                        sync_run_id,
                        account_snapshot,
                        archive,
                        fetch_result.raw_games,
                        fetch_result.etag,
                        fetch_result.last_modified,
                        checked_at,
                    )
                    states_by_url[archive.archive_url] = state_snapshot
                    imported_game_ids.extend(archive_new_ids)

                if pending_unchanged > 0:
                    await asyncio.to_thread(
                        self._increment_archives_unchanged, sync_run_id, pending_unchanged
                    )

            return await asyncio.to_thread(
                self._finalize_sync_run_success, sync_run_id, imported_game_ids
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return await asyncio.to_thread(
                self._finalize_sync_run_error, sync_run_id, str(exc), imported_game_ids
            )
