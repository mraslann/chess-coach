"""Deterministic tests for Spec 006 pattern, error-nature & endgame classifier (T008).

Covers every P0-1, P0-2, P1-1, and P2-1 requirement plus all 6 strategic motifs, all 3
mutually exclusive error natures, false-positive traps, and endgame entry/final/WP parity.
"""

from __future__ import annotations

import chess

from app.analysis.patterns import (
    PATTERNS_VERSION,
    PatternPlyInput,
    classify_game_patterns_and_endgame,
)


def _make_single_ply_game(
    fen_before: str,
    played_uci: str,
    *,
    player_color: str = "white",
    best_move_uci: str | None = None,
    best_pv_san: list[str] | None = None,
    opp_reply_uci: str | None = None,
    opp_pv_san: list[str] | None = None,
    eval_cp_before: int | None = 0,
    eval_mate_before: int | None = None,
    wp_white_before: float = 50.0,
    eval_cp_after: int | None = -120,
    eval_mate_after: int | None = None,
    wp_white_after: float = 40.0,
    win_prob_loss: float = 10.0,
    phase: str = "middlegame",
    classification: str = "mistake",
    ply_number: int = 15,
) -> list[PatternPlyInput]:
    """Build a minimal valid 1-ply (final) or 2-ply (non-final) PatternPlyInput sequence."""
    b_prev = chess.Board(fen_before)
    mv = chess.Move.from_uci(played_uci)
    assert mv in b_prev.legal_moves, f"Illegal test move {played_uci} on {fen_before}"
    b_after = b_prev.copy(stack=False)
    b_after.push(mv)

    top_pvs = (
        [
            {
                "rank": 1,
                "move_uci": best_move_uci or "",
                "move_san": best_pv_san[0],
                "san_line": best_pv_san,
            }
        ]
        if best_pv_san
        else None
    )
    ply1 = PatternPlyInput(
        ply_number=ply_number,
        side_to_move=player_color,
        uci=played_uci,
        fen=b_after.fen(),
        eval_cp=eval_cp_after,
        eval_mate=eval_mate_after,
        eval_win_prob_white=wp_white_after,
        win_prob_loss=win_prob_loss,
        best_move_uci=best_move_uci,
        phase=phase,  # type: ignore[arg-type]
        classification=classification,
        top_pvs=top_pvs,
    )

    if opp_reply_uci is None and opp_pv_san is None:
        return [ply1]

    if opp_reply_uci is not None:
        omv = chess.Move.from_uci(opp_reply_uci)
    else:
        assert opp_pv_san is not None
        omv = b_after.parse_san(opp_pv_san[0])
    assert omv in b_after.legal_moves
    b_after2 = b_after.copy(stack=False)
    b_after2.push(omv)

    opp_top_pvs = (
        [{"rank": 1, "move_uci": omv.uci(), "move_san": opp_pv_san[0], "san_line": opp_pv_san}]
        if opp_pv_san
        else None
    )
    ply2 = PatternPlyInput(
        ply_number=ply_number + 1,
        side_to_move="black" if player_color == "white" else "white",
        uci=omv.uci(),
        fen=b_after2.fen(),
        eval_cp=eval_cp_after,
        eval_mate=eval_mate_after,
        eval_win_prob_white=wp_white_after,
        win_prob_loss=0.0,
        best_move_uci=omv.uci(),
        phase=phase,  # type: ignore[arg-type]
        classification="best",
        top_pvs=opp_top_pvs,
    )
    return [ply1, ply2]


def _pattern_keys(res, kind: str) -> list[str]:
    return [p.pattern_key for p in res.patterns if p.pattern_kind == kind]


# ---------------------------------------------------------------------------
# P0-1 & Error Nature tests
# ---------------------------------------------------------------------------


