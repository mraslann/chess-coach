"""Deterministic Key Signals polarity, materiality, dedup, suppression & ranking (FR-013)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.analytics.confidence import ConfidenceLevel

SignalDirection = Literal["improvement", "regression", "persistent_pattern"]
EligibleConfidence = Literal["low", "moderate", "high"]
SignalCategory = Literal[
    "results",
    "accuracy",
    "phase",
    "errors",
    "conversion",
    "defense",
    "time_management",
    "termination",
    "opening",
]
SignalUnit = Literal["pp", "%", "cp", "per_100_moves", "per_game"]

CONFIDENCE_RANK: dict[EligibleConfidence, int] = {
    "high": 3,
    "moderate": 2,
    "low": 1,
}

# Fixed deterministic metric priority tie-breaker (FR-013)
METRIC_PRIORITY: dict[str, int] = {
    "winning_conversion_pct": 1,
    "chronic_low_conversion": 1,
    "endgame_accuracy": 2,
    "middlegame_accuracy": 3,
    "opening_accuracy": 4,
    "overall_accuracy": 5,
    "player_acpl": 6,
    "blunders_mistakes_per_100": 7,
    "blunders_per_game": 8,
    "chronic_time_trouble_penalty": 9,
    "time_trouble_game_rate_pct": 10,
    "defensive_save_pct": 11,
    "timeout_loss_share_pct": 12,
    "overall_score_pct": 13,
    "opening_score_pct": 14,
    "chronic_weak_opening": 14,
}

# Higher-is-better delta materiality thresholds
HIGHER_IS_BETTER_MATERIALITY: dict[str, float] = {
    "overall_score_pct": 5.0,
    "overall_accuracy": 2.0,
    "opening_accuracy": 2.0,
    "middlegame_accuracy": 2.0,
    "endgame_accuracy": 2.0,
    "winning_conversion_pct": 10.0,
    "defensive_save_pct": 10.0,
    "opening_score_pct": 12.0,
}

# Lower-is-better delta materiality thresholds
LOWER_IS_BETTER_MATERIALITY: dict[str, float] = {
    "player_acpl": 8.0,
    "blunders_mistakes_per_100": 1.5,
    "blunders_per_game": 0.25,
    "time_trouble_game_rate_pct": 10.0,
    "timeout_loss_share_pct": 8.0,
}

MAX_OPENING_SIGNALS = 2
MAX_TOTAL_SIGNALS = 6
_EPS = 1e-9


@dataclass(frozen=True)
class SignalCandidate:
    """Internal candidate before deduplication, suppression, and deterministic ranking."""

    signal_id: str
    category: SignalCategory
    metric_key: str
    direction: SignalDirection
    confidence: EligibleConfidence
    effect_ratio: float
    unit: SignalUnit
    headline: str
    detail: str
    drilldown: dict[str, object]
    recent_value: float | None = None
    baseline_value: float | None = None
    delta: float | None = None
    overall_value: float | None = None
    comparison_value: float | None = None
    sample_recent: int | None = None
    sample_baseline: int | None = None
    sample_overall: int | None = None
    sample_comparison: int | None = None
    sample_games: int | None = None
    opening_identity: tuple[str, str] | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "signal_id": self.signal_id,
            "category": self.category,
            "metric_key": self.metric_key,
            "direction": self.direction,
            "confidence": self.confidence,
            "effect_ratio": round(self.effect_ratio, 4),
            "unit": self.unit,
            "headline": self.headline,
            "detail": self.detail,
            "recent_value": self.recent_value,
            "baseline_value": self.baseline_value,
            "delta": self.delta,
            "overall_value": self.overall_value,
            "comparison_value": self.comparison_value,
            "sample_recent": self.sample_recent,
            "sample_baseline": self.sample_baseline,
            "sample_overall": self.sample_overall,
            "sample_comparison": self.sample_comparison,
            "sample_games": self.sample_games,
            "drilldown": self.drilldown,
        }


def evaluate_delta_direction_and_ratio(
    metric_key: str,
    delta: float | None,
) -> tuple[Literal["improvement", "regression"], float] | None:
    """Return (direction, effect_ratio) if |delta| crosses FR-013 materiality, else None."""
    if delta is None:
        return None

    if metric_key in HIGHER_IS_BETTER_MATERIALITY:
        materiality = HIGHER_IS_BETTER_MATERIALITY[metric_key]
        if abs(delta) + _EPS < materiality:
            return None
        direction: Literal["improvement", "regression"] = (
            "improvement" if delta > 0 else "regression"
        )
        return direction, abs(delta) / materiality

    if metric_key in LOWER_IS_BETTER_MATERIALITY:
        materiality = LOWER_IS_BETTER_MATERIALITY[metric_key]
        if abs(delta) + _EPS < materiality:
            return None
        direction = "improvement" if delta < 0 else "regression"
        return direction, abs(delta) / materiality

    return None


def make_delta_candidate(
    *,
    signal_id: str,
    category: SignalCategory,
    metric_key: str,
    confidence: ConfidenceLevel,
    recent_value: float | None,
    baseline_value: float | None,
    overall_value: float | None,
    sample_recent: int,
    sample_baseline: int,
    sample_overall: int,
    unit: SignalUnit,
    headline_fn: object,
    detail_fn: object,
    drilldown: dict[str, object],
    opening_identity: tuple[str, str] | None = None,
) -> SignalCandidate | None:
    """Create a delta SignalCandidate iff confidence != insufficient and |delta| >= materiality."""
    if confidence == "insufficient" or recent_value is None or baseline_value is None:
        return None
    raw_delta = recent_value - baseline_value
    evaluated = evaluate_delta_direction_and_ratio(metric_key, raw_delta)
    if evaluated is None:
        return None
    direction, effect_ratio = evaluated
    rounded_recent = round(recent_value, 2)
    rounded_baseline = round(baseline_value, 2)
    rounded_delta = round(raw_delta, 2)
    rounded_overall = round(overall_value, 2) if overall_value is not None else None

    headline = headline_fn(direction, rounded_recent, rounded_baseline, rounded_delta)
    detail = detail_fn(direction, rounded_recent, rounded_baseline, rounded_delta)

    return SignalCandidate(
        signal_id=signal_id,
        category=category,
        metric_key=metric_key,
        direction=direction,
        confidence=confidence,
        effect_ratio=effect_ratio,
        unit=unit,
        headline=headline,
        detail=detail,
        drilldown=drilldown,
        recent_value=rounded_recent,
        baseline_value=rounded_baseline,
        delta=rounded_delta,
        overall_value=rounded_overall,
        comparison_value=None,
        sample_recent=sample_recent,
        sample_baseline=sample_baseline,
        sample_overall=sample_overall,
        sample_comparison=None,
        sample_games=None,
        opening_identity=opening_identity,
    )


def make_chronic_game_candidate(
    *,
    signal_id: str,
    category: SignalCategory,
    metric_key: Literal["chronic_low_conversion", "chronic_weak_opening"],
    confidence: ConfidenceLevel,
    overall_value: float | None,
    sample_overall: int,
    headline: str,
    detail: str,
    drilldown: dict[str, object],
    opening_identity: tuple[str, str] | None = None,
) -> SignalCandidate | None:
    """Create a game-count Overall persistent_pattern candidate with exact FR-013 nullability."""
    if confidence == "insufficient" or overall_value is None:
        return None

    if metric_key == "chronic_low_conversion":
        if overall_value >= 75.0 - _EPS:
            return None
        effect_ratio = (75.0 - overall_value) / 10.0
    else:
        if overall_value >= 40.0 - _EPS:
            return None
        effect_ratio = (40.0 - overall_value) / 10.0

    return SignalCandidate(
        signal_id=signal_id,
        category=category,
        metric_key=metric_key,
        direction="persistent_pattern",
        confidence=confidence,
        effect_ratio=effect_ratio,
        unit="%",
        headline=headline,
        detail=detail,
        drilldown=drilldown,
        recent_value=None,
        baseline_value=None,
        delta=None,
        overall_value=round(overall_value, 2),
        comparison_value=None,
        sample_recent=None,
        sample_baseline=None,
        sample_overall=sample_overall,
        sample_comparison=None,
        sample_games=None,
        opening_identity=opening_identity,
    )


def make_chronic_tt_penalty_candidate(
    *,
    confidence: ConfidenceLevel,
    tt_error_rate: float | None,
    normal_error_rate: float | None,
    tt_moves: int,
    normal_moves: int,
    tt_games: int,
    headline: str,
    detail: str,
    drilldown: dict[str, object],
) -> SignalCandidate | None:
    """Create within-slice chronic_time_trouble_penalty candidate with exact FR-013 nullability."""
    if confidence == "insufficient" or tt_error_rate is None or normal_error_rate is None:
        return None
    gap = tt_error_rate - normal_error_rate
    if gap + _EPS < 5.0:
        return None
    effect_ratio = gap / 5.0

    return SignalCandidate(
        signal_id="chronic:time_trouble_penalty",
        category="time_management",
        metric_key="chronic_time_trouble_penalty",
        direction="persistent_pattern",
        confidence=confidence,
        effect_ratio=effect_ratio,
        unit="pp",
        headline=headline,
        detail=detail,
        drilldown=drilldown,
        recent_value=None,
        baseline_value=None,
        delta=round(gap, 2),
        overall_value=round(tt_error_rate, 2),
        comparison_value=round(normal_error_rate, 2),
        sample_recent=None,
        sample_baseline=None,
        sample_overall=tt_moves,
        sample_comparison=normal_moves,
        sample_games=tt_games,
        opening_identity=None,
    )


def select_and_rank_key_signals(
    candidates: list[SignalCandidate],
    *,
    eligible_overall_accuracy_delta: float | None = None,
) -> list[SignalCandidate]:
    """Apply FR-013 dedup, contradiction suppression, opening cap & deterministic sort."""
    fired_metric_keys = {c.metric_key for c in candidates}
    fired_opening_deltas = {
        c.opening_identity
        for c in candidates
        if c.metric_key == "opening_score_pct" and c.opening_identity is not None
    }

    surviving: list[SignalCandidate] = []
    for cand in candidates:
        # 1. Precision family: overall_accuracy takes precedence over player_acpl;
        #    also suppress player_acpl if eligible overall_accuracy moved in the opposite direction.
        if cand.metric_key == "player_acpl":
            if "overall_accuracy" in fired_metric_keys:
                continue
            if eligible_overall_accuracy_delta is not None:
                # Higher accuracy is improvement; lower ACPL is improvement.
                if cand.direction == "regression" and eligible_overall_accuracy_delta > _EPS:
                    continue
                if cand.direction == "improvement" and eligible_overall_accuracy_delta < -_EPS:
                    continue

        # 2. Error-rate family: blunders_mistakes_per_100 takes precedence over blunders_per_game.
        if (
            cand.metric_key == "blunders_per_game"
            and "blunders_mistakes_per_100" in fired_metric_keys
        ):
            continue

        # 3. Delta vs. persistent_pattern suppression on same metric or (color, family_key).
        if (
            cand.metric_key == "chronic_low_conversion"
            and "winning_conversion_pct" in fired_metric_keys
        ):
            continue
        if (
            cand.metric_key == "chronic_time_trouble_penalty"
            and "time_trouble_game_rate_pct" in fired_metric_keys
        ):
            continue
        if (
            cand.metric_key == "chronic_weak_opening"
            and cand.opening_identity is not None
            and cand.opening_identity in fired_opening_deltas
        ):
            continue

        surviving.append(cand)

    # 4. Deterministic ranking:
    # (confidence_rank DESC, round(effect_ratio, 6) DESC, metric_priority ASC, signal_id ASC)
    surviving.sort(
        key=lambda c: (
            -CONFIDENCE_RANK[c.confidence],
            -round(c.effect_ratio, 6),
            METRIC_PRIORITY.get(c.metric_key, 99),
            c.signal_id,
        )
    )

    # 5. Enforce opening caps (max 1 per (color, family_key), max 2 opening total) & max 6 total
    final: list[SignalCandidate] = []
    seen_openings: set[tuple[str, str]] = set()
    opening_count = 0

    for cand in surviving:
        if len(final) >= MAX_TOTAL_SIGNALS:
            break
        if cand.category == "opening":
            if opening_count >= MAX_OPENING_SIGNALS:
                continue
            if cand.opening_identity is not None and cand.opening_identity in seen_openings:
                continue
            opening_count += 1
            if cand.opening_identity is not None:
                seen_openings.add(cand.opening_identity)
        final.append(cand)

    return final
