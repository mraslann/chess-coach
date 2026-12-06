"""Comprehensive deterministic unit tests for FR-008 through FR-014."""

from __future__ import annotations

import math

import chess
import pytest

from app.analysis.scoring import (
    ScoredPlyInput,
    aggregate_game_summary,
    capped_side_cp,
    capped_white_cp,
    classify_move,
    compute_ply_losses,
    compute_pv1_pv2_win_prob_gap,
    compute_time_trouble,
    detect_phase,
    is_critical_moment,
    move_accuracy_from_loss,
    mover_had_forced_mate,
    parse_time_control_seconds,
    win_prob_for_side,
    win_prob_white_from_eval,
)
from app.engine.uci_analyzer import evaluate_terminal_position

# ---------------------------------------------------------------------------
# FR-008: Exact 5 automatic terminal states & delivered checkmate convention
# ---------------------------------------------------------------------------


def test_terminal_white_delivers_checkmate_fools_mate_reversed() -> None:
    # Scholar's mate: White delivers checkmate on Black's turn
    board = chess.Board()
    for san in ["e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6", "Qxf7#"]:
        board.push_san(san)
    assert board.is_checkmate()
    assert board.turn == chess.BLACK

    result = evaluate_terminal_position(board)
    assert result is not None
    assert result.is_terminal is True
    assert result.eval_cp is None
    assert result.eval_mate == 0
    assert result.eval_win_prob_white == 100.0
    assert result.top_pvs == []


def test_terminal_black_delivers_checkmate_fools_mate() -> None:
    board = chess.Board()
    for san in ["f3", "e5", "g4", "Qh4#"]:
        board.push_san(san)
    assert board.is_checkmate()
    assert board.turn == chess.WHITE

    result = evaluate_terminal_position(board)
    assert result is not None
    assert result.is_terminal is True
    assert result.eval_cp is None
    assert result.eval_mate == 0
    assert result.eval_win_prob_white == 0.0


def test_terminal_stalemate_insufficient_fivefold_seventyfive() -> None:
    # 1. Stalemate
    stalemate_board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert stalemate_board.is_stalemate()
    res = evaluate_terminal_position(stalemate_board)
    assert res is not None
    assert (res.eval_cp, res.eval_mate, res.eval_win_prob_white) == (0, None, 50.0)

    # 2. Insufficient material (K vs K+N)
    insuff_board = chess.Board("8/8/4k3/8/8/4K3/5N2/8 w - - 0 1")
    assert insuff_board.is_insufficient_material()
    res = evaluate_terminal_position(insuff_board)
    assert res is not None
    assert (res.eval_cp, res.eval_mate, res.eval_win_prob_white) == (0, None, 50.0)

    # 3. Fivefold repetition (initial pos repeated 5 times via Nf3 Nf6 Ng1 Ng8 x4)
    rep_board = chess.Board()
    for _ in range(4):
        for uci in ["g1f3", "g8f6", "f3g1", "f6g8"]:
            rep_board.push_uci(uci)
    assert rep_board.is_fivefold_repetition()
    res = evaluate_terminal_position(rep_board)
    assert res is not None
    assert (res.eval_cp, res.eval_mate, res.eval_win_prob_white) == (0, None, 50.0)

    # 4. 75-move rule (halfmove_clock == 150)
    sf_board = chess.Board("8/8/4k3/8/8/4K3/5R2/8 w - - 150 90")
    assert sf_board.is_seventyfive_moves()
    res = evaluate_terminal_position(sf_board)
    assert res is not None
    assert (res.eval_cp, res.eval_mate, res.eval_win_prob_white) == (0, None, 50.0)

    # Non-terminal starting position returns None
    assert evaluate_terminal_position(chess.Board()) is None


# ---------------------------------------------------------------------------
# FR-009: Win probability, sharpness gap, capped CPL & forced/best-move guards
# ---------------------------------------------------------------------------


