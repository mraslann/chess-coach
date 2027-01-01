"""Unit tests for deterministic chess move explanations & refutation arrows."""

from __future__ import annotations

import chess
import pytest

from app.schemas import EvaluatePositionResponse, TopPvLineRead
from app.training.explainer import explain_correct_move, explain_incorrect_move
from app.training.grader import grade_candidate_move


class _StubEvaluator:
    def __init__(self, responses: dict[str, EvaluatePositionResponse]) -> None:
        self._responses = responses

    async def evaluate(
        self,
        *,
        root_fen: str | None = None,
        moves_uci: list[str] | None = None,
        depth: int = 14,
        multipv: int = 1,
        is_disconnected=None,
    ) -> EvaluatePositionResponse:
        key = (moves_uci[-1] if moves_uci else "").lower()
        return self._responses[key]


def test_explain_incorrect_move_identifies_hanging_piece_capture() -> None:
    # White plays Qe2?? leaving the knight on f3 undefended? Even simpler:
    # White knight on c3, Black bishop on b4, White plays a3? Wait:
    # White rook on a1? Let's craft an exact minimal legal board:
    # White: Kg1, Qd1, Nf3; Black: Kg8, Qc7, Bg4 -> White plays Ne5?? allowing Qxe5
    board = chess.Board("6k1/2q2ppp/8/8/8/5N2/5PPP/3Q2K1 w - - 0 1")
    cand = chess.Move.from_uci("f3e5")  # hangs the knight to Qxe5
    explanation, ref_uci, ref_san = explain_incorrect_move(
        board_before=board,
        cand_move=cand,
        refutation_uci="c7e5",
        opp_eval_mate=None,
        loss_vs_best_wp=35.0,
        repeated_blunder=False,
        had_mate_in_1=False,
        had_mate_in_2=False,
        theme_cue="Check undefended pieces.",
    )
    assert ref_uci == "c7e5"
    assert ref_san == "Qxe5"
    assert "Qxe5" in explanation
    assert "knight" in explanation.lower()


def test_explain_incorrect_move_identifies_forced_mate_allowed() -> None:
    # White plays a3?? allowing back-rank mate Rd1#
    board = chess.Board("3r2k1/5ppp/8/8/8/8/P4PPP/6K1 w - - 0 1")
    cand = chess.Move.from_uci("a2a3")
    explanation, ref_uci, ref_san = explain_incorrect_move(
        board_before=board,
        cand_move=cand,
        refutation_uci="d8d1",
        opp_eval_mate=-1,
        loss_vs_best_wp=80.0,
        repeated_blunder=False,
        had_mate_in_1=False,
        had_mate_in_2=False,
        theme_cue="Watch your back rank.",
    )
    assert ref_uci == "d8d1"
    assert ref_san == "Rd1#"
    assert "checkmate" in explanation.lower()
    assert "Rd1#" in explanation


def test_explain_incorrect_move_identifies_fork_and_repeated_blunder() -> None:
    # White Kg1, Qc1; Black Kg8, Nd4 -> White plays h3?? allowing Ne2+ forking Kg1 and Qc1
    board = chess.Board("6k1/5ppp/8/8/3n4/8/5PPP/2Q3K1 w - - 0 1")
    cand = chess.Move.from_uci("h2h3")
    explanation, ref_uci, ref_san = explain_incorrect_move(
        board_before=board,
        cand_move=cand,
        refutation_uci="d4e2",
        opp_eval_mate=None,
        loss_vs_best_wp=42.0,
        repeated_blunder=True,
        had_mate_in_1=False,
        had_mate_in_2=False,
        theme_cue="Watch for knight forks.",
    )
    assert ref_uci == "d4e2"
    assert ref_san == "Ne2+"
    assert "same move" in explanation.lower() or "game" in explanation.lower()
    assert "Ne2+" in explanation
    assert "fork" in explanation.lower()


