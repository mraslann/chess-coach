"""Deterministic 4-step opening family consolidation & ECO fallback table (FR-007).

Shared by Overview analytics, game ingestion/ORM persistence, Alembic migration 0003,
and GET /api/games?opening_family=<key> drill-down queries for 100% parity (SC-003).
"""

from __future__ import annotations

import re

UNCLASSIFIED_KEY = "unclassified"
UNCLASSIFIED_DISPLAY = "Unclassified Opening"
MAX_FAMILY_KEY_LEN = 96

_APOSTROPHE_RE = re.compile(r"['’`]")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_BASE_SPLIT_RE = re.compile(r"[:,\u2014\u2013]")

# Pass 1: Ordered prefix-match rules (most-specific-first).
# Matches `normalized == pattern or normalized.startswith(f"{pattern} ")`, preventing
# sub-variation names (e.g. "Four Knights Game: Italian Variation", "English Opening:
# Reversed Sicilian", "Petrov's Defense: French Attack") from hijacking the parent family.
_PREFIX_OPENING_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    # Specific Queen's Pawn / Indian / Gambits before broader prefixes
    (
        "queens-gambit-declined",
        "Queen's Gambit Declined",
        ("queens gambit declined", "qgd"),
    ),
    (
        "queens-gambit-accepted",
        "Queen's Gambit Accepted",
        ("queens gambit accepted", "qga"),
    ),
    (
        "slav-defense",
        "Slav Defense",
        ("semi slav", "slav defense", "slav"),
    ),
    (
        "tarrasch-defense",
        "Tarrasch Defense",
        ("tarrasch defense",),
    ),
    (
        "albin-countergambit",
        "Albin Countergambit",
        ("albin countergambit", "albin counter gambit"),
    ),
    (
        "chigorin-defense",
        "Chigorin Defense",
        ("chigorin defense",),
    ),
    (
        "queens-gambit",
        "Queen's Gambit",
        ("queens gambit",),
    ),
    (
        "nimzo-indian-defense",
        "Nimzo-Indian Defense",
        ("nimzo indian",),
    ),
    (
        "queens-indian-defense",
        "Queen's Indian Defense",
        ("queens indian",),
    ),
    (
        "bogo-indian-defense",
        "Bogo-Indian Defense",
        ("bogo indian",),
    ),
    (
        "kings-indian-attack",
        "King's Indian Attack",
        ("kings indian attack",),
    ),
    (
        "kings-indian-defense",
        "King's Indian Defense",
        ("kings indian defense", "kings indian"),
    ),
    (
        "grunfeld-defense",
        "Grünfeld Defense",
        ("grunfeld", "gruenfeld"),
    ),
    (
        "benko-gambit",
        "Benko Gambit",
        ("benko gambit", "volga gambit"),
    ),
    (
        "benoni-defense",
        "Benoni Defense",
        ("benoni",),
    ),
    (
        "old-indian-defense",
        "Old Indian Defense",
        ("old indian",),
    ),
    (
        "budapest-gambit",
        "Budapest Gambit",
        ("budapest",),
    ),
    (
        "catalan-opening",
        "Catalan Opening",
        ("catalan",),
    ),
    (
        "dutch-defense",
        "Dutch Defense",
        ("dutch defense", "dutch"),
    ),
    (
        "london-system",
        "London System",
        ("london system", "london"),
    ),
    (
        "trompowsky-attack",
        "Trompowsky Attack",
        ("trompowsky",),
    ),
    (
        "torre-attack",
        "Torre Attack",
        ("torre attack",),
    ),
    (
        "colle-system",
        "Colle System",
        ("colle system", "colle zukertort", "colle"),
    ),
    (
        "stonewall-attack",
        "Stonewall Attack",
        ("stonewall attack",),
    ),
    (
        "englund-gambit",
        "Englund Gambit",
        ("englund gambit",),
    ),
    # Major 1.e4 defenses & openings
    (
        "sicilian-defense",
        "Sicilian Defense",
        ("closed sicilian", "alapin sicilian", "sicilian"),
    ),
    (
        "caro-kann-defense",
        "Caro-Kann Defense",
        ("caro kann",),
    ),
    (
        "french-defense",
        "French Defense",
        ("french defense", "french"),
    ),
    (
        "scandinavian-defense",
        "Scandinavian Defense",
        ("scandinavian", "center counter"),
    ),
    (
        "alekhine-defense",
        "Alekhine's Defense",
        ("alekhines defense", "alekhine defense", "alekhine"),
    ),
    (
        "pirc-defense",
        "Pirc Defense",
        ("pirc",),
    ),
    (
        "modern-defense",
        "Modern Defense",
        ("modern defense", "robatsch"),
    ),
    (
        "owens-defense",
        "Owen's Defense",
        ("owens defense", "owen defense"),
    ),
    (
        "nimzowitsch-defense",
        "Nimzowitsch Defense",
        ("nimzowitsch defense",),
    ),
    (
        "ruy-lopez",
        "Ruy Lopez",
        ("ruy lopez", "spanish game", "spanish opening", "spanish"),
    ),
    (
        "italian-game",
        "Italian Game",
        (
            "italian game",
            "giuoco piano",
            "giuoco pianissimo",
            "two knights defense",
            "evans gambit",
            "hungarian defense",
            "fried liver",
            "italian",
        ),
    ),
    (
        "scotch-game",
        "Scotch Game",
        ("scotch game", "scotch gambit", "scotch"),
    ),
    (
        "four-knights-game",
        "Four Knights Game",
        ("four knights",),
    ),
    (
        "three-knights-game",
        "Three Knights Game",
        ("three knights",),
    ),
    (
        "petrov-defense",
        "Petrov's Defense",
        (
            "petrovs defense",
            "petrov defense",
            "petrov",
            "petroff",
            "russian game",
            "stafford gambit",
        ),
    ),
    (
        "philidor-defense",
        "Philidor Defense",
        ("philidor",),
    ),
    (
        "vienna-game",
        "Vienna Game",
        ("vienna game", "vienna gambit", "vienna"),
    ),
    (
        "kings-gambit",
        "King's Gambit",
        ("kings gambit",),
    ),
    (
        "bishops-opening",
        "Bishop's Opening",
        ("bishops opening", "bishop opening"),
    ),
    (
        "ponziani-opening",
        "Ponziani Opening",
        ("ponziani",),
    ),
    (
        "center-game",
        "Center Game",
        ("center game", "danish gambit"),
    ),
    # Flank openings — explicit English Defense BEFORE English Opening!
    (
        "english-defense",
        "English Defense",
        ("english defense",),
    ),
    (
        "english-opening",
        "English Opening",
        ("english opening", "english"),
    ),
    (
        "reti-opening",
        "Réti Opening",
        ("reti opening", "reti"),
    ),
    (
        "bird-opening",
        "Bird's Opening",
        ("birds opening", "bird opening"),
    ),
    (
        "nimzowitsch-larsen-attack",
        "Nimzowitsch-Larsen Attack",
        ("nimzowitsch larsen", "larsens opening", "larsen opening"),
    ),
    (
        "polish-opening",
        "Polish Opening",
        ("polish opening", "sokolsky", "orangutan"),
    ),
    (
        "grob-opening",
        "Grob's Attack",
        ("grobs attack", "grob attack", "grob opening"),
    ),
    # Broad fallbacks for generic pawn openings
    (
        "queens-pawn-game",
        "Queen's Pawn Game",
        ("queens pawn", "indian game", "indian defense"),
    ),
    (
        "kings-pawn-game",
        "King's Pawn Game",
        ("kings pawn", "kings knight opening"),
    ),
)

