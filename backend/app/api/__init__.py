"""Shared API dependencies & unified current-user resolution for Chess Coach endpoints."""

from __future__ import annotations

import secrets
from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.session import (
    MultiUserSessionPayload,
    verify_multiuser_session_token,
    verify_session_token,
)
from app.config import Settings
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.ingestion.base import PlatformAdapter
from app.ingestion.lichess import LichessAdapter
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


def promote_or_create_admin(
    db: Session,
    *,
    email: str,
    password_hash: str,
    display_name: str | None = None,
) -> User:
    """Promote existing local owner (preserving all games) or create an admin User."""
    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("Admin email must be a valid email address.")

    existing_by_email = db.scalar(select(User).where(User.email == normalized_email))
    if existing_by_email is not None:
        existing_by_email.password_hash = password_hash
        existing_by_email.role = "admin"
        existing_by_email.is_active = True
        if display_name and display_name.strip():
            existing_by_email.display_name = display_name.strip()[:120]
        db.commit()
        db.refresh(existing_by_email)
        return existing_by_email

    local_owner = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if local_owner is not None and not local_owner.email:
        local_owner.email = normalized_email
        local_owner.password_hash = password_hash
        local_owner.role = "admin"
        local_owner.is_active = True
        if display_name and display_name.strip():
            local_owner.display_name = display_name.strip()[:120]
        db.commit()
        db.refresh(local_owner)
        return local_owner

    admin = User(
        slug=f"admin-{secrets.token_hex(4)}",
        display_name=(display_name or "Admin").strip()[:120] or "Admin",
        email=normalized_email,
        password_hash=password_hash,
        role="admin",
        is_active=True,
        session_version=1,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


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


def get_lichess_adapter(request: Request) -> LichessAdapter:
    return request.app.state.lichess_adapter_factory()


def get_interactive_evaluator(request: Request) -> InteractivePositionEvaluator:
    return request.app.state.interactive_evaluator


def resolve_authenticated_subject(request: Request, settings: Settings) -> str | None:
    """Return verified user slug from request state or signed session cookie, else None."""
    if settings.auth_mode == "local":
        return DEFAULT_LOCAL_USER_SLUG
    if settings.auth_mode != "password":
        return None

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


def resolve_authenticated_multiuser_session(
    request: Request, settings: Settings
) -> MultiUserSessionPayload | None:
    """Return verified v2 multiuser session payload from request state or signed cookie."""
    if settings.auth_mode != "multiuser":
        return None
    state_uid = getattr(request.state, "auth_user_id", None)
    state_sv = getattr(request.state, "auth_session_version", None)
    if (
        isinstance(state_uid, int)
        and state_uid >= 1
        and isinstance(state_sv, int)
        and state_sv >= 1
    ):
        return MultiUserSessionPayload(
            version=2,
            user_id=state_uid,
            session_version=state_sv,
            issued_at=0,
            expires_at=0,
        )
    cookie_token = request.cookies.get(settings.auth_cookie_name)
    if not cookie_token or not settings.auth_session_secret:
        return None
    return verify_multiuser_session_token(
        cookie_token,
        secret=settings.auth_session_secret.strip(),
    )


def resolve_authenticated_user(
    request: Request,
    db: Session,
    settings: Settings,
) -> User | None:
    """Resolve authenticated active User (verifying live session_version in multiuser mode)."""
    if settings.auth_mode == "local":
        return ensure_default_local_user(db)

    if settings.auth_mode == "password":
        subject = resolve_authenticated_subject(request, settings)
        if not subject:
            return None
        return db.scalar(select(User).where(User.slug == subject))

    payload = resolve_authenticated_multiuser_session(request, settings)
    if payload is None:
        return None
    user = db.scalar(select(User).where(User.id == payload.user_id))
    if user is None or not user.is_active or user.session_version != payload.session_version:
        return None
    return user


def get_current_user(
    request: Request,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Unified user-resolution boundary for all protected routes (local/password/multiuser)."""
    user = resolve_authenticated_user(request, db, settings)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "auth_required",
                "message": "Sign in to access Chess Study Room.",
            },
            headers={"Cache-Control": "no-store"},
        )
    return user


def require_admin(
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Require an active admin user (permits local/password owner in single-user modes)."""
    if settings.auth_mode in ("local", "password") or user.role == "admin":
        return user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "admin_required",
            "message": "Administrator access is required.",
        },
        headers={"Cache-Control": "no-store"},
    )


def enforce_interactive_rate_limit(request: Request, user: User, settings: Settings) -> None:
    """Enforce per-member sliding-window rate limit on interactive Stockfish endpoints."""
    if settings.auth_mode != "multiuser" or user.role == "admin":
        return
    limiter = getattr(request.app.state, "interactive_rate_limiter", None)
    if limiter is None:
        return
    allowed, retry_after = limiter.consume(f"interactive:u:{user.id}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "interactive_rate_limited",
                "message": (
                    f"Too many live engine requests. Wait {retry_after}s and try again."
                ),
                "retry_after_sec": retry_after,
            },
            headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
        )


# Backward-compatible alias retained for internal tests and callers.
get_local_user = get_current_user
