"""Tests for fair-tolerance grader, mate guards, step_index=1, sparring & real Stockfish 17.1."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import chess
import pytest

from app.config import Settings
from app.engine.health import resolve_stockfish_path
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.schemas import EvaluatePositionResponse, TopPvLineRead
from app.training.grader import (
    GradingClientDisconnectedError,
    grade_candidate_move,
)
from app.training.sparring import (
    SparringClientDisconnectedError,
    SparringValidationError,
    run_sparring_step,
    select_calibrated_reply,
)


class _FakeEvaluator:
    """Deterministic fake InteractivePositionEvaluator for fast unit tests."""

    def __init__(
        self,
        *,
        wp_white: float = 55.0,
        eval_cp: int | None = 50,
        eval_mate: int | None = None,
        return_none: bool = False,
        top_pvs: list[TopPvLineRead] | None = None,
    ) -> None:
        self.wp_white = wp_white
        self.eval_cp = eval_cp
        self.eval_mate = eval_mate
        self.return_none = return_none
        self.top_pvs = top_pvs or []
        self.calls: list[dict[str, Any]] = []

    async def evaluate(
        self,
        *,
        root_fen: str | None,
        moves_uci: list[str],
        depth: int | None = None,
        multipv: int = 3,
        is_disconnected: Any = None,
    ) -> EvaluatePositionResponse | None:
        self.calls.append(
            {"root_fen": root_fen, "moves_uci": list(moves_uci), "depth": depth, "multipv": multipv}
        )
        if self.return_none:
            return None
        board = chess.Board(root_fen) if root_fen else chess.Board()
        for u in moves_uci:
            board.push(chess.Move.from_uci(u))
        return EvaluatePositionResponse(
            fen=board.fen(),
            side_to_move="white" if board.turn == chess.WHITE else "black",
            eval_cp=self.eval_cp,
            eval_mate=self.eval_mate,
            eval_win_prob_white=self.wp_white,
            is_terminal=board.is_game_over(),
            terminal_reason=None,
            engine_name="FakeEngine",
            depth=depth or 12,
            top_pvs=self.top_pvs,
        )


@pytest.mark.asyncio
async def test_grader_stored_multipv_fast_path_accepts_strong_alternative() -> None:
    fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    fake = _FakeEvaluator()
    top_pvs = [
        {
            "rank": 1,
            "move_uci": "g1f3",
            "move_san": "Nf3",
            "san_line": ["Nf3", "Nc6"],
            "eval_cp": 35,
            "eval_mate": None,
            "eval_win_prob_white": 53.5,
        },
        {
            "rank": 2,
            "move_uci": "b1c3",
            "move_san": "Nc3",
            "san_line": ["Nc3", "Nf6"],
            "eval_cp": 15,
            "eval_mate": None,
            "eval_win_prob_white": 51.0,  # 2.5% loss <= 4.0% solved tolerance!
        },
        {
            "rank": 3,
            "move_uci": "f1c4",
            "move_san": "Bc4",
            "san_line": ["Bc4", "Nf6"],
            "eval_cp": -15,
            "eval_mate": None,
            "eval_win_prob_white": 47.5,  # 6.0% loss -> playable!
        },
    ]

    # Alternative strong move (Nc3) passes with ZERO Stockfish calls!
    res_alt = await grade_candidate_move(
        fen_before=fen,
        side_to_move="white",
        best_move_uci="g1f3",
        best_move_san="Nf3",
        best_line_san=["Nf3", "Nc6"],
        played_game_uci="d1h5",
        played_game_san="Qh5",
        refutation_uci="b8c6",
        eval_mate_before=None,
        win_prob_white_before=53.5,
        top_pvs=top_pvs,
        theme_cue="Develop pieces toward the center.",
        action="attempt",
        candidate_uci="b1c3",
        attempt_number=1,
        evaluator=fake,  # type: ignore[arg-type]
        interactive_depth=12,
    )
    assert res_alt.verdict == "solved"
    assert res_alt.resolved is True
    assert res_alt.grading_source == "stored_multipv"
    assert len(fake.calls) == 0
    assert len(res_alt.visual_shapes) >= 1

    # Playable move (Bc4, 6% loss) -> resolved=False with ZERO spoilers leaked (P1-1)!
    res_play = await grade_candidate_move(
        fen_before=fen,
        side_to_move="white",
        best_move_uci="g1f3",
        best_move_san="Nf3",
        best_line_san=["Nf3", "Nc6"],
        played_game_uci="d1h5",
        played_game_san="Qh5",
        refutation_uci="b8c6",
        eval_mate_before=None,
        win_prob_white_before=53.5,
        top_pvs=top_pvs,
        theme_cue="Develop pieces toward the center.",
        action="attempt",
        candidate_uci="f1c4",
        attempt_number=1,
        evaluator=fake,  # type: ignore[arg-type]
        interactive_depth=12,
    )
    assert res_play.verdict == "playable"
    assert res_play.resolved is False
    assert res_play.best_move_uci is None
    assert res_play.best_move_san is None
    assert res_play.visual_shapes == []
    assert res_play.sparring_start_fen is None


@pytest.mark.asyncio
async def test_grader_mate_in_1_guard_and_step2_decrement() -> None:
    # White has back-rank mate in 1: Re8#
    mate1_fen = "6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 30"
    fake = _FakeEvaluator(wp_white=99.0, eval_cp=900)

    # Playing h3 instead of mate-in-1 must be MISSED (not solved even if wp=99%!)
    res_miss = await grade_candidate_move(
        fen_before=mate1_fen,
        side_to_move="white",
        best_move_uci="e1e8",
        best_move_san="Re8#",
        best_line_san=["Re8#"],
        played_game_uci="g1f1",
        played_game_san="Kf1",
        refutation_uci=None,
        eval_mate_before=2,  # Step-0 mate-in-2 decremented to mate-in-1 on step_index=1 (P0-2)
        win_prob_white_before=100.0,
        top_pvs=None,
        theme_cue="Look at forcing checks.",
        action="attempt",
        candidate_uci="h2h3",
        attempt_number=1,
        evaluator=fake,  # type: ignore[arg-type]
        interactive_depth=12,
        allow_stored_pv_fast_path=False,
        is_step_two=True,
    )
    assert res_miss.verdict == "missed"
    assert res_miss.resolved is False
    assert res_miss.nudge is not None and "checkmate in 1" in res_miss.nudge.lower()
    assert res_miss.best_move_uci is None
    assert res_miss.repeated_game_blunder is False

    # Delivering checkmate resolves instantly with zero Stockfish calls!
    fake.calls.clear()
    res_mate = await grade_candidate_move(
        fen_before=mate1_fen,
        side_to_move="white",
        best_move_uci="e1e8",
        best_move_san="Re8#",
        best_line_san=["Re8#"],
        played_game_uci=None,
        played_game_san=None,
        refutation_uci=None,
        eval_mate_before=2,
        win_prob_white_before=100.0,
        top_pvs=None,
        theme_cue="Look at forcing checks.",
        action="attempt",
        candidate_uci="e1e8",
        attempt_number=1,
        evaluator=fake,  # type: ignore[arg-type]
        interactive_depth=12,
        allow_stored_pv_fast_path=False,
        is_step_two=True,
    )
    assert res_mate.verdict == "solved"
    assert res_mate.resolved is True
    assert res_mate.grading_source == "checkmate"
    assert len(fake.calls) == 0


@pytest.mark.asyncio
async def test_grader_and_sparring_handle_client_disconnect_cleanly() -> None:
    fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    disconnected = _FakeEvaluator(return_none=True)

    with pytest.raises(GradingClientDisconnectedError):
        await grade_candidate_move(
            fen_before=fen,
            side_to_move="white",
            best_move_uci="g1f3",
            best_move_san="Nf3",
            best_line_san=["Nf3"],
            played_game_uci="d1h5",
            played_game_san="Qh5",
            refutation_uci=None,
            eval_mate_before=None,
            win_prob_white_before=53.0,
            top_pvs=[],
            theme_cue="Develop.",
            action="attempt",
            candidate_uci="a2a3",
            attempt_number=1,
            evaluator=disconnected,  # type: ignore[arg-type]
            interactive_depth=12,
        )

    with pytest.raises(SparringClientDisconnectedError):
        await run_sparring_step(
            starting_fen=fen,
            player_color="white",
            start_wp_player=55.0,
            moves_uci=[],
            player_move_uci="g1f3",
            difficulty="match_level",
            active_band="club",
            max_player_moves=8,
            prior_worst_slip_move=None,
            evaluator=disconnected,  # type: ignore[arg-type]
            interactive_depth=12,
        )


def test_select_calibrated_reply_avoids_self_mate_and_respects_band() -> None:
    board = chess.Board()
    pvs = [
        TopPvLineRead(
            rank=1,
            move_uci="e2e4",
            move_san="e4",
            san_line=["e4"],
            eval_cp=30,
            eval_mate=None,
            eval_win_prob_white=52.8,
        ),
        TopPvLineRead(
            rank=2,
            move_uci="d2d4",
            move_san="d4",
            san_line=["d4"],
            eval_cp=25,
            eval_mate=None,
            eval_win_prob_white=52.3,
        ),
        TopPvLineRead(
            rank=3,
            move_uci="f2f3",
            move_san="f3",
            san_line=["f3"],
            eval_cp=None,
            eval_mate=-1,
            eval_win_prob_white=0.0,
        ),
    ]
    full_pick = select_calibrated_reply(
        board=board, top_pvs=pvs, difficulty="full", active_band="beginner"
    )
    assert full_pick is not None and full_pick.move_uci == "e2e4"

    beg_pick = select_calibrated_reply(
        board=board, top_pvs=pvs, difficulty="match_level", active_band="beginner"
    )
    assert beg_pick is not None and beg_pick.move_uci != "f2f3"


@pytest.mark.asyncio
async def test_real_stockfish_sparring_and_live_grading_integration(tmp_path: Path) -> None:
    sf_path = resolve_stockfish_path("/usr/games/stockfish")
    if not sf_path:
        pytest.skip("Stockfish binary not available in test environment.")

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'sf.db'}",
        stockfish_path=sf_path,
        stockfish_interactive_depth=10,
    )
    evaluator = InteractivePositionEvaluator(settings=settings)
    try:
        # 1. Live grading of an off-PV move via real Stockfish
        fen = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
        res = await grade_candidate_move(
            fen_before=fen,
            side_to_move="white",
            best_move_uci="f1b5",
            best_move_san="Bb5",
            best_line_san=["Bb5", "a6"],
            played_game_uci="h2h4",
            played_game_san="h4",
            refutation_uci=None,
            eval_mate_before=None,
            win_prob_white_before=54.0,
            top_pvs=[],  # force live Stockfish!
            theme_cue="Develop pieces.",
            action="attempt",
            candidate_uci="f1c4",  # Italian Game: strong alternative!
            attempt_number=1,
            evaluator=evaluator,
            interactive_depth=10,
        )
        assert res.grading_source == "live_engine"
        assert res.verdict in ("solved", "playable")

        # 2. Live calibrated sparring step across Club & Full modes without UCI option mutation
        spar = await run_sparring_step(
            starting_fen=fen,
            player_color="white",
            start_wp_player=54.0,
            moves_uci=[],
            player_move_uci="f1c4",
            difficulty="match_level",
            active_band="club",
            max_player_moves=8,
            prior_worst_slip_move=None,
            evaluator=evaluator,
            interactive_depth=10,
        )
        assert spar.status == "ongoing"
        assert spar.player_moves_played == 1
        assert spar.engine_move_uci is not None
        assert len(spar.moves_uci_after) == 2
    finally:
        evaluator.close()


class _SequenceFakeEvaluator:
    """Fake evaluator returning scripted responses in sequence (for P0-1 step-2 tests)."""

    def __init__(self, responses: list[tuple[float, int | None, str | None]]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def evaluate(
        self,
        *,
        root_fen: str | None,
        moves_uci: list[str],
        depth: int | None = None,
        multipv: int = 3,
        is_disconnected: Any = None,
    ) -> EvaluatePositionResponse | None:
        self.calls.append({"root_fen": root_fen, "moves_uci": list(moves_uci)})
        wp, mate, term = self._responses.pop(0)
        board = chess.Board(root_fen) if root_fen else chess.Board()
        for u in moves_uci:
            board.push(chess.Move.from_uci(u))
        return EvaluatePositionResponse(
            fen=board.fen(),
            side_to_move="white" if board.turn == chess.WHITE else "black",
            eval_cp=None if mate is not None else 600,
            eval_mate=mate,
            eval_win_prob_white=wp,
            is_terminal=term is not None or board.is_game_over(),
            terminal_reason=term,
            engine_name="SeqFake",
            depth=depth or 12,
            top_pvs=[],
        )


@pytest.mark.asyncio
async def test_step_two_off_pv_mate_in_1_and_mate_in_2_guards() -> None:
    # 1. Step-2 where best_move_uci is immediate mate (best_res.terminal_reason == "checkmate"):
    #    converting post-move checkmate -> pre-move mate-in-1 must mark a non-mate move as `missed`.
    mate1_fen = "4r1k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 26"
    seq1 = _SequenceFakeEvaluator(
        [
            (96.0, None, None),  # candidate g1f1 (keeps huge advantage, not mate)
            (100.0, 0, "checkmate"),  # best_move e1e8 is checkmate
        ]
    )
    res1 = await grade_candidate_move(
        fen_before=mate1_fen,
        side_to_move="white",
        best_move_uci="e1e8",
        best_move_san="Rxe8#",
        best_line_san=["Rxe8#"],
        played_game_uci="h2h3",
        played_game_san="h3",
        refutation_uci=None,
        eval_mate_before=None,
        win_prob_white_before=100.0,
        top_pvs=None,
        theme_cue="Look at checks.",
        action="attempt",
        candidate_uci="g1f1",
        attempt_number=1,
        evaluator=seq1,  # type: ignore[arg-type]
        interactive_depth=12,
        allow_stored_pv_fast_path=False,
        is_step_two=True,
    )
    assert res1.verdict == "missed"
    assert res1.resolved is False
    assert res1.nudge is not None and "checkmate in 1" in res1.nudge.lower()

    # 2. Step-2 where best_move_uci leaves mate-in-1 AFTER it (i.e. pre-move mate-in-2):
    #    converting post-move eval_mate=+1 -> pre-move effective_mate_before=+2 must grade a
    #    still-winning non-mate alternative (wp=96.0 >= 92.0) as `playable`, NOT mate-in-1 `missed`!
    fen2 = "6k1/5ppp/8/8/8/8/4QPPP/4R1K1 w - - 0 30"
    seq2 = _SequenceFakeEvaluator(
        [
            (96.0, None, None),  # candidate e2e3: still winning, not forced mate
            (100.0, 1, None),  # best_move e2e8+: mate in 1 AFTER best move => mate in 2 BEFORE!
        ]
    )
    res2 = await grade_candidate_move(
        fen_before=fen2,
        side_to_move="white",
        best_move_uci="e2e8",
        best_move_san="Qe8+",
        best_line_san=["Qe8+"],
        played_game_uci="h2h3",
        played_game_san="h3",
        refutation_uci=None,
        eval_mate_before=None,
        win_prob_white_before=100.0,
        top_pvs=None,
        theme_cue="Look at checks.",
        action="attempt",
        candidate_uci="e2e3",
        attempt_number=1,
        evaluator=seq2,  # type: ignore[arg-type]
        interactive_depth=12,
        allow_stored_pv_fast_path=False,
        is_step_two=True,
    )
    assert res2.verdict == "playable"
    assert res2.resolved is False


@pytest.mark.asyncio
async def test_mate_in_1_omits_sparring_start_and_sparring_rejects_terminal_kickoff() -> None:
    mate1_fen = "4r1k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 26"
    fake = _FakeEvaluator()
    res = await grade_candidate_move(
        fen_before=mate1_fen,
        side_to_move="white",
        best_move_uci="e1e8",
        best_move_san="Rxe8#",
        best_line_san=["Rxe8#"],
        played_game_uci="h2h3",
        played_game_san="h3",
        refutation_uci=None,
        eval_mate_before=1,
        win_prob_white_before=100.0,
        top_pvs=[],
        theme_cue="Look at back-rank checks.",
        action="attempt",
        candidate_uci="e1e8",
        attempt_number=1,
        evaluator=fake,  # type: ignore[arg-type]
        interactive_depth=12,
    )
    assert res.verdict == "solved"
    assert res.resolved is True
    assert res.sparring_start_fen is None
    assert res.sparring_start_wp_player is None

    # Kicking off sparring on a terminal checkmate FEN must be rejected (P0-2)
    checkmated_fen = "4R1k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 26"
    with pytest.raises(SparringValidationError):
        await run_sparring_step(
            starting_fen=checkmated_fen,
            player_color="white",
            start_wp_player=100.0,
            moves_uci=[],
            player_move_uci=None,
            difficulty="match_level",
            active_band="club",
            max_player_moves=8,
            prior_worst_slip_move=None,
            evaluator=fake,  # type: ignore[arg-type]
            interactive_depth=12,
        )
