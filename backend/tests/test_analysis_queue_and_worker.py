"""Comprehensive tests for analysis queue, worker, lease recovery, unlink safety & auto-enqueue."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import chess
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.pipeline import analyze_game_snapshot, commit_game_analysis
from app.analysis.queue import (
    HIGH_PRIORITY,
    NORMAL_PRIORITY,
    auto_enqueue_imported_games,
    claim_next_analysis_job,
    enqueue_batch_analysis,
    enqueue_game_analysis,
    get_analysis_status,
    get_or_create_analysis_settings,
    recover_stale_analysis_jobs,
    update_analysis_settings,
)
from app.analysis.scoring import win_prob_white_from_eval
from app.api import ensure_default_local_user
from app.config import Settings
from app.engine.uci_analyzer import PositionEvaluation, PvLine, evaluate_terminal_position
from app.ingestion.base import ArchiveFetchResult, ArchiveInfo, PlatformAdapter, PlayerProfile
from app.ingestion.sync_service import SyncManager
from app.models import (
    AnalysisJob,
    Game,
    GameAnalysisSummary,
    GamePly,
    LinkedAccount,
)
from app.worker import AnalysisWorker


class FakeEngineAnalyzer:
    """Fast, deterministic in-memory EngineAnalyzer for queue/worker/pipeline tests."""

    def __init__(
        self,
        *,
        name: str = "FakeStockfish 17.1",
        cp_by_fen: dict[str, int] | None = None,
        fail_on_call: int | None = None,
        on_evaluate: Any = None,
    ) -> None:
        self._name = name
        self._cp_by_fen = cp_by_fen or {}
        self._fail_on_call = fail_on_call
        self._on_evaluate = on_evaluate
        self.calls: list[dict[str, Any]] = []
        self.closed = False

    @property
    def engine_name(self) -> str:
        return self._name

    def evaluate_position(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        timeout_sec: float,
        game: object | None = None,
    ) -> PositionEvaluation:
        self.calls.append(
            {
                "fen": board.fen(),
                "stack_len": len(board.move_stack),
                "depth": depth,
                "multipv": multipv,
                "timeout_sec": timeout_sec,
            }
        )
        if self._fail_on_call is not None and len(self.calls) == self._fail_on_call:
            raise RuntimeError("Simulated Stockfish subprocess crash")
        if self._on_evaluate is not None:
            self._on_evaluate(len(self.calls), board)

        terminal = evaluate_terminal_position(board)
        if terminal is not None:
            return terminal

        legal = list(board.legal_moves)
        base_cp = self._cp_by_fen.get(board.fen(), 25 + depth)
        pvs: list[PvLine] = []
        for idx, move in enumerate(legal[: max(1, multipv)], start=1):
            cp = base_cp - (idx - 1) * 30 if board.turn == chess.WHITE else base_cp + (idx - 1) * 30
            san = board.san(move)
            pvs.append(
                PvLine(
                    rank=idx,
                    move_uci=move.uci(),
                    move_san=san,
                    san_line=[san],
                    eval_cp=cp,
                    eval_mate=None,
                    eval_win_prob_white=win_prob_white_from_eval(cp, None),
                )
            )
        return PositionEvaluation(
            eval_cp=pvs[0].eval_cp,
            eval_mate=None,
            eval_win_prob_white=pvs[0].eval_win_prob_white,
            top_pvs=pvs,
            is_terminal=False,
        )

    def close(self) -> None:
        self.closed = True


def _seed_account_and_games(
    db: Session,
    *,
    count: int = 3,
    moves_san: list[str] | None = None,
    initial_fen: str | None = None,
    time_class: str = "blitz",
    time_control: str = "180+2",
) -> tuple[int, LinkedAccount, list[Game]]:
    user = ensure_default_local_user(db)
    account = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="tester",
        display_username="Tester",
    )
    db.add(account)
    db.flush()

    base_time = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
    games: list[Game] = []
    san_list = ["e4", "e5", "Nf3", "Nc6"] if moves_san is None else moves_san

    for idx in range(count):
        board = chess.Board(initial_fen) if initial_fen else chess.Board()
        plies: list[GamePly] = []
        for ply_idx, san in enumerate(san_list, start=1):
            side = "white" if board.turn == chess.WHITE else "black"
            move = board.parse_san(san)
            uci = move.uci()
            board.push(move)
            plies.append(
                GamePly(
                    ply_number=ply_idx,
                    side_to_move=side,
                    san=san,
                    uci=uci,
                    fen=board.fen(),
                    clock_remaining_sec=180.0 - ply_idx * 5.0 if time_class != "daily" else None,
                    time_spent_sec=5.0 if (ply_idx > 2 and time_class != "daily") else None,
                )
            )

        game = Game(
            user_id=user.id,
            linked_account_id=account.id,
            platform="chesscom",
            external_game_id=f"game-{idx + 1}",
            external_url=f"https://www.chess.com/game/live/{idx + 1}",
            played_at=base_time + timedelta(hours=idx),
            time_class=time_class,
            time_control=time_control,
            rated=True,
            rules="chess",
            initial_fen=initial_fen,
            player_color="white",
            white_username="Tester",
            white_rating=1500,
            black_username="Opponent",
            black_rating=1500,
            player_result="win",
            termination="resigned",
            ply_count=len(plies),
            pgn='[Event "Test"]\n\n1. e4 e5 1-0',
            analysis_status="pending",
            plies=plies,
        )
        db.add(game)
        games.append(game)

    db.commit()
    for g in games:
        db.refresh(g)
    return user.id, account, games


def test_auto_enqueue_newest_first_cap_and_zero_cap(
    db_session: Session, valid_settings: Settings
) -> None:
    user_id, _, games = _seed_account_and_games(db_session, count=25)
    all_ids = [g.id for g in games]

    # Cap = 20 -> only newest 20 enqueued, oldest 5 stay pending
    settings_20 = valid_settings.model_copy(update={"auto_analyze_initial_limit": 20})
    enqueued = auto_enqueue_imported_games(db_session, user_id, all_ids, settings=settings_20)
    assert enqueued == 20

    status = get_analysis_status(db_session, user_id, settings=settings_20)
    assert status.total_games == 25
    assert status.queued_games == 20
    assert status.pending_games == 5

    # Verify oldest 5 are still pending and newest 20 are queued
    refreshed = list(
        db_session.scalars(
            select(Game).where(Game.user_id == user_id).order_by(Game.played_at.asc())
        )
    )
    assert all(g.analysis_status == "pending" for g in refreshed[:5])
    assert all(g.analysis_status == "queued" for g in refreshed[5:])

    # Cap = 0 disables auto-enqueue
    settings_0 = valid_settings.model_copy(update={"auto_analyze_initial_limit": 0})
    remaining_ids = [g.id for g in refreshed[:5]]
    assert auto_enqueue_imported_games(db_session, user_id, remaining_ids, settings=settings_0) == 0


def test_priority_preemption_pause_resume_and_single_flight_unique_index(
    db_session: Session, valid_settings: Settings
) -> None:
    user_id, _, games = _seed_account_and_games(db_session, count=3)
    g1, g2, g3 = games

    # Enqueue g1 & g2 at normal priority
    auto_enqueue_imported_games(db_session, user_id, [g1.id, g2.id], settings=valid_settings)

    # DB partial unique index forbids duplicate active jobs for same game
    dup_job = AnalysisJob(
        user_id=user_id,
        game_id=g1.id,
        priority=0,
        depth_preset="standard",
        target_depth=14,
        status="queued",
    )
    db_session.add(dup_job)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Promote g1 (already queued at normal priority) to high priority + deep preset
    resp = enqueue_game_analysis(
        db_session, user_id, g1.id, settings=valid_settings, depth_preset="deep"
    )
    assert resp.action == "promoted"
    assert resp.priority == HIGH_PRIORITY
    assert resp.depth_preset == "deep"
    assert resp.target_depth == valid_settings.stockfish_deep_depth

    # Pause background analysis -> worker MUST still claim high-priority g1, then skip normal g2!
    update_analysis_settings(db_session, user_id, background_paused=True)
    snap1 = claim_next_analysis_job(db_session)
    assert snap1 is not None
    assert snap1.game_id == g1.id
    assert snap1.target_depth == valid_settings.stockfish_deep_depth

    # Next claim while paused returns None (g2 is normal priority)
    assert claim_next_analysis_job(db_session) is None

    # Explicit on-demand Analyze on g3 while paused STILL gets claimed!
    resp_g3 = enqueue_game_analysis(db_session, user_id, g3.id, settings=valid_settings)
    assert resp_g3.action == "enqueued"
    assert resp_g3.priority == HIGH_PRIORITY
    snap3 = claim_next_analysis_job(db_session)
    assert snap3 is not None
    assert snap3.game_id == g3.id

    # Resume background analysis -> now normal priority g2 is claimed
    update_analysis_settings(db_session, user_id, background_paused=False)
    snap2 = claim_next_analysis_job(db_session)
    assert snap2 is not None
    assert snap2.game_id == g2.id


def test_stale_lease_recovery_retries_and_exhaustion(
    db_session: Session, valid_settings: Settings
) -> None:
    user_id, _, games = _seed_account_and_games(db_session, count=1)
    game = games[0]
    t0 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)

    enqueue_game_analysis(db_session, user_id, game.id, settings=valid_settings, now_fn=lambda: t0)
    snap = claim_next_analysis_job(db_session, now_fn=lambda: t0)
    assert snap is not None

    # Before lease timeout -> nothing recovered
    t_fresh = t0 + timedelta(seconds=60)
    recovered_fresh = recover_stale_analysis_jobs(
        db_session, lease_timeout_sec=180, now_fn=lambda: t_fresh
    )
    assert recovered_fresh == (0, 0)

    # After lease timeout (attempt 1 < max 3) -> BOTH job and game reset to queued
    t_stale = t0 + timedelta(seconds=181)
    recovered_stale = recover_stale_analysis_jobs(
        db_session, lease_timeout_sec=180, now_fn=lambda: t_stale
    )
    assert recovered_stale == (1, 0)
    db_session.expire_all()
    job = db_session.get(AnalysisJob, snap.job_id)
    g = db_session.get(Game, game.id)
    assert job is not None and job.status == "queued" and job.locked_at is None
    assert g is not None and g.analysis_status == "queued"

    # Exhaust remaining attempts (attempt 2 & attempt 3)
    for attempt_idx in (2, 3):
        t_claim = t_stale + timedelta(minutes=attempt_idx * 10)
        claimed = claim_next_analysis_job(db_session, now_fn=lambda dt=t_claim: dt)
        assert claimed is not None
        t_expire = t_claim + timedelta(seconds=200)
        requeued, failed = recover_stale_analysis_jobs(
            db_session, lease_timeout_sec=180, now_fn=lambda dt=t_expire: dt
        )
        if attempt_idx < 3:
            assert (requeued, failed) == (1, 0)
        else:
            assert (requeued, failed) == (0, 1)

    db_session.expire_all()
    job = db_session.get(AnalysisJob, snap.job_id)
    g = db_session.get(Game, game.id)
    assert job is not None and job.status == "failed" and job.finished_at is not None
    assert g is not None and g.analysis_status == "failed"


def test_worker_end_to_end_zero_move_deep_upgrade_and_idempotent_force_reanalysis(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        user_id, _, games = _seed_account_and_games(db, count=1)
        normal_game_id = games[0].id
        # Also create a 0-move game
        zero_game = Game(
            user_id=user_id,
            linked_account_id=games[0].linked_account_id,
            platform="chesscom",
            external_game_id="zero-move",
            external_url="https://www.chess.com/game/live/zero",
            played_at=datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC),
            time_class="blitz",
            time_control="180",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="Tester",
            black_username="Opponent",
            player_result="draw",
            termination="abandoned",
            ply_count=0,
            pgn='[Event "Abandoned"]\n\n*',
            analysis_status="pending",
            plies=[],
        )
        db.add(zero_game)
        db.commit()
        zero_game_id = zero_game.id

        enqueue_game_analysis(
            db, user_id, normal_game_id, settings=valid_settings, depth_preset="standard"
        )
        enqueue_game_analysis(
            db, user_id, zero_game_id, settings=valid_settings, depth_preset="standard"
        )

    analyzer = FakeEngineAnalyzer()
    worker = AnalysisWorker(
        session_factory=session_factory,
        settings=valid_settings,
        analyzer=analyzer,
    )
    assert worker.process_once() is True
    assert worker.process_once() is True
    assert worker.process_once() is False

    # Verify zero-move game used 0 engine searches for its job & has analysis_depth == 0
    # Normal 4-ply game evaluated B_0..B_4 -> exactly 5 engine calls, final B_4 used multipv=1!
    assert len(analyzer.calls) == 5
    assert analyzer.calls[0]["multipv"] == valid_settings.stockfish_multipv
    assert analyzer.calls[-1]["multipv"] == 1

    with session_factory() as db:
        g_norm = db.get(Game, normal_game_id)
        g_zero = db.get(Game, zero_game_id)
        assert g_norm is not None and g_norm.analysis_status == "analyzed"
        assert g_norm.analysis_summary is not None
        assert g_norm.analysis_summary.analysis_depth == valid_settings.stockfish_standard_depth
        assert g_zero is not None and g_zero.analysis_status == "analyzed"
        assert g_zero.analysis_summary is not None
        assert g_zero.analysis_summary.analysis_depth == 0
        assert g_zero.analysis_summary.initial_eval_cp is None

        # Idempotent no-op when requesting Standard again without force
        noop = enqueue_game_analysis(
            db, user_id, normal_game_id, settings=valid_settings, depth_preset="standard"
        )
        assert noop.action == "already_analyzed"

        # Standard -> Deep upgrade preserves existing summary until atomic replacement!
        upgrade = enqueue_game_analysis(
            db, user_id, normal_game_id, settings=valid_settings, depth_preset="deep"
        )
        assert upgrade.action == "enqueued"
        assert upgrade.target_depth == valid_settings.stockfish_deep_depth

        db.refresh(g_norm)
        assert g_norm.analysis_status == "queued"
        assert g_norm.analysis_summary is not None
        assert g_norm.analysis_summary.analysis_depth == valid_settings.stockfish_standard_depth

    assert worker.process_once() is True

    with session_factory() as db:
        summaries = list(
            db.scalars(
                select(GameAnalysisSummary).where(GameAnalysisSummary.game_id == normal_game_id)
            )
        )
        assert len(summaries) == 1  # Zero duplicates!
        assert summaries[0].analysis_depth == valid_settings.stockfish_deep_depth


def test_concurrent_account_unlink_mid_analysis_aborts_cleanly(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        user_id, account, games = _seed_account_and_games(db, count=1)
        account_id = account.id
        game_id = games[0].id
        enqueue_game_analysis(db, user_id, game_id, settings=valid_settings)

    def delete_account_mid_search(call_idx: int, _board: chess.Board) -> None:
        if call_idx == 2:
            with session_factory() as del_db:
                acc = del_db.get(LinkedAccount, account_id)
                if acc is not None:
                    del_db.delete(acc)
                    del_db.commit()

    analyzer = FakeEngineAnalyzer(on_evaluate=delete_account_mid_search)
    worker = AnalysisWorker(
        session_factory=session_factory,
        settings=valid_settings,
        analyzer=analyzer,
    )
    # Must complete without raising any exception or leaving orphan rows!
    assert worker.process_once() is True

    with session_factory() as db:
        assert db.get(Game, game_id) is None
        assert list(db.scalars(select(AnalysisJob))) == []
        assert list(db.scalars(select(GameAnalysisSummary))) == []


def test_worker_engine_crash_triggers_bounded_retry_then_succeeds(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        user_id, _, games = _seed_account_and_games(db, count=1)
        game_id = games[0].id
        enqueue_game_analysis(db, user_id, game_id, settings=valid_settings)

    # First run crashes on call 2 -> job re-queued (attempt 1 of 3)
    crashing_analyzer = FakeEngineAnalyzer(fail_on_call=2)
    worker = AnalysisWorker(
        session_factory=session_factory,
        settings=valid_settings,
        analyzer=crashing_analyzer,
    )
    assert worker.process_once() is True
    with session_factory() as db:
        g = db.get(Game, game_id)
        assert g is not None and g.analysis_status == "queued"

    # Second run succeeds cleanly
    worker._analyzer = FakeEngineAnalyzer()
    assert worker.process_once() is True
    with session_factory() as db:
        g = db.get(Game, game_id)
        assert g is not None and g.analysis_status == "analyzed"


def test_batch_enqueue_skips_analyzed_and_active_jobs(
    db_session: Session, valid_settings: Settings
) -> None:
    user_id, _, games = _seed_account_and_games(db_session, count=5)
    games[4].analysis_status = "analyzed"
    games[3].analysis_status = "failed"
    db_session.commit()

    res = enqueue_batch_analysis(db_session, user_id, settings=valid_settings, scope="latest_50")
    assert res.enqueued_count == 4
    assert res.status.queued_games == 4
    assert res.status.analyzed_games == 1
    assert res.status.pending_games == 0
    assert res.status.failed_games == 0

    # Calling batch again enqueues 0 new jobs
    res2 = enqueue_batch_analysis(
        db_session, user_id, settings=valid_settings, scope="all_remaining"
    )
    assert res2.enqueued_count == 0


async def test_sync_completion_and_partial_sync_auto_enqueue_imported_games(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    class PartialSyncAdapter(PlatformAdapter):
        platform = "chesscom"

        def __init__(self, fail_second: bool) -> None:
            self._fail_second = fail_second

        async def __aenter__(self) -> PartialSyncAdapter:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def validate_player(self, username: str) -> PlayerProfile:
            return PlayerProfile(
                platform="chesscom",
                normalized_username=username.lower(),
                display_username=username,
            )

        async def list_archives(self, normalized_username: str) -> list[ArchiveInfo]:
            return [
                ArchiveInfo("https://api.chess.com/pub/player/tester/games/2026/12", 2026, 12),
                ArchiveInfo("https://api.chess.com/pub/player/tester/games/2026/11", 2026, 11),
            ]

        async def fetch_archive(
            self,
            archive_url: str,
            *,
            etag: str | None = None,
            last_modified: str | None = None,
        ) -> ArchiveFetchResult:
            if self._fail_second and archive_url.endswith("/11"):
                raise RuntimeError("Transient upstream 503")
            month_tag = "dec" if archive_url.endswith("/12") else "nov"
            base_ts = 1796100000 if month_tag == "dec" else 1793500000
            raw_games = [
                {
                    "uuid": f"{month_tag}-{i}",
                    "url": f"https://www.chess.com/game/live/{month_tag}-{i}",
                    "end_time": base_ts + i * 60,
                    "time_class": "blitz",
                    "time_control": "180",
                    "rated": True,
                    "rules": "chess",
                    "white": {"username": "tester", "rating": 1500, "result": "win"},
                    "black": {"username": "opp", "rating": 1500, "result": "resigned"},
                    "pgn": '[Event "Live"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0',
                }
                for i in range(4)
            ]
            return ArchiveFetchResult(
                archive_url=archive_url,
                not_modified=False,
                raw_games=raw_games,
            )

    cap_settings = valid_settings.model_copy(update={"auto_analyze_initial_limit": 3})

    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="tester",
            display_username="Tester",
        )
        db.add(account)
        db.commit()
        user_id = user.id
        account_id = account.id

    manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: PartialSyncAdapter(fail_second=True),
        on_games_imported=lambda db, uid, gids: auto_enqueue_imported_games(
            db, uid, gids, settings=cap_settings
        ),
    )

    with session_factory() as db:
        run, _ = manager.start_sync(db, user_id=user_id, linked_account_id=account_id)
    await manager.wait_for_account(account_id)

    # Partial sync imported 4 games from Dec, auto-enqueued top 3 newest!
    with session_factory() as db:
        status = get_analysis_status(db, user_id, settings=cap_settings)
        assert status.total_games == 4
        assert status.queued_games == 3
        assert status.pending_games == 1
        jobs = list(db.scalars(select(AnalysisJob)))
        assert all(j.priority == NORMAL_PRIORITY for j in jobs)
        assert run.id > 0

    # Ensure settings persistence across sessions
    with session_factory() as db:
        prefs = get_or_create_analysis_settings(db, user_id)
        assert prefs.default_depth_preset == "standard"
        assert prefs.background_paused is False

    # Direct pipeline commit test for sanity
    with session_factory() as db:
        snap = claim_next_analysis_job(db)
        assert snap is not None
    out = analyze_game_snapshot(snap, analyzer=FakeEngineAnalyzer(), multipv=3, timeout_sec=5.0)
    with session_factory() as db:
        committed = commit_game_analysis(
            db, game_id=snap.game_id, job_id=snap.job_id, output=out
        )
        assert committed is True


def test_failed_deep_upgrade_preserves_prior_analyzed_status_and_summary(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    """B1: Both engine-failure and stale-lease exhaustion keep Game.analysis_status='analyzed'
    when a valid prior GameAnalysisSummary already exists."""
    low_retry_settings = valid_settings.model_copy(update={"analysis_max_attempts": 1})
    with session_factory() as db:
        user_id, _account, games = _seed_account_and_games(db, count=2)
        g1_id, g2_id = games[0].id, games[1].id

    # Analyze both games at Standard D14 first
    with session_factory() as db:
        enqueue_game_analysis(
            db, user_id, g1_id, settings=low_retry_settings, depth_preset="standard"
        )
        enqueue_game_analysis(
            db, user_id, g2_id, settings=low_retry_settings, depth_preset="standard"
        )

    ok_worker = AnalysisWorker(
        session_factory=session_factory,
        settings=low_retry_settings,
        analyzer=FakeEngineAnalyzer(),
    )
    assert ok_worker.process_once() is True
    assert ok_worker.process_once() is True

    # 1. Enqueue Deep upgrade for g1 and force terminal engine failure
    with session_factory() as db:
        up1 = enqueue_game_analysis(
            db, user_id, g1_id, settings=low_retry_settings, depth_preset="deep"
        )
        assert up1.action == "enqueued"
        assert up1.job_id is not None
        up1_job_id = up1.job_id

    crashing_worker = AnalysisWorker(
        session_factory=session_factory,
        settings=low_retry_settings,
        analyzer=FakeEngineAnalyzer(fail_on_call=1),
    )
    assert crashing_worker.process_once() is True

    with session_factory() as db:
        job1 = db.get(AnalysisJob, up1_job_id)
        game1 = db.get(Game, g1_id)
        summary1 = db.scalar(
            select(GameAnalysisSummary).where(GameAnalysisSummary.game_id == g1_id)
        )
        assert job1 is not None and job1.status == "failed"
        assert job1.finished_at is not None and job1.error_message
        assert game1 is not None and game1.analysis_status == "analyzed"
        assert summary1 is not None
        assert summary1.analysis_depth == low_retry_settings.stockfish_standard_depth

    # 2. Enqueue Deep upgrade for g2, claim it, and exhaust via stale-lease recovery
    base_time = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    with session_factory() as db:
        up2 = enqueue_game_analysis(
            db,
            user_id,
            g2_id,
            settings=low_retry_settings,
            depth_preset="deep",
            now_fn=lambda: base_time,
        )
        assert up2.job_id is not None
        up2_job_id = up2.job_id
        snap2 = claim_next_analysis_job(db, now_fn=lambda: base_time)
        assert snap2 is not None and snap2.job_id == up2_job_id

    with session_factory() as db:
        requeued, failed = recover_stale_analysis_jobs(
            db,
            lease_timeout_sec=180,
            now_fn=lambda: base_time + timedelta(seconds=200),
        )
        assert (requeued, failed) == (0, 1)

    with session_factory() as db:
        job2 = db.get(AnalysisJob, up2_job_id)
        game2 = db.get(Game, g2_id)
        summary2 = db.scalar(
            select(GameAnalysisSummary).where(GameAnalysisSummary.game_id == g2_id)
        )
        assert job2 is not None and job2.status == "failed"
        assert game2 is not None and game2.analysis_status == "analyzed"
        assert summary2 is not None
        assert summary2.analysis_depth == low_retry_settings.stockfish_standard_depth


def test_commit_and_failure_abort_cleanly_on_concurrent_deletion_commit_errors(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    """B2: IntegrityError / StaleDataError during commit after concurrent unlink aborts cleanly."""
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm.exc import StaleDataError

    from app.analysis.queue import record_job_failure

    with session_factory() as db:
        user_id, _account, games = _seed_account_and_games(db, count=2)
        g1_id, g2_id = games[0].id, games[1].id
        enqueue_game_analysis(db, user_id, g1_id, settings=valid_settings)
        enqueue_game_analysis(db, user_id, g2_id, settings=valid_settings)
        snap1 = claim_next_analysis_job(db)
        snap2 = claim_next_analysis_job(db)
        assert snap1 is not None and snap2 is not None

    out1 = analyze_game_snapshot(snap1, analyzer=FakeEngineAnalyzer(), multipv=3, timeout_sec=5.0)

    # Simulate concurrent unlink deleting g1 right as db.commit() fires IntegrityError
    with session_factory() as db:
        real_commit = db.commit

        def failing_commit() -> None:
            with session_factory() as other_db:
                g = other_db.get(Game, g1_id)
                if g is not None:
                    other_db.delete(g)
                    other_db.commit()
            raise IntegrityError("DELETE cascade race", {}, Exception("fk violation"))

        db.commit = failing_commit  # type: ignore[method-assign]
        try:
            committed = commit_game_analysis(
                db, game_id=snap1.game_id, job_id=snap1.job_id, output=out1
            )
            assert committed is False
        finally:
            db.commit = real_commit  # type: ignore[method-assign]

    # Simulate concurrent unlink deleting g2 when record_job_failure commits (StaleDataError)
    with session_factory() as db:
        real_commit = db.commit

        def stale_commit() -> None:
            with session_factory() as other_db:
                g = other_db.get(Game, g2_id)
                if g is not None:
                    other_db.delete(g)
                    other_db.commit()
            raise StaleDataError("Row already deleted concurrently")

        db.commit = stale_commit  # type: ignore[method-assign]
        try:
            outcome = record_job_failure(
                db,
                game_id=snap2.game_id,
                job_id=snap2.job_id,
                error_message="engine crash",
            )
            assert outcome == "deleted"
        finally:
            db.commit = real_commit  # type: ignore[method-assign]


def test_worker_aborts_remaining_plies_early_when_heartbeat_detects_deletion(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    """Worker aborts immediately when heartbeat returns False on a long unlinked game."""
    long_moves = [
        "e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7",
        "Re1", "b5", "Bb3", "d6", "c3", "O-O", "h3", "Na5", "Bc2", "c5",
        "d4", "Qc7", "Nbd2", "cxd4", "cxd4", "Nc6", "Nb3", "a5",
    ]
    with session_factory() as db:
        user_id, account, games = _seed_account_and_games(db, count=1, moves_san=long_moves)
        enqueue_game_analysis(db, user_id, games[0].id, settings=valid_settings)
        account_id = account.id

    def delete_after_few_plies(call_num: int, _board: chess.Board) -> None:
        if call_num == 5:
            with session_factory() as other_db:
                acc = other_db.get(LinkedAccount, account_id)
                if acc is not None:
                    other_db.delete(acc)
                    other_db.commit()

    analyzer = FakeEngineAnalyzer(on_evaluate=delete_after_few_plies)
    worker = AnalysisWorker(
        session_factory=session_factory,
        settings=valid_settings,
        analyzer=analyzer,
    )
    assert worker.process_once() is True
    # 28 plies + B_0 = 29 evals if uninterrupted; heartbeat fires at ply 15 and aborts early!
    assert len(analyzer.calls) < 20
