"""Bundled offline CC0 opening catalog lookup & verified book continuations (FR-008)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import chess

from app.analytics.openings import normalize_opening_text
from app.coaching.rating_profile import CoachingBand

_DATA_PATH = Path(__file__).resolve().parent / "data" / "cc0_openings.json"

OpeningInitiator = Literal["white", "black", "mutual"]
_REQUIRED_BANDS: tuple[CoachingBand, ...] = ("beginner", "improver", "club", "advanced")


@dataclass(frozen=True)
class OpeningResponseLine:
    id: str
    label: str
    opponent_move_hint: str
    san_moves: tuple[str, ...]
    uci_moves: tuple[str, ...]
    plan: str
    key_break: str


@dataclass(frozen=True)
class CounterLineEntry:
    for_side: Literal["white", "black"]
    label: str
    eco: str
    san_moves: tuple[str, ...]
    uci_moves: tuple[str, ...]
    idea: str = ""


@dataclass(frozen=True)
class OpeningCatalogEntry:
    eco: str
    name: str
    family_key: str
    initiator: OpeningInitiator
    recommended_side: Literal["white", "black"]
    style_tags: tuple[str, ...]
    san_moves: tuple[str, ...]
    uci_moves: tuple[str, ...]
    epd_positions: tuple[str, ...]
    description: str
    ideas: tuple[str, ...]
    pitfall: str
    counter_lines: tuple[CounterLineEntry, ...]
    goal: str = ""
    pawn_structure: str = ""
    piece_squares: str = ""
    level_focus: dict[CoachingBand, str] | None = None
    responses: tuple[OpeningResponseLine, ...] = ()


def _board_epd_key(board: chess.Board) -> str:
    """Canonical 4-field FEN key for transposition-aware offline position lookup."""
    parts = board.fen().split()
    return " ".join(parts[:4])


def _validate_and_compile_line(
    san_moves: list[str],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Replay SAN moves from standard start, returning canonical (san, uci, epd_prefix_keys)."""
    board = chess.Board()
    canonical_san: list[str] = []
    canonical_uci: list[str] = []
    epds: list[str] = []
    for raw in san_moves:
        move = board.parse_san(raw)
        canonical_san.append(board.san(move))
        canonical_uci.append(move.uci())
        board.push(move)
        epds.append(_board_epd_key(board))
    return tuple(canonical_san), tuple(canonical_uci), tuple(epds)


class OpeningBookCatalog:
    """100% offline in-memory CC0 opening catalog (< 5ms lookup)."""

    def __init__(self, entries: list[OpeningCatalogEntry]) -> None:
        self._entries = tuple(entries)
        self._by_family: dict[str, OpeningCatalogEntry] = {
            entry.family_key: entry for entry in entries
        }
        # Map 4-field EPD -> deepest matching (entry, ply_depth)
        self._by_epd: dict[str, list[tuple[OpeningCatalogEntry, int]]] = {}
        for entry in entries:
            for depth, epd in enumerate(entry.epd_positions, start=1):
                self._by_epd.setdefault(epd, []).append((entry, depth))

    @property
    def entries(self) -> tuple[OpeningCatalogEntry, ...]:
        return self._entries

    def get_by_family_key(self, family_key: str) -> OpeningCatalogEntry | None:
        return self._by_family.get((family_key or "").strip().lower())

    def initiator_for_family(self, family_key: str) -> OpeningInitiator:
        entry = self.get_by_family_key(family_key)
        if entry is not None:
            return entry.initiator
        # Deterministic defaults for families in app.analytics.openings not explicitly in catalog
        key = (family_key or "").strip().lower()
        white_prefixes = (
            "london",
            "italian",
            "ruy-lopez",
            "scotch",
            "vienna",
            "queens-gambit",
            "catalan",
            "english-opening",
            "reti",
            "bird",
            "trompowsky",
            "torre",
            "colle",
            "stonewall",
            "kings-gambit",
            "kings-indian-attack",
            "bishops-opening",
            "ponziani",
            "center-game",
            "four-knights",
            "three-knights",
            "nimzowitsch-larsen",
            "polish",
            "grob",
            "saragossa",
            "kings-fianchetto",
            "van-t-kruijs",
            "mieses",
            "barnes",
            "anderssen",
            "ware",
            "sodium",
            "clemenz",
            "amar",
            "kadas",
            "gedult",
        )
        black_prefixes = (
            "sicilian",
            "caro-kann",
            "french",
            "scandinavian",
            "petrov",
            "philidor",
            "pirc",
            "modern",
            "alekhine",
            "owens",
            "nimzowitsch-defense",
            "slav",
            "queens-gambit-declined",
            "queens-gambit-accepted",
            "tarrasch",
            "albin",
            "chigorin",
            "nimzo-indian",
            "queens-indian",
            "bogo-indian",
            "kings-indian-defense",
            "grunfeld",
            "benko",
            "benoni",
            "old-indian",
            "budapest",
            "dutch",
            "englund",
            "english-defense",
        )
        if any(key.startswith(p) for p in black_prefixes):
            return "black"
        if any(key.startswith(p) for p in white_prefixes):
            return "white"
        return "mutual"

    def lookup_by_query(self, query: str) -> list[OpeningCatalogEntry]:
        """Match by family_key, ECO code, or normalized opening name."""
        raw = (query or "").strip()
        if not raw:
            return []
        lower = raw.lower()
        if lower in self._by_family:
            return [self._by_family[lower]]

        upper = raw.upper()
        eco_matches = [e for e in self._entries if e.eco.upper() == upper]
        if eco_matches:
            return eco_matches

        norm = normalize_opening_text(raw)
        if not norm:
            return []
        matches = [
            e
            for e in self._entries
            if norm in normalize_opening_text(e.name) or norm in e.family_key.replace("-", " ")
        ]
        return matches[:5]

    def lookup_by_board(self, board: chess.Board) -> dict[str, object]:
        """Identify opening from current board position and return legal book continuations."""
        epd = _board_epd_key(board)
        hits = self._by_epd.get(epd, [])

        # Also inspect move_stack prefix if caller supplied full history from standard start
        if not hits and board.move_stack:
            replay = board.copy()
            while replay.move_stack:
                replay.pop()
                cand = self._by_epd.get(_board_epd_key(replay), [])
                if cand:
                    hits = cand
                    break

        if not hits:
            return {
                "found": False,
                "eco": None,
                "opening_name": None,
                "family_key": None,
                "continuations": [],
            }

        # Pick deepest matching canonical line
        hits_sorted = sorted(hits, key=lambda pair: pair[1], reverse=True)
        primary_entry, matched_depth = hits_sorted[0]

        continuations: list[dict[str, object]] = []
        seen_lines: set[tuple[str, ...]] = set()
        for entry, depth in hits_sorted:
            # Remaining book moves from current board if exact current EPD matches
            if depth < len(entry.epd_positions) and entry.epd_positions[depth - 1] == epd:
                rem = entry.san_moves[depth:]
                if rem and rem not in seen_lines:
                    # Verify legality from current board
                    test_board = board.copy(stack=False)
                    verified: list[str] = []
                    for san in rem:
                        try:
                            mv = test_board.parse_san(san)
                            verified.append(test_board.san(mv))
                            test_board.push(mv)
                        except ValueError:
                            verified = []
                            break
                    if verified:
                        seen_lines.add(tuple(verified))
                        continuations.append(
                            {
                                "label": entry.name,
                                "eco": entry.eco,
                                "san_moves": verified,
                            }
                        )

        return {
            "found": True,
            "eco": primary_entry.eco,
            "opening_name": primary_entry.name,
            "family_key": primary_entry.family_key,
            "initiator": primary_entry.initiator,
            "matched_ply_depth": matched_depth,
            "description": primary_entry.description,
            "ideas": list(primary_entry.ideas),
            "pitfall": primary_entry.pitfall,
            "starter_line_san": list(primary_entry.san_moves),
            "continuations": continuations[:4],
            "counter_lines": [
                {
                    "for_side": cl.for_side,
                    "label": cl.label,
                    "eco": cl.eco,
                    "san_moves": list(cl.san_moves),
                    "idea": cl.idea,
                }
                for cl in primary_entry.counter_lines
            ],
        }


