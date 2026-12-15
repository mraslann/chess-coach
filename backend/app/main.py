"""FastAPI application bootstrap, CORS, lifespan default user seeding & stale sync recovery."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.queue import auto_enqueue_imported_games
from app.api import ensure_default_local_user
from app.api.accounts import router as accounts_router
from app.api.analysis import router as analysis_router
from app.api.coach import router as coach_router
from app.api.games import router as games_router
from app.api.health import router as health_router
from app.api.overview import router as overview_router
from app.api.study import router as study_router
from app.api.training import router as training_router
from app.coaching.providers import CoachLLMProvider
from app.coaching.service import CoachService
from app.config import Settings, get_settings
from app.db import get_session_factory
from app.engine.health import EngineHealthResult, check_stockfish_health
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.ingestion.base import PlatformAdapter
from app.ingestion.chesscom import ChessComAdapter
from app.ingestion.sync_service import SyncManager, reconcile_stale_sync_runs


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    adapter_factory: Callable[[], PlatformAdapter] | None = None,
    sync_manager: SyncManager | None = None,
    engine_health_fn: Callable[[], EngineHealthResult] | None = None,
    interactive_evaluator: InteractivePositionEvaluator | None = None,
    coach_provider_factory: Callable[[Settings], CoachLLMProvider] | None = None,
) -> FastAPI:
    """Create and configure the Chess Coach FastAPI application."""
    resolved_settings = settings or get_settings()
    resolved_session_factory = session_factory or get_session_factory()
    resolved_adapter_factory = adapter_factory or (lambda: ChessComAdapter(resolved_settings))
    resolved_sync_manager = sync_manager or SyncManager(
        session_factory=resolved_session_factory,
        adapter_factory=resolved_adapter_factory,
        on_games_imported=lambda db, uid, gids: auto_enqueue_imported_games(
            db, uid, gids, settings=resolved_settings
        ),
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
            reconcile_stale_sync_runs(db)
        try:
            yield
        finally:
            await application.state.sync_manager.cancel_all()
            application.state.interactive_evaluator.close()

    application = FastAPI(
        title="Chess Coach API",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.state.settings = resolved_settings
    application.state.session_factory = resolved_session_factory
    application.state.adapter_factory = resolved_adapter_factory
    application.state.sync_manager = resolved_sync_manager
    application.state.engine_health_fn = resolved_engine_health_fn
    application.state.interactive_evaluator = resolved_interactive_evaluator
    application.state.coach_service = resolved_coach_service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(accounts_router)
    application.include_router(games_router)
    application.include_router(analysis_router)
    application.include_router(overview_router)
    application.include_router(coach_router)
    application.include_router(study_router)
    application.include_router(training_router)

    return application


app = create_app()