def test_win_prob_white_from_eval_formula_and_mates() -> None:
    assert win_prob_white_from_eval(0, None) == pytest.approx(50.0)
    expected_p100 = 100.0 / (1.0 + math.exp(-0.00368208 * 100))
    assert win_prob_white_from_eval(100, None) == pytest.approx(expected_p100)
    assert win_prob_white_from_eval(-100, None) == pytest.approx(100.0 - expected_p100)

    # Clamping at +-10000 cp
    assert win_prob_white_from_eval(50000, None) == pytest.approx(
        win_prob_white_from_eval(10000, None)
    )
    assert win_prob_white_from_eval(-50000, None) == pytest.approx(
        win_prob_white_from_eval(-10000, None)
    )

    # Forced mates & delivered checkmate
    assert win_prob_white_from_eval(None, 3) == 100.0
    assert win_prob_white_from_eval(None, -2) == 0.0
    assert win_prob_white_from_eval(None, 0, delivered_mate_winner="white") == 100.0
    assert win_prob_white_from_eval(None, 0, delivered_mate_winner="black") == 0.0
    with pytest.raises(ValueError):
        win_prob_white_from_eval(None, 0)

    # Mover perspective
    assert win_prob_for_side(72.5, "white") == pytest.approx(72.5)
    assert win_prob_for_side(72.5, "black") == pytest.approx(27.5)


def test_capped_cp_and_losses_with_guards() -> None:
    assert capped_white_cp(2500, None, 99.9) == 1000
    assert capped_white_cp(-1800, None, 0.1) == -1000
    assert capped_white_cp(None, 4, 100.0) == 1000
    assert capped_white_cp(None, -1, 0.0) == -1000
    assert capped_white_cp(None, 0, 100.0) == 1000
    assert capped_white_cp(None, 0, 0.0) == -1000
    assert capped_side_cp(350, None, 78.0, "black") == -350

    # Played best move guard: zero loss even if depth horizon shifted eval
    wp_loss, cpl = compute_ply_losses(
        side_to_move="white",
        played_uci="e2e4",
        best_move_uci="e2e4",
        legal_moves_count=20,
        eval_cp_before=120,
        eval_mate_before=None,
        wp_white_before=60.8,
        eval_cp_after=40,
        eval_mate_after=None,
        wp_white_after=53.7,
    )
    assert wp_loss == 0.0
    assert cpl == 0

    # Forced single legal move guard
    wp_loss, cpl = compute_ply_losses(
        side_to_move="black",
        played_uci="g8h8",
        best_move_uci="g8f8",
        legal_moves_count=1,
        eval_cp_before=0,
        eval_mate_before=None,
        wp_white_before=50.0,
        eval_cp_after=500,
        eval_mate_after=None,
        wp_white_after=86.3,
    )
    assert wp_loss == 0.0
    assert cpl == 0

    # Normal loss for Black (White eval improves from +50 to +300 -> Black loses)
    wp_before = win_prob_white_from_eval(50, None)
    wp_after = win_prob_white_from_eval(300, None)
    wp_loss, cpl = compute_ply_losses(
        side_to_move="black",
        played_uci="c8g4",
        best_move_uci="e7e6",
        legal_moves_count=30,
        eval_cp_before=50,
        eval_mate_before=None,
        wp_white_before=wp_before,
        eval_cp_after=300,
        eval_mate_after=None,
        wp_white_after=wp_after,
    )
    assert wp_loss == pytest.approx((100.0 - wp_before) - (100.0 - wp_after))
    assert cpl == 250


def test_pv1_pv2_gap_and_forced_mate_flag() -> None:
    # Single PV or empty -> 0.0
    assert compute_pv1_pv2_win_prob_gap([], "white") == 0.0
    assert compute_pv1_pv2_win_prob_gap([75.0], "white") == 0.0
    # White mover: PV1 80%, PV2 55% -> gap 25.0
    assert compute_pv1_pv2_win_prob_gap([80.0, 55.0], "white") == pytest.approx(25.0)
    # Black mover: PV1 white 15% (black 85%), PV2 white 45% (black 55%) -> gap 30.0
    assert compute_pv1_pv2_win_prob_gap([15.0, 45.0], "black") == pytest.approx(30.0)

    assert mover_had_forced_mate(3, "white") is True
    assert mover_had_forced_mate(-3, "white") is False
    assert mover_had_forced_mate(-2, "black") is True
    assert mover_had_forced_mate(2, "black") is False
    assert mover_had_forced_mate(None, "white") is False


