"""Verified Improvement Loop — 2-query scalar JOIN live-game impact service (Spec 008, FR-009)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.confidence import ConfidenceLevel
from app.analytics.endgame_playbook import (
    ERROR_NATURE_CATALOG,
    REACHABLE_ENDGAME_ORDER,
    STRATEGIC_MOTIF_CATALOG,
    TACTICAL_MOTIF_CATALOG,
)
from app.analytics.partitioning import ensure_utc
from app.models import (
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    TrainingAttempt,
    TrainingDrill,
    utc_now,
)
from app.schemas import (
    GameDrilldownDescriptor,
    ImpactMetricKindLiteral,
    ImpactStatusLiteral,
    ImpactVerdictLiteral,
    SuggestedTrainingThemeRead,
    ThemeImpactItemRead,
    TrainingImpactResponse,
)
from app.training.scheduler import is_drill_actionable, is_drill_review_due
from app.training.themes import parse_theme_tags, resolve_theme_info

MIN_PRE_DRILL_GAMES = 10
MIN_POST_DRILL_GAMES = 10
BEFORE_BASELINE_CAP = 100
MEANINGFUL_DELTA_DEADBAND = 2.0
RECENT_SUGGESTION_WINDOW = 50

_TACTICAL_KEYS = frozenset(TACTICAL_MOTIF_CATALOG.keys())
_STRATEGIC_KEYS = frozenset(STRATEGIC_MOTIF_CATALOG.keys())
_ERROR_NATURE_KEYS = frozenset(ERROR_NATURE_CATALOG.keys())
_ENDGAME_KEYS = frozenset(f"endgame:{eg}" for eg in REACHABLE_ENDGAME_ORDER)


@dataclass(frozen=True)
class _AnalyzedGameScalar:
    id: int
    played_at: datetime
    opening_family_key: str | None
    player_accuracy: float | None
    opening_accuracy: float | None
    endgame_entry_type: str | None
    endgame_accuracy: float | None


def _format_short_date(dt: datetime) -> str:
    d = ensure_utc(dt)
    return f"{d.strftime('%b')} {d.day}"


def _build_theme_drilldown(theme_key: str, expected_count: int) -> GameDrilldownDescriptor | None:
    if expected_count <= 0:
        return None
    info = resolve_theme_info(theme_key)
    label = f"{expected_count:,} {'game' if expected_count == 1 else 'games'}: {info.label}"
    if theme_key in _TACTICAL_KEYS:
        return GameDrilldownDescriptor(
            label=label,
            expected_count=expected_count,
            analyzed_only=True,
            tactical_motif=theme_key,  # type: ignore[arg-type]
        )
    if theme_key in _STRATEGIC_KEYS:
        return GameDrilldownDescriptor(
            label=label,
            expected_count=expected_count,
            analyzed_only=True,
            strategic_motif=theme_key,  # type: ignore[arg-type]
        )
    if theme_key in _ERROR_NATURE_KEYS:
        return GameDrilldownDescriptor(
            label=label,
            expected_count=expected_count,
            analyzed_only=True,
            error_nature=theme_key,  # type: ignore[arg-type]
        )
    if theme_key in _ENDGAME_KEYS:
        eg_type = theme_key.split(":", 1)[1]
        return GameDrilldownDescriptor(
            label=label,
            expected_count=expected_count,
            analyzed_only=True,
            endgame_type=eg_type,  # type: ignore[arg-type]
        )
    if theme_key.startswith("opening:"):
        fam = theme_key.split(":", 1)[1]
        return GameDrilldownDescriptor(
            label=label,
            expected_count=expected_count,
            analyzed_only=True,
            opening_family=fam,
        )
    return None


def _classify_impact_verdict(
    *,
    n_before: int,
    n_after: int,
    before_val: float | None,
    after_val: float | None,
    higher_is_better: bool,
) -> tuple[ImpactStatusLiteral, ConfidenceLevel, ImpactVerdictLiteral, str, float | None]:
    """Apply strict n_before >= 10 & n_after >= 10 gate + ±2.0 deadband (P0-4)."""
    if n_after < MIN_POST_DRILL_GAMES:
        return ("collecting", "insufficient", "collecting", "Collecting live games", None)
    if n_before < MIN_PRE_DRILL_GAMES or before_val is None or after_val is None:
        return (
            "insufficient_baseline",
            "insufficient",
            "insufficient_baseline",
            "Small baseline",
            None,
        )

    delta = round(after_val - before_val, 1)
    n_eff = min(n_before, n_after)
    if n_eff >= 30:
        conf: ConfidenceLevel = "high"
    elif n_eff >= 15:
        conf = "moderate"
    else:
        conf = "low"

    favorable_change = delta if higher_is_better else -delta
    if favorable_change >= MEANINGFUL_DELTA_DEADBAND:
        verdict: ImpactVerdictLiteral = "improving"
        v_label = "Verified improvement" if conf in ("moderate", "high") else "Early improvement"
    elif favorable_change <= -MEANINGFUL_DELTA_DEADBAND:
        verdict = "needs_work"
        v_label = "Needs attention" if higher_is_better else "Still recurring"
    else:
        verdict = "steady"
        v_label = "Holding steady"

    return ("ok", conf, verdict, v_label, delta)


def _fetch_analyzed_games_and_patterns(
    db: Session,
    user_id: int,
) -> tuple[list[_AnalyzedGameScalar], dict[tuple[str, str], set[int]]]:
    """2-query scalar JOIN pattern (zero unbounded IN clauses, P1-4)."""
    game_rows = db.execute(
        select(
            Game.id,
            Game.played_at,
            Game.opening_family_key,
            GameAnalysisSummary.player_accuracy,
            GameAnalysisSummary.opening_accuracy,
            GameAnalysisSummary.endgame_entry_type,
            GameAnalysisSummary.endgame_accuracy,
        )
        .select_from(Game)
        .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
    ).all()

    games = [
        _AnalyzedGameScalar(
            id=int(r.id),
            played_at=ensure_utc(r.played_at),
            opening_family_key=r.opening_family_key,
            player_accuracy=float(r.player_accuracy) if r.player_accuracy is not None else None,
            opening_accuracy=float(r.opening_accuracy) if r.opening_accuracy is not None else None,
            endgame_entry_type=r.endgame_entry_type,
            endgame_accuracy=float(r.endgame_accuracy) if r.endgame_accuracy is not None else None,
        )
        for r in game_rows
    ]

    pat_rows = db.execute(
        select(
            GameErrorPattern.pattern_kind,
            GameErrorPattern.pattern_key,
            GameErrorPattern.game_id,
        )
        .select_from(GameErrorPattern)
        .join(Game, GameErrorPattern.game_id == Game.id)
        .where(
            GameErrorPattern.user_id == user_id,
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
        )
    ).all()

    pattern_games: dict[tuple[str, str], set[int]] = defaultdict(set)
    for r in pat_rows:
        pattern_games[(str(r.pattern_kind), str(r.pattern_key))].add(int(r.game_id))

    return games, pattern_games


def _is_trackable_theme(theme_key: str) -> bool:
    return (
        theme_key in _TACTICAL_KEYS
        or theme_key in _STRATEGIC_KEYS
        or theme_key in _ERROR_NATURE_KEYS
        or theme_key in _ENDGAME_KEYS
        or (theme_key.startswith("opening:") and len(theme_key) > len("opening:"))
    )


def _fetch_scalar_drills_and_attempts(
    db: Session,
    user_id: int,
) -> tuple[list[Any], list[Any]]:
    """Project ONLY scalar columns from training_drills & training_attempts (P1-1 5k-game scale)."""
    drills = list(
        db.execute(
            select(
                TrainingDrill.status,
                TrainingDrill.due_at,
                TrainingDrill.attempts_count,
                TrainingDrill.theme_tags,
                TrainingDrill.primary_theme,
            ).where(
                TrainingDrill.user_id == user_id,
                TrainingDrill.status != "suspended",
            )
        ).all()
    )
    drill_attempts = list(
        db.execute(
            select(
                TrainingAttempt.attempted_at,
                TrainingAttempt.verdict,
                TrainingAttempt.hints_used,
                TrainingAttempt.theme_tags,
                TrainingAttempt.primary_theme,
            ).where(
                TrainingAttempt.user_id == user_id,
                TrainingAttempt.mode == "drill",
            )
        ).all()
    )
    return drills, drill_attempts


def compute_training_impact(
    db: Session,
    *,
    user_id: int,
    prefetched_drills: list[Any] | None = None,
    prefetched_attempts: list[Any] | None = None,
) -> TrainingImpactResponse:
    """Compute Verified Improvement Loop across all practiced themes (FR-009, P0-1, P0-4, P1-1)."""
    games, pattern_games = _fetch_analyzed_games_and_patterns(db, user_id)

    if prefetched_drills is None or prefetched_attempts is None:
        drills, drill_attempts = _fetch_scalar_drills_and_attempts(db, user_id)
    else:
        drills, drill_attempts = prefetched_drills, prefetched_attempts

    # Multi-theme credit across EVERY canonical tag in theme_tags (P0-1)
    drills_total_by_theme: dict[str, int] = defaultdict(int)
    drills_practiced_by_theme: dict[str, int] = defaultdict(int)
    drills_mastered_by_theme: dict[str, int] = defaultdict(int)
    mastered_drills_total = 0

    for d in drills:
        if d.status == "mastered":
            mastered_drills_total += 1
        for tkey in parse_theme_tags(d.theme_tags, d.primary_theme):
            if not _is_trackable_theme(tkey):
                continue
            drills_total_by_theme[tkey] += 1
            if int(d.attempts_count or 0) > 0:
                drills_practiced_by_theme[tkey] += 1
            if d.status == "mastered":
                drills_mastered_by_theme[tkey] += 1

    first_practiced_by_theme: dict[str, datetime] = {}
    attempts_by_theme: dict[str, int] = defaultdict(int)
    clean_solves_by_theme: dict[str, int] = defaultdict(int)

    for att in drill_attempts:
        att_ts = ensure_utc(att.attempted_at)
        is_clean = att.verdict == "solved" and int(att.hints_used or 0) == 0
        for tkey in parse_theme_tags(att.theme_tags, att.primary_theme):
            if not _is_trackable_theme(tkey):
                continue
            attempts_by_theme[tkey] += 1
            if is_clean:
                clean_solves_by_theme[tkey] += 1
            prev_first = first_practiced_by_theme.get(tkey)
            if prev_first is None or att_ts < prev_first:
                first_practiced_by_theme[tkey] = att_ts

    theme_items: list[ThemeImpactItemRead] = []
    for tkey, first_at in first_practiced_by_theme.items():
        info = resolve_theme_info(tkey)
        att_total = attempts_by_theme[tkey]
        clean_rate = (
            round((clean_solves_by_theme[tkey] / att_total) * 100.0, 1) if att_total else None
        )

        # Filter to eligible denominator games FIRST, THEN apply 100-game Before cap (P0-4)
        metric_kind: ImpactMetricKindLiteral
        higher_is_better: bool
        before_val: float | None
        after_val: float | None
        total_matching_all = 0

        if tkey in _TACTICAL_KEYS or tkey in _STRATEGIC_KEYS or tkey in _ERROR_NATURE_KEYS:
            metric_kind = "motif_game_rate_pct"
            higher_is_better = False
            pkind = (
                "tactical_motif"
                if tkey in _TACTICAL_KEYS
                else ("strategic_motif" if tkey in _STRATEGIC_KEYS else "error_nature")
            )
            matching_ids = pattern_games.get((pkind, tkey), set())
            eligible = [g for g in games if g.player_accuracy is not None]
            before_pool = [g for g in eligible if g.played_at < first_at][:BEFORE_BASELINE_CAP]
            after_pool = [g for g in eligible if g.played_at >= first_at]
            n_before = len(before_pool)
            n_after = len(after_pool)
            before_val = (
                round((sum(1 for g in before_pool if g.id in matching_ids) / n_before) * 100.0, 1)
                if n_before > 0
                else None
            )
            after_val = (
                round((sum(1 for g in after_pool if g.id in matching_ids) / n_after) * 100.0, 1)
                if n_after >= MIN_POST_DRILL_GAMES
                else None
            )
            total_matching_all = len(matching_ids)
        elif tkey in _ENDGAME_KEYS:
            metric_kind = "phase_accuracy_pct"
            higher_is_better = True
            eg_type = tkey.split(":", 1)[1]
            eligible = [
                g
                for g in games
                if g.endgame_entry_type == eg_type and g.endgame_accuracy is not None
            ]
            before_pool = [g for g in eligible if g.played_at < first_at][:BEFORE_BASELINE_CAP]
            after_pool = [g for g in eligible if g.played_at >= first_at]
            n_before = len(before_pool)
            n_after = len(after_pool)
            before_val = (
                round(sum(g.endgame_accuracy or 0.0 for g in before_pool) / n_before, 1)
                if n_before > 0
                else None
            )
            after_val = (
                round(sum(g.endgame_accuracy or 0.0 for g in after_pool) / n_after, 1)
                if n_after >= MIN_POST_DRILL_GAMES
                else None
            )
            total_matching_all = sum(1 for g in games if g.endgame_entry_type == eg_type)
        else:
            # opening:<family_key>
            metric_kind = "phase_accuracy_pct"
            higher_is_better = True
            fam = tkey.split(":", 1)[1]
            eligible = [
                g for g in games if g.opening_family_key == fam and g.opening_accuracy is not None
            ]
            before_pool = [g for g in eligible if g.played_at < first_at][:BEFORE_BASELINE_CAP]
            after_pool = [g for g in eligible if g.played_at >= first_at]
            n_before = len(before_pool)
            n_after = len(after_pool)
            before_val = (
                round(sum(g.opening_accuracy or 0.0 for g in before_pool) / n_before, 1)
                if n_before > 0
                else None
            )
            after_val = (
                round(sum(g.opening_accuracy or 0.0 for g in after_pool) / n_after, 1)
                if n_after >= MIN_POST_DRILL_GAMES
                else None
            )
            total_matching_all = sum(1 for g in games if g.opening_family_key == fam)

        status, conf, verdict, verdict_label, delta = _classify_impact_verdict(
            n_before=n_before,
            n_after=n_after,
            before_val=before_val,
            after_val=after_val,
            higher_is_better=higher_is_better,
        )
        since_str = _format_short_date(first_at)
        if status == "collecting":
            noun = (
                f"analyzed {info.label.lower()}"
                if metric_kind == "phase_accuracy_pct"
                else "analyzed games"
            )
            status_note = (
                f"Collecting live games ({n_after}/{MIN_POST_DRILL_GAMES} "
                f"{noun} since {since_str})."
            )
        elif status == "insufficient_baseline":
            status_note = (
                f"Only {n_before} eligible pre-drill games "
                f"(needs {MIN_PRE_DRILL_GAMES}+ before and after)."
            )
        else:
            assert before_val is not None and after_val is not None and delta is not None
            sign = "+" if delta > 0 else ""
            status_note = (
                f"{before_val:.1f}% (n={n_before}) → {after_val:.1f}% "
                f"(n={n_after}, {sign}{delta:.1f}%) since {since_str}."
            )

        theme_items.append(
            ThemeImpactItemRead(
                theme_key=tkey,
                label=info.label,
                category=info.category,
                metric_kind=metric_kind,
                higher_is_better=higher_is_better,
                drills_total=drills_total_by_theme[tkey],
                drills_practiced=drills_practiced_by_theme[tkey],
                drills_mastered=drills_mastered_by_theme[tkey],
                attempts_total=att_total,
                clean_solve_rate_pct=clean_rate,
                first_practiced_at=first_at,
                n_before=n_before,
                n_after=n_after,
                before_value=before_val,
                after_value=after_val if status == "ok" else None,
                delta=delta,
                status=status,
                confidence=conf,
                verdict=verdict,
                verdict_label=verdict_label,
                status_note=status_note,
                study_guide_slug=info.study_guide_slug,
                drilldown=_build_theme_drilldown(tkey, total_matching_all),
            )
        )

    # Sort verified/ok themes first, then by attempts descending
    status_rank = {"ok": 0, "collecting": 1, "insufficient_baseline": 2}
    theme_items.sort(
        key=lambda item: (
            status_rank.get(item.status, 3),
            -item.attempts_total,
            item.theme_key,
        )
    )

    # Build suggested themes ready to drill (unpracticed themes appearing in last 50 analyzed games)
    recent_window = games[:RECENT_SUGGESTION_WINDOW]
    recent_ids = {g.id for g in recent_window}
    recent_window_n = len(recent_window)
    practiced_set = set(first_practiced_by_theme.keys())

    suggested: list[SuggestedTrainingThemeRead] = []
    if recent_window_n > 0:
        for tkey, total_drills in drills_total_by_theme.items():
            if tkey in practiced_set or total_drills <= 0:
                continue
            if tkey in _TACTICAL_KEYS:
                recent_hits = len(pattern_games.get(("tactical_motif", tkey), set()) & recent_ids)
            elif tkey in _STRATEGIC_KEYS:
                recent_hits = len(pattern_games.get(("strategic_motif", tkey), set()) & recent_ids)
            elif tkey in _ERROR_NATURE_KEYS:
                recent_hits = len(pattern_games.get(("error_nature", tkey), set()) & recent_ids)
            elif tkey in _ENDGAME_KEYS:
                eg_type = tkey.split(":", 1)[1]
                recent_hits = sum(1 for g in recent_window if g.endgame_entry_type == eg_type)
            elif tkey.startswith("opening:"):
                fam = tkey.split(":", 1)[1]
                recent_hits = sum(1 for g in recent_window if g.opening_family_key == fam)
            else:
                recent_hits = 0
            if recent_hits <= 0:
                continue
            info = resolve_theme_info(tkey)
            suggested.append(
                SuggestedTrainingThemeRead(
                    theme_key=tkey,
                    label=info.label,
                    category=info.category,
                    recent_games_affected=recent_hits,
                    recent_window_games=recent_window_n,
                    drills_available=total_drills,
                    study_guide_slug=info.study_guide_slug,
                )
            )
    # Prioritize concrete tactical/strategic/endgame/opening themes ahead of broad catch-all
    # error_nature buckets so suggested themes reflect specific, actionable habits.
    suggested.sort(
        key=lambda s: (
            1 if s.theme_key in _ERROR_NATURE_KEYS else 0,
            -s.recent_games_affected,
            -s.drills_available,
            s.theme_key,
        )
    )

    return TrainingImpactResponse(
        min_games_required=MIN_POST_DRILL_GAMES,
        analyzed_games_total=len(games),
        practiced_themes_count=len(theme_items),
        mastered_drills_total=mastered_drills_total,
        themes=theme_items,
        suggested_themes=suggested[:5],
    )


def build_coach_training_summary(
    db: Session,
    *,
    user_id: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compact deterministic training summary exposed inside `query_player_patterns` (FR-010)."""
    now_utc = ensure_utc(now or utc_now())
    drills, drill_attempts = _fetch_scalar_drills_and_attempts(db, user_id)

    due_count = sum(1 for d in drills if is_drill_actionable(d, now_utc))
    review_due_count = sum(1 for d in drills if is_drill_review_due(d, now_utc))
    practiced_drills_count = sum(1 for d in drills if int(d.attempts_count or 0) > 0)
    mastered_drills_count = sum(1 for d in drills if d.status == "mastered")

    seven_days_ago = now_utc - timedelta(days=7)
    recent_attempts_7d = sum(
        1 for att in drill_attempts if ensure_utc(att.attempted_at) >= seven_days_ago
    )

    impact = compute_training_impact(
        db,
        user_id=user_id,
        prefetched_drills=drills,
        prefetched_attempts=drill_attempts,
    )
    return {
        "due_drills_count": due_count,
        "review_due_count": review_due_count,
        "practiced_drills_count": practiced_drills_count,
        "mastered_drills_count": mastered_drills_count,
        "recent_attempts_7d": recent_attempts_7d,
        "active_themes": [
            {
                "theme_key": t.theme_key,
                "label": t.label,
                "drills_practiced": t.drills_practiced,
                "drills_mastered": t.drills_mastered,
                "clean_solve_rate_pct": t.clean_solve_rate_pct,
                "n_before": t.n_before,
                "n_after": t.n_after,
                "before_value": t.before_value,
                "after_value": t.after_value,
                "delta": t.delta,
                "status": t.status,
                "confidence": t.confidence,
                "verdict": t.verdict,
                "verdict_label": t.verdict_label,
            }
            for t in impact.themes[:5]
        ],
    }
