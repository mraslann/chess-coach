"""Background Chess.com sync orchestrator with closed-month skip, checkpointing & single-flight."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ingestion.base import ArchiveInfo, PlatformAdapter
from app.ingestion.pgn_parser import parse_chesscom_game
from app.models import ArchiveSyncState, Game, GamePly, LinkedAccount, SyncRun, utc_now

logger = logging.getLogger(__name__)

ACTIVE_SYNC_STATUSES = ("queued", "running")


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
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self._session_factory = session_factory
        self._adapter_factory = adapter_factory
        self._now_fn = now_fn
        self._active_tasks: dict[int, asyncio.Task[None]] = {}

    def has_active_task(self, linked_account_id: int) -> bool:
        task = self._active_tasks.get(linked_account_id)
        return task is not None and not task.done()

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
        db.commit()
        db.refresh(sync_run)

        task = asyncio.create_task(
            self._run_background(sync_run.id, linked_account_id),
            name=f"sync-account-{linked_account_id}-run-{sync_run.id}",
        )
        self._active_tasks[linked_account_id] = task
        task.add_done_callback(lambda _t, acc_id=linked_account_id: self._cleanup_task(acc_id, _t))
        return sync_run, False

    def _cleanup_task(self, linked_account_id: int, task: asyncio.Task[None]) -> None:
        if self._active_tasks.get(linked_account_id) is task:
            self._active_tasks.pop(linked_account_id, None)

    async def wait_for_account(self, linked_account_id: int) -> None:
        """Await any active background task for `linked_account_id` (useful in tests/shutdown)."""
        task = self._active_tasks.get(linked_account_id)
        if task is not None:
            await task

    async def cancel_all(self) -> None:
        """Cancel and await any active tasks during application shutdown."""
        tasks = list(self._active_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_background(self, sync_run_id: int, linked_account_id: int) -> None:
        try:
            await self.execute_sync_run(sync_run_id)
        except asyncio.CancelledError:
            logger.info("Sync run %s for account %s cancelled.", sync_run_id, linked_account_id)
            raise
        except Exception:
            logger.exception("Unhandled error in sync run %s", sync_run_id)

    def _ingest_archive_games(
        self,
        db: Session,
        *,
        account: LinkedAccount,
        sync_run: SyncRun,
        archive_url: str,
        raw_games: list[dict[str, Any]],
        checked_at: datetime,
    ) -> int:
        """Parse, deduplicate, and persist games for a single archive.

        Returns the count of unique standard games present in the archive.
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

        for raw_game in raw_games:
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
            if outcome.status == "skipped_variant":
                sync_run.games_skipped_variant += 1
                continue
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
                ply_count=parsed.ply_count,
                pgn=parsed.pgn,
                analysis_status="pending",
                created_at=checked_at,
            )
            db.add(game_row)
            db.flush()

            if parsed.plies:
                db.add_all(
                    [
                        GamePly(
                            game_id=game_row.id,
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
                )

            sync_run.games_imported += 1

        return standard_games_in_archive

    async def execute_sync_run(self, sync_run_id: int) -> SyncRun:
        """Execute a queued SyncRun end-to-end with per-archive commit checkpoints."""
        with self._session_factory() as db:
            sync_run = db.get(SyncRun, sync_run_id)
            if sync_run is None:
                raise ValueError(f"SyncRun {sync_run_id} not found.")

            account = db.get(LinkedAccount, sync_run.linked_account_id)
            if account is None:
                sync_run.status = "failed"
                sync_run.finished_at = self._now_fn()
                sync_run.error_message = "Linked account no longer exists."
                db.commit()
                return sync_run

            sync_run.status = "running"
            db.commit()

            adapter = self._adapter_factory()
            now_at_start = self._now_fn()

            try:
                archives = await adapter.list_archives(account.normalized_username)
                sync_run.archives_total = len(archives)
                db.commit()

                states_by_url: dict[str, ArchiveSyncState] = {
                    state.archive_url: state
                    for state in db.scalars(
                        select(ArchiveSyncState).where(
                            ArchiveSyncState.linked_account_id == account.id
                        )
                    ).all()
                }

                pending_unchanged_commit = False
                for archive in archives:
                    state = states_by_url.get(archive.archive_url)

                    # Routine incremental sync skips already-synced closed historical months
                    if (
                        sync_run.mode == "incremental"
                        and state is not None
                        and state.last_synced_at is not None
                        and is_closed_historical_month(archive, now_at_start)
                    ):
                        sync_run.archives_unchanged += 1
                        pending_unchanged_commit = True
                        continue

                    if pending_unchanged_commit:
                        db.commit()
                        pending_unchanged_commit = False

                    fetch_result = await adapter.fetch_archive(
                        archive.archive_url,
                        etag=state.etag if state is not None else None,
                        last_modified=state.last_modified if state is not None else None,
                    )

                    checked_at = self._now_fn()
                    if state is None:
                        state = ArchiveSyncState(
                            linked_account_id=account.id,
                            archive_url=archive.archive_url,
                            year=archive.year,
                            month=archive.month,
                            games_count=0,
                        )
                        db.add(state)
                        states_by_url[archive.archive_url] = state

                    state.last_checked_at = checked_at
                    if fetch_result.etag is not None:
                        state.etag = fetch_result.etag
                    if fetch_result.last_modified is not None:
                        state.last_modified = fetch_result.last_modified

                    if fetch_result.not_modified:
                        if state.last_synced_at is None:
                            state.last_synced_at = checked_at
                        sync_run.archives_unchanged += 1
                        db.commit()
                        continue

                    standard_games_in_archive = self._ingest_archive_games(
                        db,
                        account=account,
                        sync_run=sync_run,
                        archive_url=archive.archive_url,
                        raw_games=fetch_result.raw_games,
                        checked_at=checked_at,
                    )

                    state.last_synced_at = checked_at
                    state.games_count = standard_games_in_archive
                    sync_run.archives_processed += 1
                    # Checkpoint commit per archive so mid-sync failures keep completed archives
                    db.commit()

                finished_at = self._now_fn()
                sync_run.status = "completed"
                sync_run.finished_at = finished_at
                account.last_synced_at = finished_at
                account.updated_at = finished_at
                db.commit()
                db.refresh(sync_run)
                return sync_run

            except Exception as exc:
                db.rollback()
                sync_run = db.get(SyncRun, sync_run_id)
                account = (
                    db.get(LinkedAccount, sync_run.linked_account_id)
                    if sync_run is not None
                    else None
                )
                if sync_run is not None:
                    finished_at = self._now_fn()
                    is_partial = sync_run.archives_processed > 0
                    sync_run.status = "partial" if is_partial else "failed"
                    sync_run.finished_at = finished_at
                    sync_run.error_message = str(exc)
                    if is_partial and account is not None:
                        account.last_synced_at = finished_at
                        account.updated_at = finished_at
                    db.commit()
                    db.refresh(sync_run)
                    return sync_run
                raise
