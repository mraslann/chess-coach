"""Bounded, serialized local UCI interactive position evaluator (Spec 004, ADR-005/ADR-011)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal

import chess

from app.config import Settings
from app.engine.uci_analyzer import (
    EngineAnalysisError,
    EngineAnalyzer,
    UCIEngineAnalyzer,
    evaluate_terminal_position,
)
from app.schemas import EvaluatePositionResponse, TerminalReason, TopPvLineRead

MAX_INTERACTIVE_MOVES = 600


class PositionValidationError(ValueError):
    """Raised when root_fen or moves_uci cannot form a legal chess position/history."""


class InteractiveEngineUnavailableError(RuntimeError):
    """Raised when the local UCI engine fails or times out during interactive evaluation."""


def detect_terminal_reason(board: chess.Board) -> TerminalReason | None:
    """Return the exact automatic terminal reason for the 5 terminal states, else None."""
    if board.is_checkmate():
        return "checkmate"
    if board.is_stalemate():
        return "stalemate"
    if board.is_insufficient_material():
        return "insufficient_material"
    if board.is_fivefold_repetition():
        return "fivefold_repetition"
    if board.is_seventyfive_moves():
        return "seventyfive_moves"
    return None


def build_validated_board(root_fen: str | None, moves_uci: list[str]) -> chess.Board:
    """Construct a python-chess Board preserving full cumulative move_stack from root_fen."""
    if len(moves_uci) > MAX_INTERACTIVE_MOVES:
        raise PositionValidationError(
            f"Move sequence exceeds maximum length of {MAX_INTERACTIVE_MOVES} half-moves."
        )

    cleaned_fen = root_fen.strip() if isinstance(root_fen, str) else None
    if cleaned_fen:
        try:
            board = chess.Board(cleaned_fen)
        except ValueError as exc:
            raise PositionValidationError(f"Invalid starting FEN: {exc}") from exc
    else:
        board = chess.Board()

    if not board.is_valid():
        raise PositionValidationError("Starting board position is not a valid chess position.")

    for idx, raw_uci in enumerate(moves_uci, start=1):
        if detect_terminal_reason(board) is not None:
            raise PositionValidationError(
                f"Cannot apply move {idx} ({raw_uci!r}) after an automatic terminal position."
            )
        cleaned_uci = (raw_uci or "").strip().lower()
        try:
            move = chess.Move.from_uci(cleaned_uci)
        except ValueError as exc:
            raise PositionValidationError(
                f"Invalid UCI move syntax at step {idx}: {raw_uci!r}."
            ) from exc

        if move not in board.legal_moves:
            raise PositionValidationError(
                f"Illegal move at step {idx}: {cleaned_uci!r} is not legal in this position."
            )
        board.push(move)

    return board


class InteractivePositionEvaluator:
    """Dedicated serialized local Stockfish evaluator isolated from the batch worker queue."""

    def __init__(
        self,
        *,
        settings: Settings,
        analyzer: EngineAnalyzer | None = None,
    ) -> None:
        self._settings = settings
        self._analyzer: EngineAnalyzer = analyzer or UCIEngineAnalyzer(
            binary_path=settings.stockfish_path,
            threads=settings.stockfish_interactive_threads,
            hash_mb=settings.stockfish_interactive_hash_mb,
        )
        self._lock = asyncio.Lock()

    async def evaluate(
        self,
        *,
        root_fen: str | None,
        moves_uci: list[str],
        depth: int | None = None,
        multipv: int = 3,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> EvaluatePositionResponse | None:
        """Validate and evaluate a position; returns None if caller disconnected before search."""
        board = build_validated_board(root_fen, moves_uci)
        side_to_move: Literal["white", "black"] = (
            "white" if board.turn == chess.WHITE else "black"
        )

        # Deterministic instant resolution for all 5 automatic terminal states (zero UCI search).
        terminal_reason = detect_terminal_reason(board)
        if terminal_reason is not None:
            terminal_eval = evaluate_terminal_position(board)
            assert terminal_eval is not None
            return EvaluatePositionResponse(
                fen=board.fen(),
                side_to_move=side_to_move,
                eval_cp=terminal_eval.eval_cp,
                eval_mate=terminal_eval.eval_mate,
                eval_win_prob_white=terminal_eval.eval_win_prob_white,
                is_terminal=True,
                terminal_reason=terminal_reason,
                engine_name=self._analyzer.engine_name,
                depth=0,
                top_pvs=[],
            )

        effective_depth = (
            depth if depth is not None else self._settings.stockfish_interactive_depth
        )
        timeout_sec = min(8.0, max(0.5, self._settings.stockfish_interactive_timeout_ms / 1000.0))

        async with self._lock:
            if is_disconnected is not None and await is_disconnected():
                return None

            try:
                position_eval = await asyncio.to_thread(
                    self._analyzer.evaluate_position,
                    board,
                    depth=effective_depth,
                    multipv=multipv,
                    timeout_sec=timeout_sec,
                    game=object(),
                )
            except EngineAnalysisError as exc:
                raise InteractiveEngineUnavailableError(
                    "Local chess engine is temporarily unavailable or timed out."
                ) from exc

            return EvaluatePositionResponse(
                fen=board.fen(),
                side_to_move=side_to_move,
                eval_cp=position_eval.eval_cp,
                eval_mate=position_eval.eval_mate,
                eval_win_prob_white=position_eval.eval_win_prob_white,
                is_terminal=position_eval.is_terminal,
                terminal_reason=None,
                engine_name=self._analyzer.engine_name,
                depth=0 if position_eval.is_terminal else effective_depth,
                top_pvs=[
                    TopPvLineRead.model_validate(pv.to_dict()) for pv in position_eval.top_pvs
                ],
            )

    def close(self) -> None:
        self._analyzer.close()
