"""REST API endpoint for Player Overview & Overall vs. Recent Trends (Spec 003)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.habits_service import get_player_habits
from app.analytics.overview_service import get_player_overview
from app.api import get_current_user, get_db_session
from app.models import User
from app.schemas import (
    ColorFilter,
    OverviewHabitsResponse,
    OverviewResponse,
    PlatformFilter,
    RatedScope,
    SpecificTimeClass,
    TimeClassFilter,
    WindowType,
)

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
    return get_player_overview(
        db,
        user_id=user.id,
        time_class=time_class,
        color=color,
        rated=rated,
        window=window,
        rating_time_class=rating_time_class,
        platform=platform,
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
    return get_player_habits(
        db,
        user_id=user.id,
        time_class=time_class,
        color=color,
        rated=rated,
        window=window,
        platform=platform,
    )
