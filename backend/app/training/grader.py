"""Shared fair-tolerance deterministic Stockfish move grader (Quiz Me + Drills, Spec 008)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import chess

from app.analysis.scoring import mover_had_forced_mate, win_prob_for_side
from app.coaching.step_visualizer import build_step_visuals
from app.engine.interactive_evaluator import InteractivePositionEvaluator, detect_terminal_reason
from app.schemas import BoardVisualShapeRead, GradeVerdictLiteral, GradingSourceLiteral
from app.training.explainer import explain_correct_move, explain_incorrect_move

SOLVED_WP_TOLERANCE = 4.0
PLAYABLE_WP_TOLERANCE = 8.0
MATE_IN_2_PLAYABLE_FLOOR_WP = 92.0


class MoveGradingValidationError(ValueError):
    """Raised when candidate_uci or board state is illegal or malformed."""


class GradingClientDisconnectedError(RuntimeError):
    """Raised when the HTTP client disconnects mid-Stockfish evaluation (P1-2)."""


@dataclass(frozen=True)
class GradeOutcome:
    verdict: GradeVerdictLiteral
    resolved: bool
    is_exact_best: bool
    repeated_game_blunder: bool
    candidate_uci: str | None
    candidate_san: str | None
    loss_vs_best_wp: float | None
    grading_source: GradingSourceLiteral
    feedback_title: str
    feedback_body: str
    nudge: str | None
    best_move_uci: str | None
    best_move_san: str | None
    played_game_uci: str | None
    played_game_san: str | None
    refutation_move_uci: str | None
    refutation_move_san: str | None
    best_line_san: list[str]
    visual_shapes: list[BoardVisualShapeRead]
    sparring_start_fen: str | None
    sparring_start_wp_player: float | None


def _build_reveal_visuals(
    *,
    fen_before: str,
    best_move_uci: str,
    best_move_san: str,
    played_game_uci: str | None,
    refutation_uci: str | None,
    include_blunder_arrows: bool,
) -> tuple[list[BoardVisualShapeRead], str]:
    """Generate Warm Study Room visual shapes & plain-English caption via step_visualizer."""
    shapes: list[BoardVisualShapeRead] = [
        BoardVisualShapeRead(
            from_square=best_move_uci[:2],
            to_square=best_move_uci[2:4],
            tone="good",
        )
    ]

    if (
        include_blunder_arrows
        and played_game_uci
        and len(played_game_uci) >= 4
        and played_game_uci[:4] != best_move_uci[:4]
    ):
        shapes.append(
            BoardVisualShapeRead(
                from_square=played_game_uci[:2],
                to_square=played_game_uci[2:4],
                tone="threat",
            )
        )
    if include_blunder_arrows and refutation_uci and len(refutation_uci) >= 4 and len(shapes) < 3:
        shapes.append(
            BoardVisualShapeRead(
                from_square=refutation_uci[:2],
                to_square=refutation_uci[2:4],
                tone="threat",
            )
        )

    steps = build_step_visuals(
        root_fen=fen_before,
        san_moves=[best_move_san],
        is_opening=False,
        scenario_kind="good_plan",
    )
    if len(steps) >= 2 and steps[1].caption:
        caption = steps[1].caption
    else:
        caption = f"Playing {best_move_san} keeps control and avoids the trouble from the game."
    return shapes[:3], caption


def _build_sparring_start(
    *,
    board_before: chess.Board,
    move_uci: str,
    wp_mover: float,
) -> tuple[str | None, float | None]:
    sandbox = board_before.copy(stack=False)
    try:
        mv = chess.Move.from_uci(move_uci)
        if mv in sandbox.legal_moves:
            sandbox.push(mv)
            if detect_terminal_reason(sandbox) is not None or sandbox.is_game_over():
                return None, None
            return sandbox.fen(), round(max(0.0, min(100.0, wp_mover)), 1)
    except ValueError:
        pass
    return None, None


def _lookup_stored_pv_move(
    top_pvs: list[dict[str, Any]] | None,
    candidate_uci: str,
    board_after_cand: chess.Board,
) -> tuple[float, int | None, str | None] | None:
    """Return `(eval_win_prob_white, eval_mate, opp_reply_uci)` if candidate is in top_pvs."""
    if not top_pvs:
        return None
    for pv in top_pvs:
        if not isinstance(pv, dict):
            continue
        if str(pv.get("move_uci") or "").strip().lower() == candidate_uci:
            wp = pv.get("eval_win_prob_white")
            if isinstance(wp, (int, float)):
                raw_mate = pv.get("eval_mate")
                mate_val = int(raw_mate) if isinstance(raw_mate, int) else None
                opp_reply_uci: str | None = None
                san_line = pv.get("san_line")
                if isinstance(san_line, list) and len(san_line) >= 2 and isinstance(
                    san_line[1], str
                ):
                    try:
                        opp_mv = board_after_cand.parse_san(san_line[1].strip())
                        if opp_mv in board_after_cand.legal_moves:
                            opp_reply_uci = opp_mv.uci()
                    except ValueError:
                        opp_reply_uci = None
                return float(wp), mate_val, opp_reply_uci
    return None


def _decrement_mate_for_next_step(
    eval_mate_before: int | None,
    side_to_move: str,
) -> int | None:
    """Decrement a pre-move forced mate count by 1 full move for `step_index == 1` (P0-2)."""
    if eval_mate_before is None or not mover_had_forced_mate(eval_mate_before, side_to_move):
        return None
    mag = abs(eval_mate_before)
    if mag <= 1:
        return eval_mate_before
    next_mag = mag - 1
    return next_mag if side_to_move == "white" else -next_mag


async def grade_candidate_move(
    *,
    fen_before: str,
    side_to_move: Literal["white", "black"],
    best_move_uci: str,
    best_move_san: str,
    best_line_san: list[str],
    played_game_uci: str | None,
    played_game_san: str | None,
    refutation_uci: str | None,
    eval_mate_before: int | None,
    win_prob_white_before: float,
    top_pvs: list[dict[str, Any]] | None,
    theme_cue: str,
    action: Literal["attempt", "accept_playable", "reveal"],
    candidate_uci: str | None,
    attempt_number: int,
    evaluator: InteractivePositionEvaluator,
    interactive_depth: int,
    history_root_fen: str | None = None,
    history_moves_uci: list[str] | None = None,
    allow_stored_pv_fast_path: bool = True,
    is_step_two: bool = False,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> GradeOutcome:
    """Grade a candidate move or reveal with strict fair-tolerance & zero-spoiler guarantees.

    Shared cleanly between Game Quiz Me and Spaced-Repetition Drills (FR-004, P0-2, P1-1, P1-2).
    """
    try:
        board_before = chess.Board(fen_before)
    except ValueError as exc:
        raise MoveGradingValidationError(f"Invalid position FEN: {exc}") from exc
    if not board_before.is_valid():
        raise MoveGradingValidationError("Position FEN is not a valid chess board.")

    best_uci_clean = best_move_uci.strip().lower()
    played_uci_clean = played_game_uci.strip().lower() if played_game_uci else None
    best_wp_mover = win_prob_for_side(win_prob_white_before, side_to_move)

    # Effective mate guard (decremented by 1 on step_index == 1 per P0-2)
    effective_mate_before = (
        _decrement_mate_for_next_step(eval_mate_before, side_to_move)
        if is_step_two
        else eval_mate_before
    )

    # ------------------------------------------------------------------
    # Action 1: Explicit reveal
    # ------------------------------------------------------------------
    if action == "reveal":
        shapes, raw_caption = _build_reveal_visuals(
            fen_before=fen_before,
            best_move_uci=best_uci_clean,
            best_move_san=best_move_san,
            played_game_uci=None if is_step_two else played_uci_clean,
            refutation_uci=None if is_step_two else refutation_uci,
            include_blunder_arrows=not is_step_two,
        )
        try:
            best_mv_obj = chess.Move.from_uci(best_uci_clean)
            caption = (
                explain_correct_move(
                    board_before=board_before,
                    winning_move=best_mv_obj,
                    best_line_san=list(best_line_san),
                    eval_mate_before=effective_mate_before,
                    played_game_uci=None if is_step_two else played_uci_clean,
                    played_game_san=None if is_step_two else played_game_san,
                    game_refutation_uci=None if is_step_two else refutation_uci,
                    fallback_caption=raw_caption,
                )
                if best_mv_obj in board_before.legal_moves
                else raw_caption
            )
        except ValueError:
            caption = raw_caption
        spar_fen, spar_wp = _build_sparring_start(
            board_before=board_before,
            move_uci=best_uci_clean,
            wp_mover=best_wp_mover,
        )
        return GradeOutcome(
            verdict="revealed",
            resolved=True,
            is_exact_best=False,
            repeated_game_blunder=False,
            candidate_uci=None,
            candidate_san=None,
            loss_vs_best_wp=None,
            grading_source="reveal",
            feedback_title=f"Best move: {best_move_san}",
            feedback_body=caption,
            nudge=None,
            best_move_uci=best_uci_clean,
            best_move_san=best_move_san,
            played_game_uci=None if is_step_two else played_uci_clean,
            played_game_san=None if is_step_two else played_game_san,
            refutation_move_uci=None,
            refutation_move_san=None,
            best_line_san=list(best_line_san),
            visual_shapes=shapes,
            sparring_start_fen=spar_fen,
            sparring_start_wp_player=spar_wp,
        )

    # ------------------------------------------------------------------
    # Validate candidate UCI move legality via python-chess
    # ------------------------------------------------------------------
    cleaned_cand = (candidate_uci or "").strip().lower()
    if not cleaned_cand:
        raise MoveGradingValidationError("A legal candidate move is required.")
    try:
        cand_move = chess.Move.from_uci(cleaned_cand)
    except ValueError as exc:
        raise MoveGradingValidationError(f"Invalid UCI move syntax: {candidate_uci!r}.") from exc
    if cand_move not in board_before.legal_moves:
        raise MoveGradingValidationError(f"Move {cleaned_cand!r} is not legal in this position.")

    cand_san = board_before.san(cand_move)
    board_after = board_before.copy(stack=False)
    board_after.push(cand_move)

    repeated_blunder = (not is_step_two) and (
        played_uci_clean is not None and cleaned_cand == played_uci_clean
    )

    # ------------------------------------------------------------------
    # Action 2: Accept playable move (resolves cleanly after user chose Accept)
    # ------------------------------------------------------------------
    if action == "accept_playable":
        shapes, caption = _build_reveal_visuals(
            fen_before=fen_before,
            best_move_uci=best_uci_clean,
            best_move_san=best_move_san,
            played_game_uci=None if is_step_two else played_uci_clean,
            refutation_uci=None if is_step_two else refutation_uci,
            include_blunder_arrows=not is_step_two,
        )
        spar_fen, spar_wp = _build_sparring_start(
            board_before=board_before,
            move_uci=cleaned_cand,
            wp_mover=max(0.0, best_wp_mover - 6.0),
        )
        return GradeOutcome(
            verdict="playable",
            resolved=True,
            is_exact_best=False,
            repeated_game_blunder=False,
            candidate_uci=cleaned_cand,
            candidate_san=cand_san,
            loss_vs_best_wp=None,
            grading_source="stored_multipv",
            feedback_title=f"Accepted solid move ({cand_san})",
            feedback_body=(
                f"{cand_san} is playable. The sharper engine choice was {best_move_san}: {caption}"
            ),
            nudge=None,
            best_move_uci=best_uci_clean,
            best_move_san=best_move_san,
            played_game_uci=None if is_step_two else played_uci_clean,
            played_game_san=None if is_step_two else played_game_san,
            refutation_move_uci=None,
            refutation_move_san=None,
            best_line_san=list(best_line_san),
            visual_shapes=shapes,
            sparring_start_fen=spar_fen,
            sparring_start_wp_player=spar_wp,
        )

    # ------------------------------------------------------------------
    # Action 3: Evaluate candidate move (Fast-path -> Live Stockfish)
    # ------------------------------------------------------------------
    grading_source: GradingSourceLiteral
    cand_wp_mover: float
    cand_eval_mate: int | None = None
    cand_refutation_uci: str | None = (
        refutation_uci if repeated_blunder and refutation_uci else None
    )
    is_exact_best = cleaned_cand == best_uci_clean

    if board_after.is_checkmate():
        grading_source = "checkmate"
        cand_wp_mover = 100.0
        cand_eval_mate = 0
        loss_vs_best = 0.0
    elif is_exact_best:
        grading_source = "exact_best"
        cand_wp_mover = best_wp_mover
        cand_eval_mate = effective_mate_before
        loss_vs_best = 0.0
    else:
        pv_hit = (
            _lookup_stored_pv_move(top_pvs, cleaned_cand, board_after)
            if allow_stored_pv_fast_path
            else None
        )
        if pv_hit is not None:
            grading_source = "stored_multipv"
            pv_wp_white, cand_eval_mate, pv_opp_reply = pv_hit
            if pv_opp_reply and not cand_refutation_uci:
                cand_refutation_uci = pv_opp_reply
            cand_wp_mover = win_prob_for_side(pv_wp_white, side_to_move)
            loss_vs_best = max(0.0, best_wp_mover - cand_wp_mover)
        else:
            grading_source = "live_engine"
            # On step_index == 1 (where best_wp_mover was from step 0), also anchor
            # baseline cleanly if needed while evaluating candidate move via local Stockfish
            if history_moves_uci is not None:
                eval_res = await evaluator.evaluate(
                    root_fen=history_root_fen,
                    moves_uci=[*history_moves_uci, cleaned_cand],
                    depth=interactive_depth,
                    multipv=1,
                    is_disconnected=is_disconnected,
                )
            else:
                eval_res = await evaluator.evaluate(
                    root_fen=fen_before,
                    moves_uci=[cleaned_cand],
                    depth=interactive_depth,
                    multipv=1,
                    is_disconnected=is_disconnected,
                )
            if eval_res is None:
                raise GradingClientDisconnectedError("Client disconnected during move grading.")

            cand_wp_mover = win_prob_for_side(eval_res.eval_win_prob_white, side_to_move)
            cand_eval_mate = eval_res.eval_mate
            if eval_res.top_pvs and eval_res.top_pvs[0].move_uci:
                cand_refutation_uci = eval_res.top_pvs[0].move_uci

            # On step_index == 1, measure against live eval of best_move_uci on next_step_fen
            # so step-0 vs step-1 depth differences never falsely penalize a strong move-2 fix
            if is_step_two:
                best_res = await evaluator.evaluate(
                    root_fen=fen_before,
                    moves_uci=[best_uci_clean],
                    depth=interactive_depth,
                    multipv=1,
                    is_disconnected=is_disconnected,
                )
                if best_res is None:
                    raise GradingClientDisconnectedError(
                        "Client disconnected during step-2 baseline grading."
                    )
                best_wp_mover = win_prob_for_side(best_res.eval_win_prob_white, side_to_move)
                if best_res.terminal_reason == "checkmate":
                    effective_mate_before = 1 if side_to_move == "white" else -1
                elif best_res.eval_mate is not None and mover_had_forced_mate(
                    best_res.eval_mate, side_to_move
                ):
                    mag = abs(best_res.eval_mate) + 1
                    effective_mate_before = mag if side_to_move == "white" else -mag

            loss_vs_best = max(0.0, best_wp_mover - cand_wp_mover)

    loss_rounded = round(max(0.0, min(100.0, loss_vs_best)), 1)

    # ------------------------------------------------------------------
    # Calibrated Verdict Thresholds & Mate Guards (FR-004, P0-2)
    # ------------------------------------------------------------------
    had_mate_in_1 = (
        mover_had_forced_mate(effective_mate_before, side_to_move)
        and effective_mate_before is not None
        and abs(effective_mate_before) == 1
    )
    had_mate_in_2 = (
        mover_had_forced_mate(effective_mate_before, side_to_move)
        and effective_mate_before is not None
        and abs(effective_mate_before) == 2
    )
    retains_forced_mate = board_after.is_checkmate() or mover_had_forced_mate(
        cand_eval_mate, side_to_move
    )

    mate_nudge: str | None = None
    verdict: GradeVerdictLiteral
    if repeated_blunder:
        verdict = "missed"
    elif had_mate_in_1 and not board_after.is_checkmate():
        verdict = "missed"
        mate_nudge = "There is a checkmate in 1 here — scan your checks."
    elif had_mate_in_2 and not retains_forced_mate:
        if cand_wp_mover >= MATE_IN_2_PLAYABLE_FLOOR_WP:
            verdict = "playable"
            mate_nudge = "You kept a winning position, though a forced checkmate was available."
        else:
            verdict = "missed"
            mate_nudge = "There is a forcing checkmate sequence here — look at your checks first."
    elif loss_vs_best <= SOLVED_WP_TOLERANCE:
        verdict = "solved"
    elif loss_vs_best <= PLAYABLE_WP_TOLERANCE:
        verdict = "playable"
    else:
        verdict = "missed"

    # ------------------------------------------------------------------
    # Build Resolved vs. Strict Zero-Spoiler Unresolved Response (P1-1)
    # ------------------------------------------------------------------
    if verdict == "solved":
        shapes, raw_caption = _build_reveal_visuals(
            fen_before=fen_before,
            best_move_uci=best_uci_clean,
            best_move_san=best_move_san,
            played_game_uci=None if is_step_two else played_uci_clean,
            refutation_uci=None if is_step_two else refutation_uci,
            include_blunder_arrows=not is_step_two,
        )
        concrete_reason = explain_correct_move(
            board_before=board_before,
            winning_move=cand_move,
            best_line_san=list(best_line_san),
            eval_mate_before=effective_mate_before,
            played_game_uci=None if is_step_two else played_uci_clean,
            played_game_san=None if is_step_two else played_game_san,
            game_refutation_uci=None if is_step_two else refutation_uci,
            fallback_caption=raw_caption,
        )
        spar_fen, spar_wp = _build_sparring_start(
            board_before=board_before,
            move_uci=cleaned_cand,
            wp_mover=cand_wp_mover,
        )
        title = (
            f"Best move ({cand_san})"
            if is_exact_best or board_after.is_checkmate()
            else f"Strong fix ({cand_san})"
        )
        body = (
            concrete_reason
            if is_exact_best or board_after.is_checkmate()
            else f"{concrete_reason} (Engine's top choice was {best_move_san}.)"
        )
        return GradeOutcome(
            verdict="solved",
            resolved=True,
            is_exact_best=is_exact_best or board_after.is_checkmate(),
            repeated_game_blunder=False,
            candidate_uci=cleaned_cand,
            candidate_san=cand_san,
            loss_vs_best_wp=loss_rounded,
            grading_source=grading_source,
            feedback_title=title,
            feedback_body=body,
            nudge=None,
            best_move_uci=best_uci_clean,
            best_move_san=best_move_san,
            played_game_uci=None if is_step_two else played_uci_clean,
            played_game_san=None if is_step_two else played_game_san,
            refutation_move_uci=None,
            refutation_move_san=None,
            best_line_san=list(best_line_san),
            visual_shapes=shapes,
            sparring_start_fen=spar_fen,
            sparring_start_wp_player=spar_wp,
        )

    if verdict == "playable":
        # P1-1: resolved=False until user accepts or retries -> ZERO spoiler fields leaked!
        playable_note = (
            mate_nudge
            or (
                f"{cand_san} is playable, though there is a sharper move available. "
                "Try again for the sharper fix or accept this move."
            )
        )
        return GradeOutcome(
            verdict="playable",
            resolved=False,
            is_exact_best=False,
            repeated_game_blunder=False,
            candidate_uci=cleaned_cand,
            candidate_san=cand_san,
            loss_vs_best_wp=loss_rounded,
            grading_source=grading_source,
            feedback_title=f"Solid move ({cand_san}) · Sharper fix available",
            feedback_body=playable_note,
            nudge=playable_note,
            best_move_uci=None,
            best_move_san=None,
            played_game_uci=None,
            played_game_san=None,
            refutation_move_uci=None,
            refutation_move_san=None,
            best_line_san=[],
            visual_shapes=[],
            sparring_start_fen=None,
            sparring_start_wp_player=None,
        )

    # Missed attempt: explain concrete reason why candidate move fails
    miss_explanation, ref_uci_valid, ref_san_valid = explain_incorrect_move(
        board_before=board_before,
        cand_move=cand_move,
        refutation_uci=cand_refutation_uci,
        opp_eval_mate=cand_eval_mate,
        loss_vs_best_wp=loss_rounded,
        repeated_blunder=repeated_blunder,
        had_mate_in_1=had_mate_in_1 and not board_after.is_checkmate(),
        had_mate_in_2=had_mate_in_2 and not retains_forced_mate,
        theme_cue=theme_cue,
    )

    if attempt_number <= 1:
        # Strict zero-spoiler 1st miss (P1-1): never leaks best_move_*, ONLY opponent refutation
        return GradeOutcome(
            verdict="missed",
            resolved=False,
            is_exact_best=False,
            repeated_game_blunder=repeated_blunder,
            candidate_uci=cleaned_cand,
            candidate_san=cand_san,
            loss_vs_best_wp=loss_rounded,
            grading_source=grading_source,
            feedback_title=f"Incorrect · {cand_san}",
            feedback_body=miss_explanation,
            nudge=miss_explanation,
            best_move_uci=None,
            best_move_san=None,
            played_game_uci=None,
            played_game_san=None,
            refutation_move_uci=ref_uci_valid,
            refutation_move_san=ref_san_valid,
            best_line_san=[],
            visual_shapes=[],
            sparring_start_fen=None,
            sparring_start_wp_player=None,
        )

    # 2nd+ miss -> resolve & reveal answer with visual arrows + concrete explanation
    shapes, raw_caption = _build_reveal_visuals(
        fen_before=fen_before,
        best_move_uci=best_uci_clean,
        best_move_san=best_move_san,
        played_game_uci=None if is_step_two else played_uci_clean,
        refutation_uci=None if is_step_two else refutation_uci,
        include_blunder_arrows=not is_step_two,
    )
    try:
        best_mv_obj = chess.Move.from_uci(best_uci_clean)
        why_best = (
            explain_correct_move(
                board_before=board_before,
                winning_move=best_mv_obj,
                best_line_san=list(best_line_san),
                eval_mate_before=effective_mate_before,
                played_game_uci=None if is_step_two else played_uci_clean,
                played_game_san=None if is_step_two else played_game_san,
                game_refutation_uci=None if is_step_two else refutation_uci,
                fallback_caption=raw_caption,
            )
            if best_mv_obj in board_before.legal_moves
            else raw_caption
        )
    except ValueError:
        why_best = raw_caption

    combined_body = f"{miss_explanation} Instead, {why_best}"
    spar_fen, spar_wp = _build_sparring_start(
        board_before=board_before,
        move_uci=best_uci_clean,
        wp_mover=best_wp_mover,
    )
    return GradeOutcome(
        verdict="missed",
        resolved=True,
        is_exact_best=False,
        repeated_game_blunder=repeated_blunder,
        candidate_uci=cleaned_cand,
        candidate_san=cand_san,
        loss_vs_best_wp=loss_rounded,
        grading_source=grading_source,
        feedback_title=f"Best move was {best_move_san}",
        feedback_body=combined_body,
        nudge=None,
        best_move_uci=best_uci_clean,
        best_move_san=best_move_san,
        played_game_uci=None if is_step_two else played_uci_clean,
        played_game_san=None if is_step_two else played_game_san,
        refutation_move_uci=ref_uci_valid,
        refutation_move_san=ref_san_valid,
        best_line_san=list(best_line_san),
        visual_shapes=shapes,
        sparring_start_fen=spar_fen,
        sparring_start_wp_player=spar_wp,
    )
