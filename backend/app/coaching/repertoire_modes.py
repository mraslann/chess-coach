"""Deterministic strictly disjoint 4-mode repertoire diagnostics & style profile (FR-007/FR-013).

Enforces Gate 1 verified rules:
- Excludes `'unclassified'` (`"Unclassified Opening"`) from all 4 modes.
- Top-down strictly disjoint historical precedence:
  1. `revise_and_counter`:
     (total >= 10 AND (score <= 45% OR (score <= color_avg - 5pp AND score < 55%)))
     OR (eligible recent-vs-baseline confidence AND delta_score <= -8.0)
     Carries `played`, `faced`, or `mutual`.
  2. `double_down` (excluding revise_and_counter):
     total >= 10 AND score > 50% AND (score >= 55% OR score >= color_avg + 5pp)
  3. `hidden_gems` (excluding revise_and_counter & double_down):
     3 <= total <= 9 AND (overall_score >= 60.0 OR overall_score >= color_avg + 8.0)
     Always surfaces exact `n` and explicit early-signal (`insufficient`/`low`) framing.
  4. `new_openings_to_try`:
     Unplayed (`0..1` games) CC0 catalog openings matched deterministically to style
     (with archive-only fallback when `0` analyzed games exist), `style-based experiment`.
- Single-color filter aware: evaluates strictly the active color for `white`/`black` slices.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from app.analytics.openings import UNCLASSIFIED_KEY
from app.coaching.opening_book import OpeningCatalogEntry, get_opening_book_catalog
from app.schemas import (
    GameDrilldownDescriptor,
    OpeningFamilyPerformance,
    OverviewResponse,
)

InitiatorTag = Literal["played", "faced", "mutual"]


@dataclass(frozen=True)
class RepertoireCandidate:
    mode: Literal["double_down", "revise_and_counter", "hidden_gems", "new_openings_to_try"]
    opening_name: str
    family_key: str
    color: Literal["white", "black"]
    initiator_tag: InitiatorTag | None
    sample_size: int | None
    score_pct: float | None
    recent_score_pct: float | None
    delta_score_pct: float | None
    confidence: Literal["insufficient", "low", "moderate", "high"] | None
    badge_label: str
    book_lines: list[dict[str, object]]
    drilldown: GameDrilldownDescriptor | None


@dataclass(frozen=True)
class PlayerStyleProfile:
    source: Literal["engine_and_archive", "archive_only"]
    preferred_tags: tuple[str, ...]
    summary: str
    weaker_color: Literal["white", "black"] | None


def resolve_initiator_tag(
    *,
    family_key: str,
    player_color: Literal["white", "black"],
) -> InitiatorTag:
    """Deterministically label whether an opening is `played`, `faced`, or `mutual`."""
    catalog = get_opening_book_catalog()
    initiator = catalog.initiator_for_family(family_key)
    if initiator == "mutual":
        return "mutual"
    return "played" if initiator == player_color else "faced"


def derive_player_style_profile(overview: OverviewResponse) -> PlayerStyleProfile:
    """Derive deterministic style tags for `New Openings to Try` (engine or archive-only)."""
    analyzed = overview.engine.coverage.analyzed_matching_games
    color_scores: dict[str, float] = {}
    for item in overview.archive.color_breakdown:
        if item.overall.score_pct is not None and item.overall.total >= 5:
            color_scores[item.color] = item.overall.score_pct

    weaker_color: Literal["white", "black"] | None = None
    if "white" in color_scores and "black" in color_scores:
        if color_scores["black"] + 3.0 < color_scores["white"]:
            weaker_color = "black"
        elif color_scores["white"] + 3.0 < color_scores["black"]:
            weaker_color = "white"

    tags: list[str] = []
    reasons: list[str] = []

    if analyzed > 0:
        eg_acc = overview.engine.phases.endgame.accuracy.overall
        mg_acc = overview.engine.phases.middlegame.accuracy.overall
        blunders_100 = overview.engine.errors.blunders_per_100.overall
        tt_rate = overview.engine.time_management.overall.time_trouble_game_rate_pct

        if eg_acc is not None and (mg_acc is None or eg_acc >= mg_acc - 2.0):
            tags.append("endgame_friendly")
            reasons.append("solid endgame comfort")
        if tt_rate is not None and tt_rate >= 25.0:
            tags.append("low_theory")
            reasons.append("saving clock early")
        if blunders_100 is not None and blunders_100 >= 4.0:
            tags.extend(["solid", "low_theory"])
            reasons.append("cleaner low-blunder structures")
        else:
            tags.extend(["positional", "balanced"])
            reasons.append("balanced piece-play structures")

        deduped = tuple(dict.fromkeys(tags)) or ("solid", "low_theory")
        return PlayerStyleProfile(
            source="engine_and_archive",
            preferred_tags=deduped,
            summary="Style-based match prioritizing " + ", ".join(dict.fromkeys(reasons)) + ".",
            weaker_color=weaker_color,
        )

    # Archive-only fallback when 0 analyzed games exist in the slice (FR-007 / FR-013)
    draw_rate = overview.archive.terminations.draw_rate.overall or 0.0
    if draw_rate >= 12.0:
        tags.extend(["positional", "endgame_friendly", "solid"])
        reasons.append("higher draw rate and positional comfort")
    else:
        tags.extend(["low_theory", "solid", "tactical"])
        reasons.append("decisive practical games with low-theory reliability")

    deduped = tuple(dict.fromkeys(tags))
    return PlayerStyleProfile(
        source="archive_only",
        preferred_tags=deduped,
        summary="Archive-only style match prioritizing " + ", ".join(reasons) + ".",
        weaker_color=weaker_color,
    )


def _book_lines_for_opening(
    *,
    entry: OpeningCatalogEntry | None,
    color: Literal["white", "black"],
    mode: Literal["double_down", "revise_and_counter", "hidden_gems", "new_openings_to_try"],
    initiator_tag: InitiatorTag | None,
) -> list[dict[str, object]]:
    """Attach verified CC0 book starter or counter lines oriented to the player's side."""
    if entry is None:
        return []
    lines: list[dict[str, object]] = []
    if mode == "revise_and_counter":
        # Prefer counter-lines tailored to the player's color (especially when facing an opening)
        for cl in entry.counter_lines:
            if cl.for_side == color:
                cl_ideas = [cl.idea] if cl.idea else list(entry.ideas[:2])
                lines.append(
                    {
                        "opening_name": entry.name,
                        "eco": cl.eco,
                        "orientation": color,
                        "label": cl.label,
                        "san_moves": list(cl.san_moves),
                        "ideas": cl_ideas,
                        "pitfall": entry.pitfall or None,
                    }
                )
        if not lines and initiator_tag != "faced":
            lines.append(
                {
                    "opening_name": entry.name,
                    "eco": entry.eco,
                    "orientation": color,
                    "label": f"{entry.name} main line",
                    "san_moves": list(entry.san_moves),
                    "ideas": list(entry.ideas),
                    "pitfall": entry.pitfall or None,
                }
            )
    elif mode in {"new_openings_to_try", "double_down", "hidden_gems"}:
        lines.append(
            {
                "opening_name": entry.name,
                "eco": entry.eco,
                "orientation": color,
                "label": f"{entry.name} starter line",
                "san_moves": list(entry.san_moves),
                "ideas": list(entry.ideas),
                "pitfall": entry.pitfall or None,
            }
        )
    return lines[:2]


