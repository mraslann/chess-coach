"""REST API endpoint for Player Overview & Overall vs. Recent Trends (Spec 003)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.overview_service import get_player_overview
from app.api import get_db_session, get_local_user
from app.models import User
from app.schemas import (
    ColorFilter,
    OverviewResponse,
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
    db: Session = Depends(get_db_session),
    user: User = Depends(get_local_user),
) -> OverviewResponse:
    return get_player_overview(
        db,
        user_id=user.id,
        time_class=time_class,
        color=color,
        rated=rated,
        window=window,
        rating_time_class=rating_time_class,
    )
