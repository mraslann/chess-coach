"""System health verification endpoint (GET / HEAD /api/health) with TTL engine probe cache."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import get_app_settings, get_db_session, resolve_authenticated_user
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.schemas import (
    ChessComUserAgentHealth,
    DatabaseHealth,
    EngineHealth,
    HealthResponse,
    MinimalHealthResponse,
)

router = APIRouter(prefix="/api", tags=["health"])

ENGINE_HEALTH_OK_TTL_SEC = 30.0
ENGINE_HEALTH_ERROR_TTL_SEC = 5.0


class HealthProbeCache:
    """App-scoped lock-protected TTL cache preventing unauthenticated Stockfish fork-bombing."""

    def __init__(
        self,
        probe_fn: Callable[[], EngineHealthResult],
        *,
        ok_ttl_sec: float = ENGINE_HEALTH_OK_TTL_SEC,
        error_ttl_sec: float = ENGINE_HEALTH_ERROR_TTL_SEC,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._probe_fn = probe_fn
        self._ok_ttl_sec = ok_ttl_sec
        self._error_ttl_sec = error_ttl_sec
        self._clock = clock
        self._lock = threading.Lock()
        self._cached: EngineHealthResult | None = None
        self._expires_at: float = 0.0

    def get_or_probe(self) -> EngineHealthResult:
        with self._lock:
            now = self._clock()
            if self._cached is not None and now < self._expires_at:
                return self._cached
            result = self._probe_fn()
            ttl = self._ok_ttl_sec if result.ok else self._error_ttl_sec
            self._cached = result
            self._expires_at = self._clock() + ttl
            return result


@router.api_route(
    "/health",
    methods=["GET", "HEAD"],
    response_model=HealthResponse | MinimalHealthResponse,
)
def get_health(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> HealthResponse | MinimalHealthResponse:
    """Verify DB connectivity & Stockfish readiness; redact diagnostics when unauthenticated."""
    try:
        db.execute(text("SELECT 1"))
        db_health = DatabaseHealth(ok=True)
    except Exception as exc:
        db_health = DatabaseHealth(ok=False, error=str(exc))

    health_cache: HealthProbeCache | None = getattr(request.app.state, "engine_health_cache", None)
    if health_cache is not None:
        engine_result = health_cache.get_or_probe()
    else:
        engine_result = request.app.state.engine_health_fn()

    engine_health = EngineHealth(
        ok=engine_result.ok,
        name=engine_result.name,
        path=engine_result.path,
        error=engine_result.error,
    )

    infra_ok = db_health.ok and engine_health.ok
    if not infra_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    show_details = settings.auth_mode == "local" or (
        resolve_authenticated_user(request, db, settings) is not None
    )
    if not show_details:
        response.headers["Cache-Control"] = "no-store"
        return MinimalHealthResponse(status="ok" if infra_ok else "degraded")

    ua_health = ChessComUserAgentHealth(
        configured=settings.is_user_agent_configured(),
        warning=settings.user_agent_warning(),
    )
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