# ---------------------------------------------------------------------------
# FR-010: All 6 move classifications & tightened missed_opportunity boundaries
# ---------------------------------------------------------------------------


def test_classify_move_precedence_and_all_six_buckets() -> None:
    # 1. best via played == best, single legal move, or loss < 2.0
    assert (
        classify_move(
            played_uci="e2e4",
            best_move_uci="e2e4",
            legal_moves_count=20,
            win_prob_loss=18.0,
            win_prob_mover_before=70.0,
            win_prob_mover_after=52.0,
            pv1_pv2_win_prob_gap=0.0,
            mover_had_forced_mate_before=False,
        )
        == "best"
    )
    assert (
        classify_move(
            played_uci="a1a2",
            best_move_uci="a1b1",
            legal_moves_count=1,
            win_prob_loss=25.0,
            win_prob_mover_before=50.0,
            win_prob_mover_after=25.0,
            pv1_pv2_win_prob_gap=0.0,
            mover_had_forced_mate_before=False,
        )
        == "best"
    )
    assert (
        classify_move(
            played_uci="d2d4",
            best_move_uci="e2e4",
            legal_moves_count=20,
            win_prob_loss=1.99,
            win_prob_mover_before=55.0,
            win_prob_mover_after=53.01,
            pv1_pv2_win_prob_gap=1.0,
            mover_had_forced_mate_before=False,
        )
        == "best"
    )

    # 2. good: 2.0 <= loss < 5.0
    assert (
        classify_move(
            played_uci="d2d4",
            best_move_uci="e2e4",
            legal_moves_count=20,
            win_prob_loss=2.0,
            win_prob_mover_before=55.0,
            win_prob_mover_after=53.0,
            pv1_pv2_win_prob_gap=2.0,
            mover_had_forced_mate_before=False,
        )
        == "good"
    )

    # 3. Still decisively winning (+8.0 -> +6.0): small win-prob drop -> best/good, not blunder!
    wp_800 = win_prob_white_from_eval(800, None)
    wp_600 = win_prob_white_from_eval(600, None)
    assert (wp_800 - wp_600) < 5.0
    assert classify_move(
        played_uci="a2a3",
        best_move_uci="d5d6",
        legal_moves_count=25,
        win_prob_loss=wp_800 - wp_600,
        win_prob_mover_before=wp_800,
        win_prob_mover_after=wp_600,
        pv1_pv2_win_prob_gap=1.0,
        mover_had_forced_mate_before=False,
    ) in {"best", "good"}

    # 4. missed_opportunity via forced mate blown to still-good non-mate (wp_after >= 75 allowed!)
    assert (
        classify_move(
            played_uci="d1d2",
            best_move_uci="d1h5",
            legal_moves_count=25,
            win_prob_loss=18.0,
            win_prob_mover_before=100.0,
            win_prob_mover_after=82.0,
            pv1_pv2_win_prob_gap=20.0,
            mover_had_forced_mate_before=True,
        )
        == "missed_opportunity"
    )

    # 5. NOT missed_opportunity when NO forced mate and wp_after >= 75 -> falls through to mistake
    assert (
        classify_move(
            played_uci="d1d2",
            best_move_uci="d1h5",
            legal_moves_count=25,
            win_prob_loss=15.0,
            win_prob_mover_before=93.0,
            win_prob_mover_after=78.0,
            pv1_pv2_win_prob_gap=15.0,
            mover_had_forced_mate_before=False,
        )
        == "mistake"
    )

    # 6. missed_opportunity via winning advantage >= 75 slipping into [40, 75)
    assert (
        classify_move(
            played_uci="c2c3",
            best_move_uci="e5e6",
            legal_moves_count=25,
            win_prob_loss=28.0,
            win_prob_mover_before=80.0,
            win_prob_mover_after=52.0,
            pv1_pv2_win_prob_gap=5.0,
            mover_had_forced_mate_before=False,
        )
        == "missed_opportunity"
    )

    # 7. missed_opportunity via sharp unique win (gap >= 15 and before >= 65)
    assert (
        classify_move(
            played_uci="c2c3",
            best_move_uci="e5e6",
            legal_moves_count=25,
            win_prob_loss=18.0,
            win_prob_mover_before=66.0,
            win_prob_mover_after=48.0,
            pv1_pv2_win_prob_gap=16.0,
            mover_had_forced_mate_before=False,
        )
        == "missed_opportunity"
    )

    # 8. Collapse into lost position (wp_after < 40) is blunder, NOT missed_opportunity
    assert (
        classify_move(
            played_uci="c2c3",
            best_move_uci="e5e6",
            legal_moves_count=25,
            win_prob_loss=55.0,
            win_prob_mover_before=85.0,
            win_prob_mover_after=30.0,
            pv1_pv2_win_prob_gap=20.0,
            mover_had_forced_mate_before=False,
        )
        == "blunder"
    )

    # 9. inaccuracy: 5.0 <= loss < 10.0
    assert (
        classify_move(
            played_uci="a2a3",
            best_move_uci="e2e4",
            legal_moves_count=20,
            win_prob_loss=7.5,
            win_prob_mover_before=55.0,
            win_prob_mover_after=47.5,
            pv1_pv2_win_prob_gap=3.0,
            mover_had_forced_mate_before=False,
        )
        == "inaccuracy"
    )

    # 10. mistake (equal position): 10.0 <= loss < 20.0
    assert (
        classify_move(
            played_uci="a2a3",
            best_move_uci="e2e4",
            legal_moves_count=20,
            win_prob_loss=14.0,
            win_prob_mover_before=52.0,
            win_prob_mover_after=38.0,
            pv1_pv2_win_prob_gap=4.0,
            mover_had_forced_mate_before=False,
        )
        == "mistake"
    )

    # 11. blunder (equal position): loss >= 20.0
    assert (
        classify_move(
            played_uci="a2a3",
            best_move_uci="e2e4",
            legal_moves_count=20,
            win_prob_loss=24.0,
            win_prob_mover_before=52.0,
            win_prob_mover_after=28.0,
            pv1_pv2_win_prob_gap=4.0,
            mover_had_forced_mate_before=False,
        )
        == "blunder"
    )


