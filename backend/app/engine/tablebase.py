"""Live 7-piece Syzygy Endgame Tablebase client (Lichess public API, SSRF-locked + LRU cached)."""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any

import chess
import httpx

from app.schemas import (
    TablebaseCategoryLiteral,
    TablebaseLookupResponse,
    TablebaseMoveRead,
)

logger = logging.getLogger(__name__)

MAX_TABLEBASE_PIECES = 7
_LICHESS_TABLEBASE_URL = "https://tablebase.lichess.ovh/standard"
_MAX_CACHE_ENTRIES = 512

_CACHE_LOCK = threading.Lock()
_TABLEBASE_CACHE: OrderedDict[str, TablebaseLookupResponse] = OrderedDict()

_VALID_CATEGORIES: frozenset[str] = frozenset(
    {
        "win",
        "maybe-win",
        "cursed-win",
        "draw",
        "blessed-loss",
        "maybe-loss",
        "loss",
        "unknown",
    }
)

# Lichess tablebase move entries report category from the OPPONENT's perspective
# after the move is played. Invert to the mover's perspective so UI labels
# ("Winning" / "Drawing" / "Losing") always match the side to move.
_INVERT_CATEGORY: dict[str, TablebaseCategoryLiteral] = {
    "win": "loss",
    "maybe-win": "maybe-loss",
    "cursed-win": "blessed-loss",
    "draw": "draw",
    "blessed-loss": "cursed-win",
    "maybe-loss": "maybe-win",
    "loss": "win",
    "unknown": "unknown",
}

_CATEGORY_RANK: dict[str, int] = {
    "win": 0,
    "maybe-win": 1,
    "cursed-win": 2,
    "draw": 3,
    "blessed-loss": 4,
    "maybe-loss": 5,
    "loss": 6,
    "unknown": 7,
}


class InvalidTablebaseFenError(ValueError):
    """Raised when the caller supplies a syntactically or legally invalid FEN."""


def clear_tablebase_cache() -> None:
    """Clear the in-memory LRU cache (intended for unit tests)."""
    with _CACHE_LOCK:
        _TABLEBASE_CACHE.clear()


def _normalize_category(raw: Any) -> TablebaseCategoryLiteral:
    if isinstance(raw, str) and raw in _VALID_CATEGORIES:
        return raw  # type: ignore[return-value]
    return "unknown"


def _invert_move_category(
    raw: Any,
    *,
    checkmate: bool,
    stalemate: bool,
    insufficient_material: bool,
) -> TablebaseCategoryLiteral:
    if checkmate:
        return "win"
    if stalemate or insufficient_material:
        return "draw"
    cat = _normalize_category(raw)
    return _INVERT_CATEGORY.get(cat, "unknown")


def _parse_int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _normalize_fen_for_cache(board: chess.Board) -> str:
    parts = board.fen().split()
    return " ".join(parts[:4])


def parse_and_validate_fen(fen: str) -> tuple[chess.Board, int]:
    cleaned = (fen or "").strip()
    if not cleaned or len(cleaned) > 128:
        raise InvalidTablebaseFenError("Provide a valid FEN string.")
    try:
        board = chess.Board(cleaned)
    except ValueError as exc:
        raise InvalidTablebaseFenError(f"Invalid FEN: {exc}") from exc
    if not board.is_valid():
        raise InvalidTablebaseFenError("FEN represents an illegal chess position.")
    return board, len(board.piece_map())


