"""Tests for Spec 004 on-demand local Stockfish interactive position evaluation."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engine.interactive_evaluator import (
    InteractiveEngineUnavailableError,
    InteractivePositionEvaluator,
    PositionValidationError,
    build_validated_board,
    detect_terminal_reason,
)
from app.engine.uci_analyzer import (
    EngineAnalysisError,
    PositionEvaluation,
    PvLine,
    UCIEngineAnalyzer,
)
from app.main import create_app


class StubAnalyzer:
    """Deterministic stub EngineAnalyzer for unit/API/concurrency tests."""

    def __init__(
        self,
        *,
        name: str = "StubStockfish",
        fail_once: bool = False,
        delay_sec: float = 0.0,
        achieved_depth: int | None = None,
    ) -> None:
        self._name = name
        self._fail_once = fail_once
        self._delay_sec = delay_sec
        self._achieved_depth = achieved_depth
        self.calls: list[dict[str, Any]] = []
        self.active_count = 0
        self.max_concurrent = 0
        self.closed = False

    @property
    def engine_name(self) -> str:
        return self._name

    @property
    def cached_engine_name(self) -> str:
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
        self.active_count += 1
        self.max_concurrent = max(self.max_concurrent, self.active_count)
        try:
            if self._delay_sec > 0:
                time.sleep(self._delay_sec)
            self.calls.append(
                {
                    "fen": board.fen(),
                    "move_stack_len": len(board.move_stack),
                    "depth": depth,
                    "multipv": multipv,
                    "timeout_sec": timeout_sec,
                    "game": game,
                }
            )
            if self._fail_once:
                self._fail_once = False
                raise EngineAnalysisError("Simulated engine timeout")

            legal_moves = list(board.legal_moves)
            pvs: list[PvLine] = []
            for rank, move in enumerate(legal_moves[:multipv], start=1):
                san = board.san(move)
                pvs.append(
                    PvLine(
                        rank=rank,
                        move_uci=move.uci(),
                        move_san=san,
                        san_line=[san],
                        eval_cp=42 - (rank - 1) * 15,
                        eval_mate=None,
                        eval_win_prob_white=53.8,
                    )
                )
            return PositionEvaluation(
                eval_cp=42,
                eval_mate=None,
                eval_win_prob_white=53.8,
                top_pvs=pvs,
                is_terminal=False,
                depth=self._achieved_depth if self._achieved_depth is not None else depth,
            )
        finally:
            self.active_count -= 1

    def close(self) -> None:
        self.closed = True


# ---------------------------------------------------------------------------
# Board & Input Validation Tests (FR-006)
# ---------------------------------------------------------------------------


def test_build_validated_board_preserves_move_stack_and_rejects_invalid() -> None:
    board = build_validated_board(None, ["e2e4", "e7e5", "g1f3"])
    assert len(board.move_stack) == 3
    assert board.turn == chess.BLACK

    # Invalid FEN syntax
    with pytest.raises(PositionValidationError, match="Invalid starting FEN"):
        build_validated_board("not-a-valid-fen", [])

    # Illegal board state (missing Black king)
    with pytest.raises(PositionValidationError, match="not a valid chess position"):
        build_validated_board("8/8/8/8/8/8/8/4K3 w - - 0 1", [])

    # Illegal UCI move in sequence
    with pytest.raises(PositionValidationError, match="Illegal move"):
        build_validated_board(None, ["e2e4", "e2e5"])

    # Invalid UCI syntax
    with pytest.raises(PositionValidationError, match="Invalid UCI move syntax"):
        build_validated_board(None, ["zzzz"])

    # Moves after automatic terminal position (Fool's mate)
    with pytest.raises(PositionValidationError, match="automatic terminal position"):
        build_validated_board(None, ["f2f3", "e7e5", "g2g4", "d8h4", "e2e4"])


# ---------------------------------------------------------------------------
# All 5 Automatic Terminal States Without Invoking UCI Search (FR-006)
# ---------------------------------------------------------------------------


def test_all_five_terminal_states_return_deterministic_without_uci(
    valid_settings: Settings,
    session_factory: Any,
    healthy_engine_probe: Any,
) -> None:
    stub = StubAnalyzer()
    evaluator = InteractivePositionEvaluator(settings=valid_settings, analyzer=stub)
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=evaluator,
    )

    with TestClient(app) as client:
        # 1a. Delivered checkmate — Black mated White (Fool's mate)
        r = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["f2f3", "e7e5", "g2g4", "d8h4"]},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "checkmate"
        assert body["eval_cp"] is None
        assert body["eval_mate"] == 0
        assert body["eval_win_prob_white"] == 0.0
        assert body["depth"] == 0
        assert body["top_pvs"] == []

        # 1b. Delivered checkmate — White mated Black (Scholar's mate)
        r = client.post(
            "/api/analysis/evaluate-position",
            json={
                "moves_uci": ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"],
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "checkmate"
        assert body["eval_cp"] is None
        assert body["eval_mate"] == 0
        assert body["eval_win_prob_white"] == 100.0
        assert body["depth"] == 0
        assert body["top_pvs"] == []

        # 2. Stalemate
        r = client.post(
            "/api/analysis/evaluate-position",
            json={"root_fen": "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "stalemate"
        assert body["eval_cp"] == 0
        assert body["eval_mate"] is None
        assert body["eval_win_prob_white"] == 50.0
        assert body["depth"] == 0
        assert body["top_pvs"] == []

        # 3. Insufficient material (K vs K)
        r = client.post(
            "/api/analysis/evaluate-position",
            json={"root_fen": "4k3/8/8/8/8/8/8/4K3 w - - 0 1"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "insufficient_material"
        assert body["eval_cp"] == 0
        assert body["eval_mate"] is None
        assert body["eval_win_prob_white"] == 50.0
        assert body["depth"] == 0
        assert body["top_pvs"] == []

        # 4. Fivefold repetition via move history
        rep_cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
        r = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": rep_cycle * 4},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "fivefold_repetition"
        assert body["eval_cp"] == 0
        assert body["eval_mate"] is None
        assert body["eval_win_prob_white"] == 50.0
        assert body["depth"] == 0
        assert body["top_pvs"] == []

        # 5. 75-move rule (halfmove clock >= 150)
        r = client.post(
            "/api/analysis/evaluate-position",
            json={"root_fen": "4k3/8/8/8/8/8/R7/4K3 w - - 150 90"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "seventyfive_moves"
        assert body["eval_cp"] == 0
        assert body["eval_mate"] is None
        assert body["eval_win_prob_white"] == 50.0
        assert body["depth"] == 0
        assert body["top_pvs"] == []

    # UCI engine was NEVER invoked for any of the 5 automatic terminal states.
    assert stub.calls == []
    assert stub.closed is True


# ---------------------------------------------------------------------------
# API Validation Bounds, 503 Recovery & Serialized Concurrency Tests
# ---------------------------------------------------------------------------


def test_evaluate_position_validation_bounds_and_503_recovery(
    valid_settings: Settings,
    session_factory: Any,
    healthy_engine_probe: Any,
) -> None:
    stub = StubAnalyzer(fail_once=True)
    evaluator = InteractivePositionEvaluator(settings=valid_settings, analyzer=stub)
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=evaluator,
    )

    with TestClient(app) as client:
        # Depth below minimum (7 < 8) -> 422
        assert (
            client.post("/api/analysis/evaluate-position", json={"depth": 7}).status_code == 422
        )
        # Depth above maximum (21 > 20) -> 422
        assert (
            client.post("/api/analysis/evaluate-position", json={"depth": 21}).status_code == 422
        )
        # MultiPV out of range -> 422
        assert (
            client.post("/api/analysis/evaluate-position", json={"multipv": 0}).status_code == 422
        )
        assert (
            client.post("/api/analysis/evaluate-position", json={"multipv": 6}).status_code == 422
        )
        # > 600 moves -> 422
        assert (
            client.post(
                "/api/analysis/evaluate-position",
                json={"moves_uci": ["e2e4"] * 601},
            ).status_code
            == 422
        )
        # Illegal move -> 422
        r_illegal = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["e2e5"]},
        )
        assert r_illegal.status_code == 422
        assert "Illegal move" in r_illegal.json()["detail"]

        # First real search fails -> 503
        r_err = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["e2e4"], "depth": 12, "multipv": 3},
        )
        assert r_err.status_code == 503

        # Next request recovers cleanly -> 200
        r_ok = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["e2e4"], "depth": 12, "multipv": 3},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["side_to_move"] == "black"
        assert body["depth"] == 12
        assert len(body["top_pvs"]) == 3


def test_interactive_evaluator_serializes_concurrent_calls_and_skips_disconnected(
    valid_settings: Settings,
) -> None:
    stub = StubAnalyzer(delay_sec=0.04)
    evaluator = InteractivePositionEvaluator(settings=valid_settings, analyzer=stub)

    async def run_concurrent() -> tuple[Any, Any, Any]:
        async def disconnected() -> bool:
            return True

        t1 = asyncio.create_task(
            evaluator.evaluate(root_fen=None, moves_uci=["e2e4"], depth=10, multipv=2)
        )
        t2 = asyncio.create_task(
            evaluator.evaluate(root_fen=None, moves_uci=["d2d4"], depth=10, multipv=2)
        )
        t3 = asyncio.create_task(
            evaluator.evaluate(
                root_fen=None,
                moves_uci=["c2c4"],
                depth=10,
                multipv=2,
                is_disconnected=disconnected,
            )
        )
        return await asyncio.gather(t1, t2, t3)

    res1, res2, res3 = asyncio.run(run_concurrent())
    assert res1 is not None
    assert res2 is not None
    assert res3 is None  # Skipped before invoking UCI engine
    assert stub.max_concurrent == 1
    assert len(stub.calls) == 2
    # Each search receives a distinct game token for ucinewgame isolation
    assert stub.calls[0]["game"] is not stub.calls[1]["game"]
    assert detect_terminal_reason(chess.Board()) is None
    evaluator.close()


def test_cancelled_coroutine_cannot_race_second_request_into_analyzer(
    valid_settings: Settings,
) -> None:
    """Cancelling a coroutine must still serialize thread access (max_concurrent == 1)."""
    stub = StubAnalyzer(delay_sec=0.12, achieved_depth=11)
    evaluator = InteractivePositionEvaluator(settings=valid_settings, analyzer=stub)

    async def run_cancel_race() -> Any:
        t1 = asyncio.create_task(
            evaluator.evaluate(root_fen=None, moves_uci=["e2e4"], depth=14, multipv=2)
        )
        await asyncio.sleep(0.02)
        t1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t1
        # Immediately fire request #2 while t1's OS thread is still inside StubAnalyzer
        return await evaluator.evaluate(
            root_fen=None, moves_uci=["d2d4"], depth=14, multipv=2
        )

    res2 = asyncio.run(run_cancel_race())
    assert res2 is not None
    # Achieved depth propagates faithfully (11 vs requested 14)
    assert res2.depth == 11
    assert stub.max_concurrent == 1
    evaluator.close()


def test_hard_watchdog_aborts_hung_engine_returns_503_and_recovers(
    valid_settings: Settings,
    session_factory: Any,
    healthy_engine_probe: Any,
) -> None:
    """Hard wall-clock watchdog kills a hung UCI search, returns 503, and next request succeeds."""

    class HangingOnceAnalyzer:
        def __init__(self) -> None:
            self._unblock = threading.Event()
            self._hang_first = True
            self.abort_count = 0

        @property
        def engine_name(self) -> str:
            return "HangStub"

        @property
        def cached_engine_name(self) -> str:
            return "HangStub"

        def evaluate_position(
            self,
            board: chess.Board,
            *,
            depth: int,
            multipv: int,
            timeout_sec: float,
            game: object | None = None,
        ) -> PositionEvaluation:
            if self._hang_first:
                self._hang_first = False
                self._unblock.wait(timeout=5.0)
                raise EngineAnalysisError("Aborted hung subprocess")
            move = next(iter(board.legal_moves))
            san = board.san(move)
            return PositionEvaluation(
                eval_cp=15,
                eval_mate=None,
                eval_win_prob_white=51.4,
                top_pvs=[
                    PvLine(
                        rank=1,
                        move_uci=move.uci(),
                        move_san=san,
                        san_line=[san],
                        eval_cp=15,
                        eval_mate=None,
                        eval_win_prob_white=51.4,
                    )
                ],
                is_terminal=False,
                depth=depth,
            )

        def force_abort(self) -> None:
            self.abort_count += 1
            self._unblock.set()

        def close(self) -> None:
            self._unblock.set()

    hung = HangingOnceAnalyzer()
    evaluator = InteractivePositionEvaluator(
        settings=valid_settings,
        analyzer=hung,
        watchdog_timeout_sec=0.15,
    )
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=evaluator,
    )

    with TestClient(app) as client:
        r_hang = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["e2e4"], "depth": 10, "multipv": 2},
        )
        assert r_hang.status_code == 503
        assert hung.abort_count >= 1

        # Next request recovers cleanly on fresh search
        r_ok = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["d2d4"], "depth": 10, "multipv": 2},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["eval_cp"] == 15

    assert InteractiveEngineUnavailableError is not None


def test_real_uci_analyzer_terminal_fast_path_spawns_zero_subprocesses(
    valid_settings: Settings,
    session_factory: Any,
    healthy_engine_probe: Any,
) -> None:
    """Evaluating automatic terminal states must NEVER spawn a real Stockfish subprocess."""
    real_analyzer = UCIEngineAnalyzer(
        binary_path=valid_settings.stockfish_path,
        threads=1,
        hash_mb=64,
    )
    evaluator = InteractivePositionEvaluator(
        settings=valid_settings,
        analyzer=real_analyzer,
    )
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=evaluator,
    )

    with TestClient(app) as client:
        r = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["f2f3", "e7e5", "g2g4", "d8h4"]},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_terminal"] is True
        assert body["terminal_reason"] == "checkmate"
        assert body["depth"] == 0
        assert body["top_pvs"] == []
        # Crucial assertion: Stockfish subprocess was NEVER launched!
        assert real_analyzer._engine is None


# ---------------------------------------------------------------------------
# Real Local Stockfish 17.1 Integration Tests (FR-006 / FR-007)
# ---------------------------------------------------------------------------


def test_real_stockfish_multipv_mate_signs_and_repetition_history(
    valid_settings: Settings,
    session_factory: Any,
    healthy_engine_probe: Any,
) -> None:
    evaluator = InteractivePositionEvaluator(settings=valid_settings)
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=evaluator,
    )

    with TestClient(app) as client:
        # 1. White to move with forced mate in 1 (Re8#): eval_mate == +1, wp == 100.0
        r_white_mate = client.post(
            "/api/analysis/evaluate-position",
            json={
                "root_fen": "6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1",
                "depth": 10,
                "multipv": 3,
            },
        )
        assert r_white_mate.status_code == 200
        wm = r_white_mate.json()
        assert wm["is_terminal"] is False
        assert wm["eval_cp"] is None
        assert wm["eval_mate"] == 1
        assert wm["eval_win_prob_white"] == 100.0
        assert len(wm["top_pvs"]) >= 1
        assert wm["top_pvs"][0]["move_uci"] == "e1e8"
        assert wm["top_pvs"][0]["move_san"] == "Re8#"

        # 2. Black to move with forced mate in 1 (Qh4# after 1. f3 e5 2. g4): eval_mate == -1
        r_black_mate = client.post(
            "/api/analysis/evaluate-position",
            json={
                "moves_uci": ["f2f3", "e7e5", "g2g4"],
                "depth": 10,
                "multipv": 3,
            },
        )
        assert r_black_mate.status_code == 200
        bm = r_black_mate.json()
        assert bm["side_to_move"] == "black"
        assert bm["eval_cp"] is None
        assert bm["eval_mate"] == -1
        assert bm["eval_win_prob_white"] == 0.0
        assert bm["top_pvs"][0]["move_uci"] == "d8h4"
        assert bm["top_pvs"][0]["move_san"] == "Qh4#"

        # 3. Standard opening MultiPV=3 returns 3 distinct ranked lines capped <= 8 plies
        r_open = client.post(
            "/api/analysis/evaluate-position",
            json={"moves_uci": ["e2e4", "c7c5", "g1f3"], "depth": 10, "multipv": 3},
        )
        assert r_open.status_code == 200
        op = r_open.json()
        assert op["depth"] == 10
        assert len(op["top_pvs"]) == 3
        assert [pv["rank"] for pv in op["top_pvs"]] == [1, 2, 3]
        assert len({pv["move_uci"] for pv in op["top_pvs"]}) == 3
        for pv in op["top_pvs"]:
            assert 1 <= len(pv["san_line"]) <= 8

        # 4. Threefold repetition history: White is down a full Rook, and after repeating
        # Qe8+ Kh7 Qe4+ Kg8 twice (so the post-Qe4+ position has already occurred twice),
        # playing Qe4+ on move 6 triggers an immediate 3-fold repetition draw (eval_cp == 0)!
        r_rep = client.post(
            "/api/analysis/evaluate-position",
            json={
                "root_fen": "6k1/5pp1/7p/8/8/8/qr3PPP/4Q1K1 w - - 0 1",
                "moves_uci": [
                    "e1e8", "g8h7", "e8e4", "h7g8",
                    "e4e8", "g8h7", "e8e4", "h7g8",
                    "e4e8", "g8h7",
                ],
                "depth": 10,
                "multipv": 2,
            },
        )
        assert r_rep.status_code == 200
        rep = r_rep.json()
        assert rep["is_terminal"] is False
        assert rep["side_to_move"] == "white"
        assert rep["eval_cp"] == 0
        assert rep["top_pvs"][0]["move_uci"] == "e8e4"
