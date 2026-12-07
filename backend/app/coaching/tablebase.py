"""Optional <=7-piece Syzygy endgame tablebase lookup with local Stockfish fallback (FR-008)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import chess
import httpx

from app.config import Settings
from app.engine.interactive_evaluator import (
    InteractiveEngineUnavailableError,
    InteractivePositionEvaluator,
)

MAX_TABLEBASE_PIECES = 7


@dataclass(frozen=True)
class TablebaseMove:
    san: str
    uci: str
    category: str | None = None
    dtz: int | None = None
    dtm: int | None = None


@dataclass(frozen=True)
class TablebaseLookupResult:
    applicable: bool
    piece_count: int
    source: Literal["not_applicable", "tablebase", "local_engine_fallback", "unavailable"]
    outcome: Literal["win", "draw", "loss", "unknown"] | None
    side_to_move: Literal["white", "black"]
    dtz: int | None
    dtm: int | None
    eval_cp: int | None
    eval_mate: int | None
    eval_win_prob_white: float | None
    best_moves: list[TablebaseMove]
    note: str | None = None


def _normalize_lichess_category(category: str | None) -> Literal["win", "draw", "loss", "unknown"]:
    cat = (category or "").strip().lower()
    if cat in {"win", "maybe-win", "cursed-win"}:
        return "win" if cat == "win" else "draw"
    if cat in {"loss", "maybe-loss", "blessed-loss"}:
        return "loss" if cat == "loss" else "draw"
    if cat == "draw":
        return "draw"
    return "unknown"


def _outcome_from_engine_eval(
    *,
    side_to_move: Literal["white", "black"],
    eval_cp: int | None,
    eval_mate: int | None,
    win_prob_white: float,
) -> Literal["win", "draw", "loss", "unknown"]:
    wp_side = win_prob_white if side_to_move == "white" else 100.0 - win_prob_white
    if eval_mate is not None:
        if eval_mate > 0:
            return "win" if side_to_move == "white" else "loss"
        if eval_mate < 0:
            return "loss" if side_to_move == "white" else "win"
        return "loss"
    if wp_side >= 80.0 or (
        eval_cp is not None and (eval_cp if side_to_move == "white" else -eval_cp) >= 200
    ):
        return "win"
    if wp_side <= 20.0 or (
        eval_cp is not None and (eval_cp if side_to_move == "white" else -eval_cp) <= -200
    ):
        return "loss"
    return "draw"


async def lookup_endgame_tablebase(
    *,
    board: chess.Board,
    settings: Settings,
    interactive_evaluator: InteractivePositionEvaluator,
    http_client: httpx.AsyncClient | None = None,
) -> TablebaseLookupResult:
    """Query optional Lichess Syzygy tablebase for <=7-piece positions with Stockfish fallback."""
    piece_count = len(board.piece_map())
    side_to_move: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"

    if piece_count > MAX_TABLEBASE_PIECES:
        return TablebaseLookupResult(
            applicable=False,
            piece_count=piece_count,
            source="not_applicable",
            outcome=None,
            side_to_move=side_to_move,
            dtz=None,
            dtm=None,
            eval_cp=None,
            eval_mate=None,
            eval_win_prob_white=None,
            best_moves=[],
            note=f"Position has {piece_count} pieces (tablebase applies to <= 7 pieces).",
        )

    fallback_reason: str | None = None
    if settings.tablebase_enabled and settings.tablebase_base_url.strip():
        timeout_sec = min(float(settings.tablebase_timeout_sec), 2.5)
        ua = (settings.chesscom_user_agent or "").strip() or "ChessCoach/0.1"
        headers = {"User-Agent": ua, "Accept": "application/json"}
        url = settings.tablebase_base_url.strip()
        try:
            if http_client is not None:
                resp = await http_client.get(
                    url,
                    params={"fen": board.fen()},
                    headers=headers,
                    timeout=timeout_sec,
                )
            else:
                async with httpx.AsyncClient(timeout=timeout_sec) as client:
                    resp = await client.get(
                        url,
                        params={"fen": board.fen()},
                        headers=headers,
                    )
            if resp.status_code == 200:
                payload = resp.json()
                outcome = _normalize_lichess_category(payload.get("category"))
                best_moves: list[TablebaseMove] = []
                for mv_item in (payload.get("moves") or [])[:5]:
                    uci = str(mv_item.get("uci") or "").strip().lower()
                    if not uci:
                        continue
                    try:
                        move = chess.Move.from_uci(uci)
                        if move not in board.legal_moves:
                            continue
                        san = board.san(move)
                    except ValueError:
                        continue
                    best_moves.append(
                        TablebaseMove(
                            san=san,
                            uci=uci,
                            category=str(mv_item.get("category") or "") or None,
                            dtz=mv_item.get("dtz"),
                            dtm=mv_item.get("dtm"),
                        )
                    )
                return TablebaseLookupResult(
                    applicable=True,
                    piece_count=piece_count,
                    source="tablebase",
                    outcome=outcome,
                    side_to_move=side_to_move,
                    dtz=payload.get("dtz"),
                    dtm=payload.get("dtm"),
                    eval_cp=None,
                    eval_mate=None,
                    eval_win_prob_white=(
                        100.0
                        if (outcome == "win" and side_to_move == "white")
                        or (outcome == "loss" and side_to_move == "black")
                        else 0.0
                        if (outcome == "loss" and side_to_move == "white")
                        or (outcome == "win" and side_to_move == "black")
                        else 50.0
                        if outcome == "draw"
                        else None
                    ),
                    best_moves=best_moves,
                    note="Exact 7-piece Syzygy tablebase truth.",
                )
            fallback_reason = (
                f"Online tablebase returned status {resp.status_code}; "
                "fell back to local Stockfish."
            )
        except (httpx.HTTPError, ValueError, OSError):
            fallback_reason = (
                "Online tablebase unavailable or timed out; fell back to local Stockfish."
            )
    else:
        fallback_reason = "Online tablebase disabled; evaluated with local Stockfish."

    # Deterministic local Stockfish fallback
    try:
        eval_res = await interactive_evaluator.evaluate(
            root_fen=board.fen(),
            moves_uci=[],
            depth=min(16, settings.stockfish_interactive_depth + 2),
            multipv=3,
        )
    except InteractiveEngineUnavailableError:
        return TablebaseLookupResult(
            applicable=True,
            piece_count=piece_count,
            source="unavailable",
            outcome="unknown",
            side_to_move=side_to_move,
            dtz=None,
            dtm=None,
            eval_cp=None,
            eval_mate=None,
            eval_win_prob_white=None,
            best_moves=[],
            note=(
                f"{fallback_reason} Local Stockfish engine is currently unavailable; "
                "tablebase evaluation could not be completed."
            ),
        )
    assert eval_res is not None
    fallback_moves = [
        TablebaseMove(san=pv.move_san, uci=pv.move_uci) for pv in eval_res.top_pvs[:3]
    ]
    return TablebaseLookupResult(
        applicable=True,
        piece_count=piece_count,
        source="local_engine_fallback",
        outcome=_outcome_from_engine_eval(
            side_to_move=side_to_move,
            eval_cp=eval_res.eval_cp,
            eval_mate=eval_res.eval_mate,
            win_prob_white=eval_res.eval_win_prob_white,
        ),
        side_to_move=side_to_move,
        dtz=None,
        dtm=None,
        eval_cp=eval_res.eval_cp,
        eval_mate=eval_res.eval_mate,
        eval_win_prob_white=eval_res.eval_win_prob_white,
        best_moves=fallback_moves,
        note=fallback_reason,
    )