def test_explain_correct_move_covers_mate_capture_fork_and_saving_piece() -> None:
    # 1. Immediate checkmate
    b_mate = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    exp_mate = explain_correct_move(
        board_before=b_mate,
        winning_move=chess.Move.from_uci("d1d8"),
        best_line_san=["Rd8#"],
        eval_mate_before=1,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci=None,
        fallback_caption="fallback",
    )
    assert "checkmate" in exp_mate.lower()

    # 2. Capturing an undefended rook
    b_cap = chess.Board("6k1/5ppp/8/4r3/8/8/5PPP/4Q1K1 w - - 0 1")
    exp_cap = explain_correct_move(
        board_before=b_cap,
        winning_move=chess.Move.from_uci("e1e5"),
        best_line_san=["Qxe5"],
        eval_mate_before=None,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci=None,
        fallback_caption="fallback",
    )
    assert "Qxe5" in exp_cap
    assert "rook" in exp_cap.lower()

    # 3. Knight fork attacking king (g8) and rook (c8)
    b_fork = chess.Board("2r3k1/5ppp/8/5N2/8/8/5PPP/6K1 w - - 0 1")
    exp_fork = explain_correct_move(
        board_before=b_fork,
        winning_move=chess.Move.from_uci("f5e7"),
        best_line_san=["Ne7+", "Kf8", "Nxc8"],
        eval_mate_before=None,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci=None,
        fallback_caption="fallback",
    )
    assert "Ne7+" in exp_fork
    assert "fork" in exp_fork.lower()

    # 4. Saving an attacked piece
    b_save = chess.Board("6k1/5ppp/8/4r3/8/4N3/5PPP/6K1 w - - 0 1")
    exp_save = explain_correct_move(
        board_before=b_save,
        winning_move=chess.Move.from_uci("e3c2"),
        best_line_san=["Nc2"],
        eval_mate_before=None,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci="e5e3",
        fallback_caption="fallback",
    )
    assert "Nc2" in exp_save
    assert (
        "safety" in exp_save.lower()
        or "saves" in exp_save.lower()
        or "knight" in exp_save.lower()
    )

    # 5. Defending a threatened friendly piece (never dumps raw "best line:" jargon)
    b_def = chess.Board("6k1/5ppp/8/4r3/8/8/4NPPP/R5K1 w - - 0 1")
    exp_def = explain_correct_move(
        board_before=b_def,
        winning_move=chess.Move.from_uci("a1e1"),
        best_line_san=["Re1", "Re8", "Kf1"],
        eval_mate_before=None,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci=None,
        fallback_caption="fallback",
    )
    assert "defend" in exp_def.lower()
    assert "best line" not in exp_def.lower()
    assert "win chance" not in exp_def.lower()

    # 6. Center control & open file concepts
    b_center = chess.Board()  # 1. e4
    exp_center = explain_correct_move(
        board_before=b_center,
        winning_move=chess.Move.from_uci("e2e4"),
        best_line_san=["e4"],
        eval_mate_before=None,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci=None,
        fallback_caption="",
    )
    assert "center" in exp_center.lower()

    b_c5 = chess.Board("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
    exp_c5 = explain_correct_move(
        board_before=b_c5,
        winning_move=chess.Move.from_uci("c7c5"),
        best_line_san=["c5"],
        eval_mate_before=None,
        played_game_uci="a7a6",
        played_game_san="a6",
        game_refutation_uci=None,
        fallback_caption="",
    )
    assert "d4" in exp_c5.lower() and "center" in exp_c5.lower()

    # 7. Open file with rook
    b_rook = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    exp_rook = explain_correct_move(
        board_before=b_rook,
        winning_move=chess.Move.from_uci("a1e1"),
        best_line_san=["Re1"],
        eval_mate_before=None,
        played_game_uci="h2h3",
        played_game_san="h3",
        game_refutation_uci=None,
        fallback_caption="",
    )
    assert "open e-file" in exp_rook.lower()

    # 8. Central pawn capture resolves tension in the center (Slav 4. cxd5)
    b_slav = chess.Board()
    for mv in ("d2d4", "d7d5", "c2c4", "c7c6", "b1c3", "g8f6"):
        b_slav.push(chess.Move.from_uci(mv))
    exp_slav = explain_correct_move(
        board_before=b_slav,
        winning_move=chess.Move.from_uci("c4d5"),
        best_line_san=["cxd5"],
        eval_mate_before=None,
        played_game_uci="c1g5",
        played_game_san="Bg5",
        game_refutation_uci=None,
        fallback_caption="",
    )
    assert "cxd5" in exp_slav and "central tension" in exp_slav.lower()


@pytest.mark.asyncio
async def test_grade_first_miss_returns_refutation_without_spoiling_solution() -> None:
    # White: Kg1, Qd1, Nf3; Black: Kg8, Qc7
    fen = "6k1/2q2ppp/8/8/8/5N2/5PPP/3Q2K1 w - - 0 1"
    stub = _StubEvaluator(
        {
            "f3e5": EvaluatePositionResponse(
                fen="6k1/2q2ppp/8/4N3/8/8/5PPP/3Q2K1 b - - 1 1",
                side_to_move="black",
                depth=12,
                eval_cp=-380,
                eval_mate=None,
                eval_win_prob_white=14.0,
                top_pvs=[
                    TopPvLineRead(
                        rank=1,
                        move_uci="c7e5",
                        move_san="Qxe5",
                        san_line=["Qxe5"],
                        eval_cp=-380,
                        eval_mate=None,
                        eval_win_prob_white=14.0,
                    )
                ],
                is_terminal=False,
                terminal_reason=None,
                engine_name="Stub",
            )
        }
    )

    outcome = await grade_candidate_move(
        fen_before=fen,
        side_to_move="white",
        best_move_uci="d1a1",
        best_move_san="Qa1",
        best_line_san=["Qa1"],
        played_game_uci="h2h3",
        played_game_san="h3",
        refutation_uci=None,
        eval_mate_before=None,
        win_prob_white_before=55.0,
        top_pvs=[],
        theme_cue="Check undefended pieces.",
        action="attempt",
        candidate_uci="f3e5",
        attempt_number=1,
        evaluator=stub,  # type: ignore[arg-type]
        interactive_depth=12,
    )
    assert outcome.verdict == "missed"
    assert outcome.resolved is False
    # Zero-spoiler invariant: solution fields remain strictly hidden on 1st miss
    assert outcome.best_move_uci is None
    assert outcome.best_move_san is None
    assert outcome.best_line_san == []
    # Refutation IS returned so UI can draw the red refutation arrow & explain why
    assert outcome.refutation_move_uci == "c7e5"
    assert outcome.refutation_move_san == "Qxe5"
    assert "Qxe5" in outcome.feedback_body


@pytest.mark.asyncio
async def test_grade_stored_multipv_miss_extracts_refutation_zero_spoiler() -> None:
    fen = "6k1/2q2ppp/8/8/8/5N2/5PPP/3Q2K1 w - - 0 1"
    stub = _StubEvaluator({})
    outcome = await grade_candidate_move(
        fen_before=fen,
        side_to_move="white",
        best_move_uci="d1a1",
        best_move_san="Qa1",
        best_line_san=["Qa1"],
        played_game_uci="h2h3",
        played_game_san="h3",
        refutation_uci=None,
        eval_mate_before=None,
        win_prob_white_before=55.0,
        top_pvs=[
            {
                "move_uci": "f3e5",
                "eval_win_prob_white": 14.0,
                "eval_mate": None,
                "san_line": ["Ne5", "Qxe5"],
            }
        ],
        theme_cue="Check undefended pieces.",
        action="attempt",
        candidate_uci="f3e5",
        attempt_number=1,
        evaluator=stub,  # type: ignore[arg-type]
        interactive_depth=12,
    )
    assert outcome.verdict == "missed"
    assert outcome.resolved is False
    assert outcome.best_move_uci is None
    assert outcome.refutation_move_uci == "c7e5"
    assert outcome.refutation_move_san == "Qxe5"
