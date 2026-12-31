"""REST API endpoint for Player Overview & Overall vs. Recent Trends (Spec 003)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.analytics.cache import (
    archive_state_version,
    get_or_compute_cached,
    training_state_version,
)
from app.analytics.coach_navigator import build_coach_next_steps
from app.analytics.habits_service import get_player_habits
from app.analytics.overview_service import get_player_overview
from app.analytics.repertoire_tree import (
    InvalidRepertoirePathError,
    build_repertoire_drill,
    get_repertoire_tree,
    record_repertoire_drill_completion,
)
from app.analytics.weekly_digest import build_weekly_digest
from app.api import get_current_user, get_db_session
from app.models import User, utc_now
from app.schemas import (
    CoachNextStepsResponse,
    ColorFilter,
    OverviewHabitsResponse,
    OverviewResponse,
    PlatformFilter,
    RatedScope,
    RepertoireDrillCompleteRequest,
    RepertoireDrillCompleteResponse,
    RepertoireDrillModeLiteral,
    RepertoireDrillResponse,
    RepertoireRecencyFilter,
    RepertoireTreeResponse,
    SpecificTimeClass,
    TimeClassFilter,
    WeeklyDigestResponse,
    WindowType,
)
from app.training.daily_goal import resolve_local_day_bounds

router = APIRouter(prefix="/api/overview", tags=["overview"])


@router.get("", response_model=OverviewResponse)
def read_player_overview(
    time_class: TimeClassFilter = Query(default="all"),
    color: ColorFilter = Query(default="both"),
    rated: RatedScope = Query(default="rated_only"),
    window: WindowType = Query(default="last_30_games"),
    rating_time_class: SpecificTimeClass | None = Query(default=None),
    platform: PlatformFilter = Query(default="all"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> OverviewResponse:
    version = archive_state_version(db, user.id)
    cache_key = (
        "overview",
        version,
        time_class,
        color,
        rated,
        window,
        rating_time_class,
        platform,
    )
    return get_or_compute_cached(
        cache_key,
        lambda: get_player_overview(
            db,
            user_id=user.id,
            time_class=time_class,
            color=color,
            rated=rated,
            window=window,
            rating_time_class=rating_time_class,
            platform=platform,
        ),
    )


@router.get("/habits", response_model=OverviewHabitsResponse)
def read_player_habits(
    time_class: TimeClassFilter = Query(default="all"),
    color: ColorFilter = Query(default="both"),
    rated: RatedScope = Query(default="rated_only"),
    window: WindowType = Query(default="last_30_games"),
    platform: PlatformFilter = Query(default="all"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> OverviewHabitsResponse:
    version = archive_state_version(db, user.id)
    cache_key = (
        "habits",
        version,
        time_class,
        color,
        rated,
        window,
        platform,
    )
    return get_or_compute_cached(
        cache_key,
        lambda: get_player_habits(
            db,
            user_id=user.id,
            time_class=time_class,
            color=color,
            rated=rated,
            window=window,
            platform=platform,
        ),
    )


@router.get("/repertoire-tree", response_model=RepertoireTreeResponse)
def read_repertoire_tree(
    color: Literal["white", "black"] = Query(default="white"),
    moves_uci: str | None = Query(default=None, max_length=256),
    platform: PlatformFilter = Query(default="all"),
    time_class: TimeClassFilter = Query(default="all"),
    rated: RatedScope = Query(default="rated_only"),
    recency: RepertoireRecencyFilter = Query(default="all"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> RepertoireTreeResponse:
    parsed_moves = [m.strip() for m in (moves_uci or "").split(",") if m.strip()]
    try:
        return get_repertoire_tree(
            db,
            user_id=user.id,
            color=color,
            moves_uci=parsed_moves,
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency=recency,
        )
    except InvalidRepertoirePathError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get("/repertoire-drill", response_model=RepertoireDrillResponse)
def read_repertoire_drill(
    color: Literal["white", "black"] = Query(default="white"),
    moves_uci: str = Query(default="", max_length=320),
    mode: RepertoireDrillModeLiteral = Query(default="line"),
    max_lines: int = Query(default=6, ge=1, le=12),
    platform: PlatformFilter = Query(default="all"),
    time_class: TimeClassFilter = Query(default="all"),
    rated: RatedScope = Query(default="rated_only"),
    recency: RepertoireRecencyFilter = Query(default="all"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> RepertoireDrillResponse:
    parsed_moves = [tok.strip() for tok in moves_uci.split(",") if tok.strip()]
    try:
        return build_repertoire_drill(
            db,
            user_id=user.id,
            color=color,
            moves_uci=parsed_moves,
            mode=mode,
            max_lines=max_lines,
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency=recency,
        )
    except InvalidRepertoirePathError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/repertoire-drill/complete", response_model=RepertoireDrillCompleteResponse)
def complete_repertoire_drill(
    payload: RepertoireDrillCompleteRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> RepertoireDrillCompleteResponse:
    """Persist spaced-repetition progress when a Repertoire Trainer line or leak finishes."""
    return record_repertoire_drill_completion(
        db,
        user_id=user.id,
        color=payload.color,
        mode=payload.mode,
        line_key=payload.line_key,
        opening_name=payload.opening_name,
        clean=payload.clean,
    )


@router.get("/next-steps", response_model=CoachNextStepsResponse)
def read_coach_next_steps(
    time_class: TimeClassFilter = Query(default="all"),
    color: ColorFilter = Query(default="both"),
    rated: RatedScope = Query(default="rated_only"),
    window: WindowType = Query(default="last_30_games"),
    platform: PlatformFilter = Query(default="all"),
    tz: str | None = Query(default=None, max_length=64),
    tz_offset_minutes: int | None = Query(default=None, ge=-840, le=840),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> CoachNextStepsResponse:
    version = training_state_version(db, user.id)
    _day_start, _day_end, local_date = resolve_local_day_bounds(
        utc_now(),
        tz=tz,
        tz_offset_minutes=tz_offset_minutes,
    )
    cache_key = (
        "next_steps",
        version,
        platform,
        time_class,
        color,
        rated,
        window,
        local_date,
        tz or "",
        tz_offset_minutes,
    )
    return get_or_compute_cached(
        cache_key,
        lambda: build_coach_next_steps(
            db,
            user_id=user.id,
            platform=platform,
            time_class=time_class,
            color=color,
            rated=rated,
            window=window,
            tz=tz,
            tz_offset_minutes=tz_offset_minutes,
        ),
    )


@router.get("/weekly-digest", response_model=WeeklyDigestResponse)
def read_weekly_digest(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> WeeklyDigestResponse:
    return build_weekly_digest(db, user_id=user.id)