def test_p0_1_bishop_takes_knight_recaptured_is_quiet_positional_not_hung_piece() -> None:
    """P0-1 regression: B×N recaptured by P×B has net_opp_gain == 0 -> NOT tactical oversight."""
    # Open center (d & e files open/semi-open), White has 2 bishops, Black has bishop + knight on c6
    fen = "r1bq1rk1/ppp2ppp/2n2n2/1B2p3/4P3/2N2N2/PPP2PPP/R1BQ1RK1 w - - 0 8"
    plies = _make_single_ply_game(
        fen,
        "b5c6",  # Bxc6
        best_move_uci="f1e1",
        opp_pv_san=["bxc6", "Nxe5"],
        wp_white_before=54.0,
        wp_white_after=42.5,
        win_prob_loss=11.5,
        classification="mistake",
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=40,
        initial_eval_mate=None,
        initial_eval_win_prob_white=54.0,
        plies=plies,
    )
    assert res.patterns_version == PATTERNS_VERSION
    assert _pattern_keys(res, "error_nature") == ["quiet_positional_leak"]
    assert _pattern_keys(res, "strategic_motif") == ["gave_up_bishop_pair_open"]
    assert all(p.classification == "mistake" for p in res.patterns)
    assert res.tactical_oversight_count == 0
    assert res.positional_leak_count == 1

    # Option A severity guard: minor inaccuracy (5%-9.9%) still classifies error_nature,
    # but MUST NOT emit a strategic_motif habit row.
    mild_plies = _make_single_ply_game(
        fen,
        "b5c6",
        best_move_uci="f1e1",
        opp_pv_san=["bxc6", "Nxe5"],
        wp_white_before=54.0,
        wp_white_after=46.5,
        win_prob_loss=7.5,
        classification="inaccuracy",
    )
    mild_res = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=40,
        initial_eval_mate=None,
        initial_eval_win_prob_white=54.0,
        plies=mild_plies,
    )
    assert _pattern_keys(mild_res, "error_nature") == ["quiet_positional_leak"]
    assert _pattern_keys(mild_res, "strategic_motif") == []


def test_one_move_tactical_oversight_hung_piece_and_en_passant_subtraction() -> None:
    """Leaving a knight undefended triggers oversight; en passant recapture has net_opp_gain = 0."""
    # White plays a3 leaving Ne5 undefended for Bxe5 (net_opp_gain = 3 - 0 = 3 >= 2)
    fen = "r2q1rk1/ppp2ppp/2nb4/4N3/8/8/PPPP1PPP/RNBQ1RK1 w - - 0 10"
    plies = _make_single_ply_game(
        fen,
        "a2a3",
        best_move_uci="e5c6",
        opp_pv_san=["Bxe5"],
        wp_white_before=52.0,
        wp_white_after=25.0,
        win_prob_loss=27.0,
        classification="blunder",
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=20,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=plies,
    )
    assert _pattern_keys(res, "error_nature") == ["one_move_tactical_oversight"]
    assert _pattern_keys(res, "strategic_motif") == []

    # En passant capture (v_player_captured == 1) recaptured by pawn (opp_see_gain == 1) -> net = 0
    ep_fen = "r1bqk2r/pp2bppp/2n2n2/2ppP3/8/2N2N2/PPPP1PPP/R1BQKB1R w KQkq d6 0 7"
    ep_plies = _make_single_ply_game(
        ep_fen,
        "e5d6",  # exd6 e.p.
        best_move_uci="f1b5",
        opp_pv_san=["Bxd6"],
        wp_white_before=55.0,
        wp_white_after=46.0,
        win_prob_loss=9.0,
        classification="inaccuracy",
    )
    ep_res = classify_game_patterns_and_endgame(
        initial_fen=ep_fen,
        player_color="white",
        initial_eval_cp=50,
        initial_eval_mate=None,
        initial_eval_win_prob_white=55.0,
        plies=ep_plies,
    )
    assert _pattern_keys(ep_res, "error_nature") == ["quiet_positional_leak"]


