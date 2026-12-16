"""Canonical theme taxonomy, labels, cues, study-guide slugs & escaped LIKE helpers (Spec 008)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.analytics.endgame_playbook import (
    ENDGAME_PLAYBOOK,
    ERROR_NATURE_CATALOG,
    REACHABLE_ENDGAME_ORDER,
    STRATEGIC_MOTIF_CATALOG,
    TACTICAL_MOTIF_CATALOG,
    TACTICAL_MOTIF_ORDER,
    ReachableEndgameType,
)
from app.analytics.openings import UNCLASSIFIED_KEY, display_name_for_family_key

TrainingCategory = Literal["tactics", "strategic", "endgames", "openings"]

_STRATEGIC_ORDER: tuple[str, ...] = (
    "gave_up_bishop_pair_open",
    "weakened_castled_king",
    "traded_down_when_behind",
    "avoided_simplification_when_ahead",
    "bad_endgame_transition",
    "delayed_development_or_castling",
)

_REACHABLE_ENDGAME_SET: frozenset[str] = frozenset(REACHABLE_ENDGAME_ORDER)


@dataclass(frozen=True)
class ThemeInfo:
    theme_key: str
    label: str
    cue: str
    category: TrainingCategory
    study_guide_slug: str | None


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards (\\, %, _) so motif keys with '_' match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def format_theme_tags(primary_theme: str, secondary_themes: list[str]) -> str:
    """Serialize deduplicated canonical theme keys into pipe-delimited `|k1|k2|` (<= 512 chars)."""
    ordered: list[str] = []
    seen: set[str] = set()
    for raw in [primary_theme, *secondary_themes]:
        key = raw.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        ordered.append(key)
    encoded = f"|{'|'.join(ordered)}|"
    if len(encoded) <= 512:
        return encoded
    # Keep as many complete tags as fit within VARCHAR(512)
    kept: list[str] = []
    size = 1
    for key in ordered:
        if size + len(key) + 1 > 512:
            break
        kept.append(key)
        size += len(key) + 1
    return f"|{'|'.join(kept)}|" if kept else f"|{primary_theme[:510]}|"


def parse_theme_tags(raw_tags: str | None, fallback_primary: str | None = None) -> list[str]:
    """Parse pipe-delimited `theme_tags` into deduplicated canonical theme keys."""
    seen: set[str] = set()
    result: list[str] = []
    if raw_tags:
        for tok in raw_tags.split("|"):
            cleaned = tok.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
    if not result and fallback_primary:
        cleaned = fallback_primary.strip()
        if cleaned:
            result.append(cleaned)
    return result


def theme_tag_like_pattern(theme_key: str) -> str:
    """Build an escaped SQL LIKE pattern matching exact membership in `|...|`."""
    return f"%|{escape_like(theme_key.strip())}|%"


def resolve_theme_info(theme_key: str) -> ThemeInfo:
    """Resolve any canonical Spec 008 theme key to plain-English label, cue, category & guide."""
    key = (theme_key or "").strip()

    if key in TACTICAL_MOTIF_CATALOG:
        meta = TACTICAL_MOTIF_CATALOG[key]
        return ThemeInfo(
            theme_key=key,
            label=meta.short_hint,
            cue=meta.coaching_cue,
            category="tactics",
            study_guide_slug=meta.study_guide_slug,
        )

    if key in STRATEGIC_MOTIF_CATALOG:
        meta = STRATEGIC_MOTIF_CATALOG[key]
        return ThemeInfo(
            theme_key=key,
            label=meta.short_hint,
            cue=meta.coaching_cue,
            category="strategic",
            study_guide_slug=meta.study_guide_slug,
        )

    if key.startswith("endgame:"):
        eg_raw = key.split(":", 1)[1]
        if eg_raw in _REACHABLE_ENDGAME_SET:
            eg_type: ReachableEndgameType = eg_raw  # type: ignore[assignment]
            pb = ENDGAME_PLAYBOOK[eg_type]
            return ThemeInfo(
                theme_key=key,
                label=pb.label,
                cue=pb.golden_rules[0],
                category="endgames",
                study_guide_slug=pb.study_guide_slug,
            )
        return ThemeInfo(
            theme_key=key,
            label="Endgame technique",
            cue=(
                "Activate your king, watch passed pawns, and double-check pawn races "
                "before trading."
            ),
            category="endgames",
            study_guide_slug="endgame-rook",
        )

    if key.startswith("opening:"):
        fam = key.split(":", 1)[1].strip()
        display = display_name_for_family_key(fam)
        if display == "Unclassified Opening" and fam:
            display = fam.replace("-", " ").title()
        return ThemeInfo(
            theme_key=key,
            label=display,
            cue="Focus on central control, piece development, king safety, and immediate threats.",
            category="openings",
            study_guide_slug=None,
        )

    if key in ERROR_NATURE_CATALOG:
        en = ERROR_NATURE_CATALOG[key]
        cat: TrainingCategory = "strategic" if key == "quiet_positional_leak" else "tactics"
        slug = (
            "position-evaluation-5-factors"
            if key == "quiet_positional_leak"
            else "checks-captures-threats"
        )
        return ThemeInfo(
            theme_key=key,
            label=en.label,
            cue=en.description,
            category=cat,
            study_guide_slug=slug,
        )

    return ThemeInfo(
        theme_key=key or "tactical_blunder",
        label="Critical turning point",
        cue="Scan checks, captures, and direct threats before committing to a move.",
        category="tactics",
        study_guide_slug="checks-captures-threats",
    )


def resolve_ply_themes(
    *,
    phase: str,
    tactical_motifs: list[str],
    strategic_motifs: list[str],
    error_natures: list[str],
    endgame_entry_type: str | None,
    opening_family_key: str | None,
) -> tuple[TrainingCategory, str, list[str], str]:
    """Deterministically assign (category, primary_theme, secondary_themes, theme_tags)."""
    ordered_themes: list[str] = []

    # 1. Tactical motifs in canonical priority order
    tac_set = set(tactical_motifs)
    for k in TACTICAL_MOTIF_ORDER:
        if k in tac_set:
            ordered_themes.append(k)

    # 2. Strategic motifs in canonical priority order
    strat_set = set(strategic_motifs)
    for k in _STRATEGIC_ORDER:
        if k in strat_set:
            ordered_themes.append(k)

    # 3. Endgame family when in endgame phase
    if phase == "endgame" and endgame_entry_type in _REACHABLE_ENDGAME_SET:
        ordered_themes.append(f"endgame:{endgame_entry_type}")

    # 4. Opening family when in opening phase
    if phase == "opening" and opening_family_key and opening_family_key != UNCLASSIFIED_KEY:
        ordered_themes.append(f"opening:{opening_family_key}"[:96])

    # 5. Error-nature fallback / secondary tag
    for en in (
        "one_move_tactical_oversight",
        "deeper_calculation_error",
        "quiet_positional_leak",
    ):
        if en in error_natures and en not in ordered_themes:
            ordered_themes.append(en)

    if not ordered_themes:
        if phase == "endgame":
            fallback = (
                f"endgame:{endgame_entry_type}"
                if endgame_entry_type in _REACHABLE_ENDGAME_SET
                else "deeper_calculation_error"
            )
        elif phase == "opening":
            fallback = (
                f"opening:{opening_family_key}"[:96]
                if opening_family_key and opening_family_key != UNCLASSIFIED_KEY
                else "one_move_tactical_oversight"
            )
        else:
            fallback = "deeper_calculation_error"
        ordered_themes.append(fallback)

    primary_theme = ordered_themes[0]
    secondary_themes = ordered_themes[1:]
    category = resolve_theme_info(primary_theme).category
    theme_tags = format_theme_tags(primary_theme, secondary_themes)
    return category, primary_theme, secondary_themes, theme_tags


def training_tag_kind_label(theme_key: str) -> str:
    """Return a clear, plain-English topic kind label for post-solve training breakdown."""
    if theme_key in ("missed_or_allowed_mate", "back_rank_weakness"):
        return "Checkmate pattern"
    if theme_key in TACTICAL_MOTIF_CATALOG:
        return "Common tactic"
    if theme_key == "one_move_tactical_oversight":
        return "Tactical awareness"
    if theme_key == "deeper_calculation_error":
        return "Calculation"
    if theme_key == "quiet_positional_leak":
        return "Positional play"
    if theme_key in STRATEGIC_MOTIF_CATALOG:
        return "Strategic habit"
    if theme_key.startswith("endgame:"):
        return "Endgame technique"
    if theme_key.startswith("opening:"):
        return "Opening"
    return "Chess principle"
