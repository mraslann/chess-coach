"""FastAPI application bootstrap, fail-closed auth, CORS, lifespan seeding & stale recovery."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.queue import auto_enqueue_imported_games
from app.api import ensure_default_local_user, promote_or_create_admin
from app.api.account_settings import router as account_settings_router
from app.api.accounts import router as accounts_router
from app.api.admin import router as admin_router
from app.api.analysis import router as analysis_router
from app.api.auth import router as auth_router
from app.api.coach import router as coach_router
from app.api.games import router as games_router
from app.api.health import HealthProbeCache
from app.api.health import router as health_router
from app.api.overview import router as overview_router
from app.api.study import router as study_router
from app.api.today import router as today_router
from app.api.training import router as training_router
from app.auth import validate_auth_settings
from app.auth.middleware import AuthMiddleware
from app.auth.rate_limit import (
    LoginRateLimiter,
    SlidingWindowRateLimiter,
    parse_trusted_proxies,
)
from app.coaching.providers import CoachLLMProvider
from app.coaching.service import CoachService
from app.config import Settings, get_settings
from app.db import get_session_factory
from app.engine.health import EngineHealthResult, check_stockfish_health
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.ingestion.base import PlatformAdapter
from app.ingestion.chesscom import ChessComAdapter
from app.ingestion.lichess import LichessAdapter
from app.ingestion.sync_service import SyncManager, reconcile_stale_sync_runs
from app.notifications.email import EmailSender, build_email_sender


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    adapter_factory: Callable[[], PlatformAdapter] | None = None,
    lichess_adapter_factory: Callable[[], LichessAdapter] | None = None,
    sync_manager: SyncManager | None = None,
    engine_health_fn: Callable[[], EngineHealthResult] | None = None,
    interactive_evaluator: InteractivePositionEvaluator | None = None,
    coach_provider_factory: Callable[[Settings], CoachLLMProvider] | None = None,
    email_sender: EmailSender | None = None,
) -> FastAPI:
    """Create and configure the Chess Coach FastAPI application."""
    resolved_settings = settings or get_settings()
    # Fail-closed validation runs strictly inside create_app() (never inside Settings init).
    validate_auth_settings(resolved_settings)

    resolved_session_factory = session_factory or get_session_factory()
    resolved_adapter_factory = adapter_factory or (lambda: ChessComAdapter(resolved_settings))
    resolved_lichess_adapter_factory = lichess_adapter_factory or (
        lambda: LichessAdapter(resolved_settings)
    )
    resolved_sync_manager = sync_manager or SyncManager(
        session_factory=resolved_session_factory,
        adapter_factory=resolved_adapter_factory,
        lichess_adapter_factory=resolved_lichess_adapter_factory,
        on_games_imported=lambda db, uid, gids: auto_enqueue_imported_games(
            db, uid, gids, settings=resolved_settings
        ),
        settings=resolved_settings,
    )
    resolved_engine_health_fn = engine_health_fn or (
        lambda: check_stockfish_health(resolved_settings.stockfish_path)
    )
    resolved_interactive_evaluator = interactive_evaluator or InteractivePositionEvaluator(
        settings=resolved_settings
    )
    resolved_coach_service = CoachService(
        session_factory=resolved_session_factory,
        settings=resolved_settings,
        interactive_evaluator=resolved_interactive_evaluator,
        provider_factory=coach_provider_factory,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        with application.state.session_factory() as db:
            ensure_default_local_user(db)
            if (
                resolved_settings.auth_mode == "multiuser"
                and (resolved_settings.admin_email or "").strip()
                and (resolved_settings.admin_password_hash or "").strip()
            ):
                promote_or_create_admin(
                    db,
                    email=resolved_settings.admin_email or "",
                    password_hash=(resolved_settings.admin_password_hash or "").strip(),
                )
            reconcile_stale_sync_runs(db)
        try:
            yield
        finally:
            await application.state.sync_manager.cancel_all()
            application.state.interactive_evaluator.close()

    docs_enabled = resolved_settings.api_docs_enabled()
    application = FastAPI(
        title="Chess Study Room API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    application.state.settings = resolved_settings
    application.state.session_factory = resolved_session_factory
    application.state.adapter_factory = resolved_adapter_factory
    application.state.lichess_adapter_factory = resolved_lichess_adapter_factory
    application.state.sync_manager = resolved_sync_manager
    application.state.engine_health_fn = resolved_engine_health_fn
    application.state.engine_health_cache = HealthProbeCache(resolved_engine_health_fn)
    application.state.interactive_evaluator = resolved_interactive_evaluator
    application.state.coach_service = resolved_coach_service
    application.state.trusted_proxies = parse_trusted_proxies(
        resolved_settings.auth_trusted_proxies
    )
    application.state.login_rate_limiter = LoginRateLimiter(
        max_attempts=resolved_settings.auth_rate_limit_max_attempts,
        window_sec=resolved_settings.auth_rate_limit_window_sec,
    )
    application.state.invite_rate_limiter = SlidingWindowRateLimiter(
        max_requests=5,
        window_sec=3600,
    )
    application.state.reset_rate_limiter = SlidingWindowRateLimiter(
        max_requests=5,
        window_sec=3600,
    )
    application.state.interactive_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.interactive_rate_limit_per_min,
        window_sec=60,
    )
    application.state.digest_test_rate_limiter = SlidingWindowRateLimiter(
        max_requests=3,
        window_sec=3600,
    )
    application.state.email_sender = email_sender or build_email_sender(resolved_settings)

    # Starlette wraps middleware LIFO: register GZip -> Auth -> CORS so CORS is outermost,
    # Auth runs before route handlers, and large JSON responses compress automatically.
    application.add_middleware(GZipMiddleware, minimum_size=1024)
    application.add_middleware(AuthMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(account_settings_router)
    application.include_router(admin_router)
    application.include_router(accounts_router)
    application.include_router(games_router)
    application.include_router(analysis_router)
    application.include_router(overview_router)
    application.include_router(coach_router)
    application.include_router(study_router)
    application.include_router(today_router)
    application.include_router(training_router)

    return application


app = create_app()
