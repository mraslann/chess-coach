"""System health verification endpoint (GET /api/health)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import get_app_settings, get_db_session
from app.config import Settings
from app.schemas import (
    ChessComUserAgentHealth,
    DatabaseHealth,
    EngineHealth,
    HealthResponse,
)

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> HealthResponse:
    """Verify DB connectivity, Stockfish UCI readiness, User-Agent warning, and AI flag."""
    try:
        db.execute(text("SELECT 1"))
        db_health = DatabaseHealth(ok=True)
    except Exception as exc:
        db_health = DatabaseHealth(ok=False, error=str(exc))

    engine_result = request.app.state.engine_health_fn()
    engine_health = EngineHealth(
        ok=engine_result.ok,
        name=engine_result.name,
        path=engine_result.path,
        error=engine_result.error,
    )

    ua_health = ChessComUserAgentHealth(
        configured=settings.is_user_agent_configured(),
        warning=settings.user_agent_warning(),
    )

    infra_ok = db_health.ok and engine_health.ok
    if not infra_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    coach_status = settings.coach_status_info()

    return HealthResponse(
        status="ok" if infra_ok else "degraded",
        database=db_health,
        engine=engine_health,
        chesscom_user_agent=ua_health,
        ai_configured=bool(coach_status["configured"]),
        ai_provider=str(coach_status["provider_label"]),
        ai_model=coach_status["model_name"]
        if isinstance(coach_status["model_name"], str)
        else None,
    )
