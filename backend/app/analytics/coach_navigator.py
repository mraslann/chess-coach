"""Deterministic Trend-Driven Coach Navigator (Spec 017).

Inspects the player's recent trends across Overview, Habits, Recurring Opening Leaks,
and due Mistake Drills to recommend 1-3 high-value next destinations in the webapp
with zero LLM latency.
"""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.analytics.cache import archive_state_version, get_or_compute_cached
from app.analytics.habits_service import get_player_habits
from app.analytics.overview_service import get_player_overview
from app.analytics.repertoire_tree import get_repertoire_tree
from app.coaching.study_catalog import PhaseStudyGuide, get_study_guide_catalog
from app.models import Game, GameAnalysisSummary, TrainingDrill, utc_now
from app.schemas import (
    CoachNavigationAction,
    CoachNextStepItem,
    CoachNextStepsResponse,
    ColorFilter,
    PlatformFilter,
    RatedScope,
    TimeClassFilter,
    WindowType,
)
from app.training.daily_goal import (
    DEFAULT_DAILY_DRILL_GOAL,
    compute_daily_goal_target,
    count_distinct_drills_practiced_today,
)
from app.training.themes import resolve_theme_info


def _find_study_guide_for_motif(
    *,
    tactical_motif: str | None = None,
    strategic_motif: str | None = None,
    endgame_type: str | None = None,
) -> PhaseStudyGuide | None:
    catalog = get_study_guide_catalog()
    for guide in catalog.guides:
        if tactical_motif and tactical_motif in guide.linked_tactical_motifs:
            return guide
        if strategic_motif and strategic_motif in guide.linked_strategic_motifs:
            return guide
        if endgame_type and guide.linked_endgame_type == endgame_type:
            return guide
    return None


def _top_due_drill_theme(db: Session, user_id: int) -> tuple[str, str, int, int] | None:
    """Return `(theme_key, theme_label, theme_due_count, total_due_count)` for active due drills.

    Prioritizes due drills from the user's most recent 50 analyzed games so `Today's focus`
    evolves as new games arrive, falling back to the full archive if recent games have none.
    """
    now = utc_now()
    due_filter = (
        TrainingDrill.user_id == user_id,
        TrainingDrill.status != "suspended",
        or_(
            TrainingDrill.status == "new",
            TrainingDrill.due_at.is_(None),
            TrainingDrill.due_at <= now,
        ),
    )

    total_due = int(
        db.scalar(select(func.count(TrainingDrill.id)).where(*due_filter)) or 0
    )
    if total_due == 0:
        return None

    recent_game_ids = list(
        db.scalars(
            select(Game.id)
            .select_from(Game)
            .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
            .where(
                Game.user_id == user_id,
                Game.analysis_status == "analyzed",
                Game.ply_count >= 1,
            )
            .order_by(Game.played_at.desc(), Game.id.desc())
            .limit(50)
        ).all()
    )

    rows = []
    if recent_game_ids:
        rows = db.execute(
            select(
                TrainingDrill.primary_theme,
                func.count(TrainingDrill.id).label("cnt"),
            )
            .where(*due_filter, TrainingDrill.game_id.in_(recent_game_ids))
            .group_by(TrainingDrill.primary_theme)
            .order_by(func.count(TrainingDrill.id).desc(), TrainingDrill.primary_theme.asc())
            .limit(5)
        ).all()

    if not rows:
        rows = db.execute(
            select(
                TrainingDrill.primary_theme,
                func.count(TrainingDrill.id).label("cnt"),
            )
            .where(*due_filter)
            .group_by(TrainingDrill.primary_theme)
            .order_by(func.count(TrainingDrill.id).desc(), TrainingDrill.primary_theme.asc())
            .limit(5)
        ).all()
    if not rows:
        return None

    # Prefer a concrete motif theme over a generic fallback when counts are close
    chosen_key = str(rows[0].primary_theme or "all")
    chosen_cnt = int(rows[0].cnt or 0)
    for row in rows:
        key = str(row.primary_theme or "")
        cnt = int(row.cnt or 0)
        if (
            key
            and key not in {"tactical_blunder", "positional_mistake", "endgame_mistake"}
            and cnt >= max(2, int(chosen_cnt * 0.5))
        ):
            chosen_key = key
            chosen_cnt = cnt
            break

    info = resolve_theme_info(chosen_key)
    return chosen_key, info.label, chosen_cnt, total_due