def _color_average_score(overview: OverviewResponse, side: Literal["white", "black"]) -> float:
    for item in overview.archive.color_breakdown:
        if item.color == side and item.overall.score_pct is not None:
            return item.overall.score_pct
    return overview.archive.record.overall.score_pct or 50.0


def build_four_mode_repertoire(
    overview: OverviewResponse,
) -> dict[str, object]:
    """Compute strictly disjoint 4-mode opening buckets + style profile from OverviewResponse."""
    catalog = get_opening_book_catalog()
    active_color_filter = overview.filters.color
    colors_to_eval: tuple[Literal["white", "black"], ...] = (
        ("white",)
        if active_color_filter == "white"
        else ("black",)
        if active_color_filter == "black"
        else ("white", "black")
    )

    double_down: list[RepertoireCandidate] = []
    revise_and_counter: list[RepertoireCandidate] = []
    hidden_gems: list[RepertoireCandidate] = []
    new_openings_to_try: list[RepertoireCandidate] = []

    played_counts_by_color: dict[Literal["white", "black"], dict[str, int]] = {
        "white": {},
        "black": {},
    }

    for side in colors_to_eval:
        rows: list[OpeningFamilyPerformance] = (
            overview.archive.openings.white if side == "white" else overview.archive.openings.black
        )
        color_avg = _color_average_score(overview, side)

        for row in rows:
            played_counts_by_color[side][row.family_key] = row.total_games
            # Explicitly exclude Unclassified Opening from ALL 4 modes
            if row.family_key == UNCLASSIFIED_KEY:
                continue

            initiator_tag = resolve_initiator_tag(family_key=row.family_key, player_color=side)
            entry = catalog.get_by_family_key(row.family_key)
            n = row.total_games
            score = row.overall_score_pct
            has_eligible_regression = (
                row.confidence != "insufficient"
                and row.delta_score_pct is not None
                and row.delta_score_pct <= -8.0
            )

            # Precedence 1: Revise & Counter (evaluated FIRST)
            is_revise = (
                n >= 10 and (score <= 45.0 or (score <= color_avg - 5.0 and score < 55.0))
            ) or has_eligible_regression
            if is_revise:
                side_label = "White" if side == "white" else "Black"
                badge = f"Leak · {initiator_tag} as {side_label}"
                revise_and_counter.append(
                    RepertoireCandidate(
                        mode="revise_and_counter",
                        opening_name=row.display_name,
                        family_key=row.family_key,
                        color=side,
                        initiator_tag=initiator_tag,
                        sample_size=n,
                        score_pct=round(score, 1),
                        recent_score_pct=round(row.recent_score_pct, 1)
                        if row.recent_score_pct is not None
                        else None,
                        delta_score_pct=round(row.delta_score_pct, 1)
                        if row.delta_score_pct is not None
                        else None,
                        confidence=row.confidence,
                        badge_label=badge,
                        book_lines=_book_lines_for_opening(
                            entry=entry,
                            color=side,
                            mode="revise_and_counter",
                            initiator_tag=initiator_tag,
                        ),
                        drilldown=row.drilldown,
                    )
                )
                continue

            # Precedence 2: Double Down (only openings the player chooses/initiates, NEVER faced)
            is_double_down = (
                initiator_tag != "faced"
                and n >= 10
                and score > 50.0
                and (score >= 55.0 or score >= color_avg + 5.0)
            )
            if is_double_down:
                double_down.append(
                    RepertoireCandidate(
                        mode="double_down",
                        opening_name=row.display_name,
                        family_key=row.family_key,
                        color=side,
                        initiator_tag=initiator_tag,
                        sample_size=n,
                        score_pct=round(score, 1),
                        recent_score_pct=round(row.recent_score_pct, 1)
                        if row.recent_score_pct is not None
                        else None,
                        delta_score_pct=round(row.delta_score_pct, 1)
                        if row.delta_score_pct is not None
                        else None,
                        confidence=row.confidence,
                        badge_label="Proven strength",
                        book_lines=_book_lines_for_opening(
                            entry=entry,
                            color=side,
                            mode="double_down",
                            initiator_tag=initiator_tag,
                        ),
                        drilldown=row.drilldown,
                    )
                )
                continue

            # Precedence 3: Hidden Gems (3..9 games, only openings the player initiates/chooses)
            is_hidden_gem = (
                initiator_tag != "faced"
                and 3 <= n <= 9
                and (score >= 60.0 or score >= color_avg + 8.0)
            )
            if is_hidden_gem:
                hidden_gems.append(
                    RepertoireCandidate(
                        mode="hidden_gems",
                        opening_name=row.display_name,
                        family_key=row.family_key,
                        color=side,
                        initiator_tag=initiator_tag,
                        sample_size=n,
                        score_pct=round(score, 1),
                        recent_score_pct=round(row.recent_score_pct, 1)
                        if row.recent_score_pct is not None
                        else None,
                        delta_score_pct=round(row.delta_score_pct, 1)
                        if row.delta_score_pct is not None
                        else None,
                        confidence="insufficient" if n < 6 else "low",
                        badge_label=f"Early signal · {n} games",
                        book_lines=_book_lines_for_opening(
                            entry=entry,
                            color=side,
                            mode="hidden_gems",
                            initiator_tag=initiator_tag,
                        ),
                        drilldown=row.drilldown,
                    )
                )

    # Sort historical buckets deterministically by leverage & practical volume
    revise_and_counter.sort(
        key=lambda c: (c.score_pct or 50.0, -(c.sample_size or 0), c.family_key)
    )
    double_down.sort(
        key=lambda c: (
            -(((c.score_pct or 50.0) - 50.0) * math.log2((c.sample_size or 1) + 1)),
            -(c.sample_size or 0),
            c.family_key,
        )
    )
    hidden_gems.sort(key=lambda c: (-(c.score_pct or 0.0), -(c.sample_size or 0), c.family_key))

    # Mode 4: New Openings to Try (unplayed 0..1 games matched to style profile)
    style = derive_player_style_profile(overview)
    preferred_tag_set = set(style.preferred_tags)
    scored_new: list[tuple[int, int, OpeningCatalogEntry]] = []
    for entry in catalog.entries:
        if entry.initiator == "mutual" or entry.family_key == UNCLASSIFIED_KEY:
            continue
        side = entry.recommended_side
        if side not in colors_to_eval:
            continue
        if played_counts_by_color[side].get(entry.family_key, 0) > 1:
            continue
        tag_overlap = len(preferred_tag_set.intersection(entry.style_tags))
        color_bonus = 2 if (style.weaker_color == side) else 0
        scored_new.append((tag_overlap + color_bonus, len(entry.san_moves), entry))

    scored_new.sort(key=lambda tup: (-tup[0], -tup[1], tup[2].family_key))

    # Pick up to 3 balanced across allowed colors (at least 1 per active color when available)
    selected_new: list[OpeningCatalogEntry] = []
    if len(colors_to_eval) == 2:
        for target_side in (
            style.weaker_color or "black",
            "white" if (style.weaker_color or "black") == "black" else "black",
        ):
            for _, _, entry in scored_new:
                if entry.recommended_side == target_side and entry not in selected_new:
                    selected_new.append(entry)
                    break
    for _, _, entry in scored_new:
        if len(selected_new) >= 3:
            break
        if entry not in selected_new:
            selected_new.append(entry)

    for entry in selected_new:
        side = entry.recommended_side
        prior_n = played_counts_by_color[side].get(entry.family_key, 0)
        new_openings_to_try.append(
            RepertoireCandidate(
                mode="new_openings_to_try",
                opening_name=entry.name,
                family_key=entry.family_key,
                color=side,
                initiator_tag="played",
                sample_size=prior_n,
                score_pct=None,
                recent_score_pct=None,
                delta_score_pct=None,
                confidence=None,
                badge_label="Style-based experiment",
                book_lines=_book_lines_for_opening(
                    entry=entry,
                    color=side,
                    mode="new_openings_to_try",
                    initiator_tag="played",
                ),
                drilldown=None,
            )
        )

    def _serialize(item: RepertoireCandidate) -> dict[str, object]:
        return {
            "mode": item.mode,
            "opening_name": item.opening_name,
            "family_key": item.family_key,
            "color": item.color,
            "initiator_tag": item.initiator_tag,
            "sample_size": item.sample_size,
            "score_pct": item.score_pct,
            "recent_score_pct": item.recent_score_pct,
            "delta_score_pct": item.delta_score_pct,
            "confidence": item.confidence,
            "badge_label": item.badge_label,
            "book_lines": item.book_lines,
            "drilldown": item.drilldown.model_dump(mode="json") if item.drilldown else None,
        }

    return {
        "style_profile": {
            "source": style.source,
            "preferred_tags": list(style.preferred_tags),
            "summary": style.summary,
            "weaker_color": style.weaker_color,
        },
        "double_down": [_serialize(c) for c in double_down[:4]],
        "revise_and_counter": [_serialize(c) for c in revise_and_counter[:4]],
        "hidden_gems": [_serialize(c) for c in hidden_gems[:4]],
        "new_openings_to_try": [_serialize(c) for c in new_openings_to_try[:3]],
    }
