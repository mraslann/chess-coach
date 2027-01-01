"""REST API endpoints for Game Quiz Me, Spaced-Repetition Drills, Sparring & Impact (Spec 008)."""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

import chess
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, selectinload

from app.analytics.cache import get_or_compute_cached, training_state_version
from app.analytics.endgame_playbook import STRATEGIC_MOTIF_CATALOG
from app.analytics.partitioning import ensure_utc
from app.api import (
    enforce_interactive_rate_limit,
    get_app_settings,
    get_current_user,
    get_db_session,
)
from app.coaching.rating_profile import resolve_coaching_level_profile
from app.config import Settings
from app.engine.interactive_evaluator import (
    InteractiveEngineUnavailableError,
    InteractivePositionEvaluator,
)
from app.models import (
    Game,
    GameAnalysisSummary,
    TrainingAttempt,
    TrainingDrill,
    User,
    utc_now,
)
from app.schemas import (
    DismissDrillResponse,
    DrillAttemptRequest,
    DrillAttemptResponse,
    DrillGameContextRead,
    DrillScheduleRead,
    GameQuizGradeRequest,
    GameQuizResponse,
    MoveGradeResponse,
    SparringStepRequest,
    SparringStepResponse,
    TrainingActiveFilterRead,
    TrainingCategoryFilterLiteral,
    TrainingDrillCardRead,
    TrainingDrillTagRead,
    TrainingImpactResponse,
    TrainingQueueResponse,
    TrainingSummaryRead,
    TrainingThemeCountRead,
)
from app.training.daily_goal import (
    DEFAULT_DAILY_DRILL_GOAL,
    compute_daily_goal_target,
    resolve_local_day_bounds,
)
from app.training.grader import (
    GradingClientDisconnectedError,
    MoveGradingValidationError,
    grade_candidate_move,
)
from app.training.harvester import (
    ensure_recent_drills_harvested,
    extract_game_quiz_items,
)
from app.training.impact import compute_training_impact
from app.training.scheduler import (
    DrillOutcomeKind,
    apply_schedule_to_drill,
    is_drill_actionable,
    is_drill_review_due,
    priority_reason_for_drill,
    rank_drills_for_queue,
    select_balanced_filtered_drills,
    select_varied_all_due_drills,
)
from app.training.sparring import (
    SparringClientDisconnectedError,
    SparringValidationError,
    run_sparring_step,
)
from app.training.themes import (
    parse_theme_tags,
    resolve_ply_themes,
    resolve_theme_info,
    training_tag_kind_label,
)

_STRATEGIC_MOTIF_KEYS = frozenset(STRATEGIC_MOTIF_CATALOG.keys())

router = APIRouter(tags=["training"])

RECENT_PRIORITY_WINDOW = 50


def get_interactive_evaluator(request: Request) -> InteractivePositionEvaluator:
    return request.app.state.interactive_evaluator


