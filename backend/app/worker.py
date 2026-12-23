"""Standalone low-impact Stockfish background worker (`python -m app.worker`).

Strictly isolates CPU-bound UCI searches from the FastAPI web process and holds zero
SQLAlchemy sessions open while Stockfish searches or while sleeping between polls.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial
from types import FrameType

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.pipeline import analyze_game_snapshot, commit_game_analysis
from app.analysis.queue import (
    claim_next_analysis_job,
    record_job_failure,
    recover_stale_analysis_jobs,
    refresh_job_heartbeat,
)
from app.analytics.partitioning import ensure_utc
from app.analytics.weekly_digest import build_weekly_digest, render_weekly_digest_email
from app.config import Settings, get_settings
from app.db import get_session_factory
from app.engine.uci_analyzer import EngineAnalysisError, EngineAnalyzer, UCIEngineAnalyzer
from app.models import User, utc_now
from app.notifications.email import EmailSender, build_email_sender

logger = logging.getLogger(__name__)


def _sanitize_worker_error_message(exc: Exception) -> str:
    """Return a safe user-facing error message without leaking internal paths or trace details."""
    if isinstance(exc, EngineAnalysisError):
        lowered = str(exc).lower()
        if "timed out" in lowered or "timeout" in lowered:
            return "Chess engine timed out while analyzing this game. Please retry."
        return "Chess engine failed while analyzing this game. Please retry."
    return "Analysis failed unexpectedly. Please retry."


class _JobAbortedError(RuntimeError):
    """Internal signal raised when a running job/game is deleted mid-analysis."""


class AnalysisWorker:
    """Sequential DB-backed Stockfish worker with lease recovery & heartbeat support."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        analyzer: EngineAnalyzer | None = None,
        email_sender: EmailSender | None = None,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._analyzer = analyzer
        self._email_sender = email_sender
        self._now_fn = now_fn
        self._stop_event = threading.Event()
        self._last_digest_check_monotonic = 0.0

    def _get_analyzer(self) -> EngineAnalyzer:
        if self._analyzer is None:
            self._analyzer = UCIEngineAnalyzer(
                binary_path=self._settings.stockfish_path,
                threads=self._settings.stockfish_threads,
                hash_mb=self._settings.stockfish_hash_mb,
            )
        return self._analyzer

    def request_stop(self) -> None:
        self._stop_event.set()

    def close(self) -> None:
        if self._analyzer is not None:
            self._analyzer.close()

    def _send_heartbeat(self, job_id: int) -> None:
        with self._session_factory() as db:
            alive = refresh_job_heartbeat(db, job_id, now_fn=self._now_fn)
        if not alive:
            raise _JobAbortedError(
                f"Job {job_id} is no longer running (deleted or unlinked mid-analysis)."
            )

    def process_once(self) -> bool:
        """Recover stale leases, claim at most one job, run Stockfish, and commit atomically.

        Returns True if a job was claimed and processed, False if the queue was idle.
        """
        # Phase 1: Short transaction to recover stale leases and claim next job
        with self._session_factory() as db:
            requeued, failed = recover_stale_analysis_jobs(
                db,
                lease_timeout_sec=self._settings.analysis_lease_timeout_sec,
                now_fn=self._now_fn,
            )
            if requeued or failed:
                logger.info(
                    "Recovered stale analysis jobs: requeued=%s failed=%s",
                    requeued,
                    failed,
                )
            snapshot = claim_next_analysis_job(db, now_fn=self._now_fn)

        if snapshot is None:
            return False

        logger.info(
            "Analyzing game_id=%s job_id=%s preset=%s depth=%s plies=%s",
            snapshot.game_id,
            snapshot.job_id,
            snapshot.depth_preset,
            snapshot.target_depth,
            len(snapshot.plies),
        )

        # Phase 2: Run Stockfish & pure scoring strictly outside ANY database session
        try:
            timeout_sec = self._settings.timeout_sec_for_depth(snapshot.target_depth)
            output = analyze_game_snapshot(
                snapshot,
                analyzer=self._get_analyzer(),
                multipv=self._settings.stockfish_multipv,
                timeout_sec=timeout_sec,
                heartbeat_callback=partial(self._send_heartbeat, snapshot.job_id),
            )
        except _JobAbortedError as exc:
            logger.info(
                "Aborted analysis early for game_id=%s job_id=%s: %s",
                snapshot.game_id,
                snapshot.job_id,
                exc,
            )
            return True
        except Exception as exc:
            logger.exception(
                "Analysis failed for game_id=%s job_id=%s: %s",
                snapshot.game_id,
                snapshot.job_id,
                exc,
            )
            with self._session_factory() as db:
                outcome = record_job_failure(
                    db,
                    game_id=snapshot.game_id,
                    job_id=snapshot.job_id,
                    error_message=_sanitize_worker_error_message(exc),
                    now_fn=self._now_fn,
                )
            logger.info(
                "Recorded failure for game_id=%s job_id=%s -> %s",
                snapshot.game_id,
                snapshot.job_id,
                outcome,
            )
            return True

        # Phase 3: Atomic commit transaction with concurrent unlink/deletion verification
        with self._session_factory() as db:
            committed = commit_game_analysis(
                db,
                game_id=snapshot.game_id,
                job_id=snapshot.job_id,
                output=output,
                now_fn=self._now_fn,
            )
        if committed:
            logger.info(
                "Completed analysis for game_id=%s job_id=%s depth=%s",
                snapshot.game_id,
                snapshot.job_id,
                output.summary.analysis_depth,
            )
        return True

    def process_due_weekly_digests(self) -> int:
        """Send opt-in weekly coaching digest emails due today (strictly multiuser + idempotent)."""
        if self._settings.auth_mode != "multiuser":
            return 0

        now = ensure_utc(self._now_fn())
        min_gap = timedelta(days=6, hours=12)
        overdue_gap = timedelta(days=7)

        with self._session_factory() as db:
            candidates = list(
                db.scalars(
                    select(User).where(
                        User.is_active.is_(True),
                        User.weekly_digest_enabled.is_(True),
                        User.email.is_not(None),
                    )
                ).all()
            )

        due_users: list[tuple[int, str, str]] = []
        for u in candidates:
            email_addr = (u.email or "").strip()
            if not email_addr:
                continue
            last_sent = (
                ensure_utc(u.weekly_digest_last_sent_at)
                if u.weekly_digest_last_sent_at
                else None
            )
            if last_sent is not None and (now - last_sent) < min_gap:
                continue
            is_preferred_day = now.weekday() == int(u.weekly_digest_day)
            is_overdue = last_sent is not None and (now - last_sent) >= overdue_gap
            if is_preferred_day or is_overdue:
                due_users.append((u.id, email_addr, u.display_name))

        if not due_users:
            return 0

        sender = self._email_sender or build_email_sender(self._settings)
        sent_count = 0
        for uid, email_addr, display_name in due_users:
            try:
                with self._session_factory() as db:
                    digest = build_weekly_digest(db, user_id=uid, now=now)
                payload = render_weekly_digest_email(
                    digest,
                    to_email=email_addr,
                    display_name=display_name,
                    app_url=self._settings.app_public_url,
                )
                result = asyncio.run(sender.send(payload))
                if result.sent:
                    with self._session_factory() as db:
                        u_row = db.get(User, uid)
                        if u_row is not None:
                            u_row.weekly_digest_last_sent_at = now
                            db.commit()
                    sent_count += 1
                    logger.info("Sent weekly coaching digest email to user_id=%s", uid)
                else:
                    logger.warning(
                        "Failed to send weekly digest to user_id=%s: %s",
                        uid,
                        result.error,
                    )
            except Exception:
                logger.exception("Unexpected error sending weekly digest for user_id=%s", uid)
        return sent_count

    def run_forever(self) -> None:
        """Poll and process analysis jobs until stopped by SIGINT/SIGTERM."""
        logger.info(
            "Chess Coach analysis worker started (threads=%s hash_mb=%s multipv=%s "
            "standard_depth=%s deep_depth=%s poll_sec=%.2f).",
            self._settings.stockfish_threads,
            self._settings.stockfish_hash_mb,
            self._settings.stockfish_multipv,
            self._settings.stockfish_standard_depth,
            self._settings.stockfish_deep_depth,
            self._settings.analysis_worker_poll_interval_sec,
        )
        try:
            while not self._stop_event.is_set():
                try:
                    did_work = self.process_once()
                except Exception:
                    logger.exception("Unexpected worker loop error; backing off before retry.")
                    did_work = False

                if not did_work:
                    now_mono = time.monotonic()
                    if (
                        now_mono - self._last_digest_check_monotonic
                        >= self._settings.weekly_digest_check_interval_sec
                    ):
                        self._last_digest_check_monotonic = now_mono
                        try:
                            self.process_due_weekly_digests()
                        except Exception:
                            logger.exception("Weekly digest scheduler check failed.")
                    self._stop_event.wait(self._settings.analysis_worker_poll_interval_sec)
        finally:
            self.close()
            logger.info("Chess Coach analysis worker stopped cleanly.")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    settings = get_settings()
    worker = AnalysisWorker(
        session_factory=get_session_factory(),
        settings=settings,
    )

    def _handle_signal(signum: int, _frame: FrameType | None) -> None:
        logger.info("Received signal %s; shutting down worker gracefully.", signum)
        worker.request_stop()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    worker.run_forever()


if __name__ == "__main__":
    main()