def test_p2_1_mate_sign_white_vs_black_and_zero_excluded() -> None:
    """White mate-in-1..2 is -2..-1; Black mate-in-1..2 is +1..+2; eval_mate == 0 excluded."""
    # Black allows White mate-in-1 (eval_mate_after = +1 favors White -> opponent of Black)
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 b - - 0 30"
    plies_black = _make_single_ply_game(
        fen,
        "g7g6",
        player_color="black",
        best_move_uci="g8f8",
        opp_pv_san=["Rd8#"],
        wp_white_before=55.0,
        wp_white_after=100.0,
        eval_mate_before=None,
        eval_mate_after=1,
        win_prob_loss=45.0,
        classification="blunder",
    )
    res_b = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="black",
        initial_eval_cp=40,
        initial_eval_mate=None,
        initial_eval_win_prob_white=55.0,
        plies=plies_black,
    )
    assert _pattern_keys(res_b, "error_nature") == ["one_move_tactical_oversight"]

    # If eval_mate_after == 0 (never a mate-in-1..2 threat), must NOT trigger 1a
    plies_zero = _make_single_ply_game(
        fen,
        "g7g6",
        player_color="black",
        best_move_uci="g8f8",
        opp_pv_san=["Kf1"],
        wp_white_before=55.0,
        wp_white_after=70.0,
        eval_mate_before=None,
        eval_mate_after=0,
        win_prob_loss=15.0,
        classification="mistake",
    )
    res_z = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="black",
        initial_eval_cp=40,
        initial_eval_mate=None,
        initial_eval_win_prob_white=55.0,
        plies=plies_zero,
    )
    assert _pattern_keys(res_z, "error_nature") == ["deeper_calculation_error"]