def _fullmove_from_fen(fen: str, ply_number: int) -> int:
    parts = fen.strip().split()
    if len(parts) >= 6:
        try:
            num = int(parts[5])
            if num >= 1:
                return num
        except ValueError:
            pass
    return max(1, (ply_number + 1) // 2)


def _format_interval_phrase(days: int) -> str:
    if days <= 1:
        return "tomorrow"
    return f"in {days} days"


# ---------------------------------------------------------------------------
# 1. Game "Quiz Me" Endpoints (/api/games/{game_id}/quiz*)
# ---------------------------------------------------------------------------


@router.get("/api/games/{game_id}/quiz", response_model=GameQuizResponse)
def get_game_quiz(
    game_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> GameQuizResponse:
    """Return spoiler-safe chronological key mistakes for an analyzed game (FR-002)."""
    game = db.scalar(
        select(Game)
        .options(
            selectinload(Game.plies),
            selectinload(Game.analysis_summary),
            selectinload(Game.error_patterns),
        )
        .where(Game.id == game_id, Game.user_id == user.id)
    )
    if game is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")
    if game.analysis_status != "analyzed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analyze this game before starting Quiz me mode.",
        )

    return extract_game_quiz_items(
        game=game,
        plies=list(game.plies),
        patterns=list(game.error_patterns),
        summary=game.analysis_summary,
    )


@router.post("/api/games/{game_id}/quiz/grade", response_model=MoveGradeResponse)
async def grade_game_quiz_attempt(
    request: Request,
    payload: GameQuizGradeRequest,
    game_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    evaluator: InteractivePositionEvaluator = Depends(get_interactive_evaluator),
) -> MoveGradeResponse | Response:
    """Grade a candidate move or reveal on a specific mistake ply in a game (FR-004, P1-1, P1-2)."""
    enforce_interactive_rate_limit(request, user, settings)
    game = db.scalar(
        select(Game)
        .options(
            selectinload(Game.plies),
            selectinload(Game.analysis_summary),
            selectinload(Game.error_patterns),
        )
        .where(Game.id == game_id, Game.user_id == user.id)
    )
    if game is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")
    if game.analysis_status != "analyzed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Game must be analyzed before grading quiz attempts.",
        )

    ordered_plies = sorted(game.plies, key=lambda p: p.ply_number)
    target_idx = next(
        (i for i, p in enumerate(ordered_plies) if p.ply_number == payload.ply_number),
        None,
    )
    if target_idx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Move not found.")

    target_ply = ordered_plies[target_idx]
    if not target_ply.best_move_uci:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="This move does not have stored engine analysis to grade against.",
        )

    summary = game.analysis_summary
    if target_idx == 0:
        fen_before = (game.initial_fen or chess.STARTING_FEN).strip()
        eval_mate_before = summary.initial_eval_mate if summary is not None else None
        wp_white_before = (
            float(summary.initial_eval_win_prob_white)
            if summary is not None and summary.initial_eval_win_prob_white is not None
            else 50.0
        )
        history_moves: list[str] = []
    else:
        prev_ply = ordered_plies[target_idx - 1]
        fen_before = prev_ply.fen.strip()
        eval_mate_before = prev_ply.eval_mate
        wp_white_before = (
            float(prev_ply.eval_win_prob_white)
            if prev_ply.eval_win_prob_white is not None
            else 50.0
        )
        history_moves = [p.uci for p in ordered_plies[:target_idx]]

    refutation_uci: str | None = None
    if target_idx + 1 < len(ordered_plies):
        nxt = ordered_plies[target_idx + 1]
        refutation_uci = nxt.best_move_uci or nxt.uci

    ply_pats = [p for p in game.error_patterns if p.ply_number == target_ply.ply_number]
    _, primary_theme, _, _ = resolve_ply_themes(
        phase=target_ply.phase or "middlegame",
        tactical_motifs=[p.pattern_key for p in ply_pats if p.pattern_kind == "tactical_motif"],
        strategic_motifs=[p.pattern_key for p in ply_pats if p.pattern_kind == "strategic_motif"],
        error_natures=[p.pattern_key for p in ply_pats if p.pattern_kind == "error_nature"],
        endgame_entry_type=summary.endgame_entry_type if summary is not None else None,
        opening_family_key=game.opening_family_key,
    )
    theme_info = resolve_theme_info(primary_theme)

    top_pvs = list(target_ply.top_pvs) if isinstance(target_ply.top_pvs, list) else []
    raw_san_line = top_pvs[0].get("san_line") if top_pvs and isinstance(top_pvs[0], dict) else None
    best_line_san = (
        [str(tok) for tok in raw_san_line[:6]]
        if isinstance(raw_san_line, list) and raw_san_line
        else [target_ply.best_move_san or target_ply.best_move_uci]
    )

    side: Literal["white", "black"] = "white" if target_ply.side_to_move == "white" else "black"
    try:
        outcome = await grade_candidate_move(
            fen_before=fen_before,
            side_to_move=side,
            best_move_uci=target_ply.best_move_uci,
            best_move_san=target_ply.best_move_san or target_ply.best_move_uci,
            best_line_san=best_line_san,
            played_game_uci=target_ply.uci,
            played_game_san=target_ply.san,
            refutation_uci=refutation_uci,
            eval_mate_before=eval_mate_before,
            win_prob_white_before=wp_white_before,
            top_pvs=top_pvs,
            theme_cue=theme_info.cue,
            action=payload.action,
            candidate_uci=payload.candidate_uci,
            attempt_number=payload.attempt_number,
            evaluator=evaluator,
            interactive_depth=settings.stockfish_interactive_depth,
            history_root_fen=game.initial_fen,
            history_moves_uci=history_moves,
            allow_stored_pv_fast_path=True,
            is_step_two=False,
            is_disconnected=request.is_disconnected,
        )
    except MoveGradingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except GradingClientDisconnectedError:
        return Response(status_code=204)
    except InteractiveEngineUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return MoveGradeResponse(
        verdict=outcome.verdict,
        resolved=outcome.resolved,
        is_exact_best=outcome.is_exact_best,
        repeated_game_blunder=outcome.repeated_game_blunder,
        candidate_uci=outcome.candidate_uci,
        candidate_san=outcome.candidate_san,
        loss_vs_best_wp=outcome.loss_vs_best_wp,
        grading_source=outcome.grading_source,
        feedback_title=outcome.feedback_title,
        feedback_body=outcome.feedback_body,
        nudge=outcome.nudge,
        best_move_uci=outcome.best_move_uci,
        best_move_san=outcome.best_move_san,
        played_game_uci=outcome.played_game_uci,
        played_game_san=outcome.played_game_san,
        refutation_move_uci=outcome.refutation_move_uci,
        refutation_move_san=outcome.refutation_move_san,
        best_line_san=outcome.best_line_san,
        visual_shapes=outcome.visual_shapes,
        sparring_start_fen=outcome.sparring_start_fen,
        sparring_start_wp_player=outcome.sparring_start_wp_player,
    )


