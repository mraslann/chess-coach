"""REST API endpoints for the Guided Daily Plan (`Today`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.today_plan import build_today_plan, mark_today_step_completed
from app.api import get_current_user, get_db_session
from app.models import User
from app.schemas import TodayCompleteStepRequest, TodayPlanResponse

router = APIRouter(prefix="/api/today", tags=["today"])


@router.get("/plan", response_model=TodayPlanResponse)
def read_today_plan(
    tz: str | None = Query(default=None, max_length=64),
    tz_offset_minutes: int | None = Query(default=None, ge=-840, le=840),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> TodayPlanResponse:
    """Return the user's personalized 3-step guided daily plan."""
    return build_today_plan(
        db,
        user_id=user.id,
        tz=tz,
        tz_offset_minutes=tz_offset_minutes,
    )


@router.post("/complete-step", response_model=TodayPlanResponse)
def complete_today_step(
    payload: TodayCompleteStepRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> TodayPlanResponse:
    """Mark a review_game or study_guide Today step complete for the user's local day."""
    return mark_today_step_completed(
        db,
        user_id=user.id,
        step_key=payload.step_key,
        target_ref=payload.target_ref,
        tz=payload.tz,
        tz_offset_minutes=payload.tz_offset_minutes,
    )