def test_p1_1_final_ply_fallback_and_malformed_san_line_safety() -> None:
    """k == N final-ply blunder detects mate-in-1 on B_N; bad san_line never crashes."""
    # Final ply (no ply 2): Black plays a7a6 leaving back-rank Rd8# on B_N
    fen = "6k1/p4ppp/8/8/8/8/5PPP/3R2K1 b - - 0 30"
    final_plies = _make_single_ply_game(
        fen,
        "a7a6",
        player_color="black",
        best_move_uci="g7g6",
        wp_white_before=50.0,
        wp_white_after=100.0,
        eval_mate_after=None,  # Even without eval_mate, B_N mate-in-1 fallback catches it!
        win_prob_loss=50.0,
        classification="blunder",
    )
    res_final = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="black",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=final_plies,
    )
    assert _pattern_keys(res_final, "error_nature") == ["one_move_tactical_oversight"]

    # Malformed / short san_line in top_pvs never raises
    b = chess.Board("r1bqkbnr/pppppppp/2n5/8/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
    b1 = b.copy(stack=False)
    b1.push_uci("a2a3")
    b2 = b1.copy(stack=False)
    b2.push_uci("e7e5")
    bad_pv_plies = [
        PatternPlyInput(
            ply_number=5,
            side_to_move="white",
            uci="a2a3",
            fen=b1.fen(),
            eval_cp=-80,
            eval_mate=None,
            eval_win_prob_white=42.0,
            win_prob_loss=8.0,
            best_move_uci="d2d4",
            phase="opening",
            classification="inaccuracy",
            top_pvs=[{"rank": 1, "san_line": ["INVALID_SAN!!", "??"]}],
        ),
        PatternPlyInput(
            ply_number=6,
            side_to_move="black",
            uci="e7e5",
            fen=b2.fen(),
            eval_cp=-80,
            eval_mate=None,
            eval_win_prob_white=42.0,
            win_prob_loss=0.0,
            best_move_uci="e7e5",
            phase="opening",
            classification="best",
            top_pvs=[{"rank": 1, "san_line": ["Zzz99+", "bad"]}],
        ),
    ]
    res_bad = classify_game_patterns_and_endgame(
        initial_fen=b.fen(),
        player_color="white",
        initial_eval_cp=10,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=bad_pv_plies,
    )
    assert len(_pattern_keys(res_bad, "error_nature")) == 1


def test_one_move_check_fork_and_deeper_calculation_error() -> None:
    """1-move check-fork (opp_pv[0] check -> opp_pv[2] wins >=3 piece) vs 2+ move blunder."""
    # White king on e1, truly loose White knight on g4 (e2 blocks Qd1), f4 pushed -> Qh4+ g3 Qxg4!
    fork_fen = "rnbqkbnr/pppp1ppp/8/4p3/5PN1/8/PPPPP1PP/RNBQKB1R w KQkq - 0 5"
    plies = _make_single_ply_game(
        fork_fen,
        "a2a3",
        best_move_uci="g4f2",
        opp_pv_san=["Qh4+", "g3", "Qxg4"],
        wp_white_before=50.0,
        wp_white_after=15.0,
        win_prob_loss=35.0,
        classification="blunder",
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=fork_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies,
    )
    assert _pattern_keys(res, "error_nature") == ["one_move_tactical_oversight"]

    # Deeper calculation error: blunder >= 20% loss with quiet opponent reply & no strategic motif
    deep_fen = "r2q1rk1/pp2bppp/2n1bn2/2pp4/3P4/2NBPN2/PP3PPP/R1BQ1RK1 w - - 0 10"
    deep_plies = _make_single_ply_game(
        deep_fen,
        "b2b3",
        best_move_uci="d4c5",
        opp_pv_san=["Rc8"],
        wp_white_before=55.0,
        wp_white_after=30.0,
        win_prob_loss=25.0,
        classification="blunder",
    )
    deep_res = classify_game_patterns_and_endgame(
        initial_fen=deep_fen,
        player_color="white",
        initial_eval_cp=40,
        initial_eval_mate=None,
        initial_eval_win_prob_white=55.0,
        plies=deep_plies,
    )
    assert _pattern_keys(deep_res, "error_nature") == ["deeper_calculation_error"]


# ---------------------------------------------------------------------------
# All 6 Strategic Motifs + False-Positive Traps (P0-2, P2-1)
# ---------------------------------------------------------------------------


def test_gave_up_bishop_pair_traps_closed_center_and_hanging_knight() -> None:
    """Closed locked center (>1 locked central pawn pairs) and hanging knight do NOT trigger."""
    # Closed center: c4/c5, d4/d5, e4/e5 locked (3 locked pairs!)
    closed_fen = "r1bq1rk1/pp3ppp/2n2n2/1Bppp3/2PPP3/2N2N2/PP3PPP/R1BQ1RK1 w - - 0 10"
    res_closed = classify_game_patterns_and_endgame(
        initial_fen=closed_fen,
        player_color="white",
        initial_eval_cp=30,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=_make_single_ply_game(
            closed_fen,
            "b5c6",
            best_move_uci="f1e1",
            opp_pv_san=["bxc6"],
            wp_white_before=52.0,
            wp_white_after=44.0,
            win_prob_loss=8.0,
            classification="inaccuracy",
        ),
    )
    assert "gave_up_bishop_pair_open" not in _pattern_keys(res_closed, "strategic_motif")

    # Exact hanging knight captured by bishop (Bb2 -> Bxe5 with zero recapture on e5)
    hang_fen_b2 = "r1bq1rk1/ppp2ppp/8/4n3/8/5N2/PB3PPP/R2QKB1R w KQ - 0 10"
    res_hang = classify_game_patterns_and_endgame(
        initial_fen=hang_fen_b2,
        player_color="white",
        initial_eval_cp=200,
        initial_eval_mate=None,
        initial_eval_win_prob_white=72.0,
        plies=_make_single_ply_game(
            hang_fen_b2,
            "b2e5",
            best_move_uci="f3e5",
            opp_pv_san=["Re8"],
            wp_white_before=72.0,
            wp_white_after=64.0,
            win_prob_loss=8.0,
            classification="inaccuracy",
        ),
    )
    assert "gave_up_bishop_pair_open" not in _pattern_keys(res_hang, "strategic_motif")


def test_weakened_castled_king_black_ranks_luft_guard_and_trapped_corner_rook() -> None:
    """Black castled g7->g5 triggers; necessary luft excluded; uncastled Kf8+Rh8 excluded (P2-1)."""
    # Positive Black case: castled kingside, pushes g7->g5 while White has Q+R+B attacking force
    black_fen = "r2q1rk1/ppp2ppp/2n1bn2/3pp3/3PP3/2N1BN2/PPP2PPP/R2Q1RK1 b - - 0 9"
    res_pos = classify_game_patterns_and_endgame(
        initial_fen=black_fen,
        player_color="black",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=_make_single_ply_game(
            black_fen,
            "g7g5",
            player_color="black",
            best_move_uci="f8e8",
            opp_pv_san=["Nxg5"],
            wp_white_before=50.0,
            wp_white_after=62.0,
            win_prob_loss=12.0,
            classification="mistake",
        ),
    )
    assert "weakened_castled_king" in _pattern_keys(res_pos, "strategic_motif")

    # Necessary luft guard: engine #1 also pushes h7->h6 on same wing -> excluded!
    res_luft = classify_game_patterns_and_endgame(
        initial_fen=black_fen,
        player_color="black",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=_make_single_ply_game(
            black_fen,
            "g7g6",
            player_color="black",
            best_move_uci="h7h6",
            opp_pv_san=["Qd2"],
            wp_white_before=50.0,
            wp_white_after=58.0,
            win_prob_loss=8.0,
            classification="inaccuracy",
        ),
    )
    assert "weakened_castled_king" not in _pattern_keys(res_luft, "strategic_motif")

    # P2-1 trapped corner rook guard: uncastled Kf8 with Rh8 trapped on h8 -> NOT castled!
    trapped_fen = "r2q1k1r/ppp2ppp/2n1bn2/3pp3/3PP3/2N1BN2/PPP2PPP/R2Q1RK1 b - - 0 9"
    res_trapped = classify_game_patterns_and_endgame(
        initial_fen=trapped_fen,
        player_color="black",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=_make_single_ply_game(
            trapped_fen,
            "g7g5",
            player_color="black",
            best_move_uci="f8g8",
            opp_pv_san=["Qd2"],
            wp_white_before=50.0,
            wp_white_after=60.0,
            win_prob_loss=10.0,
            classification="mistake",
        ),
    )
    assert "weakened_castled_king" not in _pattern_keys(res_trapped, "strategic_motif")


def test_p0_2_traded_down_when_behind_and_any_equal_trade_guard() -> None:
    """Trading queens when behind triggers; suppressed if engine #1 is ANY equal non-pawn trade."""
    fen = "3r1rk1/ppp2ppp/2n5/3q4/3Q4/2N5/PPP2PPP/R4RK1 w - - 0 18"
    res_pos = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=-200,
        initial_eval_mate=None,
        initial_eval_win_prob_white=30.0,
        plies=_make_single_ply_game(
            fen,
            "d4d5",
            best_move_uci="d4e4",
            opp_pv_san=["Rxd5"],
            wp_white_before=30.0,
            wp_white_after=18.5,
            win_prob_loss=11.5,
            classification="mistake",
        ),
    )
    assert "traded_down_when_behind" in _pattern_keys(res_pos, "strategic_motif")

    # P0-2 trap: best_move is ANOTHER equal non-pawn trade (R×R while player played B×N)
    fen2 = "3r1rk1/ppp2ppp/2n5/1B6/8/8/PPP2PPP/3R1RK1 w - - 0 20"
    res_trap = classify_game_patterns_and_endgame(
        initial_fen=fen2,
        player_color="white",
        initial_eval_cp=-200,
        initial_eval_mate=None,
        initial_eval_win_prob_white=30.0,
        plies=_make_single_ply_game(
            fen2,
            "b5c6",
            best_move_uci="d1d8",
            opp_pv_san=["bxc6"],
            wp_white_before=30.0,
            wp_white_after=19.0,
            win_prob_loss=11.0,
            classification="mistake",
        ),
    )
    assert "traded_down_when_behind" not in _pattern_keys(res_trap, "strategic_motif")


