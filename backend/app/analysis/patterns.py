"""100% deterministic error-nature, strategic-motif, and endgame classifier (Spec 006).

Runs purely in Python + `python-chess` from persisted move evaluations/PVs with ZERO Stockfish
calls and strict live-vs-backfill bit-for-bit parity (FR-001, FR-002, FR-004, FR-005).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import chess

from app.analysis.scoring import (
    GamePhase,
    capped_side_cp,
    detect_phase,
    win_prob_for_side,
)
from app.coaching.endgame import EndgameType, classify_game_endgame

PATTERNS_VERSION = 3
STRATEGIC_MOTIF_MIN_WIN_PROB_LOSS = 10.0

ErrorNatureKey = Literal[
    "one_move_tactical_oversight",
    "quiet_positional_leak",
    "deeper_calculation_error",
]
StrategicMotifKey = Literal[
    "gave_up_bishop_pair_open",
    "weakened_castled_king",
    "traded_down_when_behind",
    "avoided_simplification_when_ahead",
    "bad_endgame_transition",
    "delayed_development_or_castling",
]
TacticalMotifKey = Literal[
    "missed_or_allowed_mate",
    "back_rank_weakness",
    "hung_piece",
    "fork_or_double_attack",
]
PatternKind = Literal["error_nature", "strategic_motif", "tactical_motif"]

ERROR_CLASSIFICATIONS = frozenset({"inaccuracy", "mistake", "blunder", "missed_opportunity"})
SEVERE_ERROR_CLASSIFICATIONS = frozenset({"mistake", "blunder", "missed_opportunity"})
NON_PAWN_PIECE_TYPES = frozenset({chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN})

_PIECE_VALUES: dict[int, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

_CENTRAL_FILES = (2, 3, 4, 5)  # c, d, e, f
_FLANK_FILES = frozenset({0, 1, 6, 7})  # a, b, g, h
_KINGSIDE_FILES = frozenset({5, 6, 7})  # f, g, h
_QUEENSIDE_FILES = frozenset({0, 1, 2})  # a, b, c


@dataclass(frozen=True)
class PatternPlyInput:
    """Canonical stored-ply fields consumed identically by live analysis and backfill (P1-1)."""

    ply_number: int
    side_to_move: str
    uci: str
    fen: str
    eval_cp: int | None
    eval_mate: int | None
    eval_win_prob_white: float | None
    win_prob_loss: float | None
    best_move_uci: str | None
    phase: GamePhase | None
    classification: str | None
    top_pvs: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class DetectedPatternRow:
    """Single deterministic row ready for persistence in `game_error_patterns`."""

    ply_number: int
    pattern_kind: PatternKind
    pattern_key: str
    phase: GamePhase
    win_prob_loss: float
    classification: str | None = None


@dataclass(frozen=True)
class GamePatternsAndEndgameResult:
    """Complete deterministic Spec 006 summary & per-ply pattern rows for one analyzed game."""

    endgame_entry_type: EndgameType
    endgame_final_type: EndgameType
    endgame_entry_ply: int | None
    endgame_peak_wp: float | None
    endgame_worst_wp: float | None
    tactical_oversight_count: int
    positional_leak_count: int
    calculation_error_count: int
    patterns_version: int
    patterns: tuple[DetectedPatternRow, ...]


def _piece_value(piece_type: int | None) -> int:
    if piece_type is None:
        return 0
    return _PIECE_VALUES.get(piece_type, 0)


def _captured_value_on_move(board: chess.Board, move: chess.Move) -> int:
    """Material value captured by `move` on `board` (`1` for en passant, `0` for non-captures)."""
    if board.is_en_passant(move):
        return 1
    if not board.is_capture(move):
        return 0
    return _piece_value(board.piece_type_at(move.to_square))


def _opp_mate_in_1_or_2(eval_mate: int | None, player_color: str) -> bool:
    """True iff `eval_mate` gives the opponent forced mate in 1 or 2 (strictly excluding 0)."""
    if eval_mate is None or eval_mate == 0:
        return False
    if player_color == "white":
        return -2 <= eval_mate <= -1
    return 1 <= eval_mate <= 2


def _mover_mate_in_1_or_2(eval_mate: int | None, player_color: str) -> bool:
    """True iff `eval_mate` gives the player forced mate in 1 or 2 (strictly excluding 0)."""
    if eval_mate is None or eval_mate == 0:
        return False
    if player_color == "white":
        return 1 <= eval_mate <= 2
    return -2 <= eval_mate <= -1


def _extract_top_pv_san_line(top_pvs: list[dict[str, Any]] | None) -> list[str]:
    if not top_pvs or not isinstance(top_pvs, list):
        return []
    first = top_pvs[0]
    if not isinstance(first, dict):
        return []
    san_line = first.get("san_line")
    if not isinstance(san_line, list):
        return []
    return [str(tok).strip() for tok in san_line if isinstance(tok, str) and tok.strip()]


def _safe_parse_san(board: chess.Board, token: str) -> chess.Move | None:
    try:
        mv = board.parse_san(token)
    except ValueError:
        return None
    return mv if mv in board.legal_moves else None


def _safe_parse_uci(board: chess.Board, uci: str | None) -> chess.Move | None:
    if not uci:
        return None
    try:
        mv = chess.Move.from_uci(uci.strip().lower())
    except ValueError:
        return None
    return mv if mv in board.legal_moves else None


def _lowest_legal_recapture(board: chess.Board, target_sq: int) -> chess.Move | None:
    """Return the lowest-value legal capture onto `target_sq` (King highest cost=100)."""
    best_move: chess.Move | None = None
    best_cost = 999
    for mv in board.legal_moves:
        if mv.to_square != target_sq or not board.is_capture(mv):
            continue
        pt = board.piece_type_at(mv.from_square)
        cost = 100 if pt == chess.KING else _piece_value(pt)
        if mv.promotion is not None:
            # Prefer queen promotions on recapture ties
            cost = max(0, cost - 1) if mv.promotion == chess.QUEEN else cost
        if cost < best_cost:
            best_cost = cost
            best_move = mv
    return best_move


def _has_legal_recapture(board: chess.Board, target_sq: int) -> bool:
    return any(mv.to_square == target_sq and board.is_capture(mv) for mv in board.legal_moves)


def _move_material_gain(board: chess.Board, move: chess.Move) -> int:
    """Immediate material gain of `move` on `board`, including promotion upgrade delta (P2-1)."""
    gain = _captured_value_on_move(board, move)
    if move.promotion is not None:
        gain += _piece_value(move.promotion) - 1
    return gain


def _see_gain_for_capture(
    board: chess.Board,
    capture_move: chess.Move,
    pv_san_tail: list[str] | None = None,
) -> int:
    """Static Exchange Evaluation (SEE) gain for the side playing `capture_move` on `board`."""
    if not board.is_capture(capture_move):
        return 0

    sq = capture_move.to_square
    work = board.copy(stack=False)
    gains: list[int] = [_move_material_gain(work, capture_move)]
    work.push(capture_move)

    pv_idx = 0
    pv_tokens = pv_san_tail or []
    for _ in range(12):
        recap: chess.Move | None = None
        if pv_idx < len(pv_tokens):
            cand = _safe_parse_san(work, pv_tokens[pv_idx])
            if cand is not None and cand.to_square == sq and work.is_capture(cand):
                recap = cand
                pv_idx += 1
        if recap is None:
            recap = _lowest_legal_recapture(work, sq)
        if recap is None:
            break
        gains.append(_move_material_gain(work, recap))
        work.push(recap)

    # Negamax stand-pat backwards pass: side may stop recapturing at any depth >= 1
    running = 0
    for idx in range(len(gains) - 1, 0, -1):
        running = max(0, gains[idx] - running)
    return gains[0] - running


def _is_equal_non_pawn_trade(board: chess.Board, move: chess.Move) -> bool:
    """True iff `move` captures an equal-value non-pawn piece with a non-pawn piece."""
    if not board.is_capture(move) or board.is_en_passant(move):
        return False
    mover_pt = board.piece_type_at(move.from_square)
    cap_pt = board.piece_type_at(move.to_square)
    if mover_pt not in NON_PAWN_PIECE_TYPES or cap_pt not in NON_PAWN_PIECE_TYPES:
        return False
    return _piece_value(mover_pt) == _piece_value(cap_pt)


def _is_equal_trade_with_recapture(board: chess.Board, move: chess.Move) -> bool:
    if not _is_equal_non_pawn_trade(board, move):
        return False
    after = board.copy(stack=False)
    after.push(move)
    return _has_legal_recapture(after, move.to_square)


def _crosses_into_endgame_via_trade(
    board_prev: chess.Board,
    move: chess.Move,
    ply_number: int,
    actual_next_uci: str | None = None,
) -> bool:
    """True iff pushing `move` (or the immediate recapture on `move.to_square`) enters endgame."""
    after = board_prev.copy(stack=False)
    after.push(move)
    if detect_phase(after, ply_number + 1, previous_phase="middlegame") == "endgame":
        return True

    recap: chess.Move | None = None
    if actual_next_uci:
        cand = _safe_parse_uci(after, actual_next_uci)
        if cand is not None and cand.to_square == move.to_square and after.is_capture(cand):
            recap = cand
    if recap is None:
        recap = _lowest_legal_recapture(after, move.to_square)
    if recap is None:
        return False
    after.push(recap)
    return detect_phase(after, ply_number + 2, previous_phase="middlegame") == "endgame"


def _is_open_or_semi_open_board(board: chess.Board) -> bool:
    """True iff center is not locked (<=1 locked pair + open/semi-open or <=14 pawns)."""
    white_pawns = board.pieces_mask(chess.PAWN, chess.WHITE)
    black_pawns = board.pieces_mask(chess.PAWN, chess.BLACK)
    total_pawns = chess.popcount(white_pawns) + chess.popcount(black_pawns)

    locked_central_pairs = 0
    open_or_semi_open_central = 0
    for f_idx in _CENTRAL_FILES:
        file_mask = chess.BB_FILES[f_idx]
        w_file = white_pawns & file_mask
        b_file = black_pawns & file_mask
        if not w_file or not b_file:
            open_or_semi_open_central += 1
            continue
        for w_sq in chess.SquareSet(w_file):
            ahead_sq = w_sq + 8
            if ahead_sq < 64 and (chess.BB_SQUARES[ahead_sq] & b_file):
                locked_central_pairs += 1
                break

    if locked_central_pairs > 1:
        return False
    return open_or_semi_open_central >= 1 or total_pawns <= 14


def _castled_king_wing(
    board: chess.Board, color: chess.Color
) -> Literal["kingside", "queenside"] | None:
    """Return 'kingside'/'queenside' iff king is genuinely tucked on a castled wing (P2-1)."""
    king_sq = board.king(color)
    if king_sq is None:
        return None
    k_file = chess.square_file(king_sq)
    k_rank = chess.square_rank(king_sq)
    back_ranks = (0, 1) if color == chess.WHITE else (6, 7)
    back_rank = 0 if color == chess.WHITE else 7
    if k_rank not in back_ranks:
        return None

    friendly_rooks = board.pieces_mask(chess.ROOK, color)

    if k_file in _KINGSIDE_FILES and not board.has_kingside_castling_rights(color):
        # P2-1 guard: exclude uncastled Kf1/Kf8 with a friendly rook trapped in g1/h1 (g8/h8)
        if k_file == 5 and k_rank == back_rank:
            trapped_mask = chess.BB_SQUARES[chess.square(6, back_rank)] | chess.BB_SQUARES[
                chess.square(7, back_rank)
            ]
            if friendly_rooks & trapped_mask:
                return None
        return "kingside"

    if k_file in _QUEENSIDE_FILES and not board.has_queenside_castling_rights(color):
        # Symmetric queenside trapped corner rook guard: Kc1/Kc8 with rook trapped on a1/b1 (a8/b8)
        if k_file == 2 and k_rank == back_rank:
            trapped_mask = chess.BB_SQUARES[chess.square(0, back_rank)] | chess.BB_SQUARES[
                chess.square(1, back_rank)
            ]
            if friendly_rooks & trapped_mask:
                return None
        return "queenside"

    return None


def _opp_non_pawn_material(board: chess.Board, opp_color: chess.Color) -> int:
    total = 0
    for pt in NON_PAWN_PIECE_TYPES:
        total += len(board.pieces(pt, opp_color)) * _piece_value(pt)
    return total


def _pv_has_double_attack(board: chess.Board, pv_san: list[str]) -> bool:
    """True iff `pv_san[0..2]` executes a tightened 1-move check-fork or non-capture double attack.

    Guards (P0-3):
    - `m0` either gives check or is a non-capture move, and from `m0.to_square` immediately
      attacks >= 2 distinct enemy high-value pieces (non-pawn pieces worth >= 3 or King).
    - `m2` originates from `m0.to_square`, captures one of those >= 2 attacked high-value
      targets, does NOT capture on `m1.to_square`, is NOT checkmate (eliminating back-rank
      interposition mates like `1...Re1+ 2. Bf1 Rxf1#`), and wins material (`SEE >= 2`).
    """
    if len(pv_san) < 3:
        return False
    work = board.copy(stack=False)
    attacker_color = work.turn
    victim_color = not attacker_color

    m0 = _safe_parse_san(work, pv_san[0])
    if m0 is None:
        return False
    gives_check_m0 = work.gives_check(m0)
    if not gives_check_m0 and work.is_capture(m0):
        return False
    work.push(m0)

    high_value_targets: set[int] = set()
    for sq in work.attacks(m0.to_square):
        piece = work.piece_at(sq)
        if piece is not None and piece.color == victim_color and (
            piece.piece_type == chess.KING or piece.piece_type in NON_PAWN_PIECE_TYPES
        ):
            high_value_targets.add(sq)
    if len(high_value_targets) < 2:
        return False

    m1 = _safe_parse_san(work, pv_san[1])
    if m1 is None:
        return False
    work.push(m1)

    m2 = _safe_parse_san(work, pv_san[2])
    if m2 is None or not work.is_capture(m2):
        return False
    if m2.from_square != m0.to_square:
        return False
    if m2.to_square not in high_value_targets:
        return False
    if m2.to_square == m1.to_square:
        return False

    after_m2 = work.copy(stack=False)
    after_m2.push(m2)
    if after_m2.is_checkmate():
        return False

    return _see_gain_for_capture(work, m2, pv_san[3:]) >= 2


def _pv_has_check_fork(board: chess.Board, pv_san: list[str]) -> bool:
    """True iff `pv_san[0]` gives check and executes a verified check-fork (P0-3)."""
    if len(pv_san) < 3:
        return False
    m0 = _safe_parse_san(board, pv_san[0])
    if m0 is None or not board.gives_check(m0):
        return False
    return _pv_has_double_attack(board, pv_san)


def _is_back_rank_weakness(
    *,
    board_after: chess.Board,
    opp_reply_1: chess.Move | None,
    opp_pv_san: list[str],
    player_color: str,
    allowed_mate: bool,
    net_opp_gain: int,
) -> bool:
    """True iff `opp_reply_1` is a Rook/Queen check on the player's home rank against a boxed king.

    Evaluates king escape-rank containment strictly on `board_after_reply` (after pushing
    `opp_reply_1`, P1-2) and requires forced mate in 1-2 or winning back-rank material.
    """
    if opp_reply_1 is None:
        return False
    color = chess.WHITE if player_color == "white" else chess.BLACK
    opp_color = not color
    home_rank = 0 if color == chess.WHITE else 7
    escape_rank = 1 if color == chess.WHITE else 6

    king_sq = board_after.king(color)
    if king_sq is None or chess.square_rank(king_sq) != home_rank:
        return False

    reply_pt = board_after.piece_type_at(opp_reply_1.from_square)
    if reply_pt not in (chess.ROOK, chess.QUEEN):
        return False
    if chess.square_rank(opp_reply_1.to_square) != home_rank:
        return False
    if not board_after.gives_check(opp_reply_1):
        return False

    board_after_reply = board_after.copy(stack=False)
    board_after_reply.push(opp_reply_1)

    k_file = chess.square_file(king_sq)
    for f_idx in range(max(0, k_file - 1), min(7, k_file + 1) + 1):
        esc_sq = chess.square(f_idx, escape_rank)
        esc_piece = board_after_reply.piece_at(esc_sq)
        occupied_by_friendly = esc_piece is not None and esc_piece.color == color
        attacked_by_opp = board_after_reply.is_attacked_by(opp_color, esc_sq)
        if not occupied_by_friendly and not attacked_by_opp:
            return False

    if allowed_mate or net_opp_gain >= 2:
        return True

    # Verify back-rank deflection/capture winning >= 2 or checkmating on home rank
    if len(opp_pv_san) >= 3:
        m1 = _safe_parse_san(board_after_reply, opp_pv_san[1])
        if m1 is not None and chess.square_rank(m1.to_square) == home_rank:
            board_after_reply.push(m1)
            m2 = _safe_parse_san(board_after_reply, opp_pv_san[2])
            if m2 is not None and chess.square_rank(m2.to_square) == home_rank:
                after_m2 = board_after_reply.copy(stack=False)
                after_m2.push(m2)
                if after_m2.is_checkmate():
                    return True
                if (
                    board_after_reply.is_capture(m2)
                    and _see_gain_for_capture(board_after_reply, m2, opp_pv_san[3:]) >= 2
                ):
                    return True

    return False


def _reply_involves_wing(
    board_after: chess.Board,
    opp_reply_move: chess.Move | None,
    wing_files: frozenset[int],
) -> bool:
    """True iff opponent's immediate reply checks or targets/moves onto the king's castled wing."""
    if opp_reply_move is None:
        return False
    if board_after.gives_check(opp_reply_move):
        return True
    return chess.square_file(opp_reply_move.to_square) in wing_files


def _evaluate_step1_tactical_oversight(
    *,
    board_prev: chess.Board,
    board_after: chess.Board,
    played_move: chess.Move,
    best_move: chess.Move | None,
    best_pv_san: list[str],
    opp_pv_san: list[str],
    is_final_ply: bool,
    player_color: str,
    classification: str,
    win_prob_loss: float,
    eval_mate_before: int | None,
    eval_mate_after: int | None,
    v_player_captured: int,
) -> tuple[bool, int, chess.Move | None, bool, list[TacticalMotifKey]]:
    """Step 1 (non-circular): compute tactical oversight, net gain, reply, double-attack & motifs.

    Always returns `net_opp_gain` and `opp_double_attack` so Step 3 (`quiet_positional_leak`)
    reuses the exact same net material calculations without recomputing.
    """
    opp_reply_1: chess.Move | None = None
    opp_see_gain = 0
    opp_undefended_pawn_loss = False
    opp_double_attack = False
    final_ply_mate_in_1 = False

    if not is_final_ply:
        if opp_pv_san:
            opp_reply_1 = _safe_parse_san(board_after, opp_pv_san[0])
            if opp_reply_1 is not None and board_after.is_capture(opp_reply_1):
                opp_see_gain = _see_gain_for_capture(
                    board_after, opp_reply_1, opp_pv_san[1:]
                )
                cap_val = _captured_value_on_move(board_after, opp_reply_1)
                if cap_val == 1 and v_player_captured == 0:
                    after_cap = board_after.copy(stack=False)
                    after_cap.push(opp_reply_1)
                    if not _has_legal_recapture(after_cap, opp_reply_1.to_square):
                        opp_undefended_pawn_loss = True
            opp_double_attack = _pv_has_double_attack(board_after, opp_pv_san)
    else:
        # P1-1: deterministic final-ply fallback directly on B_N (100% live-vs-backfill parity)
        best_cap_see = 0
        best_cap_move: chess.Move | None = None
        for mv in board_after.legal_moves:
            if not final_ply_mate_in_1 and board_after.gives_check(mv):
                test_b = board_after.copy(stack=False)
                test_b.push(mv)
                if test_b.is_checkmate():
                    final_ply_mate_in_1 = True
                    opp_reply_1 = mv
                    break
            if board_after.is_capture(mv):
                see = _see_gain_for_capture(board_after, mv)
                if see > best_cap_see:
                    best_cap_see = see
                    best_cap_move = mv
                if (
                    not opp_undefended_pawn_loss
                    and v_player_captured == 0
                    and _captured_value_on_move(board_after, mv) == 1
                ):
                    after_cap = board_after.copy(stack=False)
                    after_cap.push(mv)
                    if not _has_legal_recapture(after_cap, mv.to_square):
                        opp_undefended_pawn_loss = True
        if not final_ply_mate_in_1 and best_cap_move is not None:
            opp_reply_1 = best_cap_move
            opp_see_gain = best_cap_see

    v_player_move_gain = _move_material_gain(board_prev, played_move)
    net_opp_gain_vs_move = opp_see_gain - v_player_move_gain

    eligible_for_oversight = (
        win_prob_loss >= 8.0 or classification in SEVERE_ERROR_CLASSIFICATIONS
    )
    if not eligible_for_oversight:
        return False, net_opp_gain_vs_move, opp_reply_1, opp_double_attack, []

    # (1a) Allowed forced mate in 1–2 (exact player-POV signs, excluding 0, guarded on k==N, P1-2)
    already_opp_mate_before = _opp_mate_in_1_or_2(eval_mate_before, player_color)
    allowed_mate = (
        _opp_mate_in_1_or_2(eval_mate_after, player_color) and not already_opp_mate_before
    ) or (final_ply_mate_in_1 and not already_opp_mate_before)

    # (1b) Net material-losing immediate capture (P0-1 + P1-2 promotion gain guard)
    allowed_hung = (net_opp_gain_vs_move >= 2) or (
        opp_undefended_pawn_loss
        and v_player_captured == 0
        and played_move.promotion is None
        and win_prob_loss >= 10.0
    )

    # (1c) Immediate 1-move check-fork or non-capture double attack (P0-3)
    allowed_double_attack = opp_double_attack

    # (1d) Missed immediate 1-move tactical win on `missed_opportunity`
    missed_mate = False
    missed_hung = False
    missed_double_attack = False
    if classification == "missed_opportunity":
        missed_mate = _mover_mate_in_1_or_2(
            eval_mate_before, player_color
        ) and not _mover_mate_in_1_or_2(eval_mate_after, player_color)
        if best_move is not None and board_prev.is_capture(best_move):
            cap_val = _captured_value_on_move(board_prev, best_move)
            mover_val = _piece_value(board_prev.piece_type_at(best_move.from_square))
            if cap_val >= 3:
                after_best = board_prev.copy(stack=False)
                after_best.push(best_move)
                if (
                    not _has_legal_recapture(after_best, best_move.to_square)
                    or cap_val > mover_val
                ) and _see_gain_for_capture(board_prev, best_move, best_pv_san[1:]) >= 2:
                    missed_hung = True
        missed_double_attack = _pv_has_double_attack(board_prev, best_pv_san)

    back_rank = _is_back_rank_weakness(
        board_after=board_after,
        opp_reply_1=opp_reply_1,
        opp_pv_san=opp_pv_san,
        player_color=player_color,
        allowed_mate=allowed_mate,
        net_opp_gain=net_opp_gain_vs_move,
    )

    is_tactical = (
        allowed_mate
        or back_rank
        or allowed_hung
        or allowed_double_attack
        or missed_mate
        or missed_hung
        or missed_double_attack
    )
    if not is_tactical:
        return False, net_opp_gain_vs_move, opp_reply_1, opp_double_attack, []

    tactical_motifs: list[TacticalMotifKey] = []
    if allowed_mate or missed_mate:
        tactical_motifs.append("missed_or_allowed_mate")
    if back_rank:
        tactical_motifs.append("back_rank_weakness")
    if allowed_hung or missed_hung:
        tactical_motifs.append("hung_piece")
    if allowed_double_attack or missed_double_attack:
        tactical_motifs.append("fork_or_double_attack")

    return True, net_opp_gain_vs_move, opp_reply_1, opp_double_attack, tactical_motifs


def _evaluate_step2_strategic_motifs(
    *,
    board_prev: chess.Board,
    board_after: chess.Board,
    played_move: chess.Move,
    best_move: chess.Move | None,
    opp_reply_1: chess.Move | None,
    actual_next_uci: str | None,
    ply_number: int,
    phase: GamePhase,
    player_color: str,
    win_prob_before: float,
    win_prob_after: float,
    win_prob_loss: float,
    cp_before: int,
    is_tactical_oversight: bool,
    classification: str | None = None,
) -> list[StrategicMotifKey]:
    """Step 2: evaluate all 6 false-positive-guarded strategic motifs (FR-002, P0-2, P2-1).

    Severity-gated: only serious errors (`mistake`, `blunder`, `missed_opportunity`) costing
    at least `STRATEGIC_MOTIF_MIN_WIN_PROB_LOSS` (`10.0%` win chances) are recorded as
    strategic leaks so minor inaccuracies (`5%–9.9%`) never inflate habit counts.
    """
    # Common pre-guards: severe errors only, not in check, not garbage time
    if (
        classification not in SEVERE_ERROR_CLASSIFICATIONS
        or win_prob_loss < STRATEGIC_MOTIF_MIN_WIN_PROB_LOSS
        or board_prev.is_check()
        or win_prob_before <= 10.0
        or win_prob_after >= 92.0
    ):
        return []

    color = chess.WHITE if player_color == "white" else chess.BLACK
    opp_color = not color
    motifs: list[StrategicMotifKey] = []

    mover_pt = board_prev.piece_type_at(played_move.from_square)
    captured_pt = (
        board_prev.piece_type_at(played_move.to_square)
        if board_prev.is_capture(played_move) and not board_prev.is_en_passant(played_move)
        else None
    )

    # 1. gave_up_bishop_pair_open
    if (
        not is_tactical_oversight
        and win_prob_loss >= 5.0
        and mover_pt == chess.BISHOP
        and captured_pt == chess.KNIGHT
        and len(board_prev.pieces(chess.BISHOP, color)) >= 2
        and len(board_after.pieces(chess.BISHOP, opp_color)) >= 1
        and _is_open_or_semi_open_board(board_prev)
        and _has_legal_recapture(board_after, played_move.to_square)
    ):
        best_same_bxn = (
            best_move is not None
            and best_move.to_square == played_move.to_square
            and board_prev.piece_type_at(best_move.from_square) == chess.BISHOP
            and board_prev.piece_type_at(best_move.to_square) == chess.KNIGHT
        )
        if not best_same_bxn:
            motifs.append("gave_up_bishop_pair_open")

    # 2. weakened_castled_king
    if (
        phase != "endgame"
        and win_prob_loss >= 6.0
        and mover_pt == chess.PAWN
        and not board_prev.is_capture(played_move)
        and _opp_non_pawn_material(board_prev, opp_color) >= 9
    ):
        wing = _castled_king_wing(board_prev, color)
        if wing is not None:
            wing_files = _KINGSIDE_FILES if wing == "kingside" else _QUEENSIDE_FILES
            shield_ranks = (1, 2) if color == chess.WHITE else (6, 5)
            from_file = chess.square_file(played_move.from_square)
            from_rank = chess.square_rank(played_move.from_square)
            if from_file in wing_files and from_rank in shield_ranks:
                # Exclude necessary luft / king escape agreed with by engine #1
                best_is_luft_or_king = False
                if best_move is not None:
                    best_pt = board_prev.piece_type_at(best_move.from_square)
                    best_from_file = chess.square_file(best_move.from_square)
                    if (best_pt == chess.PAWN and best_from_file in wing_files) or (
                        best_pt == chess.KING
                    ):
                        best_is_luft_or_king = True
                # If tactical oversight, require opponent reply to involve the king's wing
                unrelated_flank_blunder = is_tactical_oversight and not _reply_involves_wing(
                    board_after, opp_reply_1, wing_files
                )
                if not best_is_luft_or_king and not unrelated_flank_blunder:
                    motifs.append("weakened_castled_king")

    # 3. traded_down_when_behind (P0-2: exclude if best_move is ANY equal-value non-pawn trade)
    if (
        not is_tactical_oversight
        and win_prob_loss >= 5.0
        and (win_prob_before <= 35.0 or cp_before <= -150)
        and _is_equal_non_pawn_trade(board_prev, played_move)
        and _has_legal_recapture(board_after, played_move.to_square)
    ):
        best_is_any_equal_trade = best_move is not None and _is_equal_non_pawn_trade(
            board_prev, best_move
        )
        if not best_is_any_equal_trade:
            motifs.append("traded_down_when_behind")

    # 4. avoided_simplification_when_ahead (P0-2: best_move must be equal-value non-pawn trade)
    if (
        not is_tactical_oversight
        and win_prob_loss >= 7.0
        and (win_prob_before >= 75.0 or cp_before >= 250)
        and best_move is not None
        and _is_equal_trade_with_recapture(board_prev, best_move)
        and captured_pt not in NON_PAWN_PIECE_TYPES
    ):
        motifs.append("avoided_simplification_when_ahead")

    # 5. bad_endgame_transition (P0-2: equal-value non-pawn trade crossing into endgame)
    if (
        not is_tactical_oversight
        and win_prob_loss >= 7.0
        and phase != "endgame"
        and _is_equal_non_pawn_trade(board_prev, played_move)
        and _has_legal_recapture(board_after, played_move.to_square)
        and _crosses_into_endgame_via_trade(board_prev, played_move, ply_number, actual_next_uci)
    ):
        best_also_endgame_trade = (
            best_move is not None
            and _is_equal_trade_with_recapture(board_prev, best_move)
            and _crosses_into_endgame_via_trade(board_prev, best_move, ply_number, None)
        )
        if not best_also_endgame_trade:
            motifs.append("bad_endgame_transition")

    # 6. delayed_development_or_castling (P2-3: board_prev.fullmove_number respects custom FENs)
    fullmove_num = board_prev.fullmove_number
    if (
        not is_tactical_oversight
        and fullmove_num <= 12
        and win_prob_loss >= 5.0
        and not board_prev.is_capture(played_move)
        and best_move is not None
    ):
        home_rank = 0 if color == chess.WHITE else 7
        king_start_sq = chess.E1 if color == chess.WHITE else chess.E8
        uncastled = (
            board_prev.king(color) == king_start_sq and board_prev.has_castling_rights(color)
        )
        undeveloped_minors = sum(
            1
            for pt in (chess.KNIGHT, chess.BISHOP)
            for sq in board_prev.pieces(pt, color)
            if chess.square_rank(sq) == home_rank
        )
        if uncastled or undeveloped_minors >= 2:
            played_castled = board_prev.is_castling(played_move)
            played_from_rank = chess.square_rank(played_move.from_square)
            played_from_file = chess.square_file(played_move.from_square)
            played_developed_minor = (
                mover_pt in (chess.KNIGHT, chess.BISHOP) and played_from_rank == home_rank
            )
            played_delaying_move = (
                not played_castled
                and not played_developed_minor
                and (
                    mover_pt == chess.QUEEN
                    or (mover_pt == chess.PAWN and played_from_file in _FLANK_FILES)
                    or (mover_pt in NON_PAWN_PIECE_TYPES and played_from_rank != home_rank)
                )
            )
            if played_delaying_move:
                best_pt = board_prev.piece_type_at(best_move.from_square)
                best_from_rank = chess.square_rank(best_move.from_square)
                best_from_file = chess.square_file(best_move.from_square)
                pawn_start_rank = 1 if color == chess.WHITE else 6
                best_develops_or_castles = (
                    board_prev.is_castling(best_move)
                    or (best_pt in (chess.KNIGHT, chess.BISHOP) and best_from_rank == home_rank)
                    or (
                        best_pt == chess.PAWN
                        and best_from_rank == pawn_start_rank
                        and best_from_file in (3, 4)
                    )
                )
                if best_develops_or_castles:
                    motifs.append("delayed_development_or_castling")

    return motifs


def classify_game_patterns_and_endgame(
    *,
    initial_fen: str | None,
    player_color: str,
    initial_eval_cp: int | None,
    initial_eval_mate: int | None,
    initial_eval_win_prob_white: float | None,
    plies: list[PatternPlyInput],
) -> GamePatternsAndEndgameResult:
    """Compute endgame summary fields + all per-ply error_nature & strategic_motif rows."""
    if not plies:
        return GamePatternsAndEndgameResult(
            endgame_entry_type="Non-endgame",
            endgame_final_type="Non-endgame",
            endgame_entry_ply=None,
            endgame_peak_wp=None,
            endgame_worst_wp=None,
            tactical_oversight_count=0,
            positional_leak_count=0,
            calculation_error_count=0,
            patterns_version=PATTERNS_VERSION,
            patterns=(),
        )

    # 1. Canonical endgame classification reusing backend/app/coaching/endgame.py verbatim
    endgame_info = classify_game_endgame(initial_fen=initial_fen, plies=plies)
    endgame_peak_wp: float | None = None
    endgame_worst_wp: float | None = None
    if endgame_info.reached and endgame_info.first_endgame_ply is not None:
        endgame_wps: list[float] = []
        first_idx = next(
            (i for i, p in enumerate(plies) if p.ply_number == endgame_info.first_endgame_ply),
            None,
        )
        if first_idx is not None:
            # Pre-move entry board B_{k-1} win probability
            entry_wp_white = (
                initial_eval_win_prob_white
                if first_idx == 0
                else plies[first_idx - 1].eval_win_prob_white
            )
            if entry_wp_white is not None:
                endgame_wps.append(win_prob_for_side(entry_wp_white, player_color))
            for eg_ply in plies[first_idx:]:
                if eg_ply.eval_win_prob_white is not None:
                    endgame_wps.append(win_prob_for_side(eg_ply.eval_win_prob_white, player_color))
        if endgame_wps:
            endgame_peak_wp = max(endgame_wps)
            endgame_worst_wp = min(endgame_wps)

    # 2. Classify linked-player error plies using strict non-circular 3-step pipeline
    patterns: list[DetectedPatternRow] = []
    tactical_count = 0
    positional_count = 0
    calculation_count = 0
    total_plies = len(plies)

    for idx, ply in enumerate(plies):
        if ply.side_to_move != player_color:
            continue
        if ply.classification not in ERROR_CLASSIFICATIONS:
            continue
        if ply.phase is None or ply.win_prob_loss is None or ply.eval_win_prob_white is None:
            continue

        pre_fen = (
            initial_fen or chess.STARTING_FEN if idx == 0 else plies[idx - 1].fen
        )
        try:
            board_prev = chess.Board(pre_fen)
        except ValueError:
            continue

        if board_prev.legal_moves.count() <= 1:
            continue

        played_move = _safe_parse_uci(board_prev, ply.uci)
        if played_move is None:
            continue

        v_player_captured = _captured_value_on_move(board_prev, played_move)
        board_after = board_prev.copy(stack=False)
        board_after.push(played_move)

        if idx == 0:
            eval_cp_before = initial_eval_cp
            eval_mate_before = initial_eval_mate
            wp_white_before = (
                initial_eval_win_prob_white if initial_eval_win_prob_white is not None else 50.0
            )
        else:
            prev_ply = plies[idx - 1]
            eval_cp_before = prev_ply.eval_cp
            eval_mate_before = prev_ply.eval_mate
            wp_white_before = (
                prev_ply.eval_win_prob_white if prev_ply.eval_win_prob_white is not None else 50.0
            )

        wp_before = win_prob_for_side(wp_white_before, player_color)
        wp_after = win_prob_for_side(ply.eval_win_prob_white, player_color)
        cp_before = capped_side_cp(eval_cp_before, eval_mate_before, wp_white_before, player_color)

        best_move = _safe_parse_uci(board_prev, ply.best_move_uci)
        best_pv_san = _extract_top_pv_san_line(ply.top_pvs)

        is_final_ply = idx == total_plies - 1
        opp_pv_san = (
            [] if is_final_ply else _extract_top_pv_san_line(plies[idx + 1].top_pvs)
        )
        actual_next_uci = None if is_final_ply else plies[idx + 1].uci

        # Step 1: Immediate 1-move tactical oversight + guarded tactical_motif breakdown (Spec 007)
        (
            is_tactical,
            net_opp_gain,
            opp_reply_1,
            opp_double_attack,
            tactical_motifs,
        ) = _evaluate_step1_tactical_oversight(
            board_prev=board_prev,
            board_after=board_after,
            played_move=played_move,
            best_move=best_move,
            best_pv_san=best_pv_san,
            opp_pv_san=opp_pv_san,
            is_final_ply=is_final_ply,
            player_color=player_color,
            classification=ply.classification,
            win_prob_loss=ply.win_prob_loss,
            eval_mate_before=eval_mate_before,
            eval_mate_after=ply.eval_mate,
            v_player_captured=v_player_captured,
        )

        # Step 2: 6 false-positive-guarded strategic motifs (severe errors >= 10% win-chance loss)
        motifs = _evaluate_step2_strategic_motifs(
            board_prev=board_prev,
            board_after=board_after,
            played_move=played_move,
            best_move=best_move,
            opp_reply_1=opp_reply_1,
            actual_next_uci=actual_next_uci,
            ply_number=ply.ply_number,
            phase=ply.phase,
            player_color=player_color,
            win_prob_before=wp_before,
            win_prob_after=wp_after,
            win_prob_loss=ply.win_prob_loss,
            cp_before=cp_before,
            is_tactical_oversight=is_tactical,
            classification=ply.classification,
        )

        # Step 3: Mutually exclusive error_nature
        if is_tactical:
            error_nature: ErrorNatureKey = "one_move_tactical_oversight"
            tactical_count += 1
        elif motifs or (
            ply.win_prob_loss < 20.0
            and ply.classification != "missed_opportunity"
            and ply.eval_mate is None
            and net_opp_gain < 1
            and not opp_double_attack
        ):
            error_nature = "quiet_positional_leak"
            positional_count += 1
        else:
            error_nature = "deeper_calculation_error"
            calculation_count += 1

        patterns.append(
            DetectedPatternRow(
                ply_number=ply.ply_number,
                pattern_kind="error_nature",
                pattern_key=error_nature,
                phase=ply.phase,
                win_prob_loss=round(ply.win_prob_loss, 4),
                classification=ply.classification,
            )
        )
        for t_motif_key in tactical_motifs:
            patterns.append(
                DetectedPatternRow(
                    ply_number=ply.ply_number,
                    pattern_kind="tactical_motif",
                    pattern_key=t_motif_key,
                    phase=ply.phase,
                    win_prob_loss=round(ply.win_prob_loss, 4),
                    classification=ply.classification,
                )
            )
        for motif_key in motifs:
            patterns.append(
                DetectedPatternRow(
                    ply_number=ply.ply_number,
                    pattern_kind="strategic_motif",
                    pattern_key=motif_key,
                    phase=ply.phase,
                    win_prob_loss=round(ply.win_prob_loss, 4),
                    classification=ply.classification,
                )
            )

    return GamePatternsAndEndgameResult(
        endgame_entry_type=endgame_info.entry_type,
        endgame_final_type=endgame_info.final_type,
        endgame_entry_ply=endgame_info.first_endgame_ply,
        endgame_peak_wp=round(endgame_peak_wp, 4) if endgame_peak_wp is not None else None,
        endgame_worst_wp=round(endgame_worst_wp, 4) if endgame_worst_wp is not None else None,
        tactical_oversight_count=tactical_count,
        positional_leak_count=positional_count,
        calculation_error_count=calculation_count,
        patterns_version=PATTERNS_VERSION,
        patterns=tuple(patterns),
    )
