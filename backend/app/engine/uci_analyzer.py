"""Pluggable local UCI chess engine boundary (ADR-011) wrapping python-chess SimpleEngine."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import chess
import chess.engine

from app.analysis.scoring import win_prob_white_from_eval
from app.engine.health import resolve_stockfish_path

MAX_PV_SAN_PLIES = 8


class EngineAnalysisError(RuntimeError):
    """Raised when the local UCI engine binary cannot start or fails mid-search."""


@dataclass(frozen=True)
class PvLine:
    """Single MultiPV candidate line with White-perspective evaluation and capped SAN moves."""

    rank: int
    move_uci: str
    move_san: str
    san_line: list[str]
    eval_cp: int | None
    eval_mate: int | None
    eval_win_prob_white: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "move_uci": self.move_uci,
            "move_san": self.move_san,
            "san_line": list(self.san_line),
            "eval_cp": self.eval_cp,
            "eval_mate": self.eval_mate,
            "eval_win_prob_white": self.eval_win_prob_white,
        }


@dataclass(frozen=True)
class PositionEvaluation:
    """Canonical White-perspective evaluation of a board position."""

    eval_cp: int | None
    eval_mate: int | None
    eval_win_prob_white: float
    top_pvs: list[PvLine]
    is_terminal: bool = False
    depth: int | None = None


class EngineAnalyzer(Protocol):
    """Pluggable local UCI engine interface (ADR-011)."""

    @property
    def engine_name(self) -> str: ...

    @property
    def cached_engine_name(self) -> str: ...

    def evaluate_position(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        timeout_sec: float,
        game: object | None = None,
    ) -> PositionEvaluation: ...

    def close(self) -> None: ...


def evaluate_terminal_position(board: chess.Board) -> PositionEvaluation | None:
    """Deterministically evaluate the exact 5 automatic terminal states without engine search.

    1. Checkmate -> eval_cp=None, eval_mate=0,
       wp_white=100.0 (White mated Black) or 0.0 (Black mated White).
    2. Stalemate, insufficient material, fivefold repetition, or 75-move rule ->
       eval_cp=0, eval_mate=None, wp_white=50.0.
    """
    if board.is_checkmate():
        # If it is Black's turn and Black is checkmated, White delivered checkmate.
        winner: Literal["white", "black"] = "white" if board.turn == chess.BLACK else "black"
        wp_white = win_prob_white_from_eval(None, 0, delivered_mate_winner=winner)
        return PositionEvaluation(
            eval_cp=None,
            eval_mate=0,
            eval_win_prob_white=wp_white,
            top_pvs=[],
            is_terminal=True,
            depth=0,
        )

    if (
        board.is_stalemate()
        or board.is_insufficient_material()
        or board.is_fivefold_repetition()
        or board.is_seventyfive_moves()
    ):
        return PositionEvaluation(
            eval_cp=0,
            eval_mate=None,
            eval_win_prob_white=50.0,
            top_pvs=[],
            is_terminal=True,
            depth=0,
        )

    return None


def _score_to_white_eval(
    score: chess.engine.PovScore,
    board_turn: chess.Color,
) -> tuple[int | None, int | None, float]:
    """Extract canonical White-perspective (eval_cp, eval_mate, eval_win_prob_white)."""
    white_score = score.white()
    if white_score.is_mate():
        mate_moves = white_score.mate()
        if mate_moves is None:
            return 0, None, 50.0
        if mate_moves == 0:
            winner: Literal["white", "black"] = "white" if board_turn == chess.BLACK else "black"
            return None, 0, win_prob_white_from_eval(None, 0, delivered_mate_winner=winner)
        return None, int(mate_moves), win_prob_white_from_eval(None, int(mate_moves))

    cp = white_score.score()
    cp_int = 0 if cp is None else int(cp)
    return cp_int, None, win_prob_white_from_eval(cp_int, None)


def _format_pv_san_line(
    board: chess.Board,
    pv_moves: list[chess.Move],
    max_plies: int = MAX_PV_SAN_PLIES,
) -> list[str]:
    """Convert up to `max_plies` UCI PV moves to clean SAN notation on a board copy."""
    sandbox = board.copy(stack=False)
    san_moves: list[str] = []
    for move in pv_moves[:max_plies]:
        if move not in sandbox.legal_moves:
            break
        san_moves.append(sandbox.san(move))
        sandbox.push(move)
    return san_moves


class UCIEngineAnalyzer:
    """Persistent local UCI chess engine analyzer backed by python-chess SimpleEngine."""

    def __init__(
        self,
        *,
        binary_path: str | None = None,
        threads: int = 2,
        hash_mb: int = 128,
        max_pv_plies: int = MAX_PV_SAN_PLIES,
        startup_timeout_sec: float = 10.0,
    ) -> None:
        self._configured_path = binary_path
        self._threads = max(1, threads)
        self._hash_mb = max(16, hash_mb)
        self._max_pv_plies = max(1, max_pv_plies)
        self._startup_timeout_sec = startup_timeout_sec
        self._engine: chess.engine.SimpleEngine | None = None
        self._engine_name: str = "Stockfish"

    @property
    def engine_name(self) -> str:
        if self._engine is None:
            with contextlib.suppress(EngineAnalysisError):
                self._ensure_engine()
        return self._engine_name

    @property
    def cached_engine_name(self) -> str:
        """Return known engine name without spawning a subprocess."""
        return self._engine_name or "Stockfish"

    def _ensure_engine(self) -> chess.engine.SimpleEngine:
        if self._engine is not None:
            return self._engine

        resolved = resolve_stockfish_path(self._configured_path)
        if not resolved:
            raise EngineAnalysisError(
                f"Local UCI engine binary not found or not executable: {self._configured_path}"
            )

        try:
            engine = chess.engine.SimpleEngine.popen_uci(
                resolved, timeout=self._startup_timeout_sec
            )
            # Track subprocess immediately so any configure() failure cleanly terminates/reaps it.
            self._engine = engine
            options: dict[str, Any] = {}
            if "Threads" in engine.options:
                options["Threads"] = self._threads
            if "Hash" in engine.options:
                options["Hash"] = self._hash_mb
            if options:
                engine.configure(options)

            self._engine_name = (engine.id.get("name") or "Stockfish").strip()[:120]
            return engine
        except Exception as exc:
            self.close()
            raise EngineAnalysisError(f"Failed to launch UCI engine at {resolved}: {exc}") from exc

    def evaluate_position(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        timeout_sec: float,
        game: object | None = None,
    ) -> PositionEvaluation:
        """Evaluate `board` (preserving full cumulative move_stack from B_0)."""
        terminal = evaluate_terminal_position(board)
        if terminal is not None:
            return terminal

        legal_count = board.legal_moves.count()
        if legal_count == 0:
            # Defensive fallback (checkmate/stalemate already handled above)
            return PositionEvaluation(
                eval_cp=0, eval_mate=None, eval_win_prob_white=50.0, top_pvs=[], is_terminal=True
            )

        effective_multipv = max(1, min(multipv, legal_count))
        engine = self._ensure_engine()

        try:
            # Pass `board` directly (with full move_stack) so python-chess sends
            # `position [startpos|fen <root>] moves ...` for accurate threefold-repetition eval.
            # Passing a distinct `game` token per game triggers `ucinewgame` cleanly between games.
            limit = chess.engine.Limit(depth=depth, time=timeout_sec)
            raw_infos = engine.analyse(board, limit=limit, multipv=effective_multipv, game=game)
        except (chess.engine.EngineTerminatedError, chess.engine.EngineError, TimeoutError) as exc:
            self.close()
            raise EngineAnalysisError(f"UCI engine failed during analysis: {exc}") from exc
        except Exception as exc:
            self.close()
            raise EngineAnalysisError(f"Unexpected UCI engine error: {exc}") from exc

        infos = raw_infos if isinstance(raw_infos, list) else [raw_infos]
        infos_sorted = sorted(infos, key=lambda item: int(item.get("multipv", 1)))[
            :effective_multipv
        ]

        top_pvs: list[PvLine] = []
        fallback_eval: tuple[int | None, int | None, float] | None = None
        achieved_depth: int | None = None

        for info in infos_sorted:
            if achieved_depth is None:
                raw_depth = info.get("depth")
                if isinstance(raw_depth, int) and raw_depth >= 0:
                    achieved_depth = raw_depth
            score = info.get("score")
            if score is None:
                continue
            eval_cp, eval_mate, wp_white = _score_to_white_eval(score, board.turn)
            if fallback_eval is None:
                fallback_eval = (eval_cp, eval_mate, wp_white)

            pv_moves = list(info.get("pv") or [])
            if not pv_moves:
                continue
            san_line = _format_pv_san_line(board, pv_moves, max_plies=self._max_pv_plies)
            if not san_line:
                continue

            top_pvs.append(
                PvLine(
                    rank=len(top_pvs) + 1,
                    move_uci=pv_moves[0].uci(),
                    move_san=san_line[0],
                    san_line=san_line,
                    eval_cp=eval_cp,
                    eval_mate=eval_mate,
                    eval_win_prob_white=wp_white,
                )
            )

        effective_achieved_depth = achieved_depth if achieved_depth is not None else depth

        if top_pvs:
            primary = top_pvs[0]
            return PositionEvaluation(
                eval_cp=primary.eval_cp,
                eval_mate=primary.eval_mate,
                eval_win_prob_white=primary.eval_win_prob_white,
                top_pvs=top_pvs,
                is_terminal=False,
                depth=effective_achieved_depth,
            )

        if fallback_eval is not None:
            return PositionEvaluation(
                eval_cp=fallback_eval[0],
                eval_mate=fallback_eval[1],
                eval_win_prob_white=fallback_eval[2],
                top_pvs=[],
                is_terminal=False,
                depth=effective_achieved_depth,
            )

        raise EngineAnalysisError("UCI engine returned no score information for position.")

    def force_abort(self) -> None:
        """Immediately close/kill an active engine subprocess to unblock a hung search."""
        engine = self._engine
        self._engine = None
        if engine is not None:
            with contextlib.suppress(Exception):
                engine.close()

    def close(self) -> None:
        engine = self._engine
        self._engine = None
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                with contextlib.suppress(Exception):
                    engine.close()
