"""Stateless thread-safe MultiPV calibrated sparring engine (Spec 008, FR-008, P1-2)."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from typing import Literal

import chess

from app.analysis.scoring import mover_had_forced_mate, win_prob_for_side
from app.coaching.rating_profile import CoachingBand
from app.engine.interactive_evaluator import (
    InteractivePositionEvaluator,
    build_validated_board,
    detect_terminal_reason,
)
from app.schemas import (
    SparringDifficultyLiteral,
    SparringModeLiteral,
    SparringStatusLiteral,
    SparringStepResponse,
    TopPvLineRead,
)

SLIP_WP_THRESHOLD = 12.0

_BAND_SPARRING_CONFIG: dict[CoachingBand, tuple[int, float, int, int]] = {
    # (search_depth, max_opp_wp_sacrifice, preferred_min_rank, preferred_max_rank)
    "beginner": (6, 14.0, 2, 4),
    "improver": (8, 8.0, 2, 3),
    "club": (10, 4.0, 1, 2),
    "advanced": (12, 1.5, 1, 2),
}


class SparringValidationError(ValueError):
    """Raised when sparring FEN, move sequence, or turn order is invalid."""


class SparringClientDisconnectedError(RuntimeError):
    """Raised when the HTTP client disconnects mid-sparring evaluation (P1-2)."""


def select_calibrated_reply(
    *,
    board: chess.Board,
    top_pvs: list[TopPvLineRead],
    difficulty: SparringDifficultyLiteral,
    active_band: CoachingBand,
) -> TopPvLineRead | None:
    """Statelessly pick a legal calibrated engine reply from MultiPV without UCI mutations."""
    if not top_pvs:
        return None
    if difficulty == "full" or len(top_pvs) == 1:
        return top_pvs[0]

    opp_side: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"
    _, max_sacrifice, min_rank, max_rank = _BAND_SPARRING_CONFIG[active_band]
    best_wp_opp = win_prob_for_side(top_pvs[0].eval_win_prob_white, opp_side)

    eligible: list[TopPvLineRead] = []
    for pv in top_pvs:
        # Avoid trivial self-checkmate in 1 when a safer alternative exists
        allows_immediate_mate = (
            pv.eval_mate is not None
            and not mover_had_forced_mate(pv.eval_mate, opp_side)
            and abs(pv.eval_mate) <= 1
        )
        if allows_immediate_mate and pv.rank > 1:
            continue
        pv_wp_opp = win_prob_for_side(pv.eval_win_prob_white, opp_side)
        sacrifice = max(0.0, best_wp_opp - pv_wp_opp)
        if sacrifice <= max_sacrifice:
            eligible.append(pv)

    if not eligible:
        return top_pvs[0]

    preferred = [pv for pv in eligible if min_rank <= pv.rank <= max_rank]
    pool = preferred if preferred else eligible

    digest = hashlib.sha256(f"{board.fen()}:{len(board.move_stack)}".encode()).digest()
    chosen_idx = int.from_bytes(digest[:4], "big") % len(pool)
    return pool[chosen_idx]


def _count_player_moves(
    starting_fen: str,
    moves_uci: list[str],
    player_color: Literal["white", "black"],
) -> int:
    start_board = chess.Board(starting_fen)
    player_turn_color = chess.WHITE if player_color == "white" else chess.BLACK
    count = 0
    turn = start_board.turn
    for _ in moves_uci:
        if turn == player_turn_color:
            count += 1
        turn = not turn
    return count


def _resolve_sparring_outcome(
    *,
    start_wp_player: float,
    end_wp_player: float,
    eval_mate_white: int | None,
    player_color: Literal["white", "black"],
    terminal_reason: str | None,
    board_after: chess.Board,
    player_moves_played: int,
    max_player_moves: int,
    worst_slip_move: int | None,
    mode: SparringModeLiteral = "drill",
) -> tuple[SparringStatusLiteral, str | None, str | None]:
    """Deterministically evaluate ongoing vs. converted / held / slipped outcome (FR-008)."""
    slip_suffix = f" on move {worst_slip_move}" if worst_slip_move is not None else ""

    if terminal_reason == "checkmate":
        winner: Literal["white", "black"] = "white" if board_after.turn == chess.BLACK else "black"
        if winner == player_color:
            return (
                "converted",
                "Checkmate · Converted",
                "Cleanly finished the position with checkmate.",
            )
        return (
            "slipped",
            f"Checkmated · Advantage slipped{slip_suffix}",
            "The engine turned the tables — retry sparring to tighten your technique.",
        )

    if terminal_reason is not None:
        if start_wp_player >= 75.0:
            return (
                "slipped",
                f"Winning position ended in a draw{slip_suffix}",
                "You started with a winning edge, but the game ended in a draw. Try again.",
            )
        return (
            "held",
            "Held the draw",
            "You neutralized the opponent's play and held a clean draw.",
        )

    # Free-play sparring continues until terminal position or horizon (no 4-move early cutoff)
    if mode == "free_play":
        if player_moves_played < max_player_moves:
            return ("ongoing", None, None)
        return (
            "held",
            f"Session pause · {player_moves_played} moves played",
            "Continue playing from here or open this line in Analysis Lab to inspect every move.",
        )

    # Early conversion check after >= 4 player moves (drill mode)
    has_short_forced_mate = (
        mover_had_forced_mate(eval_mate_white, player_color)
        and eval_mate_white is not None
        and abs(eval_mate_white) <= 5
    )
    if player_moves_played >= 4 and (end_wp_player >= 95.0 or has_short_forced_mate):
        return (
            "converted",
            "Advantage cleanly converted",
            "You built a decisive winning position against the engine.",
        )

    if player_moves_played < max_player_moves:
        return ("ongoing", None, None)

    # Reached bounded horizon (`max_player_moves`)
    if start_wp_player >= 70.0:
        if end_wp_player >= 75.0:
            return (
                "converted",
                "Advantage maintained",
                "You preserved a winning position through the full sparring sequence.",
            )
        if end_wp_player >= 45.0:
            return (
                "held",
                "Position stayed playable",
                f"You kept a solid game, though part of your winning edge slipped{slip_suffix}.",
            )
        return (
            "slipped",
            f"Advantage slipped{slip_suffix}",
            "The winning edge turned against you — review the flagged move and retry sparring.",
        )

    if start_wp_player >= 35.0:
        if end_wp_player >= 65.0:
            return (
                "converted",
                "Seized the initiative",
                "You outplayed the engine and built a clear advantage.",
            )
        if end_wp_player >= 40.0:
            return (
                "held",
                "Held a solid position",
                "You stayed on level footing against the engine throughout the sparring sequence.",
            )
        return (
            "slipped",
            f"Position slipped{slip_suffix}",
            "The position drifted into trouble — check the flagged move and try again.",
        )

    # Defensive save start (< 35%)
    if end_wp_player >= 40.0:
        return (
            "held",
            "Defended resourcefully",
            "You neutralized the attack and steered into a playable position.",
        )
    return (
        "slipped",
        f"Defense broke down{slip_suffix}",
        "The attack broke through — retry sparring to find a sturdier defensive setup.",
    )


async def run_sparring_step(
    *,
    starting_fen: str,
    player_color: Literal["white", "black"],
    start_wp_player: float,
    moves_uci: list[str],
    player_move_uci: str | None,
    difficulty: SparringDifficultyLiteral,
    active_band: CoachingBand,
    max_player_moves: int,
    prior_worst_slip_move: int | None,
    evaluator: InteractivePositionEvaluator,
    interactive_depth: int,
    mode: SparringModeLiteral = "drill",
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> SparringStepResponse:
    """Execute one stateless bounded sparring step with strict Stockfish call budget."""
    try:
        board = build_validated_board(starting_fen, moves_uci)
    except Exception as exc:
        raise SparringValidationError(str(exc)) from exc

    player_turn_color = chess.WHITE if player_color == "white" else chess.BLACK
    applied_moves = [m.strip().lower() for m in moves_uci]

    player_move_san: str | None = None
    player_move_loss_wp: float | None = None
    player_move_slipped = False
    better_move_san: str | None = None
    worst_slip_move = prior_worst_slip_move

    # 1. Apply player's move when supplied
    if player_move_uci is not None:
        if board.turn != player_turn_color:
            raise SparringValidationError("It is not the player's turn in this sparring position.")
        cleaned_pm = player_move_uci.strip().lower()
        try:
            pm = chess.Move.from_uci(cleaned_pm)
        except ValueError as exc:
            raise SparringValidationError(f"Invalid move syntax: {player_move_uci!r}.") from exc
        if pm not in board.legal_moves:
            raise SparringValidationError(f"Move {cleaned_pm!r} is not legal here.")

        # Pre-move baseline (Call #1 of bounded budget: depth=min(10, interactive_depth), multipv=1)
        pre_eval = await evaluator.evaluate(
            root_fen=starting_fen,
            moves_uci=applied_moves,
            depth=min(10, interactive_depth),
            multipv=1,
            is_disconnected=is_disconnected,
        )
        if pre_eval is None:
            raise SparringClientDisconnectedError("Client disconnected during sparring baseline.")

        pre_wp_player = win_prob_for_side(pre_eval.eval_win_prob_white, player_color)
        best_pre_pv = pre_eval.top_pvs[0] if pre_eval.top_pvs else None
        move_num_now = board.fullmove_number

        player_move_san = board.san(pm)
        board.push(pm)
        applied_moves.append(cleaned_pm)

        # Post-player-move evaluation (Call #2 of bounded budget; zero subprocess if terminal!)
        band_depth = _BAND_SPARRING_CONFIG[active_band][0]
        reply_depth = (
            min(14, interactive_depth)
            if difficulty == "full"
            else min(band_depth, interactive_depth)
        )
        reply_multipv = 1 if difficulty == "full" else 5

        after_player_eval = await evaluator.evaluate(
            root_fen=starting_fen,
            moves_uci=applied_moves,
            depth=reply_depth,
            multipv=reply_multipv,
            is_disconnected=is_disconnected,
        )
        if after_player_eval is None:
            raise SparringClientDisconnectedError("Client disconnected during sparring reply.")

        post_wp_player = win_prob_for_side(after_player_eval.eval_win_prob_white, player_color)
        if best_pre_pv is not None and best_pre_pv.move_uci == cleaned_pm:
            raw_loss = 0.0
        else:
            raw_loss = max(0.0, pre_wp_player - post_wp_player)
        player_move_loss_wp = round(raw_loss, 1)
        if raw_loss >= SLIP_WP_THRESHOLD:
            player_move_slipped = True
            if best_pre_pv is not None and best_pre_pv.move_uci != cleaned_pm:
                better_move_san = best_pre_pv.move_san
            if worst_slip_move is None:
                worst_slip_move = move_num_now
    else:
        # Engine opening kickoff call (when starting_fen is engine's turn right after drill fix)
        if detect_terminal_reason(board) is not None or board.is_game_over():
            raise SparringValidationError("Position is already game over; sparring cannot start.")
        if board.turn == player_turn_color:
            raise SparringValidationError(
                "player_move_uci is required when it is the player's turn."
            )
        band_depth = _BAND_SPARRING_CONFIG[active_band][0]
        reply_depth = (
            min(14, interactive_depth)
            if difficulty == "full"
            else min(band_depth, interactive_depth)
        )
        reply_multipv = 1 if difficulty == "full" else 5

        after_player_eval = await evaluator.evaluate(
            root_fen=starting_fen,
            moves_uci=applied_moves,
            depth=reply_depth,
            multipv=reply_multipv,
            is_disconnected=is_disconnected,
        )
        if after_player_eval is None:
            raise SparringClientDisconnectedError("Client disconnected during sparring kickoff.")
        post_wp_player = win_prob_for_side(after_player_eval.eval_win_prob_white, player_color)

    player_moves_played = _count_player_moves(starting_fen, applied_moves, player_color)
    terminal_after_player = detect_terminal_reason(board)

    engine_move_uci: str | None = None
    engine_move_san: str | None = None
    eval_cp_white = after_player_eval.eval_cp
    eval_mate_white = after_player_eval.eval_mate
    end_wp_player = post_wp_player

    # 2. If non-terminal and under horizon (or kickoff), play calibrated engine reply
    should_engine_reply = (
        terminal_after_player is None
        and board.turn != player_turn_color
        and (player_move_uci is None or player_moves_played < max_player_moves)
    )
    if should_engine_reply:
        chosen_pv = select_calibrated_reply(
            board=board,
            top_pvs=after_player_eval.top_pvs,
            difficulty=difficulty,
            active_band=active_band,
        )
        if chosen_pv is not None:
            try:
                eng_mv = chess.Move.from_uci(chosen_pv.move_uci)
                if eng_mv in board.legal_moves:
                    engine_move_san = board.san(eng_mv)
                    engine_move_uci = chosen_pv.move_uci
                    board.push(eng_mv)
                    applied_moves.append(chosen_pv.move_uci)
                    eval_cp_white = chosen_pv.eval_cp
                    eval_mate_white = chosen_pv.eval_mate
                    end_wp_player = win_prob_for_side(chosen_pv.eval_win_prob_white, player_color)
            except ValueError:
                pass

    terminal_final = detect_terminal_reason(board)
    if terminal_final == "checkmate":
        winner: Literal["white", "black"] = "white" if board.turn == chess.BLACK else "black"
        end_wp_player = 100.0 if winner == player_color else 0.0
        eval_cp_white = None
        eval_mate_white = 0
    elif terminal_final is not None:
        end_wp_player = 50.0
        eval_cp_white = 0
        eval_mate_white = None

    status, headline, summary_text = _resolve_sparring_outcome(
        start_wp_player=start_wp_player,
        end_wp_player=end_wp_player,
        eval_mate_white=eval_mate_white,
        player_color=player_color,
        terminal_reason=terminal_final,
        board_after=board,
        player_moves_played=player_moves_played,
        max_player_moves=max_player_moves,
        worst_slip_move=worst_slip_move,
        mode=mode,
    )

    return SparringStepResponse(
        status=status,
        difficulty=difficulty,
        calibrated_band=active_band,
        player_moves_played=player_moves_played,
        max_player_moves=max_player_moves,
        player_move_san=player_move_san,
        player_move_loss_wp=player_move_loss_wp,
        player_move_slipped=player_move_slipped,
        better_move_san=better_move_san,
        engine_move_uci=engine_move_uci,
        engine_move_san=engine_move_san,
        moves_uci_after=applied_moves,
        fen_after=board.fen(),
        eval_cp_white=eval_cp_white,
        eval_mate_white=eval_mate_white,
        win_prob_player=round(end_wp_player, 1),
        is_terminal=terminal_final is not None,
        terminal_reason=terminal_final,
        outcome_headline=headline,
        outcome_summary=summary_text,
        worst_slip_move_number=worst_slip_move,
    )