# ---------------------------------------------------------------------------
# FR-011: Non-vacuous monotonic game phases
# ---------------------------------------------------------------------------


def test_detect_phase_opening_middlegame_endgame_and_monotonicity() -> None:
    # Start position -> opening
    assert detect_phase(chess.Board(), ply_number=1, previous_phase=None) == "opening"

    # Developed >= 6 non-pawn pieces at ply 11 -> middlegame (c)
    dev_board = chess.Board("r2qk2r/pppppppp/2n2n2/2b1b3/2B1B3/2N2N2/PPPPPPPP/R2QK2R w KQkq - 0 6")
    # 8 developed minors on non-starting ranks, full material (62 > 48)
    assert detect_phase(dev_board, ply_number=10, previous_phase="opening") == "opening"
    assert detect_phase(dev_board, ply_number=11, previous_phase="opening") == "middlegame"

    # Ply >= 21 triggers middlegame even with zero development
    assert detect_phase(chess.Board(), ply_number=21, previous_phase="opening") == "middlegame"

    # Queenless middlegame with 2R+2B+2N each (total material = 44 > 26): NOT endgame!
    queenless_mid = chess.Board(
        "rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNB1KBNR w KQkq - 0 10"
    )
    assert detect_phase(queenless_mid, ply_number=12, previous_phase="opening") == "middlegame"

    # Queenless endgame: 2R+1B vs 2R+1N (total material = 26 <= 26, no queens) -> endgame (a)
    queenless_end = chess.Board("r3k2r/ppp2ppp/2n5/8/8/2B5/PPP2PPP/R3K2R w KQkq - 0 25")
    assert detect_phase(queenless_end, ply_number=49, previous_phase="middlegame") == "endgame"

    # Endgame (c): Both sides have Q + 1 minor, 0 rooks, total = 24 <= 26 -> endgame!
    q_minor_end = chess.Board("4k3/ppp2ppp/2n1q3/8/8/2B1Q3/PPP2PPP/4K3 w - - 0 30")
    assert detect_phase(q_minor_end, ply_number=59, previous_phase="middlegame") == "endgame"

    # Counter-example to (c): White has Q + R (14), Black has Q (9), total = 23 <= 26,
    # NOT <= 20, and White has a rook -> stays middlegame!
    q_rook_mid = chess.Board("4k3/ppp2ppp/4q3/8/8/4Q3/PPP2PPP/R3K3 w - - 0 30")
    assert detect_phase(q_rook_mid, ply_number=59, previous_phase="middlegame") == "middlegame"

    # Endgame (b): total material <= 20 even with Q + R vs bare K (14 <= 20)
    q_rook_vs_k = chess.Board("4k3/8/8/8/8/4Q3/8/R3K3 w - - 0 40")
    assert detect_phase(q_rook_vs_k, ply_number=79, previous_phase="middlegame") == "endgame"

    # Monotonicity across pawn promotions: once endgame, never reverts even if board has 4 queens!
    assert detect_phase(chess.Board(), ply_number=90, previous_phase="endgame") == "endgame"
    assert detect_phase(chess.Board(), ply_number=15, previous_phase="middlegame") == "middlegame"


