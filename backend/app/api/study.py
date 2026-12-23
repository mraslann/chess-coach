"""REST API endpoints for Rating-Adaptive Study Hub & Interactive Study Guides (Spec 007)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.analytics.cache import archive_state_version, get_or_compute_cached
from app.api import get_current_user, get_db_session
from app.coaching.rating_profile import resolve_coaching_level_profile
from app.coaching.study_service import (
    get_opening_study_guide,
    get_phase_study_guide,
    get_study_hub,
)
from app.models import User
from app.schemas import (
    CoachingLevelProfileRead,
    OpeningStudyGuideRead,
    PhaseStudyGuideRead,
    StudyHubResponse,
)

router = APIRouter(prefix="/api/study", tags=["study"])


@router.get("/profile", response_model=CoachingLevelProfileRead)
def read_study_profile(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> CoachingLevelProfileRead:
    """Return deterministic auto-calibrated rating band & persisted coaching_level preference."""
    return resolve_coaching_level_profile(db, user.id).to_schema()


@router.get("/guides", response_model=StudyHubResponse)
def read_study_hub(
    category: Literal[
        "all", "openings", "tactics_checkmates", "middlegame", "endgame"
    ] = Query(default="all"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> StudyHubResponse:
    """Return personalized Study Hub across Openings, Tactics, Middlegame & Endgames."""
    version = archive_state_version(db, user.id)
    return get_or_compute_cached(
        ("study_hub", version, category),
        lambda: get_study_hub(db, user_id=user.id, category=category),
    )


@router.get("/guides/{slug}", response_model=PhaseStudyGuideRead)
def read_phase_study_guide(
    slug: str = Path(..., pattern=r"^[a-z0-9-]{3,64}$"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> PhaseStudyGuideRead:
    """Return one of the 18 curated Tactics/Mates, Middlegame, or Endgame interactive guides."""
    guide = get_phase_study_guide(db, user_id=user.id, slug=slug)
    if guide is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Study guide not found.",
        )
    return guide


@router.get("/openings/{family_key}", response_model=OpeningStudyGuideRead)
def read_opening_study_guide(
    family_key: str = Path(..., pattern=r"^[a-z0-9-]{1,96}$"),
    color: Literal["white", "black"] | None = Query(default=None),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> OpeningStudyGuideRead:
    """Return curated multi-response Opening Study Guide or graceful fallback for any opening."""
    return get_opening_study_guide(
        db,
        user_id=user.id,
        family_key=family_key,
        preferred_color=color,
    )