# ---------------------------------------------------------------------------
# 2. Personal Spaced-Repetition Drills (/api/training/*)
# ---------------------------------------------------------------------------


@router.get("/api/training/queue", response_model=TrainingQueueResponse)
def get_training_queue(
    category: TrainingCategoryFilterLiteral = Query(default="all"),
    theme: str | None = Query(default=None, pattern=r"^[a-zA-Z0-9_:-]{2,96}$"),
    include_upcoming: bool = Query(default=False),
    shuffle: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=50),
    tz: str | None = Query(default=None, max_length=64),
    tz_offset_minutes: int | None = Query(default=None, ge=-840, le=840),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> TrainingQueueResponse:
    """Harvest recent/matching games (zero Stockfish) & return prioritized drill queue."""
    cleaned_theme = theme.strip() if theme else None
    ensure_recent_drills_harvested(
        db,
        user_id=user.id,
        category=category,
        theme=cleaned_theme,
    )

    now = utc_now()
    profile = resolve_coaching_level_profile(db, user.id)

    analyzed_games_count = int(
        db.scalar(
            select(func.count(Game.id))
            .select_from(Game)
            .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
            .where(
                Game.user_id == user.id,
                Game.analysis_status == "analyzed",
                Game.ply_count >= 1,
            )
        )
        or 0
    )

    # Project ONLY lightweight scalar columns across all active drills (P1-1: never hydrate
    # top_pvs_json / best_line_* across 15,000 rows, and eliminate redundant filtered_stmt query)
    scalar_rows = db.execute(
        select(
            TrainingDrill.id,
            TrainingDrill.game_id,
            TrainingDrill.status,
            TrainingDrill.due_at,
            TrainingDrill.primary_theme,
            TrainingDrill.theme_tags,
            TrainingDrill.category,
            TrainingDrill.win_prob_loss,
            TrainingDrill.game_played_at,
        ).where(
            TrainingDrill.user_id == user.id,
            TrainingDrill.status != "suspended",
        )
    ).all()

    # Summary counters across all active drills (P0-6 exact due_count & review_due_count)
    due_count_total = 0
    review_due_total = 0
    new_count = 0
    learning_count = 0
    review_count = 0
    mastered_count = 0

    theme_total_counts: dict[str, int] = defaultdict(int)
    theme_due_counts: dict[str, int] = defaultdict(int)
    matched_rows: list[object] = []

    for row in scalar_rows:
        actionable = is_drill_actionable(row, now)
        if actionable:
            due_count_total += 1
        if is_drill_review_due(row, now):
            review_due_total += 1
        if row.status == "new":
            new_count += 1
        elif row.status == "learning":
            learning_count += 1
        elif row.status == "review":
            review_count += 1
        elif row.status == "mastered":
            mastered_count += 1

        tags = parse_theme_tags(row.theme_tags, row.primary_theme)
        for tkey in tags:
            theme_total_counts[tkey] += 1
            if actionable:
                theme_due_counts[tkey] += 1

        # Inclusive multi-theme category & theme filtering right in memory (P0-1, P1-1, P2)
        if cleaned_theme:
            if cleaned_theme in tags:
                matched_rows.append(row)
        elif category == "all":
            matched_rows.append(row)
        elif category == "endgames":
            if row.category == "endgames" or any(t.startswith("endgame:") for t in tags):
                matched_rows.append(row)
        elif category == "openings":
            if row.category == "openings" or any(t.startswith("opening:") for t in tags):
                matched_rows.append(row)
        elif category == "strategic":
            if row.category == "strategic" or any(t in _STRATEGIC_MOTIF_KEYS for t in tags):
                matched_rows.append(row)
        elif category == "tactics" and row.category == "tactics":
            matched_rows.append(row)

    # Recent practice stats from training_attempts (distinct drills in local calendar day)
    day_start_utc, day_end_utc, _local_day = resolve_local_day_bounds(
        now,
        tz=tz,
        tz_offset_minutes=tz_offset_minutes,
    )
    attempt_rows = db.execute(
        select(
            TrainingAttempt.drill_id,
            TrainingAttempt.verdict,
            TrainingAttempt.hints_used,
            TrainingAttempt.attempted_at,
        ).where(
            TrainingAttempt.user_id == user.id,
            TrainingAttempt.mode == "drill",
        )
    ).all()
    practiced_today_drill_ids_set: set[int] = set()
    total_drill_attempts = len(attempt_rows)
    clean_solves_total = 0
    for r in attempt_rows:
        att_utc = ensure_utc(r.attempted_at)
        if r.drill_id is not None and day_start_utc <= att_utc < day_end_utc:
            practiced_today_drill_ids_set.add(int(r.drill_id))
        if r.verdict == "solved" and int(r.hints_used or 0) == 0:
            clean_solves_total += 1
    practiced_today_drill_ids = sorted(practiced_today_drill_ids_set)
    practiced_today = len(practiced_today_drill_ids)
    daily_goal_target = compute_daily_goal_target(
        practiced_today,
        due_count_total,
        daily_goal=DEFAULT_DAILY_DRILL_GOAL,
    )
    clean_solve_rate = (
        round((clean_solves_total / total_drill_attempts) * 100.0, 1)
        if total_drill_attempts > 0
        else None
    )

    # Actionable subset vs. Practice Ahead (`include_upcoming=True`)
    if include_upcoming:
        queue_pool = matched_rows
    else:
        queue_pool = [r for r in matched_rows if is_drill_actionable(r, now)]

    # Identify last 50 analyzed games & active recent themes for adaptive ranking
    recent_game_ids = set(
        int(gid)
        for gid in db.scalars(
            select(Game.id)
            .select_from(Game)
            .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
            .where(
                Game.user_id == user.id,
                Game.analysis_status == "analyzed",
                Game.ply_count >= 1,
            )
            .order_by(Game.played_at.desc(), Game.id.desc())
            .limit(RECENT_PRIORITY_WINDOW)
        ).all()
    )
    recent_theme_hits: dict[str, int] = defaultdict(int)
    for r in scalar_rows:
        if r.game_id in recent_game_ids:
            recent_theme_hits[r.primary_theme] += 1
    active_recent_themes = {k for k, cnt in recent_theme_hits.items() if cnt >= 2}

    if shuffle and not include_upcoming:
        if category == "all" and cleaned_theme is None:
            ranked_scalars = select_varied_all_due_drills(
                queue_pool,
                limit=limit,
                now=now,
                recent_game_ids=recent_game_ids,
                active_recent_themes=active_recent_themes,
            )
        else:
            ranked_scalars = select_balanced_filtered_drills(
                queue_pool,
                limit=limit,
                now=now,
                recent_game_ids=recent_game_ids,
                active_recent_themes=active_recent_themes,
            )
    else:
        ranked_scalars = rank_drills_for_queue(
            queue_pool,
            now=now,
            recent_game_ids=recent_game_ids,
            active_recent_themes=active_recent_themes,
        )[:limit]
    ranked_ids = [int(r.id) for r in ranked_scalars]

    # Hydrate ONLY the <= 50 winning drill cards joined with Game.opening_name (zero N+1, P1-1)
    hydrated_by_id: dict[int, tuple[TrainingDrill, str | None]] = {}
    if ranked_ids:
        hydrated_rows = db.execute(
            select(TrainingDrill, Game.opening_name)
            .options(
                defer(TrainingDrill.top_pvs_json),
                defer(TrainingDrill.best_line_san),
                defer(TrainingDrill.secondary_themes),
            )
            .join(Game, TrainingDrill.game_id == Game.id)
            .where(TrainingDrill.id.in_(ranked_ids))
        ).all()
        for drill, opening_name in hydrated_rows:
            hydrated_by_id[drill.id] = (drill, opening_name)

    cards: list[TrainingDrillCardRead] = []
    for r in ranked_scalars:
        pair = hydrated_by_id.get(int(r.id))
        if pair is None:
            continue
        d, opening_name = pair
        display_theme = cleaned_theme if cleaned_theme else d.primary_theme
        t_info = resolve_theme_info(display_theme)
        raw_tags = parse_theme_tags(d.theme_tags, d.primary_theme)
        resolved_tags: list[TrainingDrillTagRead] = []
        seen_tag_keys: set[str] = set()
        for tk in raw_tags:
            if tk in seen_tag_keys:
                continue
            seen_tag_keys.add(tk)
            ti = resolve_theme_info(tk)
            resolved_tags.append(
                TrainingDrillTagRead(
                    theme_key=tk,
                    label=ti.label,
                    kind_label=training_tag_kind_label(tk),
                    cue=ti.cue,
                )
            )
        is_multi = bool(
            d.is_multi_move and isinstance(d.best_line_uci, list) and len(d.best_line_uci) >= 3
        )
        cards.append(
            TrainingDrillCardRead(
                id=d.id,
                game_id=d.game_id,
                ply_number=d.ply_number,
                move_number=_fullmove_from_fen(d.fen_before, d.ply_number),
                fen_before=d.fen_before,
                side_to_move="white" if d.side_to_move == "white" else "black",
                last_move_uci=d.last_move_uci,
                last_move_san=d.last_move_san,
                phase=d.phase,  # type: ignore[arg-type]
                category=d.category,  # type: ignore[arg-type]
                primary_theme=d.primary_theme,
                theme_label=t_info.label,
                theme_cue=t_info.cue,
                training_tags=resolved_tags,
                hint_origin_square=d.best_move_uci[:2],
                study_guide_slug=t_info.study_guide_slug,
                is_multi_move=is_multi,
                expected_steps=2 if is_multi else 1,
                status=d.status,  # type: ignore[arg-type]
                due_at=d.due_at,
                interval_days=d.interval_days,
                repetitions=d.repetitions,
                attempts_count=d.attempts_count,
                clean_solves_count=int(d.clean_solves_count or 0),
                last_practiced_at=d.last_practiced_at,
                opponent_username=d.opponent_username,
                game_played_at=d.game_played_at,
                opening_name=opening_name,
                priority_reason=priority_reason_for_drill(
                    d,
                    now=now,
                    recent_game_ids=recent_game_ids,
                    active_recent_themes=active_recent_themes,
                ),
            )
        )

    available_themes: list[TrainingThemeCountRead] = []
    for tkey, tot in theme_total_counts.items():
        if tot <= 0:
            continue
        t_info = resolve_theme_info(tkey)
        available_themes.append(
            TrainingThemeCountRead(
                theme_key=tkey,
                label=t_info.label,
                category=t_info.category,
                due_count=theme_due_counts.get(tkey, 0),
                total_count=tot,
            )
        )
    available_themes.sort(key=lambda t: (-t.due_count, -t.total_count, t.theme_key))

    # Scoped due_count for the active filter so caught-up empty state matches `items` cleanly (P0-6)
    filtered_due_count = sum(1 for r in matched_rows if is_drill_actionable(r, now))
    filtered_review_due = sum(1 for r in matched_rows if is_drill_review_due(r, now))
    effective_due_count = (
        filtered_due_count if (cleaned_theme or category != "all") else due_count_total
    )
    effective_review_due = (
        filtered_review_due if (cleaned_theme or category != "all") else review_due_total
    )

    return TrainingQueueResponse(
        analyzed_games_count=analyzed_games_count,
        active_band=profile.active_band,
        active_band_label=profile.band_label,
        summary=TrainingSummaryRead(
            due_count=effective_due_count,
            total_due_count=due_count_total,
            review_due_count=effective_review_due,
            new_count=new_count,
            learning_count=learning_count,
            review_count=review_count,
            mastered_count=mastered_count,
            practiced_count=learning_count + review_count + mastered_count,
            practiced_today_count=practiced_today,
            daily_goal=DEFAULT_DAILY_DRILL_GOAL,
            daily_goal_target=daily_goal_target,
            practiced_today_drill_ids=practiced_today_drill_ids,
            clean_solve_rate_pct=clean_solve_rate,
        ),
        active_filter=TrainingActiveFilterRead(
            category=category,
            theme=cleaned_theme,
            theme_label=resolve_theme_info(cleaned_theme).label if cleaned_theme else None,
        ),
        available_themes=available_themes[:16],
        items=cards,
    )


