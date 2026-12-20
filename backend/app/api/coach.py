"""Spec 005 Provider-Agnostic AI Coach REST API endpoints (/api/coach/*)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api import get_app_settings, get_current_user, get_db_session
from app.coaching.providers.base import CoachProviderError
from app.coaching.service import (
    CoachConflictError,
    CoachNotFoundError,
    CoachService,
    CoachValidationError,
)
from app.config import DEFAULT_GEMINI_MODEL, DEFAULT_OPENAI_COMPATIBLE_MODEL, Settings
from app.models import User, UserLLMCredential
from app.schemas import (
    AskCoachResponse,
    AskGameCoachRequest,
    AskOverviewCoachRequest,
    AskStudyCoachRequest,
    CoachingThreadListResponse,
    CoachingThreadRead,
    CoachStatusResponse,
    ColorFilter,
    CreateGameThreadRequest,
    GameCoachingReviewRead,
    GameCoachingReviewStateResponse,
    GenerateGameReviewRequest,
    GenerateOverviewBriefRequest,
    OverviewCoachBriefRead,
    OverviewCoachBriefStateResponse,
    RatedScope,
    StudyGuideTypeLiteral,
    TimeClassFilter,
    WindowType,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/coach", tags=["coach"])


def get_coach_service(request: Request) -> CoachService:
    return request.app.state.coach_service


def _raise_http_for_coach_error(exc: Exception) -> None:
    if isinstance(exc, CoachProviderError):
        raise HTTPException(
            status_code=exc.http_status,
            detail={
                "code": exc.code,
                "message": exc.user_message,
                "retryable": exc.retryable,
            },
        ) from exc
    if isinstance(exc, CoachValidationError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "validation_error", "message": str(exc), "retryable": False},
        ) from exc
    if isinstance(exc, CoachNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": str(exc), "retryable": False},
        ) from exc
    if isinstance(exc, CoachConflictError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": str(exc), "retryable": False},
        ) from exc
    logger.exception("Unhandled coach endpoint error")
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail={
            "code": "internal_error",
            "message": "Something went wrong while running the coach.",
            "retryable": True,
        },
    ) from exc


@router.get("/status", response_model=CoachStatusResponse)
def get_coach_status(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> CoachStatusResponse:
    """Safe non-secret coaching availability metadata (honoring per-user BYOK if configured)."""
    if settings.is_byok_enabled():
        cred = db.get(UserLLMCredential, user.id)
        if cred is not None:
            provider = "gemini" if cred.provider == "gemini" else "openai_compatible"
            default_model = (
                DEFAULT_GEMINI_MODEL if provider == "gemini" else DEFAULT_OPENAI_COMPATIBLE_MODEL
            )
            return CoachStatusResponse(
                configured=True,
                provider_label=provider,
                model_name=cred.model or default_model,
                setup_hint=None,
            )
    info = settings.coach_status_info()
    return CoachStatusResponse.model_validate(info)


@router.get("/games/{game_id}/review", response_model=GameCoachingReviewStateResponse)
def get_game_review(
    game_id: int,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> GameCoachingReviewStateResponse:
    try:
        return service.get_game_review_state(db, user_id=user.id, game_id=game_id)
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.post("/games/{game_id}/review", response_model=GameCoachingReviewRead)
async def generate_game_review(
    game_id: int,
    payload: GenerateGameReviewRequest | None = Body(default=None),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> GameCoachingReviewRead:
    req = payload or GenerateGameReviewRequest()
    try:
        return await service.generate_game_review(
            user_id=user.id,
            game_id=game_id,
            force_refresh=req.force_refresh,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.get("/games/{game_id}/threads", response_model=CoachingThreadListResponse)
def list_game_threads(
    game_id: int,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> CoachingThreadListResponse:
    try:
        threads = service.list_game_threads(db, user_id=user.id, game_id=game_id)
        return CoachingThreadListResponse(threads=threads)
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.post(
    "/games/{game_id}/threads",
    response_model=CoachingThreadRead,
    status_code=status.HTTP_201_CREATED,
)
def create_game_thread(
    game_id: int,
    payload: CreateGameThreadRequest | None = Body(default=None),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> CoachingThreadRead:
    req = payload or CreateGameThreadRequest()
    try:
        return service.create_game_thread(
            db,
            user_id=user.id,
            game_id=game_id,
            title=req.title,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.post("/games/{game_id}/ask", response_model=AskCoachResponse)
async def ask_game_coach(
    game_id: int,
    payload: AskGameCoachRequest,
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> AskCoachResponse:
    try:
        return await service.ask_game_coach(
            user_id=user.id,
            game_id=game_id,
            question=payload.question,
            anchor_ply=payload.anchor_ply,
            variation_moves_uci=payload.variation_moves_uci,
            thread_id=payload.thread_id,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.get("/overview/brief", response_model=OverviewCoachBriefStateResponse)
def get_overview_brief(
    time_class: TimeClassFilter = Query(default="all"),
    color: ColorFilter = Query(default="both"),
    rated: RatedScope = Query(default="rated_only"),
    window: WindowType = Query(default="last_30_games"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> OverviewCoachBriefStateResponse:
    try:
        return service.get_overview_brief_state(
            db,
            user_id=user.id,
            time_class=time_class,
            color=color,
            rated=rated,
            window=window,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.post("/overview/brief", response_model=OverviewCoachBriefRead)
async def generate_overview_brief(
    payload: GenerateOverviewBriefRequest | None = Body(default=None),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> OverviewCoachBriefRead:
    req = payload or GenerateOverviewBriefRequest()
    try:
        return await service.generate_overview_brief(
            user_id=user.id,
            time_class=req.time_class,
            color=req.color,
            rated=req.rated,
            window=req.window,
            force_refresh=req.force_refresh,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.post("/overview/ask", response_model=AskCoachResponse)
async def ask_overview_coach(
    payload: AskOverviewCoachRequest,
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> AskCoachResponse:
    try:
        return await service.ask_overview_coach(
            user_id=user.id,
            time_class=payload.time_class,
            color=payload.color,
            rated=payload.rated,
            window=payload.window,
            question=payload.question,
            thread_id=payload.thread_id,
            page_context=payload.page_context,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.get("/study/threads", response_model=CoachingThreadListResponse)
def list_study_threads(
    guide_type: StudyGuideTypeLiteral = Query(...),
    guide_slug: str = Query(..., pattern=r"^[a-z0-9-]{1,96}$"),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> CoachingThreadListResponse:
    try:
        threads = service.list_study_threads(
            db,
            user_id=user.id,
            guide_type=guide_type,
            guide_slug=guide_slug,
        )
        return CoachingThreadListResponse(threads=threads)
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise


@router.post("/study/ask", response_model=AskCoachResponse)
async def ask_study_coach(
    payload: AskStudyCoachRequest,
    user: User = Depends(get_current_user),
    service: CoachService = Depends(get_coach_service),
) -> AskCoachResponse:
    try:
        return await service.ask_study_coach(
            user_id=user.id,
            guide_type=payload.guide_type,
            guide_slug=payload.guide_slug,
            guide_title=payload.guide_title,
            scenario_label=payload.scenario_label,
            root_fen=payload.root_fen,
            moves_uci=payload.moves_uci,
            question=payload.question,
            thread_id=payload.thread_id,
        )
    except Exception as exc:
        _raise_http_for_coach_error(exc)
        raise
