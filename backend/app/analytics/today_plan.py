"""Deterministic Guided Daily Plan (`Today`) builder & completion persistence."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.analytics.coach_navigator import _top_due_drill_theme
from app.analytics.partitioning import ensure_utc
from app.analytics.repertoire_tree import (
    _make_repertoire_line_key,
    get_repertoire_tree,
)
from app.coaching.rating_profile import resolve_coaching_level_profile
from app.coaching.study_catalog import get_study_guide_catalog
from app.models import (
    DailyPlanCompletion,
    Game,
    GameAnalysisSummary,
    GamePly,
    RepertoireDrillProgress,
    TrainingDrill,
    utc_now,
)
from app.schemas import (
    TodayCompletableStepKeyLiteral,
    TodayPlanResponse,
    TodayPlanStepRead,
    TodayStepActionRead,
)
from app.training.daily_goal import (
    count_distinct_drills_practiced_today,
    resolve_local_day_bounds,
)

TODAY_PLAN_DRILL_TARGET = 5


def _format_short_date(dt: datetime) -> str:
    return ensure_utc(dt).strftime("%b %-d")


def _latest_rating_label(db: Session, user_id: int) -> str | None:
    row = db.execute(
        select(
            Game.time_class,
            Game.player_color,
            Game.white_rating,
            Game.black_rating,
        )
        .where(
            Game.user_id == user_id,
            Game.rated.is_(True),
            Game.time_class.in_(("rapid", "blitz", "bullet", "daily")),
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    rating = row.white_rating if row.player_color == "white" else row.black_rating
    if not rating:
        return None
    speed = str(row.time_class or "rapid").capitalize()
    return f"{speed} {int(rating):,}"


def _pick_recent_game_to_review(
    db: Session,
    *,
    user_id: int,
) -> tuple[Game, GameAnalysisSummary, int, int] | None:
    """Return `(game, summary, mistakes_count, first_mistake_ply)` for Step 1."""
    rows = db.execute(
        select(Game, GameAnalysisSummary)
        .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
        )
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(10)
    ).all()
    if not rows:
        return None

    chosen_game: Game = rows[0][0]
    chosen_summary: GameAnalysisSummary = rows[0][1]
    chosen_mistakes = int(
        (chosen_summary.blunder_count or 0)
        + (chosen_summary.mistake_count or 0)
        + (chosen_summary.missed_opportunity_count or 0)
    )
    if chosen_mistakes == 0:
        for game, summary in rows[1:]:
            cnt = int(
                (summary.blunder_count or 0)
                + (summary.mistake_count or 0)
                + (summary.missed_opportunity_count or 0)
            )
            if cnt > 0:
                chosen_game, chosen_summary, chosen_mistakes = game, summary, cnt
                break

    first_mistake_ply = 1
    if chosen_mistakes > 0:
        mistake_ply = db.scalar(
            select(GamePly.ply_number)
            .where(
                GamePly.game_id == chosen_game.id,
                GamePly.side_to_move == chosen_game.player_color,
                GamePly.classification.in_(("blunder", "mistake", "missed_opportunity")),
            )
            .order_by(GamePly.ply_number.asc())
            .limit(1)
        )
        if mistake_ply is not None:
            first_mistake_ply = int(mistake_ply)

    return chosen_game, chosen_summary, chosen_mistakes, first_mistake_ply


def _pick_recommended_study_guide(
    db: Session,
    *,
    user_id: int,
    top_theme_key: str | None,
) -> tuple[str, str]:
    """Return `(slug, title)` matched to the user's top theme or coaching band."""
    catalog = get_study_guide_catalog()
    if top_theme_key:
        for guide in catalog.guides:
            if (
                top_theme_key in guide.linked_tactical_motifs
                or top_theme_key in guide.linked_strategic_motifs
                or (
                    top_theme_key.startswith("endgame:")
                    and guide.linked_endgame_type == top_theme_key.split(":", 1)[1]
                )
            ):
                return guide.slug, guide.title

    profile = resolve_coaching_level_profile(db, user_id)
    for guide in catalog.guides:
        if profile.active_band in guide.recommended_bands:
            return guide.slug, guide.title

    first = catalog.guides[0]
    return first.slug, first.title


