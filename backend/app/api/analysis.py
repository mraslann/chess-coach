"""REST API endpoints for Stockfish analysis status, settings, preemption & batch triggers."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.analysis.queue import (
    QueueCapExceededError,
    enqueue_batch_analysis,
    enqueue_game_analysis,
    get_analysis_status,
    update_analysis_settings,
)
from app.api import (
    enforce_interactive_rate_limit,
    get_app_settings,
    get_current_user,
    get_db_session,
    get_interactive_evaluator,
)
from app.config import Settings
from app.engine.interactive_evaluator import (
    InteractiveEngineUnavailableError,
    InteractivePositionEvaluator,
    PositionValidationError,
)
from app.engine.tablebase import InvalidTablebaseFenError, lookup_tablebase
from app.models import User
from app.schemas import (
    AnalysisSettingsUpdateRequest,
    AnalysisStatusResponse,
    BatchEnqueueRequest,
    BatchEnqueueResponse,
    EnqueueGameAnalysisRequest,
    EnqueueGameAnalysisResponse,
    EvaluatePositionRequest,
    EvaluatePositionResponse,
    TablebaseLookupResponse,
)

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.get("/status", response_model=AnalysisStatusResponse)
def read_analysis_status(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> AnalysisStatusResponse:
    return get_analysis_status(db, user.id, settings=settings)


@router.patch("/settings", response_model=AnalysisStatusResponse)
def patch_analysis_settings(
    payload: AnalysisSettingsUpdateRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> AnalysisStatusResponse:
    update_analysis_settings(
        db,
        user.id,
        settings=settings,
        background_paused=payload.background_paused,
        default_depth=payload.default_depth,
        default_depth_preset=payload.default_depth_preset,
        coaching_level=payload.coaching_level,
    )
    return get_analysis_status(db, user.id, settings=settings)


@router.post("/games/{game_id}", response_model=EnqueueGameAnalysisResponse)
def trigger_game_analysis(
    game_id: int,
    payload: EnqueueGameAnalysisRequest | None = Body(default=None),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> EnqueueGameAnalysisResponse:
    request_data = payload or EnqueueGameAnalysisRequest()
    try:
        return enqueue_game_analysis(
            db,
            user.id,
            game_id,
            settings=settings,
            target_depth=request_data.target_depth,
            depth_preset=request_data.depth_preset,
            force=request_data.force,
        )
    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Game not found.",
        ) from None
    except QueueCapExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from None


@router.post("/batch", response_model=BatchEnqueueResponse)
def trigger_batch_analysis(
    payload: BatchEnqueueRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> BatchEnqueueResponse:
    return enqueue_batch_analysis(
        db,
        user.id,
        settings=settings,
        scope=payload.scope,
        target_depth=payload.target_depth,
        depth_preset=payload.depth_preset,
    )


@router.post("/evaluate-position", response_model=EvaluatePositionResponse)
async def evaluate_position_endpoint(
    payload: EvaluatePositionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    evaluator: InteractivePositionEvaluator = Depends(get_interactive_evaluator),
) -> EvaluatePositionResponse | Response:
    enforce_interactive_rate_limit(request, user, settings)
    try:
        result = await evaluator.evaluate(
            root_fen=payload.root_fen,
            moves_uci=payload.moves_uci,
            depth=payload.depth,
            multipv=payload.multipv,
            is_disconnected=request.is_disconnected,
        )
    except PositionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    except InteractiveEngineUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from None

    if result is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return result


@router.get("/tablebase", response_model=TablebaseLookupResponse)
async def get_tablebase_lookup(
    fen: str = Query(..., min_length=8, max_length=128),
    _user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> TablebaseLookupResponse:
    """Query 7-piece Syzygy Endgame Tablebase (Lichess public API, LRU cached)."""
    try:
        return await lookup_tablebase(
            fen,
            user_agent=settings.chesscom_user_agent or "ChessCoach/0.1",
        )
    except InvalidTablebaseFenError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
