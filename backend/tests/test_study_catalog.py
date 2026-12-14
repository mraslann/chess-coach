"""100% python-chess legality & hygiene validation for Opening & Phase catalogs (T017, T030)."""

from __future__ import annotations

import re

import chess

from app.coaching.opening_book import get_opening_book_catalog
from app.coaching.study_catalog import get_study_guide_catalog

BANNED_COPY_RE = re.compile(
    r"\b(?:plies|centipawns?|acpl|game review|brilliant)\b",
    re.IGNORECASE,
)


def test_opening_book_all_34_entries_enriched_legal_and_clean() -> None:
    book = get_opening_book_catalog().entries
    assert len(book) == 34

    for entry in book:
        key = entry.family_key
        assert key.strip()
        assert entry.goal.strip(), f"{key}: missing goal"
        assert entry.pawn_structure.strip(), f"{key}: missing pawn_structure"
        assert entry.piece_squares.strip(), f"{key}: missing piece_squares"
        assert entry.pitfall.strip(), f"{key}: missing pitfall"
        assert set(entry.level_focus.keys()) == {"beginner", "improver", "club", "advanced"}
        for band, text in entry.level_focus.items():
            assert text.strip(), f"{key}: empty level_focus[{band}]"

        # Starter line legal canonical SAN
        board = chess.Board()
        for san in entry.san_moves:
            mv = board.parse_san(san)
            assert board.san(mv) == san
            board.push(mv)

        # 3-4 realistic opponent responses per opening, 100% legal canonical SAN
        assert 3 <= len(entry.responses) <= 4, f"{key}: expected 3-4 responses"
        seen_ids: set[str] = set()
        for resp in entry.responses:
            assert resp.id not in seen_ids, f"{key}: duplicate response id {resp.id}"
            seen_ids.add(resp.id)
            assert resp.label.strip()
            assert resp.opponent_move_hint.strip()
            assert resp.plan.strip()
            assert resp.key_break.strip()
            assert len(resp.san_moves) >= 4
            assert len(resp.uci_moves) == len(resp.san_moves)

            rboard = chess.Board()
            for san, uci in zip(resp.san_moves, resp.uci_moves, strict=True):
                mv = rboard.parse_san(san)
                assert rboard.san(mv) == san
                assert mv.uci() == uci
                rboard.push(mv)

        # Copy hygiene across all prose fields
        prose = " ".join(
            [
                entry.name,
                entry.goal,
                entry.pawn_structure,
                entry.piece_squares,
                entry.pitfall,
                *entry.level_focus.values(),
                *(
                    f"{r.label} {r.opponent_move_hint} {r.plan} {r.key_break}"
                    for r in entry.responses
                ),
            ]
        )
        assert not BANNED_COPY_RE.search(prose), f"Banned jargon in opening {key}: {prose}"


def test_study_guides_catalog_all_18_guides_legal_and_clean() -> None:
    catalog = get_study_guide_catalog().guides
    assert len(catalog) == 18

    by_category: dict[str, int] = {}
    band_priorities: dict[str, list[int]] = {
        "beginner": [],
        "improver": [],
        "club": [],
        "advanced": [],
    }

    for guide in catalog:
        slug = guide.slug
        assert slug.strip()
        by_category[guide.category] = by_category.get(guide.category, 0) + 1
        assert guide.title.strip()
        assert guide.subtitle.strip()
        assert guide.goal.strip()
        assert guide.pitfall.strip()
        assert len(guide.checklist) >= 3
        assert set(guide.level_focus.keys()) == {"beginner", "improver", "club", "advanced"}
        assert set(guide.band_priority.keys()) == {"beginner", "improver", "club", "advanced"}
        for band, rank in guide.band_priority.items():
            band_priorities[band].append(rank)

        assert 2 <= len(guide.scenarios) <= 4, f"{slug}: expected 2-4 scenarios"
        for sc in guide.scenarios:
            board = chess.Board(sc.fen)
            assert board.is_valid(), f"{slug}/{sc.id}: invalid fen"
            assert len(sc.san_moves) >= 2
            assert len(sc.uci_moves) == len(sc.san_moves)
            for san, uci in zip(sc.san_moves, sc.uci_moves, strict=True):
                mv = board.parse_san(san)
                assert board.san(mv) == san, f"{slug}/{sc.id}: non-canonical SAN {san}"
                assert mv.uci() == uci
                board.push(mv)

        prose = " ".join(
            [
                guide.title,
                guide.subtitle,
                guide.goal,
                guide.pawn_structure or "",
                guide.pitfall,
                *guide.checklist,
                *guide.level_focus.values(),
                *(f"{s.label} {s.explanation} {s.key_idea}" for s in guide.scenarios),
            ]
        )
        assert not BANNED_COPY_RE.search(prose), f"Banned jargon in guide {slug}"

    assert by_category == {
        "tactics_checkmates": 6,
        "middlegame": 6,
        "endgame": 6,
    }
    for band, ranks in band_priorities.items():
        assert sorted(ranks) == list(range(1, 19)), f"{band} priorities must be 1..18"