# Pass 2: Safe unambiguous containment fallback ONLY for transposed/prefixed forms
# that cannot collide with unrelated variation names.
_CONTAINMENT_OPENING_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "sicilian-defense",
        "Sicilian Defense",
        ("closed sicilian", "alapin sicilian", "grand prix attack", "smith morra"),
    ),
    ("caro-kann-defense", "Caro-Kann Defense", ("caro kann",)),
    ("london-system", "London System", ("london system",)),
    ("queens-gambit-declined", "Queen's Gambit Declined", ("queens gambit declined",)),
    ("queens-gambit-accepted", "Queen's Gambit Accepted", ("queens gambit accepted",)),
    ("slav-defense", "Slav Defense", ("semi slav", "slav defense")),
    ("nimzo-indian-defense", "Nimzo-Indian Defense", ("nimzo indian",)),
    ("queens-indian-defense", "Queen's Indian Defense", ("queens indian defense",)),
    ("kings-indian-defense", "King's Indian Defense", ("kings indian defense",)),
    ("grunfeld-defense", "Grünfeld Defense", ("grunfeld", "gruenfeld")),
    ("benoni-defense", "Benoni Defense", ("benoni",)),
    ("ruy-lopez", "Ruy Lopez", ("ruy lopez",)),
    (
        "italian-game",
        "Italian Game",
        ("giuoco piano", "giuoco pianissimo", "two knights defense", "evans gambit", "fried liver"),
    ),
    ("philidor-defense", "Philidor Defense", ("philidor defense",)),
    ("pirc-defense", "Pirc Defense", ("pirc defense",)),
    ("alekhine-defense", "Alekhine's Defense", ("alekhines defense", "alekhine defense")),
    ("catalan-opening", "Catalan Opening", ("catalan opening",)),
    ("bird-opening", "Bird's Opening", ("birds opening", "bird opening")),
)