def mark_today_step_completed(
    db: Session,
    *,
    user_id: int,
    step_key: TodayCompletableStepKeyLiteral,
    target_ref: str | None = None,
    tz: str | None = None,
    tz_offset_minutes: int | None = None,
    now: datetime | None = None,
) -> TodayPlanResponse:
    """Idempotently record completion of a guided Today step and return refreshed plan."""
    now_utc = ensure_utc(now or utc_now())
    _, _, local_date = resolve_local_day_bounds(
        now_utc, tz=tz, tz_offset_minutes=tz_offset_minutes
    )
    existing = db.scalar(
        select(DailyPlanCompletion).where(
            DailyPlanCompletion.user_id == user_id,
            DailyPlanCompletion.local_date == local_date,
            DailyPlanCompletion.step_key == step_key,
        )
    )
    cleaned_ref = (target_ref or "").strip()[:128] or None
    if existing is None:
        db.add(
            DailyPlanCompletion(
                user_id=user_id,
                local_date=local_date,
                step_key=step_key,
                target_ref=cleaned_ref,
                completed_at=now_utc,
            )
        )
    else:
        existing.completed_at = now_utc
        if cleaned_ref is not None:
            existing.target_ref = cleaned_ref
    db.commit()

    return build_today_plan(
        db,
        user_id=user_id,
        tz=tz,
        tz_offset_minutes=tz_offset_minutes,
        now=now_utc,
    )