# ---------------------------------------------------------------------------
# FR-012: Critical moment selection
# ---------------------------------------------------------------------------


def test_is_critical_moment_rules_and_decided_guard() -> None:
    # Major turning point (loss >= 15) in contested game -> True
    assert (
        is_critical_moment(
            win_prob_white_before=55.0,
            win_prob_white_after=35.0,
            win_prob_loss=20.0,
            pv1_pv2_win_prob_gap=5.0,
            win_prob_mover_before=55.0,
        )
        is True
    )

    # Sharp single-resource decision (gap >= 20 and mover_before >= 25) -> True even if played best!
    assert (
        is_critical_moment(
            win_prob_white_before=45.0,
            win_prob_white_after=45.0,
            win_prob_loss=0.0,
            pv1_pv2_win_prob_gap=22.0,
            win_prob_mover_before=45.0,
        )
        is True
    )

    # Hopelessly decided position before AND after (>= 92 or <= 8) -> False
    assert (
        is_critical_moment(
            win_prob_white_before=98.0,
            win_prob_white_after=93.0,
            win_prob_loss=0.0,
            pv1_pv2_win_prob_gap=30.0,
            win_prob_mover_before=98.0,
        )
        is False
    )
    assert (
        is_critical_moment(
            win_prob_white_before=4.0,
            win_prob_white_after=7.0,
            win_prob_loss=0.0,
            pv1_pv2_win_prob_gap=35.0,
            win_prob_mover_before=96.0,
        )
        is False
    )

    # Routine quiet move -> False
    assert (
        is_critical_moment(
            win_prob_white_before=52.0,
            win_prob_white_after=50.0,
            win_prob_loss=2.0,
            pv1_pv2_win_prob_gap=4.0,
            win_prob_mover_before=52.0,
        )
        is False
    )


# ---------------------------------------------------------------------------
# FR-013: Time trouble tagging (Bullet/Blitz/Rapid/Daily/clockless/zero-base/inc)
# ---------------------------------------------------------------------------


def test_time_control_parsing_and_time_trouble() -> None:
    assert parse_time_control_seconds("180+2") == (180.0, 2.0)
    assert parse_time_control_seconds("600") == (600.0, 0.0)
    assert parse_time_control_seconds("0+5") == (None, 5.0)
    assert parse_time_control_seconds("1/259200") == (None, 0.0)

    # Daily & clockless always None
    assert compute_time_trouble("daily", "1/259200", 120.0, None) is None
    assert compute_time_trouble("blitz", "180+2", None, None) is None

    # Bullet 60+0 -> threshold = min(15, 0.2*60) = 12.0
    assert compute_time_trouble("bullet", "60", 12.0, 1.0) is True
    assert compute_time_trouble("bullet", "60", 12.1, 0.5) is False

    # Blitz 180+2 -> threshold = min(30, 0.15*180) = 27.0
    # Entered move at 26.0s, spent 0.5s, +2s inc -> post-move 27.5s, watermark 25.5s <= 27.0 -> True
    assert compute_time_trouble("blitz", "180+2", 27.5, 0.5) is True
    # Comfortable clock: 100s left, spent 2s -> False
    assert compute_time_trouble("blitz", "180+2", 100.0, 2.0) is False

    # Rapid 600+0 -> threshold = min(60, 0.10*600) = 60.0
    assert compute_time_trouble("rapid", "600", 59.9, 5.0) is True
    assert compute_time_trouble("rapid", "600", 65.0, 5.0) is False

    # Zero-base custom 0+5 blitz -> falls back to default 30.0 (NOT 0.0!)
    assert compute_time_trouble("blitz", "0+5", 25.0, 1.0) is True
    assert compute_time_trouble("blitz", "0+5", 45.0, 1.0) is False


