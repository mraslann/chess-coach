"""Deterministic sample-size thresholds, confidence bands & comparison builders (FR-012)."""

from __future__ import annotations

from typing import Literal

ConfidenceLevel = Literal["insufficient", "low", "moderate", "high"]
MetricStatus = Literal["ok", "insufficient_data", "not_applicable"]
DeltaKind = Literal["general", "conversion_defense", "opening"]
PersistentKind = Literal["chronic_conversion", "chronic_opening"]

MIN_SAMPLE_BY_DELTA_KIND: dict[DeltaKind, int] = {
    "general": 10,
    "conversion_defense": 8,
    "opening": 6,
}


def evaluate_game_delta_confidence(
    n_recent: int,
    n_baseline: int,
    kind: DeltaKind = "general",
) -> ConfidenceLevel:
    """Evaluate FR-012 game-count Recent vs. Prior Baseline confidence band."""
    min_req = MIN_SAMPLE_BY_DELTA_KIND[kind]
    if n_recent < min_req or n_baseline < min_req:
        return "insufficient"

    n_eff = min(n_recent, n_baseline)
    if kind == "opening":
        if n_eff >= 30:
            return "high"
        if n_eff >= 15:
            return "moderate"
        return "low"

    # General (10..19, 20..49, >=50) & conversion/defense (8..19, 20..49, >=50)
    if n_eff >= 50:
        return "high"
    if n_eff >= 20:
        return "moderate"
    return "low"


def evaluate_persistent_game_confidence(
    n_overall: int,
    kind: PersistentKind,
) -> ConfidenceLevel:
    """Evaluate FR-012 Overall game-count persistent_pattern confidence band."""
    min_req = 12 if kind == "chronic_conversion" else 10
    if n_overall < min_req:
        return "insufficient"
    if n_overall >= 50:
        return "high"
    if n_overall >= 20:
        return "moderate"
    return "low"


def evaluate_within_slice_tt_confidence(
    *,
    tt_moves: int,
    tt_games: int,
    normal_moves: int,
    normal_games: int,
) -> ConfidenceLevel:
    """Evaluate FR-012 within-slice time-trouble vs. normal-clock move confidence."""
    if tt_moves < 30 or tt_games < 5 or normal_moves < 30 or normal_games < 5:
        return "insufficient"
    n_eff = min(tt_moves, normal_moves)
    if n_eff >= 150:
        return "high"
    if n_eff >= 50:
        return "moderate"
    return "low"


def evaluate_tt_delta_confidence(
    *,
    tt_moves_recent: int,
    tt_games_recent: int,
    tt_moves_baseline: int,
    tt_games_baseline: int,
) -> ConfidenceLevel:
    """Evaluate FR-012 Recent vs. Prior Baseline time-trouble error-rate delta confidence."""
    if (
        tt_moves_recent < 20
        or tt_games_recent < 5
        or tt_moves_baseline < 20
        or tt_games_baseline < 5
    ):
        return "insufficient"
    n_eff = min(tt_moves_recent, tt_moves_baseline)
    if n_eff >= 150:
        return "high"
    if n_eff >= 50:
        return "moderate"
    return "low"


def round_opt(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(value, digits)


def build_metric_comparison(
    *,
    overall: float | None,
    recent: float | None,
    baseline: float | None,
    sample_overall: int,
    sample_recent: int,
    sample_baseline: int,
    kind: DeltaKind = "general",
    not_applicable: bool = False,
    digits: int = 2,
) -> dict[str, object]:
    """Build a canonical MetricComparison dictionary respecting FR-012."""
    min_req = MIN_SAMPLE_BY_DELTA_KIND[kind]
    if not_applicable:
        return {
            "overall": None,
            "recent": None,
            "baseline": None,
            "delta": None,
            "sample_overall": 0,
            "sample_recent": 0,
            "sample_baseline": 0,
            "min_sample_required": min_req,
            "confidence": "insufficient",
            "status": "not_applicable",
        }

    confidence = evaluate_game_delta_confidence(sample_recent, sample_baseline, kind)
    delta: float | None = None
    if recent is not None and baseline is not None:
        delta = round(recent - baseline, digits)

    status: MetricStatus = (
        "ok" if confidence != "insufficient" and delta is not None else "insufficient_data"
    )
    if status != "ok":
        confidence = "insufficient"

    return {
        "overall": round_opt(overall, digits),
        "recent": round_opt(recent, digits),
        "baseline": round_opt(baseline, digits),
        "delta": delta,
        "sample_overall": sample_overall,
        "sample_recent": sample_recent,
        "sample_baseline": sample_baseline,
        "min_sample_required": min_req,
        "confidence": confidence,
        "status": status,
    }
