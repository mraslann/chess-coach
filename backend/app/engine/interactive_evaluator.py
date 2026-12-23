"""Bounded, thread-safe local UCI interactive position evaluator (Spec 004, ADR-005/ADR-011)."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import chess

from app.config import Settings
from app.engine.uci_analyzer import (
    EngineAnalysisError,
    EngineAnalyzer,
    PositionEvaluation,
    UCIEngineAnalyzer,
    evaluate_terminal_position,
)
from app.schemas import EvaluatePositionResponse, TerminalReason, TopPvLineRead

MAX_INTERACTIVE_MOVES = 600
HARD_WATCHDOG_CEILING_SEC = 8.0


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
    """Dedicated serialized local Stockfish evaluator isolated from the batch worker queue.

    Uses a dedicated single-worker executor + threading.Lock so coroutine cancellation
    (client AbortController on rapid move scrubbing) can NEVER race two threads into the
    non-thread-safe UCIEngineAnalyzer, and enforces a hard wall-clock watchdog (<= 8.0s)
    that aborts/reaps a hung UCI subprocess and recovers cleanly on the next request.
    """

    def __init__(
        self,
        *,
        settings: Settings,
        analyzer: EngineAnalyzer | None = None,
        watchdog_timeout_sec: float | None = None,
    ) -> None:
        self._settings = settings
        self._analyzer: EngineAnalyzer = analyzer or UCIEngineAnalyzer(
            binary_path=settings.stockfish_path,
            threads=settings.stockfish_interactive_threads,
            hash_mb=settings.stockfish_interactive_hash_mb,
        )
        self._watchdog_override = watchdog_timeout_sec
        self._thread_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="cc-interactive-uci",
        )
        self._async_gate = asyncio.Lock()
        self._eval_cache_lock = threading.Lock()
        self._eval_cache: OrderedDict[
            tuple[str, int, int], EvaluatePositionResponse
        ] = OrderedDict()
        self._max_eval_cache = 256

    def _safe_cached_engine_name(self) -> str:
        """Read engine name without ever spawning a UCI subprocess."""
        cached = getattr(self._analyzer, "cached_engine_name", None)
        if isinstance(cached, str) and cached.strip():
            return cached.strip()
        return "Stockfish"

    def _abort_hung_engine(self) -> None:
        """Immediately terminate a hung UCI subprocess so the worker thread unblocks."""
        force_abort = getattr(self._analyzer, "force_abort", None)
        if callable(force_abort):
            with contextlib.suppress(Exception):
                force_abort()
        else:
            with contextlib.suppress(Exception):
                self._analyzer.close()

    def _run_search_sync(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        timeout_sec: float,
    ) -> tuple[PositionEvaluation, str]:
        with self._thread_lock:
            result = self._analyzer.evaluate_position(
                board,
                depth=depth,
                multipv=multipv,
                timeout_sec=timeout_sec,
                game=object(),
            )
            name = self._safe_cached_engine_name()
            return result, name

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

        # Deterministic instant resolution for all 5 automatic terminal states.
        # NEVER acquires engine lock or spawns a UCI subprocess (FR-006).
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
                engine_name=self._safe_cached_engine_name(),
                depth=0,
                top_pvs=[],
            )

        effective_depth = (
            depth if depth is not None else self._settings.stockfish_interactive_depth
        )
        position_fen = board.fen()
        eval_cache_key = (position_fen, effective_depth, multipv)
        with self._eval_cache_lock:
            cached_eval = self._eval_cache.get(eval_cache_key)
            if cached_eval is not None:
                self._eval_cache.move_to_end(eval_cache_key)
                return cached_eval
        timeout_sec = min(
            HARD_WATCHDOG_CEILING_SEC,
            max(0.5, self._settings.stockfish_interactive_timeout_ms / 1000.0),
        )
        watchdog_sec = (
            self._watchdog_override
            if self._watchdog_override is not None
            else min(timeout_sec + 2.0, HARD_WATCHDOG_CEILING_SEC)
        )

        async with self._async_gate:
            if is_disconnected is not None and await is_disconnected():
                return None

            loop = asyncio.get_running_loop()
            search_future = loop.run_in_executor(
                self._executor,
                lambda: self._run_search_sync(
                    board,
                    depth=effective_depth,
                    multipv=multipv,
                    timeout_sec=timeout_sec,
                ),
            )
            try:
                position_eval, resolved_engine_name = await asyncio.wait_for(
                    asyncio.shield(search_future),
                    timeout=watchdog_sec,
                )
            except TimeoutError:
                self._abort_hung_engine()
                # Wait briefly for the worker thread to release _thread_lock after abort
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(search_future, timeout=1.0)
                raise InteractiveEngineUnavailableError(
                    "Position evaluation timed out; local engine was reset."
                ) from None
            except EngineAnalysisError as exc:
                raise InteractiveEngineUnavailableError(
                    "Local chess engine is temporarily unavailable or timed out."
                ) from exc

            achieved_depth = (
                0
                if position_eval.is_terminal
                else (
                    position_eval.depth
                    if position_eval.depth is not None
                    else effective_depth
                )
            )
            response = EvaluatePositionResponse(
                fen=position_fen,
                side_to_move=side_to_move,
                eval_cp=position_eval.eval_cp,
                eval_mate=position_eval.eval_mate,
                eval_win_prob_white=position_eval.eval_win_prob_white,
                is_terminal=position_eval.is_terminal,
                terminal_reason=None,
                engine_name=resolved_engine_name,
                depth=achieved_depth,
                top_pvs=[
                    TopPvLineRead.model_validate(pv.to_dict()) for pv in position_eval.top_pvs
                ],
            )
            with self._eval_cache_lock:
                self._eval_cache[eval_cache_key] = response
                self._eval_cache.move_to_end(eval_cache_key)
                while len(self._eval_cache) > self._max_eval_cache:
                    self._eval_cache.popitem(last=False)
            return response

    def close(self) -> None:
        self._abort_hung_engine()
        with self._thread_lock:
            self._analyzer.close()
        self._executor.shutdown(wait=False, cancel_futures=True)