_CANONICAL_DISPLAY_BY_KEY: dict[str, str] = {
    key: display for key, display, _ in _PREFIX_OPENING_RULES
}


def normalize_opening_text(raw: str) -> str:
    """Step 1: lowercase, strip apostrophes, fold punctuation to spaces, collapse whitespace."""
    lowered = raw.strip().lower()
    lowered = (
        lowered.replace("é", "e")
        .replace("è", "e")
        .replace("ü", "u")
        .replace("ö", "o")
        .replace("ä", "a")
    )
    no_apostrophes = _APOSTROPHE_RE.sub("", lowered)
    spaced = _NON_ALNUM_RE.sub(" ", no_apostrophes)
    return " ".join(spaced.split())


def _resolve_from_eco_code(eco_code: str) -> tuple[str, str]:
    """Deterministic ECO-code family table (Step 3b)."""
    code = eco_code.strip().upper()
    if len(code) != 3 or code[0] not in "ABCDE" or not code[1:].isdigit():
        slug = _NON_ALNUM_RE.sub("-", code.lower()).strip("-")[: MAX_FAMILY_KEY_LEN - 4].strip("-")
        return (
            f"eco-{slug}" if slug else UNCLASSIFIED_KEY,
            f"ECO {code}" if slug else UNCLASSIFIED_DISPLAY,
        )

    letter = code[0]
    num = int(code[1:])

    if letter == "A":
        if num == 1:
            return ("nimzowitsch-larsen-attack", "Nimzowitsch-Larsen Attack")
        if 2 <= num <= 3:
            return ("bird-opening", "Bird's Opening")
        if 4 <= num <= 9:
            return ("reti-opening", "Réti Opening")
        if 10 <= num <= 39:
            return ("english-opening", "English Opening")
        if 40 <= num <= 44:
            return ("queens-pawn-game", "Queen's Pawn Game")
        if 45 <= num <= 46:
            return ("trompowsky-attack", "Trompowsky Attack")
        if 47 <= num <= 49:
            return ("queens-indian-defense", "Queen's Indian Defense")
        if 51 <= num <= 52:
            return ("budapest-gambit", "Budapest Gambit")
        if 53 <= num <= 55:
            return ("old-indian-defense", "Old Indian Defense")
        if 56 <= num <= 79:
            return ("benoni-defense", "Benoni Defense")
        if 80 <= num <= 99:
            return ("dutch-defense", "Dutch Defense")
    elif letter == "B":
        if num == 0:
            return ("kings-pawn-game", "King's Pawn Game")
        if num == 1:
            return ("scandinavian-defense", "Scandinavian Defense")
        if 2 <= num <= 5:
            return ("alekhine-defense", "Alekhine's Defense")
        if num == 6:
            return ("modern-defense", "Modern Defense")
        if 7 <= num <= 9:
            return ("pirc-defense", "Pirc Defense")
        if 10 <= num <= 19:
            return ("caro-kann-defense", "Caro-Kann Defense")
        if 20 <= num <= 99:
            return ("sicilian-defense", "Sicilian Defense")
    elif letter == "C":
        if 0 <= num <= 19:
            return ("french-defense", "French Defense")
        if 20 <= num <= 22:
            return ("center-game", "Center Game")
        if 23 <= num <= 24:
            return ("bishops-opening", "Bishop's Opening")
        if 25 <= num <= 29:
            return ("vienna-game", "Vienna Game")
        if 30 <= num <= 39:
            return ("kings-gambit", "King's Gambit")
        if num == 41:
            return ("philidor-defense", "Philidor Defense")
        if 42 <= num <= 43:
            return ("petrov-defense", "Petrov's Defense")
        if 44 <= num <= 45:
            return ("scotch-game", "Scotch Game")
        if num == 46:
            return ("three-knights-game", "Three Knights Game")
        if 47 <= num <= 49:
            return ("four-knights-game", "Four Knights Game")
        if 50 <= num <= 59:
            return ("italian-game", "Italian Game")
        if 60 <= num <= 99:
            return ("ruy-lopez", "Ruy Lopez")
    elif letter == "D":
        if 0 <= num <= 5:
            return ("queens-pawn-game", "Queen's Pawn Game")
        if num == 6:
            return ("queens-gambit", "Queen's Gambit")
        if num == 7:
            return ("chigorin-defense", "Chigorin Defense")
        if 8 <= num <= 9:
            return ("albin-countergambit", "Albin Countergambit")
        if 10 <= num <= 19:
            return ("slav-defense", "Slav Defense")
        if 20 <= num <= 29:
            return ("queens-gambit-accepted", "Queen's Gambit Accepted")
        if 30 <= num <= 69:
            return ("queens-gambit-declined", "Queen's Gambit Declined")
        if 70 <= num <= 99:
            return ("grunfeld-defense", "Grünfeld Defense")
    elif letter == "E":
        if 0 <= num <= 9:
            return ("catalan-opening", "Catalan Opening")
        if num == 11:
            return ("bogo-indian-defense", "Bogo-Indian Defense")
        if 12 <= num <= 19:
            return ("queens-indian-defense", "Queen's Indian Defense")
        if 20 <= num <= 59:
            return ("nimzo-indian-defense", "Nimzo-Indian Defense")
        if 60 <= num <= 99:
            return ("kings-indian-defense", "King's Indian Defense")

    return (f"eco-{code.lower()}", f"ECO {code}")