async def lookup_tablebase(
    fen: str,
    *,
    user_agent: str = "ChessCoach/0.1",
    timeout_sec: float = 4.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> TablebaseLookupResponse:
    """Query Lichess 7-piece Syzygy tablebase with strict eligibility guard & LRU cache."""
    board, piece_count = parse_and_validate_fen(fen)
    canonical_fen = board.fen()

    if piece_count > MAX_TABLEBASE_PIECES:
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=False,
            available=False,
            piece_count=piece_count,
            reason="too_many_pieces",
        )

    if board.has_castling_rights(chess.WHITE) or board.has_castling_rights(chess.BLACK):
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=False,
            available=False,
            piece_count=piece_count,
            reason="castling_rights",
        )

    if board.is_game_over():
        if board.is_checkmate():
            cat: TablebaseCategoryLiteral = "loss"
        else:
            cat = "draw"
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=True,
            available=True,
            piece_count=piece_count,
            category=cat,
            checkmate=board.is_checkmate(),
            stalemate=board.is_stalemate(),
            insufficient_material=board.is_insufficient_material(),
            moves=[],
        )

    cache_key = _normalize_fen_for_cache(board)
    with _CACHE_LOCK:
        cached = _TABLEBASE_CACHE.get(cache_key)
        if cached is not None:
            _TABLEBASE_CACHE.move_to_end(cache_key)
            return cached.model_copy(update={"fen": canonical_fen})

    headers = {
        "Accept": "application/json",
        "User-Agent": (user_agent or "ChessCoach/0.1").strip() or "ChessCoach/0.1",
    }

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_sec),
            follow_redirects=False,
            transport=transport,
        ) as client:
            resp = await client.get(
                _LICHESS_TABLEBASE_URL,
                params={"fen": canonical_fen},
                headers=headers,
            )
    except httpx.HTTPError as exc:
        logger.debug("Tablebase lookup network error: %s", exc)
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=True,
            available=False,
            piece_count=piece_count,
            reason="unavailable",
        )

    if resp.status_code != 200:
        logger.debug("Tablebase lookup returned HTTP %s", resp.status_code)
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=True,
            available=False,
            piece_count=piece_count,
            reason="rate_limited" if resp.status_code == 429 else "unavailable",
        )

    try:
        payload = resp.json()
    except ValueError:
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=True,
            available=False,
            piece_count=piece_count,
            reason="unavailable",
        )

    if not isinstance(payload, dict):
        return TablebaseLookupResponse(
            fen=canonical_fen,
            eligible=True,
            available=False,
            piece_count=piece_count,
            reason="unavailable",
        )

    raw_moves = payload.get("moves")
    parsed_moves: list[TablebaseMoveRead] = []
    if isinstance(raw_moves, list):
        for item in raw_moves:
            if not isinstance(item, dict):
                continue
            uci = str(item.get("uci") or "").strip().lower()
            san = str(item.get("san") or "").strip()
            if not uci or not san:
                continue
            m_checkmate = bool(item.get("checkmate"))
            m_stalemate = bool(item.get("stalemate"))
            m_insuff = bool(item.get("insufficient_material"))
            mover_cat = _invert_move_category(
                item.get("category"),
                checkmate=m_checkmate,
                stalemate=m_stalemate,
                insufficient_material=m_insuff,
            )
            raw_dtz = _parse_int_or_none(item.get("dtz"))
            raw_dtm = _parse_int_or_none(item.get("dtm"))
            parsed_moves.append(
                TablebaseMoveRead(
                    uci=uci,
                    san=san,
                    category=mover_cat,
                    dtz=abs(raw_dtz) if raw_dtz is not None else None,
                    dtm=abs(raw_dtm) if raw_dtm is not None else None,
                    zeroing=bool(item.get("zeroing")),
                    checkmate=m_checkmate,
                    stalemate=m_stalemate,
                    insufficient_material=m_insuff,
                )
            )

    # Preserve Lichess Syzygy's optimal ordering within each outcome category
    # (fastest/zeroing wins first, longest-resistance losses first).
    parsed_moves.sort(
        key=lambda m: (
            _CATEGORY_RANK.get(m.category, 7),
            0 if m.checkmate else 1,
        )
    )

    top_dtz = _parse_int_or_none(payload.get("dtz"))
    top_dtm = _parse_int_or_none(payload.get("dtm"))
    result = TablebaseLookupResponse(
        fen=canonical_fen,
        eligible=True,
        available=True,
        piece_count=piece_count,
        category=_normalize_category(payload.get("category")),
        dtz=abs(top_dtz) if top_dtz is not None else None,
        dtm=abs(top_dtm) if top_dtm is not None else None,
        checkmate=bool(payload.get("checkmate")),
        stalemate=bool(payload.get("stalemate")),
        insufficient_material=bool(payload.get("insufficient_material")),
        moves=parsed_moves[:20],
    )

    with _CACHE_LOCK:
        _TABLEBASE_CACHE[cache_key] = result
        _TABLEBASE_CACHE.move_to_end(cache_key)
        while len(_TABLEBASE_CACHE) > _MAX_CACHE_ENTRIES:
            _TABLEBASE_CACHE.popitem(last=False)

    return result