# ---------------------------------------------------------------------------
# FR-014: Move accuracy & Game summary aggregation (0-ply, 1-ply, full game)
# ---------------------------------------------------------------------------


def test_move_accuracy_formula() -> None:
    assert move_accuracy_from_loss(0.0) == 100.0
    expected_10 = 103.1668 * math.exp(-0.04354 * 10.0) - 3.1669
    assert move_accuracy_from_loss(10.0) == pytest.approx(expected_10)
    assert move_accuracy_from_loss(100.0) == 0.0


def test_aggregate_game_summary_zero_ply_and_one_ply_and_extremes() -> None:
    # 0-ply game
    zero = aggregate_game_summary(
        player_color="white",
        time_class="blitz",
        engine_name="Stockfish 17.1",
        analysis_depth=14,
        multipv_count=3,
        initial_eval_cp=None,
        initial_eval_mate=None,
        initial_eval_win_prob_white=None,
        plies=[],
    )
    assert zero.analysis_depth == 0
    assert zero.initial_eval_cp is None
    assert zero.player_accuracy is None
    assert zero.opponent_accuracy is None
    assert zero.opening_accuracy is None
    assert zero.player_acpl is None
    assert zero.best_count == 0
    assert zero.time_trouble_moves_count is None
    assert zero.peak_win_prob is None
    assert zero.worst_win_prob is None
    assert zero.peak_advantage_cp is None
    assert zero.worst_deficit_cp is None

    # 1-ply game where White played 1. e4 and linked player is Black (0 player plies!)
    one_ply = aggregate_game_summary(
        player_color="black",
        time_class="rapid",
        engine_name="Stockfish 17.1",
        analysis_depth=14,
        multipv_count=3,
        initial_eval_cp=20,
        initial_eval_mate=None,
        initial_eval_win_prob_white=51.8,
        plies=[
            ScoredPlyInput(
                side_to_move="white",
                eval_cp=30,
                eval_mate=None,
                eval_win_prob_white=52.8,
                win_prob_loss=0.0,
                cpl=0,
                phase="opening",
                classification="best",
                is_critical=False,
                is_time_trouble=False,
            )
        ],
    )
    assert one_ply.player_accuracy is None
    assert one_ply.player_acpl is None
    assert one_ply.opponent_accuracy == pytest.approx(100.0)
    assert one_ply.opening_accuracy is None
    assert one_ply.time_trouble_moves_count is None
    assert one_ply.peak_win_prob == pytest.approx(47.2)
    assert one_ply.worst_win_prob == pytest.approx(47.2)
    assert one_ply.peak_advantage_cp == -30
    assert one_ply.worst_deficit_cp == -30

    # Multi-ply game as Black with forced mate and delivered checkmate extremes -> +-1000
    full = aggregate_game_summary(
        player_color="black",
        time_class="blitz",
        engine_name="Stockfish 17.1",
        analysis_depth=14,
        multipv_count=3,
        initial_eval_cp=15,
        initial_eval_mate=None,
        initial_eval_win_prob_white=51.4,
        plies=[
            ScoredPlyInput(
                side_to_move="white",
                eval_cp=400,
                eval_mate=None,
                eval_win_prob_white=81.3,
                win_prob_loss=0.0,
                cpl=0,
                phase="opening",
                classification="best",
                is_critical=False,
                is_time_trouble=False,
            ),
            ScoredPlyInput(
                side_to_move="black",
                eval_cp=-1200,
                eval_mate=None,
                eval_win_prob_white=1.2,
                win_prob_loss=0.0,
                cpl=0,
                phase="middlegame",
                classification="best",
                is_critical=True,
                is_time_trouble=True,
            ),
            ScoredPlyInput(
                side_to_move="white",
                eval_cp=None,
                eval_mate=-2,
                eval_win_prob_white=0.0,
                win_prob_loss=30.0,
                cpl=500,
                phase="endgame",
                classification="blunder",
                is_critical=True,
                is_time_trouble=False,
            ),
            ScoredPlyInput(
                side_to_move="black",
                eval_cp=None,
                eval_mate=0,
                eval_win_prob_white=0.0,
                win_prob_loss=0.0,
                cpl=0,
                phase="endgame",
                classification="best",
                is_critical=False,
                is_time_trouble=False,
            ),
        ],
    )
    assert full.player_accuracy == pytest.approx(100.0)
    assert full.opening_accuracy is None
    assert full.middlegame_accuracy == pytest.approx(100.0)
    assert full.endgame_accuracy == pytest.approx(100.0)
    assert full.player_acpl == pytest.approx(0.0)
    assert full.best_count == 2
    assert full.critical_moments_count == 1
    assert full.time_trouble_moves_count == 1
    assert full.tt_blunder_count == 0
    assert full.tt_mistake_count == 0
    assert full.tt_accuracy_sum == pytest.approx(100.0)
    assert full.normal_clock_moves_count == 1
    assert full.normal_clock_blunder_count == 0
    assert full.normal_clock_mistake_count == 0
    assert full.normal_clock_accuracy_sum == pytest.approx(100.0)
    assert full.peak_win_prob == pytest.approx(100.0)
    assert full.worst_win_prob == pytest.approx(18.7)
    assert full.peak_advantage_cp == 1000
    assert full.worst_deficit_cp == -400