def resolve_opening_family(
    opening_name: str | None,
    eco_code: str | None,
) -> tuple[str, str]:
    """Consolidate a game's opening metadata into canonical (family_key, display_name) (FR-007)."""
    cleaned_name = (opening_name or "").strip()
    if cleaned_name and cleaned_name != "?":
        normalized = normalize_opening_text(cleaned_name)
        if normalized:
            # Pass 1 (highest priority): prefix match on canonical family opening names
            for family_key, display_name, patterns in _PREFIX_OPENING_RULES:
                for pattern in patterns:
                    if normalized == pattern or normalized.startswith(f"{pattern} "):
                        return (family_key, display_name)

            # Pass 2: safe unambiguous containment fallback for transposed/prefixed variations
            padded = f" {normalized} "
            for family_key, display_name, patterns in _CONTAINMENT_OPENING_RULES:
                for pattern in patterns:
                    if f" {pattern} " in padded:
                        return (family_key, display_name)

            # Step 3a: deterministic base-name fallback before ':' or ','
            base_raw = _BASE_SPLIT_RE.split(cleaned_name, maxsplit=1)[0].strip()
            base_display = base_raw or cleaned_name
            base_norm = normalize_opening_text(base_display)
            if base_norm:
                slug = base_norm.replace(" ", "-")[:MAX_FAMILY_KEY_LEN].strip("-")
                if slug:
                    return (slug, base_display[:120])

    cleaned_eco = (eco_code or "").strip().upper()
    if cleaned_eco and cleaned_eco != "?":
        return _resolve_from_eco_code(cleaned_eco)

    return (UNCLASSIFIED_KEY, UNCLASSIFIED_DISPLAY)


def display_name_for_family_key(
    family_key: str,
    sample_opening_name: str | None = None,
    sample_eco_code: str | None = None,
) -> str:
    """Resolve human display name for a stored family_key."""
    if family_key == UNCLASSIFIED_KEY:
        return UNCLASSIFIED_DISPLAY
    known = _CANONICAL_DISPLAY_BY_KEY.get(family_key)
    if known is not None:
        return known
    _, derived = resolve_opening_family(sample_opening_name, sample_eco_code)
    return derived


def format_eco_range(eco_codes: set[str] | list[str]) -> str | None:
    """Format sorted unique ECO codes into a compact range like 'B10–B19' or 'C50'."""
    valid = sorted({c.strip().upper() for c in eco_codes if c and c.strip() and c.strip() != "?"})
    if not valid:
        return None
    if len(valid) == 1:
        return valid[0]
    return f"{valid[0]}–{valid[-1]}"