@router.post("/api/training/drills/{drill_id}/attempt", response_model=DrillAttemptResponse)
async def submit_drill_attempt(
    request: Request,
    payload: DrillAttemptRequest,
    drill_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    evaluator: InteractivePositionEvaluator = Depends(get_interactive_evaluator),
) -> DrillAttemptResponse | Response:
    """Grade single-move or 2-move drill attempt, update SM-2 & log TrainingAttempt."""
    enforce_interactive_rate_limit(request, user, settings)
    row = db.execute(
        select(TrainingDrill, Game.opening_name)
        .join(Game, TrainingDrill.game_id == Game.id)
        .where(TrainingDrill.id == drill_id, TrainingDrill.user_id == user.id)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drill not found.")

    drill, opening_name = row[0], row[1]
    side: Literal["white", "black"] = "white" if drill.side_to_move == "white" else "black"
    theme_info = resolve_theme_info(drill.primary_theme)
    line_uci = list(drill.best_line_uci) if isinstance(drill.best_line_uci, list) else []
    line_san = list(drill.best_line_san) if isinstance(drill.best_line_san, list) else []
    is_valid_multi = bool(drill.is_multi_move and len(line_uci) >= 3)

    game_ctx = DrillGameContextRead(
        game_id=drill.game_id,
        ply_number=drill.ply_number,
        move_number=_fullmove_from_fen(drill.fen_before, drill.ply_number),
        opponent_username=drill.opponent_username,
        game_played_at=drill.game_played_at,
        opening_name=opening_name,
    )

    # ------------------------------------------------------------------
    # Resolve active board & grading inputs for step_index == 0 vs. step_index == 1 (P0-2)
    # ------------------------------------------------------------------
    if payload.step_index == 1:
        if not is_valid_multi:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="This drill does not have a second move step.",
            )
        try:
            b_step2 = chess.Board(drill.fen_before)
            m1 = chess.Move.from_uci(line_uci[0])
            opp1 = chess.Move.from_uci(line_uci[1])
            b_step2.push(m1)
            b_step2.push(opp1)
            m2 = chess.Move.from_uci(line_uci[2])
            if m2 not in b_step2.legal_moves:
                raise ValueError("Invalid stored step-2 move.")
            step2_best_san = b_step2.san(m2)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unable to reconstruct step 2 position: {exc}",
            ) from exc

        active_fen = b_step2.fen()
        active_best_uci = line_uci[2]
        active_best_san = step2_best_san
        active_best_line_san = line_san[2:] if len(line_san) >= 3 else [step2_best_san]
        allow_pv_fast_path = False  # P0-2: NEVER consult step-0 top_pvs_json on step_index == 1!
        is_step_two = True
    else:
        active_fen = drill.fen_before
        active_best_uci = drill.best_move_uci
        active_best_san = drill.best_move_san
        active_best_line_san = line_san if line_san else [drill.best_move_san]
        allow_pv_fast_path = True
        is_step_two = False

    try:
        outcome = await grade_candidate_move(
            fen_before=active_fen,
            side_to_move=side,
            best_move_uci=active_best_uci,
            best_move_san=active_best_san,
            best_line_san=active_best_line_san,
            played_game_uci=None if is_step_two else drill.played_uci,
            played_game_san=None if is_step_two else drill.played_san,
            refutation_uci=None if is_step_two else drill.refutation_uci,
            eval_mate_before=drill.eval_mate_before,
            win_prob_white_before=drill.win_prob_white_before,
            top_pvs=None if is_step_two else drill.top_pvs_json,
            theme_cue=theme_info.cue,
            action=payload.action,
            candidate_uci=payload.candidate_uci,
            attempt_number=payload.attempt_number,
            evaluator=evaluator,
            interactive_depth=settings.stockfish_interactive_depth,
            allow_stored_pv_fast_path=allow_pv_fast_path,
            is_step_two=is_step_two,
            is_disconnected=request.is_disconnected,
        )
    except MoveGradingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except GradingClientDisconnectedError:
        return Response(status_code=204)
    except InteractiveEngineUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # ------------------------------------------------------------------
    # 2-Move Forced Sequence Transition on step_index == 0 (P0-2)
    # ------------------------------------------------------------------
    if (
        payload.step_index == 0
        and payload.action == "attempt"
        and is_valid_multi
        and outcome.verdict == "solved"
        and (payload.candidate_uci or "").strip().lower() == line_uci[0].lower()
    ):
        try:
            b_mid = chess.Board(drill.fen_before)
            b_mid.push(chess.Move.from_uci(line_uci[0]))
            opp_mv = chess.Move.from_uci(line_uci[1])
            if opp_mv in b_mid.legal_moves:
                opp_san = b_mid.san(opp_mv)
                b_mid.push(opp_mv)
                next_fen = b_mid.fen()
                return DrillAttemptResponse(
                    drill_id=drill.id,
                    verdict="solved",
                    resolved=False,
                    needs_next_step=True,
                    auto_opponent_reply_uci=line_uci[1],
                    auto_opponent_reply_san=opp_san,
                    next_step_fen=next_fen,
                    next_step_hint_origin_square=line_uci[2][:2],
                    is_exact_best=True,
                    repeated_game_blunder=False,
                    candidate_uci=outcome.candidate_uci,
                    candidate_san=outcome.candidate_san,
                    loss_vs_best_wp=0.0,
                    grading_source=outcome.grading_source,
                    feedback_title="Good move — finish the sequence",
                    feedback_body=f"Your opponent replies {opp_san}. Find the follow-up move.",
                    nudge=None,
                    best_move_uci=None,
                    best_move_san=None,
                    played_game_uci=None,
                    played_game_san=None,
                    refutation_move_uci=None,
                    refutation_move_san=None,
                    best_line_san=[],
                    visual_shapes=[],
                    sparring_start_fen=None,
                    sparring_start_wp_player=None,
                    schedule=None,
                    game_context=game_ctx,
                )
        except ValueError:
            pass

    # ------------------------------------------------------------------
    # Persist SM-2 update & immutable TrainingAttempt ONLY when resolved
    # ------------------------------------------------------------------
    schedule_read: DrillScheduleRead | None = None
    feedback_title = outcome.feedback_title
    if outcome.resolved:
        now = utc_now()
        sm2_outcome: DrillOutcomeKind
        if outcome.verdict == "solved":
            sm2_outcome = "hinted" if payload.hints_used > 0 else "solved"
        elif outcome.verdict == "playable":
            sm2_outcome = "playable"
        elif outcome.verdict == "revealed":
            sm2_outcome = "revealed"
        else:
            sm2_outcome = "failed"

        sched = apply_schedule_to_drill(drill, outcome=sm2_outcome, now=now)
        attempt_row = TrainingAttempt(
            user_id=user.id,
            linked_account_id=drill.linked_account_id,
            drill_id=drill.id,
            mode="drill",
            primary_theme=drill.primary_theme,
            theme_tags=drill.theme_tags,  # P0-1: snapshot full multi-theme tags!
            candidate_uci=outcome.candidate_uci,
            verdict=sm2_outcome,
            hints_used=payload.hints_used,
            win_prob_loss_vs_best=outcome.loss_vs_best_wp,
            attempted_at=now,
        )
        db.add(attempt_row)
        db.commit()

        schedule_read = DrillScheduleRead(
            status=sched.status,
            interval_days=sched.interval_days,
            repetitions=sched.repetitions,
            due_at=sched.due_at,
            requeue_in_session=sched.requeue_in_session,
        )
        if sm2_outcome == "solved":
            interval_phrase = _format_interval_phrase(sched.interval_days)
            feedback_title = f"{outcome.feedback_title} · Next review {interval_phrase}"
        elif sm2_outcome == "hinted":
            feedback_title = (
                f"Solved with hint · Review {_format_interval_phrase(sched.interval_days)}"
            )
        elif sm2_outcome in ("failed", "revealed"):
            feedback_title = f"{outcome.feedback_title} · Queued again this session"

    return DrillAttemptResponse(
        drill_id=drill.id,
        verdict=outcome.verdict,
        resolved=outcome.resolved,
        needs_next_step=False,
        auto_opponent_reply_uci=None,
        auto_opponent_reply_san=None,
        next_step_fen=None,
        next_step_hint_origin_square=None,
        is_exact_best=outcome.is_exact_best,
        repeated_game_blunder=outcome.repeated_game_blunder,
        candidate_uci=outcome.candidate_uci,
        candidate_san=outcome.candidate_san,
        loss_vs_best_wp=outcome.loss_vs_best_wp,
        grading_source=outcome.grading_source,
        feedback_title=feedback_title,
        feedback_body=outcome.feedback_body,
        nudge=outcome.nudge,
        best_move_uci=outcome.best_move_uci,
        best_move_san=outcome.best_move_san,
        played_game_uci=outcome.played_game_uci,
        played_game_san=outcome.played_game_san,
        refutation_move_uci=outcome.refutation_move_uci,
        refutation_move_san=outcome.refutation_move_san,
        best_line_san=outcome.best_line_san,
        visual_shapes=outcome.visual_shapes,
        sparring_start_fen=outcome.sparring_start_fen,
        sparring_start_wp_player=outcome.sparring_start_wp_player,
        schedule=schedule_read,
        game_context=game_ctx,
    )