@lru_cache(maxsize=1)
def get_opening_book_catalog() -> OpeningBookCatalog:
    """Load and validate bundled CC0 opening catalog once in memory."""
    raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    entries: list[OpeningCatalogEntry] = []
    for item in raw["openings"]:
        san_moves, uci_moves, epds = _validate_and_compile_line(item["san_moves"])
        compiled_counters: list[CounterLineEntry] = []
        for cl in item.get("counter_lines", []):
            c_san, c_uci, _ = _validate_and_compile_line(cl["san_moves"])
            compiled_counters.append(
                CounterLineEntry(
                    for_side=cl["for_side"],
                    label=str(cl["label"]),
                    eco=str(cl.get("eco") or item["eco"]),
                    san_moves=c_san,
                    uci_moves=c_uci,
                    idea=str(cl.get("idea") or "").strip(),
                )
            )
        compiled_responses: list[OpeningResponseLine] = []
        for resp in item.get("responses", []):
            r_san, r_uci, _ = _validate_and_compile_line(resp["san_moves"])
            compiled_responses.append(
                OpeningResponseLine(
                    id=str(resp["id"]).strip(),
                    label=str(resp["label"]).strip(),
                    opponent_move_hint=str(resp.get("opponent_move_hint") or "").strip(),
                    san_moves=r_san,
                    uci_moves=r_uci,
                    plan=str(resp.get("plan") or "").strip(),
                    key_break=str(resp.get("key_break") or "").strip(),
                )
            )
        raw_level_focus = item.get("level_focus") or {}
        compiled_level_focus: dict[CoachingBand, str] = {
            band: str(raw_level_focus.get(band) or item.get("description") or "").strip()
            for band in _REQUIRED_BANDS
        }
        raw_ideas = item.get("ideas") or []
        ideas_tuple = tuple(str(x).strip() for x in raw_ideas if str(x).strip())
        entries.append(
            OpeningCatalogEntry(
                eco=str(item["eco"]),
                name=str(item["name"]),
                family_key=str(item["family_key"]),
                initiator=item["initiator"],
                recommended_side=item["recommended_side"],
                style_tags=tuple(item.get("style_tags", [])),
                san_moves=san_moves,
                uci_moves=uci_moves,
                epd_positions=epds,
                description=str(item.get("description", "")),
                ideas=ideas_tuple,
                pitfall=str(item.get("pitfall") or "").strip(),
                counter_lines=tuple(compiled_counters),
                goal=str(item.get("goal") or item.get("description") or "").strip(),
                pawn_structure=str(item.get("pawn_structure") or "").strip(),
                piece_squares=str(item.get("piece_squares") or "").strip(),
                level_focus=compiled_level_focus,
                responses=tuple(compiled_responses),
            )
        )
    return OpeningBookCatalog(entries)
