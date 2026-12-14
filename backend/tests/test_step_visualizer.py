"""Deterministic tests for Study Board visual step narrator (`step_visualizer.py`)."""

from __future__ import annotations

import chess

from app.coaching.opening_book import get_opening_book_catalog
from app.coaching.step_visualizer import build_step_visuals
from app.coaching.study_catalog import get_study_guide_catalog

_VALID_SQUARES = frozenset(chess.SQUARE_NAMES)


def test_step_visualizer_covers_all_curated_openings_and_phase_guides() -> None:
    """Every curated opening response and phase scenario produces exact, valid step visuals."""
    openings = get_opening_book_catalog()
    for entry in openings.entries:
        for resp in entry.responses:
            visuals = build_step_visuals(
                root_fen=chess.STARTING_FEN,
                san_moves=list(resp.san_moves),
                is_opening=True,
                summary_hint=resp.plan,
                key_takeaway=resp.key_break,
            )
            assert len(visuals) == len(resp.san_moves) + 1
            for idx, step in enumerate(visuals):
                assert step.step_index == idx
                assert step.caption.strip()
                assert "plies" not in step.caption.lower()
                assert "centipawn" not in step.caption.lower()
                assert len(step.shapes) <= 3
                for sh in step.shapes:
                    assert sh.from_square in _VALID_SQUARES
                    if sh.to_square is not None:
                        assert sh.to_square in _VALID_SQUARES

    guides = get_study_guide_catalog()
    for guide in guides.guides:
        for sc in guide.scenarios:
            visuals = build_step_visuals(
                root_fen=sc.fen,
                san_moves=list(sc.san_moves),
                is_opening=False,
                scenario_kind=sc.kind,
                summary_hint=sc.explanation,
                key_takeaway=sc.key_idea,
            )
            assert len(visuals) == len(sc.san_moves) + 1
            for idx, step in enumerate(visuals):
                assert step.step_index == idx
                assert step.caption.strip()
                assert len(step.shapes) <= 3
                for sh in step.shapes:
                    assert sh.from_square in _VALID_SQUARES
                    if sh.to_square is not None:
                        assert sh.to_square in _VALID_SQUARES


def test_step_visualizer_detects_checkmate_double_attack_and_defense_arrows() -> None:
    """Plain-English captions and threat/good arrows reflect exact board geometry."""
    # Back-rank checkmate in 2
    mate_steps = build_step_visuals(
        root_fen="3r2k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 30",
        san_moves=["Re8+", "Rxe8"],
        is_opening=False,
        scenario_kind="technique",
    )
    assert any(sh.tone == "threat" and sh.to_square == "g8" for sh in mate_steps[1].shapes)
    assert "check" in mate_steps[1].caption.lower()

    # Pure checkmate on move 1
    mate1 = build_step_visuals(
        root_fen="6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 30",
        san_moves=["Re8#"],
        is_opening=False,
        scenario_kind="technique",
    )
    assert "checkmate" in mate1[1].caption.lower()
    assert any(sh.tone == "threat" and sh.from_square == "g8" for sh in mate1[1].shapes)

    # London ...Qb6 attacking b2 -> Qb3 defending b2 draws threat arrow then good defense arrow!
    london_qb6 = build_step_visuals(
        root_fen=chess.STARTING_FEN,
        san_moves=["d4", "d5", "Bf4", "c5", "e3", "Nc6", "c3", "Qb6", "Qb3"],
        is_opening=True,
    )
    qb6_step = london_qb6[8]
    qb3_step = london_qb6[9]
    assert any(
        sh.tone == "threat" and sh.from_square == "b6" and sh.to_square == "b2"
        for sh in qb6_step.shapes
    )
    assert any(
        sh.tone == "good" and sh.from_square == "b3" and sh.to_square == "b2"
        for sh in qb3_step.shapes
    )
    assert "unprotected" in qb6_step.caption.lower()
    assert "protect" in qb3_step.caption.lower()