def test_aggregate_game_summary_tt_and_normal_rollups_and_daily_exclusion() -> None:
    plies = [
        ScoredPlyInput(
            side_to_move="white",
            eval_cp=20,
            eval_mate=None,
            eval_win_prob_white=52.0,
            win_prob_loss=25.0,
            cpl=220,
            phase="middlegame",
            classification="blunder",
            is_critical=True,
            is_time_trouble=True,
        ),
        ScoredPlyInput(
            side_to_move="white",
            eval_cp=-10,
            eval_mate=None,
            eval_win_prob_white=49.0,
            win_prob_loss=12.0,
            cpl=90,
            phase="endgame",
            classification="mistake",
            is_critical=False,
            is_time_trouble=True,
        ),
        ScoredPlyInput(
            side_to_move="white",
            eval_cp=15,
            eval_mate=None,
            eval_win_prob_white=51.5,
            win_prob_loss=0.0,
            cpl=0,
            phase="opening",
            classification="best",
            is_critical=False,
            is_time_trouble=False,
        ),
    ]

    live = aggregate_game_summary(
        player_color="white",
        time_class="blitz",
        engine_name="Stockfish 17.1",
        analysis_depth=14,
        multipv_count=3,
        initial_eval_cp=15,
        initial_eval_mate=None,
        initial_eval_win_prob_white=51.4,
        plies=plies,
    )
    assert live.time_trouble_moves_count == 2
    assert live.tt_blunder_count == 1
    assert live.tt_mistake_count == 1
    assert live.tt_accuracy_sum == pytest.approx(
        move_accuracy_from_loss(25.0) + move_accuracy_from_loss(12.0)
    )
    assert live.normal_clock_moves_count == 1
    assert live.normal_clock_blunder_count == 0
    assert live.normal_clock_mistake_count == 0
    assert live.normal_clock_accuracy_sum == pytest.approx(100.0)

    daily = aggregate_game_summary(
        player_color="white",
        time_class="daily",
        engine_name="Stockfish 17.1",
        analysis_depth=14,
        multipv_count=3,
        initial_eval_cp=15,
        initial_eval_mate=None,
        initial_eval_win_prob_white=51.4,
        plies=plies,
    )
    assert daily.time_trouble_moves_count is None
    assert daily.tt_blunder_count is None
    assert daily.tt_accuracy_sum is None
    assert daily.normal_clock_moves_count is None
    assert daily.normal_clock_accuracy_sum is None
