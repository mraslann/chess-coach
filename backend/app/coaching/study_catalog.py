"""Bundled offline 18-guide Phase Study Catalog loader & python-chess validator (Spec 007)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import chess

from app.analysis.patterns import ErrorNatureKey, StrategicMotifKey, TacticalMotifKey
from app.analytics.endgame_playbook import ReachableEndgameType
from app.coaching.rating_profile import CoachingBand

_DATA_PATH = Path(__file__).resolve().parent / "data" / "study_guides.json"

StudyGuideCategory = Literal["tactics_checkmates", "middlegame", "endgame"]
StudyScenarioKind = Literal["good_plan", "common_mistake", "defense", "technique"]
_REQUIRED_BANDS: tuple[CoachingBand, ...] = ("beginner", "improver", "club", "advanced")


@dataclass(frozen=True)
class StudyScenario:
    id: str
    label: str
    kind: StudyScenarioKind
    fen: str
    orientation: Literal["white", "black"]
    san_moves: tuple[str, ...]
    uci_moves: tuple[str, ...]
    explanation: str
    key_idea: str


@dataclass(frozen=True)
class PhaseStudyGuide:
    slug: str
    category: StudyGuideCategory
    title: str
    subtitle: str
    recommended_bands: tuple[CoachingBand, ...]
    band_priority: dict[CoachingBand, int]
    goal: str
    checklist: tuple[str, ...]
    pawn_structure: str | None
    pitfall: str
    level_focus: dict[CoachingBand, str]
    linked_tactical_motifs: tuple[TacticalMotifKey, ...]
    linked_strategic_motifs: tuple[StrategicMotifKey, ...]
    linked_error_natures: tuple[ErrorNatureKey, ...]
    linked_endgame_type: ReachableEndgameType | None
    scenarios: tuple[StudyScenario, ...]


def _validate_and_compile_scenario(
    fen: str,
    san_moves: list[str],
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    board = chess.Board(fen)
    if not board.is_valid():
        raise ValueError(f"Invalid FEN in study_guides.json: {fen!r}")
    canonical_fen = board.fen()
    canonical_san: list[str] = []
    canonical_uci: list[str] = []
    for raw in san_moves:
        move = board.parse_san(raw)
        canonical_san.append(board.san(move))
        canonical_uci.append(move.uci())
        board.push(move)
    return canonical_fen, tuple(canonical_san), tuple(canonical_uci)


class StudyGuideCatalog:
    """100% offline in-memory Phase Study Guide catalog (< 5ms lookup)."""

    def __init__(self, guides: list[PhaseStudyGuide]) -> None:
        self._guides = tuple(guides)
        self._by_slug: dict[str, PhaseStudyGuide] = {g.slug: g for g in guides}
        self._by_category: dict[StudyGuideCategory, tuple[PhaseStudyGuide, ...]] = {
            "tactics_checkmates": tuple(g for g in guides if g.category == "tactics_checkmates"),
            "middlegame": tuple(g for g in guides if g.category == "middlegame"),
            "endgame": tuple(g for g in guides if g.category == "endgame"),
        }

    @property
    def guides(self) -> tuple[PhaseStudyGuide, ...]:
        return self._guides

    def get_by_slug(self, slug: str) -> PhaseStudyGuide | None:
        return self._by_slug.get((slug or "").strip().lower())

    def by_category(self, category: StudyGuideCategory) -> tuple[PhaseStudyGuide, ...]:
        return self._by_category[category]


@lru_cache(maxsize=1)
def get_study_guide_catalog() -> StudyGuideCatalog:
    """Load and python-chess-validate all 18 curated phase study guides once in memory."""
    raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    guides: list[PhaseStudyGuide] = []
    seen_slugs: set[str] = set()

    for item in raw["guides"]:
        slug = str(item["slug"]).strip().lower()
        if not slug or slug in seen_slugs:
            raise ValueError(f"Duplicate or empty study guide slug: {slug!r}")
        seen_slugs.add(slug)

        compiled_scenarios: list[StudyScenario] = []
        seen_sc_ids: set[str] = set()
        for sc in item["scenarios"]:
            sc_id = str(sc["id"]).strip().lower()
            if not sc_id or sc_id in seen_sc_ids:
                raise ValueError(f"Duplicate scenario id {sc_id!r} in guide {slug!r}")
            seen_sc_ids.add(sc_id)
            canonical_fen, c_san, c_uci = _validate_and_compile_scenario(
                str(sc["fen"]), list(sc["san_moves"])
            )
            compiled_scenarios.append(
                StudyScenario(
                    id=sc_id,
                    label=str(sc["label"]).strip(),
                    kind=sc["kind"],
                    fen=canonical_fen,
                    orientation="black" if sc.get("orientation") == "black" else "white",
                    san_moves=c_san,
                    uci_moves=c_uci,
                    explanation=str(sc["explanation"]).strip(),
                    key_idea=str(sc["key_idea"]).strip(),
                )
            )

        raw_priority = item.get("band_priority") or {}
        band_priority: dict[CoachingBand, int] = {
            band: int(raw_priority[band]) for band in _REQUIRED_BANDS
        }
        raw_focus = item.get("level_focus") or {}
        level_focus: dict[CoachingBand, str] = {
            band: str(raw_focus[band]).strip() for band in _REQUIRED_BANDS
        }

        guides.append(
            PhaseStudyGuide(
                slug=slug,
                category=item["category"],
                title=str(item["title"]).strip(),
                subtitle=str(item["subtitle"]).strip(),
                recommended_bands=tuple(item["recommended_bands"]),
                band_priority=band_priority,
                goal=str(item["goal"]).strip(),
                checklist=tuple(str(c).strip() for c in item["checklist"] if str(c).strip()),
                pawn_structure=(
                    str(item["pawn_structure"]).strip()
                    if item.get("pawn_structure") is not None
                    else None
                ),
                pitfall=str(item["pitfall"]).strip(),
                level_focus=level_focus,
                linked_tactical_motifs=tuple(item.get("linked_tactical_motifs") or []),
                linked_strategic_motifs=tuple(item.get("linked_strategic_motifs") or []),
                linked_error_natures=tuple(item.get("linked_error_natures") or []),
                linked_endgame_type=item.get("linked_endgame_type"),
                scenarios=tuple(compiled_scenarios),
            )
        )

    return StudyGuideCatalog(guides)