def test_p0_2_avoided_simplification_when_ahead_requires_equal_trade_best_move() -> None:
    """Ahead >= 75%: triggers on equal Q×Q best_move; NOT when best grabs free queen."""
    fen = "3r1rk1/ppp2ppp/8/3q4/3Q4/8/PPP2PPP/3R1RK1 w - - 0 22"
    res_pos = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=320,
        initial_eval_mate=None,
        initial_eval_win_prob_white=80.0,
        plies=_make_single_ply_game(
            fen,
            "d4e3",  # avoided Qxd5
            best_move_uci="d4d5",  # Q×Q with Rd8xd5 recapture
            opp_pv_san=["Rfe8"],  # quiet improving reply (no hung pawn oversight)
            wp_white_before=80.0,
            wp_white_after=70.0,
            win_prob_loss=10.0,
            classification="mistake",
        ),
    )
    assert "avoided_simplification_when_ahead" in _pattern_keys(res_pos, "strategic_motif")

    # Trap: best_move captures a free undefended queen -> tactical miss, NOT simplification motif
    free_q_fen = "5rk1/ppp2ppp/8/3q4/3Q4/8/PPP2PPP/3R1RK1 w - - 0 22"
    res_trap = classify_game_patterns_and_endgame(
        initial_fen=free_q_fen,
        player_color="white",
        initial_eval_cp=320,
        initial_eval_mate=None,
        initial_eval_win_prob_white=80.0,
        plies=_make_single_ply_game(
            free_q_fen,
            "d4e3",
            best_move_uci="d4d5",
            opp_pv_san=["Rfe8"],
            wp_white_before=80.0,
            wp_white_after=70.0,
            win_prob_loss=10.0,
            classification="mistake",
        ),
    )
    assert "avoided_simplification_when_ahead" not in _pattern_keys(res_trap, "strategic_motif")


