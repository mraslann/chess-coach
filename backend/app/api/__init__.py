"""Shared API dependencies & unified current-user resolution for Chess Coach endpoints."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.session import verify_session_token
from app.config import Settings
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.ingestion.base import PlatformAdapter
from app.ingestion.sync_service import SyncManager
from app.models import DEFAULT_LOCAL_USER_NAME, DEFAULT_LOCAL_USER_SLUG, User


def ensure_default_local_user(db: Session) -> User:
    """Fetch or auto-provision the single default local User profile."""
    user = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if user is not None:
        return user
    user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_db_session_factory(request: Request) -> sessionmaker[Session]:
    return request.app.state.session_factory


def get_db_session(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_sync_manager(request: Request) -> SyncManager:
    return request.app.state.sync_manager


def get_platform_adapter(request: Request) -> PlatformAdapter:
    return request.app.state.adapter_factory()


def get_interactive_evaluator(request: Request) -> InteractivePositionEvaluator:
    return request.app.state.interactive_evaluator


def resolve_authenticated_subject(request: Request, settings: Settings) -> str | None:
    """Return verified user slug from request state or signed session cookie, else None."""
    if settings.auth_mode != "password":
        return DEFAULT_LOCAL_USER_SLUG

    state_slug = getattr(request.state, "auth_user_slug", None)
    if isinstance(state_slug, str) and state_slug:
        return state_slug

    cookie_token = request.cookies.get(settings.auth_cookie_name)
    if not cookie_token or not settings.auth_session_secret or not settings.auth_password_hash:
        return None
    payload = verify_session_token(
        cookie_token,
        secret=settings.auth_session_secret.strip(),
        password_hash=settings.auth_password_hash.strip(),
    )
    if payload is None:
        return None
    return payload.subject


def get_current_user(
    request: Request,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Unified user-resolution boundary for all protected routes (local or password mode)."""
    if settings.auth_mode == "local":
        return ensure_default_local_user(db)

    subject = resolve_authenticated_subject(request, settings)
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "auth_required",
                "message": "Sign in to access ChessCoach.",
            },
            headers={"Cache-Control": "no-store"},
        )

    user = db.scalar(select(User).where(User.slug == subject))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "auth_required",
                "message": "Sign in to access ChessCoach.",
            },
            headers={"Cache-Control": "no-store"},
        )
    return user


# Backward-compatible alias retained for internal tests and callers.
get_local_user = get_current_user
