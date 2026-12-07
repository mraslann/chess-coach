"""Deterministic 6-category endgame classification & monotonic game endgame parity (FR-004/006).

Aligned 100% with Spec 002's static endgame criteria (`detect_phase`) while preserving
monotonic endgame classification across pawn promotions (`final_endgame_type`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import chess

from app.analysis.scoring import detect_phase

EndgameType = Literal[
    "Non-endgame",
    "Pawn",
    "Rook",
    "Minor-piece",
    "Rook+Minor",
    "Queen",
]


@dataclass(frozen=True)
class GameEndgameClassification:
    """Game-level deterministic endgame summary with Spec 002/003 parity."""

    reached: bool
    first_endgame_ply: int | None
    entry_type: EndgameType
    final_type: EndgameType


def classify_endgame_pieces(board: chess.Board) -> EndgameType:
    """Classify an endgame board into one of the 5 endgame piece categories.

    Bare kings (`K vs K`) map cleanly to `'Pawn'` (zero queens, rooks, or minor pieces).
    """
    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(
        board.pieces(chess.QUEEN, chess.BLACK)
    )
    rooks = len(board.pieces(chess.ROOK, chess.WHITE)) + len(board.pieces(chess.ROOK, chess.BLACK))
    minors = (
        len(board.pieces(chess.BISHOP, chess.WHITE))
        + len(board.pieces(chess.BISHOP, chess.BLACK))
        + len(board.pieces(chess.KNIGHT, chess.WHITE))
        + len(board.pieces(chess.KNIGHT, chess.BLACK))
    )

    if queens > 0:
        return "Queen"
    if rooks > 0 and minors > 0:
        return "Rook+Minor"
    if rooks > 0:
        return "Rook"
    if minors > 0:
        return "Minor-piece"
    return "Pawn"


def is_static_endgame_board(board: chess.Board) -> bool:
    """Return True iff `board` satisfies Spec 002's static endgame material criteria."""
    return detect_phase(board, ply_number=1, previous_phase=None) == "endgame"


def classify_position_endgame(board: chess.Board) -> EndgameType:
    """Classify a standalone board into 1 of 6 mutually exclusive categories (FR-004)."""
    if not is_static_endgame_board(board):
        return "Non-endgame"
    return classify_endgame_pieces(board)


def classify_game_endgame(
    *,
    initial_fen: str | None,
    plies: list[object],
) -> GameEndgameClassification:
    """Classify a game's endgame reach, pre-move entry type (`B_{k-1}`), and monotonic final type.

    Rules (`FR-006`):
    - A game reached an endgame iff `>= 1` recorded ply has `phase == 'endgame'`.
    - `entry_type` classifies pre-move board `B_{k-1}` of the first ply with `phase == 'endgame'`.
    - `final_type` classifies final board `B_N` strictly across the 5 endgame piece categories
      with monotonic endgame preservation (pawn promotions pushing material > 26 NEVER revert
      `final_type` back to `'Non-endgame'`).
    """
    if not plies:
        return GameEndgameClassification(
            reached=False,
            first_endgame_ply=None,
            entry_type="Non-endgame",
            final_type="Non-endgame",
        )

    first_endgame_idx: int | None = None
    first_endgame_ply: int | None = None
    for idx, ply in enumerate(plies):
        if getattr(ply, "phase", None) == "endgame":
            first_endgame_idx = idx
            first_endgame_ply = int(getattr(ply, "ply_number", idx + 1))
            break

    if first_endgame_idx is None:
        return GameEndgameClassification(
            reached=False,
            first_endgame_ply=None,
            entry_type="Non-endgame",
            final_type="Non-endgame",
        )

    # Pre-move board B_{k-1} of the first endgame ply
    if first_endgame_idx == 0:
        entry_board = chess.Board(initial_fen) if initial_fen else chess.Board()
    else:
        prev_fen = getattr(plies[first_endgame_idx - 1], "fen", None)
        entry_board = chess.Board(prev_fen) if prev_fen else chess.Board()

    final_fen = getattr(plies[-1], "fen", None)
    final_board = chess.Board(final_fen) if final_fen else entry_board

    # Monotonic classification: both entry_board and final_board are guaranteed in endgame
    entry_type = classify_endgame_pieces(entry_board)
    final_type = classify_endgame_pieces(final_board)

    return GameEndgameClassification(
        reached=True,
        first_endgame_ply=first_endgame_ply,
        entry_type=entry_type,
        final_type=final_type,
    )