def test_p0_2_bad_endgame_transition_checks_post_recapture_and_best_move_guard() -> None:
    """Q×Q crossing middlegame->endgame after Rxd5 triggers; suppressed if best also enters."""
    # Pre-move: Q+Q+R+R+B+N = 34 (middlegame). After Qxd5 Rxd5 -> R+R+B+N = 16 (ENDGAME!).
    fen = "3r2k1/ppp2ppp/2n5/3q4/3Q4/2B5/PPP2PPP/3R2K1 w - - 0 24"
    res_pos = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=30,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=_make_single_ply_game(
            fen,
            "d4d5",
            best_move_uci="d4g4",
            opp_pv_san=["Rxd5"],
            wp_white_before=52.0,
            wp_white_after=40.0,
            win_prob_loss=12.0,
            phase="middlegame",
            classification="mistake",
        ),
    )
    assert "bad_endgame_transition" in _pattern_keys(res_pos, "strategic_motif")

    # P0-2 trap: best_move is ALSO an equal-value endgame-entering trade (R×R: 29 -> 19)
    fen_both = "3r1rk1/ppp2ppp/2b2n2/8/8/2B5/PPP2PPP/3R1RK1 w - - 0 24"
    res_trap = classify_game_patterns_and_endgame(
        initial_fen=fen_both,
        player_color="white",
        initial_eval_cp=20,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=_make_single_ply_game(
            fen_both,
            "c3f6",
            best_move_uci="d1d8",
            opp_pv_san=["gxf6"],
            wp_white_before=52.0,
            wp_white_after=42.0,
            win_prob_loss=10.0,
            phase="middlegame",
            classification="mistake",
        ),
    )
    assert "bad_endgame_transition" not in _pattern_keys(res_trap, "strategic_motif")


def test_delayed_development_or_castling_and_good_move_guard() -> None:
    """Early queen sortie while uncastled triggers at mistake+; good/inaccuracy never."""
    fen = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    res = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=30,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=_make_single_ply_game(
            fen,
            "d1e2",  # early Queen move instead of Bf1->b5 / Nc3 / d4
            best_move_uci="f1b5",
            opp_pv_san=["Nf6"],
            wp_white_before=52.0,
            wp_white_after=40.5,
            win_prob_loss=11.5,
            phase="opening",
            classification="mistake",
            ply_number=5,
        ),
    )
    assert "delayed_development_or_castling" in _pattern_keys(res, "strategic_motif")

    # Good/best move guard: NEVER emit any pattern rows
    res_good = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=30,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=_make_single_ply_game(
            fen,
            "d1e2",
            best_move_uci="f1b5",
            opp_pv_san=["Nf6"],
            wp_white_before=52.0,
            wp_white_after=49.0,
            win_prob_loss=3.0,
            phase="opening",
            classification="good",
            ply_number=5,
        ),
    )
    assert res_good.patterns == ()