@router.post("/api/training/drills/{drill_id}/dismiss", response_model=DismissDrillResponse)
def dismiss_drill(
    drill_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> DismissDrillResponse:
    """Suspend a drill so it no longer appears in active due queues (FR-006)."""
    drill = db.scalar(
        select(TrainingDrill).where(
            TrainingDrill.id == drill_id,
            TrainingDrill.user_id == user.id,
        )
    )
    if drill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drill not found.")

    drill.status = "suspended"
    drill.updated_at = utc_now()
    db.commit()
    return DismissDrillResponse(drill_id=drill.id, status="suspended")


# ---------------------------------------------------------------------------
# 3. "Play It Out vs. Engine" Sparring Endpoint
# ---------------------------------------------------------------------------


@router.post("/api/training/sparring/step", response_model=SparringStepResponse)
async def sparring_step(
    request: Request,
    payload: SparringStepRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    evaluator: InteractivePositionEvaluator = Depends(get_interactive_evaluator),
) -> SparringStepResponse | Response:
    """Execute one stateless bounded sparring step against calibrated local Stockfish (FR-008)."""
    enforce_interactive_rate_limit(request, user, settings)
    profile = resolve_coaching_level_profile(db, user.id)

    drill: TrainingDrill | None = None
    if payload.drill_id is not None:
        drill = db.scalar(
            select(TrainingDrill).where(
                TrainingDrill.id == payload.drill_id,
                TrainingDrill.user_id == user.id,
            )
        )
        if drill is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drill not found.")

    try:
        result = await run_sparring_step(
            starting_fen=payload.starting_fen,
            player_color=payload.player_color,
            start_wp_player=payload.start_wp_player,
            moves_uci=payload.moves_uci,
            player_move_uci=payload.player_move_uci,
            difficulty=payload.difficulty,
            active_band=profile.active_band,
            max_player_moves=payload.max_player_moves,
            prior_worst_slip_move=payload.prior_worst_slip_move,
            evaluator=evaluator,
            interactive_depth=settings.stockfish_interactive_depth,
            mode=payload.mode,
            is_disconnected=request.is_disconnected,
        )
    except SparringValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except SparringClientDisconnectedError:
        return Response(status_code=204)
    except InteractiveEngineUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # Persist compact sparring attempt row when completed & linked to a drill
    if drill is not None and result.status in ("converted", "held", "slipped"):
        verdict_map = {
            "converted": "sparring_converted",
            "held": "sparring_held",
            "slipped": "sparring_slipped",
        }
        db.add(
            TrainingAttempt(
                user_id=user.id,
                linked_account_id=drill.linked_account_id,
                drill_id=drill.id,
                mode="sparring",
                primary_theme=drill.primary_theme,
                theme_tags=drill.theme_tags,
                candidate_uci=None,
                verdict=verdict_map[result.status],
                hints_used=0,
                win_prob_loss_vs_best=None,
                sparring_moves_count=result.player_moves_played,
                attempted_at=utc_now(),
            )
        )
        db.commit()

    return result


# ---------------------------------------------------------------------------
# 4. Verified Improvement Loop Endpoint
# ---------------------------------------------------------------------------


@router.get("/api/training/impact", response_model=TrainingImpactResponse)
def get_training_impact(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> TrainingImpactResponse:
    """Return Before vs. After live Chess.com impact across practiced themes (FR-009)."""
    version = training_state_version(db, user.id)
    return get_or_compute_cached(
        ("training_impact", version),
        lambda: compute_training_impact(db, user_id=user.id),
    )