def build_coach_next_steps(
    db: Session,
    *,
    user_id: int,
    platform: PlatformFilter = "all",
    time_class: TimeClassFilter = "all",
    color: ColorFilter = "both",
    rated: RatedScope = "rated_only",
    window: WindowType = "last_30_games",
    tz: str | None = None,
    tz_offset_minutes: int | None = None,
) -> CoachNextStepsResponse:
    """Compute up to 3 concrete trend-backed next steps pointing directly into the webapp."""
    arch_version = archive_state_version(db, user_id)
    overview = get_or_compute_cached(
        (
            "overview",
            arch_version,
            time_class,
            color,
            rated,
            window,
            None,
            platform,
        ),
        lambda: get_player_overview(
            db,
            user_id=user_id,
            platform=platform,
            time_class=time_class,
            color=color,
            rated=rated,
            window=window,
        ),
    )
    part = overview.partition
    steps: list[CoachNextStepItem] = []

    if part.total_archive_games == 0:
        return CoachNextStepsResponse(
            summary_line="Sync your games to unlock personalized next steps.",
            steps=[],
        )

    # 1. Coverage gate: if recent games are mostly unanalyzed, nudge analysis first
    if part.overall_games >= 3 and part.recent_analyzed < min(5, part.recent_games):
        steps.append(
            CoachNextStepItem(
                id="analyze-recent",
                category="analyze",
                title="Analyze your recent games with Stockfish",
                reason=(
                    f"Only {part.recent_analyzed} of your {part.recent_games} recent games "
                    "have engine analysis — running a quick batch unlocks habit trends, "
                    "opening leaks, and personal mistake drills."
                ),
                metric_badge=f"{part.recent_analyzed}/{part.recent_games} analyzed",
                action=CoachNavigationAction(
                    kind="analyze_batch",
                    label="Analyze latest 50",
                ),
            )
        )

    # 2. Due spaced-repetition drills in Train (calm daily-goal framing, never giant raw backlogs)
    due_info = _top_due_drill_theme(db, user_id)
    if due_info is not None:
        theme_key, theme_label, _theme_cnt, total_due = due_info
        now = utc_now()
        practiced_today, _ids = count_distinct_drills_practiced_today(
            db,
            user_id=user_id,
            now_utc=now,
            tz=tz,
            tz_offset_minutes=tz_offset_minutes,
        )
        goal_target = compute_daily_goal_target(
            practiced_today,
            total_due,
            daily_goal=DEFAULT_DAILY_DRILL_GOAL,
        )
        if goal_target > 0 and practiced_today >= goal_target:
            metric_badge = f"Today: {practiced_today} of {goal_target} done"
            reason = (
                f"Daily goal complete — keep practicing {theme_label.lower()} "
                "from your recent mistakes whenever you want."
            )
        else:
            effective_target = goal_target or DEFAULT_DAILY_DRILL_GOAL
            remaining = max(1, effective_target - practiced_today)
            metric_badge = f"Today: {practiced_today} of {effective_target}"
            reason = (
                f"Work toward today's {effective_target}-drill goal ({remaining} left) — "
                f"{theme_label.lower()} is your top theme from recent mistakes."
            )
        steps.append(
            CoachNextStepItem(
                id=f"train-{theme_key}",
                category="train",
                title=f"Drill {theme_label} from your games",
                reason=reason,
                metric_badge=metric_badge,
                action=CoachNavigationAction(
                    kind="train_theme",
                    label=f"Open Train · {theme_label}",
                    theme_key=theme_key,
                ),
            )
        )

    # 3. Recurring opening leaks in Repertoire Tree (check active color(s))
    colors_to_check: tuple[str, ...] = (
        ("white",) if color == "white" else ("black",) if color == "black" else ("white", "black")
    )
    top_leak = None
    top_leak_color: str = "white"
    for side in colors_to_check:
        tree = get_repertoire_tree(
            db,
            user_id=user_id,
            color="white" if side == "white" else "black",
            moves_uci=[],
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency="all",
        )
        if tree.recurring_leaks:
            cand = tree.recurring_leaks[0]
            if top_leak is None or (cand.avg_win_prob_loss * cand.games) > (
                top_leak.avg_win_prob_loss * top_leak.games
            ):
                top_leak = cand
                top_leak_color = side

    if top_leak is not None:
        opening_label = top_leak.opening_name or (
            "White opening" if top_leak_color == "white" else "Black opening"
        )
        rec_hint = (
            f" (engine prefers {top_leak.recommended_san})"
            if top_leak.recommended_san
            else ""
        )
        steps.append(
            CoachNextStepItem(
                id=f"rep-leak-{top_leak_color}-{top_leak.played_uci}",
                category="repertoire",
                title=f"Fix your {opening_label} leak",
                reason=(
                    f"As {top_leak_color.title()}, you played {top_leak.played_san} in "
                    f"{top_leak.games} games averaging −{top_leak.avg_win_prob_loss:.1f}% "
                    f"win probability{rec_hint}."
                ),
                metric_badge=f"{top_leak.games} games · −{top_leak.avg_win_prob_loss:.1f}% wp",
                action=CoachNavigationAction(
                    kind="repertoire_tree",
                    label="Drill leak in Repertoire Tree",
                    color="white" if top_leak_color == "white" else "black",
                    moves_uci=list(top_leak.path_uci),
                ),
            )
        )

    # 4. Recent tactical / strategic / endgame habits -> Study Guide or filtered Games
    if len(steps) < 3:
        habits = get_or_compute_cached(
            (
                "habits",
                arch_version,
                time_class,
                color,
                rated,
                window,
                platform,
            ),
            lambda: get_player_habits(
                db,
                user_id=user_id,
                platform=platform,
                time_class=time_class,
                color=color,
                rated=rated,
                window=window,
            ),
        )
        def _rate_delta(rc: object | None) -> float:
            if rc is not None and getattr(rc, "status", None) == "ok":
                delta = getattr(rc, "delta", None)
                if isinstance(delta, (int, float)):
                    return float(delta)
            return 0.0

        # Pick highest-signal active recent tactical motif or strategic leak
        active_tactics = [
            t
            for t in habits.tactical_breakdown.items
            if t.recent_games >= 2 or (t.recent_games >= 1 and t.distinct_games >= 3)
        ]
        active_tactics.sort(
            key=lambda t: (
                -_rate_delta(t.rate_comparison),
                -t.recent_games,
                -t.distinct_games,
            )
        )
        active_strategic = [
            s
            for s in habits.strategic_leaks.items
            if s.recent_games >= 2 or s.distinct_games >= 3
        ]
        active_strategic.sort(
            key=lambda s: (
                -_rate_delta(s.rate_comparison),
                -s.recent_games,
                -s.distinct_games,
            )
        )
        weak_endgames = [
            e
            for e in habits.endgame_playbook.items
            if e.games_reached >= 3
            and e.winning_conversion_pct is not None
            and e.winning_conversion_pct < 70.0
        ]
        weak_endgames.sort(key=lambda e: (e.winning_conversion_pct or 100.0, -e.games_reached))

        if active_tactics:
            tac = active_tactics[0]
            catalog = get_study_guide_catalog()
            guide = (
                catalog.get_by_slug(tac.study_guide_slug)
                or _find_study_guide_for_motif(tactical_motif=tac.motif_key)
            )
            delta = _rate_delta(tac.rate_comparison)
            trend_note = f" (+{delta:.1f}% vs. prior)" if delta > 1.0 else ""
            if guide is not None:
                steps.append(
                    CoachNextStepItem(
                        id=f"study-tac-{guide.slug}",
                        category="study",
                        title=f"Study {guide.title}",
                        reason=(
                            f"{tac.title} showed up in {tac.recent_games} recent "
                            f"{'game' if tac.recent_games == 1 else 'games'} "
                            f"({tac.distinct_games} overall{trend_note})."
                        ),
                        metric_badge=f"{tac.recent_games} recent games",
                        action=CoachNavigationAction(
                            kind="study_guide",
                            label=f"Open Study · {guide.title}",
                            study_slug=guide.slug,
                        ),
                    )
                )
            else:
                steps.append(
                    CoachNextStepItem(
                        id=f"games-tac-{tac.motif_key}",
                        category="games",
                        title=f"Review recent {tac.title.lower()} games",
                        reason=(
                            f"{tac.title} appeared in {tac.recent_games} recent games "
                            f"({tac.distinct_games} overall{trend_note})."
                        ),
                        metric_badge=f"{tac.distinct_games} games",
                        action=CoachNavigationAction(
                            kind="games_drilldown",
                            label="Review games",
                            drilldown=tac.recent_drilldown or tac.drilldown,
                        ),
                    )
                )
        elif weak_endgames:
            eg = weak_endgames[0]
            catalog = get_study_guide_catalog()
            guide = (
                catalog.get_by_slug(eg.study_guide_slug)
                or _find_study_guide_for_motif(endgame_type=eg.endgame_type)
            )
            conv_pct = round(eg.winning_conversion_pct or 0.0)
            if guide is not None:
                steps.append(
                    CoachNextStepItem(
                        id=f"study-eg-{guide.slug}",
                        category="study",
                        title=f"Sharpen {guide.title}",
                        reason=(
                            f"You're converting {conv_pct}% of winning {eg.label.lower()} "
                            f"positions across {eg.games_reached} games."
                        ),
                        metric_badge=f"{conv_pct}% converted",
                        action=CoachNavigationAction(
                            kind="study_guide",
                            label=f"Open Study · {guide.title}",
                            study_slug=guide.slug,
                        ),
                    )
                )
            else:
                steps.append(
                    CoachNextStepItem(
                        id=f"games-eg-{eg.endgame_type}",
                        category="games",
                        title=f"Review unconverted {eg.label.lower()} games",
                        reason=(
                            f"Winning conversion is {conv_pct}% across {eg.games_reached} "
                            f"{eg.label.lower()} games."
                        ),
                        metric_badge=f"{eg.games_reached} games",
                        action=CoachNavigationAction(
                            kind="games_drilldown",
                            label="Review endgames",
                            drilldown=eg.unconverted_drilldown,
                        ),
                    )
                )
        elif active_strategic:
            st = active_strategic[0]
            catalog = get_study_guide_catalog()
            guide = (
                catalog.get_by_slug(st.study_guide_slug)
                or _find_study_guide_for_motif(strategic_motif=st.motif_key)
            )
            if guide is not None:
                steps.append(
                    CoachNextStepItem(
                        id=f"study-strat-{guide.slug}",
                        category="study",
                        title=f"Study {guide.title}",
                        reason=(
                            f"{st.title} appeared in {st.recent_games} recent games "
                            f"({st.distinct_games} overall)."
                        ),
                        metric_badge=f"{st.distinct_games} games",
                        action=CoachNavigationAction(
                            kind="study_guide",
                            label=f"Open Study · {guide.title}",
                            study_slug=guide.slug,
                        ),
                    )
                )

    # 5. If still < 3 steps and there's a strong key signal, link directly to its Games drilldown
    if len(steps) < 3 and overview.key_signals:
        sig = overview.key_signals[0]
        steps.append(
            CoachNextStepItem(
                id=f"games-signal-{sig.id}",
                category="games",
                title=sig.title,
                reason=sig.detail,
                metric_badge=sig.metric_value,
                action=CoachNavigationAction(
                    kind="games_drilldown",
                    label=f"Review {sig.drilldown.expected_count} games",
                    drilldown=sig.drilldown,
                ),
            )
        )

    # Trim to top 3 concrete next steps
    final_steps = steps[:3]
    if final_steps:
        summary_line = (
            f"Based on your last {part.recent_games} games, here's where to focus next."
            if part.recent_games > 0
            else "Based on your archive, here's where to focus next."
        )
    else:
        summary_line = "Your archive is synced — explore Habits, Study guides, or Analyze."

    return CoachNextStepsResponse(
        summary_line=summary_line,
        steps=final_steps,
    )
