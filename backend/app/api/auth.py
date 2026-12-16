"""Authentication REST endpoints (GET /api/auth/status, POST /api/auth/login, logout)."""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import (
    ensure_default_local_user,
    get_app_settings,
    get_db_session,
    resolve_authenticated_subject,
)
from app.auth.passwords import verify_password
from app.auth.rate_limit import extract_client_ip
from app.auth.session import clear_session_cookie, create_session_token, set_session_cookie
from app.config import Settings
from app.models import User
from app.schemas import AuthStatusResponse, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _format_wait_message(retry_after_sec: int) -> str:
    if retry_after_sec >= 60:
        mins = max(1, math.ceil(retry_after_sec / 60))
        unit = "minute" if mins == 1 else "minutes"
        return f"Too many sign-in attempts. Try again in {mins} {unit}."
    unit = "second" if retry_after_sec == 1 else "seconds"
    return f"Too many sign-in attempts. Try again in {retry_after_sec} {unit}."


@router.get("/status", response_model=AuthStatusResponse)
def get_auth_status(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AuthStatusResponse:
    """Return non-sensitive auth mode & session validity (called first on frontend boot)."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode == "local":
        return AuthStatusResponse(auth_mode="local", authenticated=True)

    subject = resolve_authenticated_subject(request, settings)
    authenticated = False
    if subject:
        user = db.scalar(select(User.id).where(User.slug == subject))
        authenticated = user is not None

    return AuthStatusResponse(auth_mode="password", authenticated=authenticated)


@router.post("/login", response_model=AuthStatusResponse)
def post_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AuthStatusResponse:
    """Authenticate personal passphrase (synchronous `def` so scrypt runs in AnyIO threadpool)."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode != "password":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "auth_not_enabled",
                "message": "Password sign-in is disabled in local mode.",
            },
            headers={"Cache-Control": "no-store"},
        )

    client_ip = extract_client_ip(request, request.app.state.trusted_proxies)
    limiter = request.app.state.login_rate_limiter

    allowed, retry_after = limiter.check(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "rate_limited",
                "message": _format_wait_message(retry_after),
                "retry_after_sec": retry_after,
            },
            headers={
                "Retry-After": str(retry_after),
                "Cache-Control": "no-store",
            },
        )

    expected_hash = (settings.auth_password_hash or "").strip()
    if not verify_password(payload.password, expected_hash):
        limiter.record_failure(client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "invalid_credentials",
                "message": "Incorrect passphrase. Please try again.",
            },
            headers={"Cache-Control": "no-store"},
        )

    limiter.reset(client_ip)
    user = ensure_default_local_user(db)
    token = create_session_token(
        subject=user.slug,
        secret=(settings.auth_session_secret or "").strip(),
        password_hash=expected_hash,
        ttl_days=settings.auth_session_ttl_days,
    )
    set_session_cookie(response, token, settings)
    return AuthStatusResponse(auth_mode="password", authenticated=True)


@router.post("/logout", response_model=AuthStatusResponse)
def post_logout(
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> AuthStatusResponse:
    """Clear the session cookie idempotently."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode != "password":
        return AuthStatusResponse(auth_mode="local", authenticated=True)

    clear_session_cookie(response, settings)
    return AuthStatusResponse(auth_mode="password", authenticated=False)
