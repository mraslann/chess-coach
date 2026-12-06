"""Unit tests for FR-007 deterministic 4-step opening family consolidation."""

from __future__ import annotations

from app.analytics.openings import (
    UNCLASSIFIED_DISPLAY,
    UNCLASSIFIED_KEY,
    format_eco_range,
    normalize_opening_text,
    resolve_opening_family,
)


def test_punctuation_and_apostrophe_normalization_matches_url_slugs() -> None:
    assert normalize_opening_text("Caro-Kann Defense: Advance Variation") == (
        "caro kann defense advance variation"
    )
    assert normalize_opening_text("Caro Kann Defense Advance Variation") == (
        "caro kann defense advance variation"
    )
    assert normalize_opening_text("Queen's Gambit Declined: Harrwitz Attack") == (
        "queens gambit declined harrwitz attack"
    )
    assert normalize_opening_text("Queens Gambit Declined Harrwitz Attack") == (
        "queens gambit declined harrwitz attack"
    )


def test_canonical_family_consolidation_across_pgn_and_url_variants() -> None:
    assert resolve_opening_family("Caro-Kann Defense: Advance Variation", "B12") == (
        "caro-kann-defense",
        "Caro-Kann Defense",
    )
    assert resolve_opening_family("Caro Kann Defense Advance Variation", "B12") == (
        "caro-kann-defense",
        "Caro-Kann Defense",
    )
    assert resolve_opening_family("Queen's Gambit Declined: Harrwitz", "D37") == (
        "queens-gambit-declined",
        "Queen's Gambit Declined",
    )
    assert resolve_opening_family("Queens Gambit Declined Harrwitz", "D37") == (
        "queens-gambit-declined",
        "Queen's Gambit Declined",
    )
    assert resolve_opening_family("Closed Sicilian Defense", "B23") == (
        "sicilian-defense",
        "Sicilian Defense",
    )
    assert resolve_opening_family("Giuoco Piano Game: Main Line", "C53") == (
        "italian-game",
        "Italian Game",
    )
    assert resolve_opening_family("Two Knights Defense: Polerio", "C58") == (
        "italian-game",
        "Italian Game",
    )
    assert resolve_opening_family("Spanish Game: Morphy Defense", "C78") == (
        "ruy-lopez",
        "Ruy Lopez",
    )
    assert resolve_opening_family("Nimzo-Indian Defense: Rubinstein", "E54") == (
        "nimzo-indian-defense",
        "Nimzo-Indian Defense",
    )
    assert resolve_opening_family("King's Indian Defense: Mar del Plata", "E97") == (
        "kings-indian-defense",
        "King's Indian Defense",
    )


def test_ordered_specificity_prevents_substring_misclassification() -> None:
    # "English Attack" inside Sicilian must resolve to Sicilian Defense, NOT English Opening
    assert resolve_opening_family("Sicilian Defense: Najdorf, English Attack", "B90") == (
        "sicilian-defense",
        "Sicilian Defense",
    )
    # King's Indian Attack must stay distinct from King's Indian Defense
    assert resolve_opening_family("King's Indian Attack: Symmetrical", "A07") == (
        "kings-indian-attack",
        "King's Indian Attack",
    )
    # Queen's Gambit Accepted must not fall into Queen's Gambit generic
    assert resolve_opening_family("Queen's Gambit Accepted: Central Variation", "D20") == (
        "queens-gambit-accepted",
        "Queen's Gambit Accepted",
    )


def test_real_chesscom_cross_family_variation_collisions_do_not_misclassify() -> None:
    cases = [
        ("English Defense", "A40", ("english-defense", "English Defense")),
        ("English Defense: Poli Gambit", "A40", ("english-defense", "English Defense")),
        (
            "Four Knights Game: Italian Variation",
            "C50",
            ("four-knights-game", "Four Knights Game"),
        ),
        (
            "Four Knights Game: Spanish Variation",
            "C48",
            ("four-knights-game", "Four Knights Game"),
        ),
        (
            "Four Knights Game: Scotch Variation",
            "C47",
            ("four-knights-game", "Four Knights Game"),
        ),
        (
            "English Opening: Four Knights System",
            "A28",
            ("english-opening", "English Opening"),
        ),
        (
            "English Opening: Reversed Sicilian",
            "A20",
            ("english-opening", "English Opening"),
        ),
        (
            "English Opening: Caro-Kann Defensive System",
            "A11",
            ("english-opening", "English Opening"),
        ),
        (
            "English Opening: Anglo-Dutch",
            "A10",
            ("english-opening", "English Opening"),
        ),
        (
            "English Opening: Anglo-Scandinavian",
            "A10",
            ("english-opening", "English Opening"),
        ),
        (
            "Petrov's Defense: French Attack",
            "C42",
            ("petrov-defense", "Petrov's Defense"),
        ),
        (
            "Petrov's Defense: Italian Variation",
            "C42",
            ("petrov-defense", "Petrov's Defense"),
        ),
        (
            "King's Gambit Accepted: Modern Defense",
            "C36",
            ("kings-gambit", "King's Gambit"),
        ),
        (
            "King's Gambit Accepted: Scandinavian",
            "C34",
            ("kings-gambit", "King's Gambit"),
        ),
        (
            "Bishop's Opening: Vienna Hybrid",
            "C24",
            ("bishops-opening", "Bishop's Opening"),
        ),
        (
            "French Defense: King's Indian Attack",
            "C00",
            ("french-defense", "French Defense"),
        ),
        (
            "Sicilian Defense: King's Indian Attack",
            "B20",
            ("sicilian-defense", "Sicilian Defense"),
        ),
        (
            "Réti Opening: Anglo-Slav",
            "A12",
            ("reti-opening", "Réti Opening"),
        ),
    ]
    for opening_name, eco, expected in cases:
        assert resolve_opening_family(opening_name, eco) == expected, (
            f"Misclassified {opening_name!r} ({eco})"
        )


def test_eco_fallback_respects_max_family_key_length() -> None:
    huge_eco = "X" * 150
    key, _ = resolve_opening_family(None, huge_eco)
    assert key.startswith("eco-")
    assert len(key) <= 96


def test_deterministic_fallbacks_base_name_eco_and_unclassified() -> None:
    # 3a: unknown opening name uses base name before ':' or ','
    assert resolve_opening_family("Bongcloud Attack: Hotbox Variation", None) == (
        "bongcloud-attack",
        "Bongcloud Attack",
    )
    assert resolve_opening_family("Amar Opening, Paris Gambit", "A00") == (
        "amar-opening",
        "Amar Opening",
    )
    # 3b: missing opening_name falls back to ECO table
    assert resolve_opening_family(None, "B12") == ("caro-kann-defense", "Caro-Kann Defense")
    assert resolve_opening_family("?", "C65") == ("ruy-lopez", "Ruy Lopez")
    assert resolve_opening_family("", "A00") == ("eco-a00", "ECO A00")
    # 3c: missing both maps to unclassified
    assert resolve_opening_family(None, None) == (UNCLASSIFIED_KEY, UNCLASSIFIED_DISPLAY)
    assert resolve_opening_family("?", "?") == (UNCLASSIFIED_KEY, UNCLASSIFIED_DISPLAY)


def test_format_eco_range() -> None:
    assert format_eco_range(set()) is None
    assert format_eco_range({"B12"}) == "B12"
    assert format_eco_range({"B19", "B10", "B12"}) == "B10–B19"
