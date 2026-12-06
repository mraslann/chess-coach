"""Canonical termination category mapping shared by Overview analytics & Games API (FR-006)."""

from __future__ import annotations

from typing import Literal

TerminationCategory = Literal[
    "checkmate",
    "resignation",
    "timeout",
    "abandonment",
    "agreement",
    "stalemate",
    "repetition",
    "insufficient_material",
    "fifty_move",
    "other",
]

DECISIVE_CATEGORY_ORDER: tuple[TerminationCategory, ...] = (
    "checkmate",
    "resignation",
    "timeout",
    "abandonment",
    "other",
)

DRAW_CATEGORY_ORDER: tuple[TerminationCategory, ...] = (
    "agreement",
    "stalemate",
    "repetition",
    "insufficient_material",
    "fifty_move",
    "other",
)

TERMINATION_LABELS: dict[TerminationCategory, str] = {
    "checkmate": "Checkmate",
    "resignation": "Resignation",
    "timeout": "Timeout",
    "abandonment": "Abandonment",
    "agreement": "Draw by agreement",
    "stalemate": "Stalemate",
    "repetition": "Repetition",
    "insufficient_material": "Insufficient material",
    "fifty_move": "50-move rule",
    "other": "Other",
}

DECISIVE_CODE_TO_CATEGORY: dict[str, TerminationCategory] = {
    "checkmated": "checkmate",
    "resigned": "resignation",
    "timeout": "timeout",
    "abandoned": "abandonment",
}

DRAW_CODE_TO_CATEGORY: dict[str, TerminationCategory] = {
    "agreed": "agreement",
    "stalemate": "stalemate",
    "repetition": "repetition",
    "insufficient": "insufficient_material",
    "timevsinsufficient": "insufficient_material",
    "50move": "fifty_move",
}

CATEGORY_TO_CODES: dict[TerminationCategory, tuple[str, ...]] = {
    "checkmate": ("checkmated",),
    "resignation": ("resigned",),
    "timeout": ("timeout",),
    "abandonment": ("abandoned",),
    "agreement": ("agreed",),
    "stalemate": ("stalemate",),
    "repetition": ("repetition",),
    "insufficient_material": ("insufficient", "timevsinsufficient"),
    "fifty_move": ("50move",),
    "other": (),
}

KNOWN_DECISIVE_CODES: tuple[str, ...] = tuple(DECISIVE_CODE_TO_CATEGORY.keys())
KNOWN_DRAW_CODES: tuple[str, ...] = tuple(DRAW_CODE_TO_CATEGORY.keys())


def map_termination_category(
    player_result: str, raw_termination: str | None
) -> TerminationCategory:
    """Map Spec 001's canonical termination code into a Spec 003 analytical category."""
    code = (raw_termination or "").strip().lower()
    if player_result == "draw":
        return DRAW_CODE_TO_CATEGORY.get(code, "other")
    return DECISIVE_CODE_TO_CATEGORY.get(code, "other")