def build_today_plan(
    db: Session,
    *,
    user_id: int,
    tz: str | None = None,
    tz_offset_minutes: int | None = None,
    now: datetime | None = None,
) -> TodayPlanResponse:
    """Build the calm 3-step guided daily plan for the user's local calendar day."""
    now_utc = ensure_utc(now or utc_now())
    day_start_utc, day_end_utc, local_date = resolve_local_day_bounds(
        now_utc, tz=tz, tz_offset_minutes=tz_offset_minutes
    )

    total_games = int(
        db.scalar(select(func.count(Game.id)).where(Game.user_id == user_id)) or 0
    )
    analyzed_games = int(
        db.scalar(
            select(func.count(Game.id)).where(
                Game.user_id == user_id,
                Game.analysis_status == "analyzed",
                Game.ply_count >= 1,
            )
        )
        or 0
    )
    rating_label = _latest_rating_label(db, user_id)

    if total_games == 0:
        return TodayPlanResponse(
            local_date=local_date,
            total_games=0,
            analyzed_games=0,
            rating_label=rating_label,
            completed_steps_count=0,
            total_steps_count=0,
            all_completed=False,
            top_pattern_line=None,
            steps=[],
        )

    # Load explicit completions recorded today (`review_game`, `study_guide`)
    today_completions = {
        row.step_key: row
        for row in db.scalars(
            select(DailyPlanCompletion).where(
                DailyPlanCompletion.user_id == user_id,
                DailyPlanCompletion.local_date == local_date,
            )
        ).all()
    }

    due_theme_info = _top_due_drill_theme(db, user_id)
    top_theme_key = due_theme_info[0] if due_theme_info else None
    top_theme_label = due_theme_info[1] if due_theme_info else None

    steps: list[TodayPlanStepRead] = []

    # ------------------------------------------------------------------
    # Step 1: Review latest analyzed game (or Analyze games when 0 analyzed)
    # ------------------------------------------------------------------
    if analyzed_games == 0:
        steps.append(
            TodayPlanStepRead(
                step_number=1,
                step_key="analyze_games",
                status="pending",
                title="Analyze your recent games",
                subtitle=(
                    f"Run Stockfish on your latest games ({total_games:,} synced) "
                    "to unlock game review and personal mistake drills."
                ),
                cta_label="Analyze latest 50",
                action=TodayStepActionRead(kind="analyze_batch"),
            )
        )
    else:
        review_pick = _pick_recent_game_to_review(db, user_id=user_id)
        s1_done = "review_game" in today_completions
        if review_pick is not None:
            game, _summary, mistake_count, first_ply = review_pick
            opp = game.black_username if game.player_color == "white" else game.white_username
            date_str = _format_short_date(game.played_at)
            if mistake_count > 0:
                mistake_txt = (
                    "1 key mistake found"
                    if mistake_count == 1
                    else f"{mistake_count} key mistakes found"
                )
            else:
                mistake_txt = "Clean game · inspect your best ideas"
            steps.append(
                TodayPlanStepRead(
                    step_number=1,
                    step_key="review_game",
                    status="completed" if s1_done else "pending",
                    title="Review your latest game",
                    subtitle=f"vs. {opp} ({date_str}) · {mistake_txt}",
                    cta_label="Review again" if s1_done else "Review game",
                    action=TodayStepActionRead(
                        kind="open_game",
                        game_id=game.id,
                        ply_number=first_ply,
                    ),
                )
            )

    # ------------------------------------------------------------------
    # Step 2: Practice 5 mistake drills from recent games
    # ------------------------------------------------------------------
    practiced_today, _ = count_distinct_drills_practiced_today(
        db,
        user_id=user_id,
        now_utc=now_utc,
        tz=tz,
        tz_offset_minutes=tz_offset_minutes,
    )
    total_due_drills = int(
        db.scalar(
            select(func.count(TrainingDrill.id)).where(
                TrainingDrill.user_id == user_id,
                TrainingDrill.status != "suspended",
                or_(
                    TrainingDrill.status == "new",
                    TrainingDrill.due_at.is_(None),
                    TrainingDrill.due_at <= now_utc,
                ),
            )
        )
        or 0
    )

    if analyzed_games == 0:
        steps.append(
            TodayPlanStepRead(
                step_number=2,
                step_key="mistake_drills",
                status="locked",
                title="Practice 5 mistake drills",
                subtitle="Unlocks automatically once your first games finish analyzing.",
                cta_label="Waiting on analysis",
                progress_current=0,
                progress_target=TODAY_PLAN_DRILL_TARGET,
                action=TodayStepActionRead(kind="practice_drills"),
            )
        )
    elif total_due_drills == 0 and practiced_today == 0:
        steps.append(
            TodayPlanStepRead(
                step_number=2,
                step_key="mistake_drills",
                status="completed",
                title="Mistake drills caught up",
                subtitle="All due drills are complete. You can still practice ahead anytime.",
                cta_label="Practice ahead",
                progress_current=0,
                progress_target=0,
                action=TodayStepActionRead(kind="practice_drills", include_upcoming=True),
            )
        )
    else:
        step_target = min(TODAY_PLAN_DRILL_TARGET, practiced_today + total_due_drills)
        s2_done = step_target > 0 and practiced_today >= step_target
        focus_phrase = (
            f"Focused on {top_theme_label.lower()} & recent games"
            if top_theme_label
            else "Pulled from your recent analyzed games"
        )
        steps.append(
            TodayPlanStepRead(
                step_number=2,
                step_key="mistake_drills",
                status="completed" if s2_done else "pending",
                title=f"Practice {step_target} mistake drills",
                subtitle=(
                    f"{focus_phrase} · {min(practiced_today, step_target)} of {step_target} "
                    "done today"
                ),
                cta_label="Keep drilling" if s2_done else "Start drills",
                progress_current=min(practiced_today, step_target),
                progress_target=step_target,
                action=TodayStepActionRead(kind="practice_drills"),
            )
        )

    # ------------------------------------------------------------------
    # Step 3: Fix 1 opening leak (with same-day reload pinning) OR 1 Study Guide
    # ------------------------------------------------------------------
    all_rep_progress = list(
        db.scalars(
            select(RepertoireDrillProgress).where(
                RepertoireDrillProgress.user_id == user_id
            )
        ).all()
    )
    practiced_rep_today = [
        r
        for r in all_rep_progress
        if r.last_practiced_at is not None
        and day_start_utc <= ensure_utc(r.last_practiced_at) < day_end_utc
    ]
    practiced_rep_today.sort(
        key=lambda r: ensure_utc(r.last_practiced_at or now_utc), reverse=True
    )

    if practiced_rep_today:
        done_rep = practiced_rep_today[0]
        rep_color: str = "white" if done_rep.color == "white" else "black"
        opening_lbl = done_rep.opening_name or f"{rep_color.title()} opening"
        steps.append(
            TodayPlanStepRead(
                step_number=3,
                step_key="opening_leak",
                status="completed",
                title="Fix 1 opening leak",
                subtitle=f"Completed today · {opening_lbl} ({rep_color.title()})",
                cta_label="Drill again",
                action=TodayStepActionRead(
                    kind="practice_openings",
                    color="white" if rep_color == "white" else "black",
                ),
            )
        )
    else:
        not_due_keys = {
            r.line_key
            for r in all_rep_progress
            if ensure_utc(r.due_at) > now_utc
        }
        chosen_leak = None
        chosen_leak_color: str = "white"
        if analyzed_games > 0:
            # Prefer recurring leaks from the last 90 days so Step 3 matches openings
            # you actually play now; fall back to all-time only if none are due recently.
            for recency_scope in ("last_90_days", "all"):
                for side in ("white", "black"):
                    tree = get_repertoire_tree(
                        db,
                        user_id=user_id,
                        color="white" if side == "white" else "black",
                        moves_uci=[],
                        platform="all",
                        time_class="all",
                        rated="rated_only",
                        recency=recency_scope,
                        now=now_utc,
                    )
                    for leak in tree.recurring_leaks:
                        lkey = _make_repertoire_line_key(
                            mode="leaks",
                            color="white" if side == "white" else "black",
                            prefix_uci=list(leak.path_uci),
                            tail_tokens=[leak.played_uci],
                        )
                        if lkey in not_due_keys:
                            continue
                        score = leak.avg_win_prob_loss * leak.games
                        if chosen_leak is None or score > (
                            chosen_leak.avg_win_prob_loss * chosen_leak.games
                        ):
                            chosen_leak = leak
                            chosen_leak_color = side
                if chosen_leak is not None:
                    break

        if chosen_leak is not None:
            opening_lbl = chosen_leak.opening_name or (
                "White opening" if chosen_leak_color == "white" else "Black opening"
            )
            steps.append(
                TodayPlanStepRead(
                    step_number=3,
                    step_key="opening_leak",
                    status="pending",
                    title="Fix 1 opening leak",
                    subtitle=(
                        f"{opening_lbl} ({chosen_leak_color.title()}) · avoid "
                        f"{chosen_leak.played_san} (played in {chosen_leak.games} games)"
                    ),
                    cta_label="Drill opening",
                    action=TodayStepActionRead(
                        kind="practice_openings",
                        color="white" if chosen_leak_color == "white" else "black",
                        moves_uci=list(chosen_leak.path_uci),
                    ),
                )
            )
        else:
            guide_slug, guide_title = _pick_recommended_study_guide(
                db, user_id=user_id, top_theme_key=top_theme_key
            )
            s3_done = "study_guide" in today_completions
            steps.append(
                TodayPlanStepRead(
                    step_number=3,
                    step_key="study_guide",
                    status="completed" if s3_done else "pending",
                    title="Walk through 1 short study guide",
                    subtitle=f"{guide_title} · ~3 min visual walkthrough",
                    cta_label="Open again" if s3_done else "Open guide",
                    action=TodayStepActionRead(
                        kind="practice_guide",
                        guide_slug=guide_slug,
                    ),
                )
            )

    completed_count = sum(1 for s in steps if s.status == "completed")
    total_steps = len(steps)
    top_pattern_line = (
        f"Top pattern from your recent games: {top_theme_label}"
        if top_theme_label
        else None
    )

    return TodayPlanResponse(
        local_date=local_date,
        total_games=total_games,
        analyzed_games=analyzed_games,
        rating_label=rating_label,
        completed_steps_count=completed_count,
        total_steps_count=total_steps,
        all_completed=total_steps > 0 and completed_count == total_steps,
        top_pattern_line=top_pattern_line,
        steps=steps,
    )