def test_endgame_entry_final_monotonic_and_endgame_only_peak_worst_wp() -> None:
    """Middlegame winning swing must NOT inflate endgame_peak_wp; late promotion stays monotonic."""
    # Ply 1 (middlegame): White was winning 92%, slips to 50% entering a Pawn endgame on ply 2!
    # Ply 2 (endgame, first_endgame_ply=2): Pawn endgame B_{k-1} is K+P vs K+P -> entry_type='Pawn'.
    # Ply 3 (endgame): White promotes a7->a8=Q -> final_type='Queen' (NEVER 'Non-endgame'!).
    b0 = chess.Board("8/P5k1/8/8/8/8/6PP/6K1 w - - 0 40")
    b1 = b0.copy(stack=False)
    b1.push_uci("g1f2")  # ply 1 (middlegame label to test middlegame WP exclusion)
    b2 = b1.copy(stack=False)
    b2.push_uci("g7f6")  # ply 2 (first endgame ply; B_{k-1} = b1 = Pawn endgame, WP=50%)
    b3 = b2.copy(stack=False)
    b3.push_uci("a7a8q")  # ply 3 (promotes to Queen -> final_type='Queen', WP=90%)

    plies = [
        PatternPlyInput(
            ply_number=1,
            side_to_move="white",
            uci="g1f2",
            fen=b1.fen(),
            eval_cp=0,
            eval_mate=None,
            eval_win_prob_white=50.0,  # B_{k-1} at endgame entry is 50%
            win_prob_loss=0.0,
            best_move_uci="g1f2",
            phase="middlegame",
            classification="best",
        ),
        PatternPlyInput(
            ply_number=2,
            side_to_move="black",
            uci="g7f6",
            fen=b2.fen(),
            eval_cp=50,
            eval_mate=None,
            eval_win_prob_white=55.0,
            win_prob_loss=0.0,
            best_move_uci="g7f6",
            phase="endgame",
            classification="best",
        ),
        PatternPlyInput(
            ply_number=3,
            side_to_move="white",
            uci="a7a8q",
            fen=b3.fen(),
            eval_cp=500,
            eval_mate=None,
            eval_win_prob_white=88.0,
            win_prob_loss=0.0,
            best_move_uci="a7a8q",
            phase="endgame",
            classification="best",
        ),
    ]
    res = classify_game_patterns_and_endgame(
        initial_fen=b0.fen(),
        player_color="white",
        initial_eval_cp=800,
        initial_eval_mate=None,
        # Middlegame initial WP=95% must NOT leak into endgame_peak_wp!
        initial_eval_win_prob_white=95.0,
        plies=plies,
    )
    assert res.endgame_entry_type == "Pawn"
    assert res.endgame_final_type == "Queen"
    assert res.endgame_entry_ply == 2
    assert res.endgame_peak_wp == 88.0  # Max over {50.0, 55.0, 88.0}, NOT 95.0!
    assert res.endgame_worst_wp == 50.0


def test_p2_1_see_promotion_capture_includes_promotion_gain() -> None:
    """P2-1: exd8=Q recaptured by Rxd8 must evaluate to +4 (5 + (9-1) - 9), NOT -4."""
    from app.analysis.patterns import _see_gain_for_capture

    # White pawn on e7 captures Black rook on d8 promoting to Q; Black rook on a8 recaptures Rxd8.
    board = chess.Board("r2r2k1/4Pppp/8/8/8/8/5PPP/6K1 w - - 0 30")
    promo_cap = chess.Move.from_uci("e7d8q")
    assert _see_gain_for_capture(board, promo_cap) == 4


def test_p2_3_delayed_development_uses_board_fullmove_number() -> None:
    """P2-3: Custom starting FEN with fullmove_number=20 at ply_number=1 must NOT trigger
    delayed_development_or_castling."""
    # Uncastled White king with undeveloped minors, but fullmove_number=20 in FEN!
    fen_late = "r1bqk2r/pppp1ppp/2n2n2/2b1p3/4P3/3P4/PPP2PPP/RNBQKBNR w KQkq - 0 20"
    plies = _make_single_ply_game(
        fen_late,
        "a2a3",
        player_color="white",
        best_move_uci="g1f3",
        best_pv_san=["Nf3", "O-O"],
        eval_cp_before=20,
        eval_cp_after=-70,
        wp_white_before=52.0,
        wp_white_after=42.0,
        win_prob_loss=10.0,
        phase="opening",
        ply_number=1,
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=fen_late,
        player_color="white",
        initial_eval_cp=20,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        plies=plies,
    )
    motifs = {p.pattern_key for p in res.patterns if p.pattern_kind == "strategic_motif"}
    assert "delayed_development_or_castling" not in motifs
