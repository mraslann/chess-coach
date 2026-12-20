"""Authentication, invite onboarding & self-service password reset REST endpoints."""

from __future__ import annotations

import logging
import math
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.partitioning import ensure_utc
from app.api import (
    ensure_default_local_user,
    get_app_settings,
    get_db_session,
    get_platform_adapter,
    resolve_authenticated_user,
)
from app.auth.passwords import hash_password, verify_password
from app.auth.rate_limit import extract_client_ip
from app.auth.session import (
    clear_session_cookie,
    create_multiuser_session_token,
    create_session_token,
    set_session_cookie,
)
from app.auth.tokens import (
    DUMMY_SCRYPT_HASH,
    MAX_MULTIUSER_PASSWORD_LENGTH,
    MIN_MULTIUSER_PASSWORD_LENGTH,
    generate_single_use_token,
    hash_token,
    normalize_email,
)
from app.config import Settings
from app.ingestion.base import PlatformAdapter
from app.ingestion.chesscom import ChessComError, normalize_chesscom_username
from app.models import AuthToken, InviteRequest, LinkedAccount, User, utc_now
from app.notifications.email import send_invite_request_alert, send_password_reset_email
from app.schemas import (
    AcceptInviteRequest,
    AcceptInviteResponse,
    AuthStatusResponse,
    AuthUserRead,
    ForgotPasswordRequest,
    GenericMessageResponse,
    InvitePreviewResponse,
    InviteRequestCreate,
    LoginRequest,
    ResetPasswordRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


def _format_wait_message(retry_after_sec: int, *, action: str = "sign-in attempts") -> str:
    if retry_after_sec >= 60:
        mins = max(1, math.ceil(retry_after_sec / 60))
        unit = "minute" if mins == 1 else "minutes"
        return f"Too many {action}. Try again in {mins} {unit}."
    unit = "second" if retry_after_sec == 1 else "seconds"
    return f"Too many {action}. Try again in {retry_after_sec} {unit}."


def _to_auth_user_read(user: User) -> AuthUserRead:
    role = "admin" if user.role == "admin" else "member"
    return AuthUserRead(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=role,
    )


def _require_multiuser_mode(settings: Settings) -> None:
    if settings.auth_mode != "multiuser":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "multiuser_not_enabled",
                "message": "This endpoint is only enabled in multi-user mode.",
            },
            headers={"Cache-Control": "no-store"},
        )


@router.get("/status", response_model=AuthStatusResponse, response_model_exclude_none=True)
def get_auth_status(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AuthStatusResponse:
    """Return non-sensitive auth mode, session validity & active user summary."""
    response.headers["Cache-Control"] = "no-store"

    if settings.auth_mode == "local":
        return AuthStatusResponse(auth_mode="local", authenticated=True)

    user = resolve_authenticated_user(request, db, settings)
    if settings.auth_mode == "password":
        return AuthStatusResponse(
            auth_mode="password",
            authenticated=user is not None,
        )

    return AuthStatusResponse(
        auth_mode="multiuser",
        authenticated=user is not None,
        user=_to_auth_user_read(user) if user is not None else None,
        byok_enabled=settings.is_byok_enabled(),
    )


@router.post("/login", response_model=AuthStatusResponse, response_model_exclude_none=True)
def post_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AuthStatusResponse:
    """Authenticate passphrase (password mode) or email+password (multiuser mode)."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode == "local":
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

    if settings.auth_mode == "password":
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

    # Multi-user mode: email + password login with anti-enumeration dummy KDF
    email = normalize_email(payload.email)
    ip_key = f"ip:{client_ip}"
    email_key = f"email:{email}" if email else None

    for key in [ip_key] + ([email_key] if email_key else []):
        allowed, retry_after = limiter.check(key)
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

    user = db.scalar(select(User).where(User.email == email)) if email else None
    stored_hash = user.password_hash if (user is not None and user.password_hash) else None
    password_ok = verify_password(payload.password, stored_hash or DUMMY_SCRYPT_HASH)

    if user is None or not stored_hash or not password_ok or not user.is_active:
        limiter.record_failure(ip_key)
        if email_key:
            limiter.record_failure(email_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "invalid_credentials",
                "message": "Invalid email or password.",
            },
            headers={"Cache-Control": "no-store"},
        )

    limiter.reset(ip_key)
    if email_key:
        limiter.reset(email_key)

    user.last_login_at = utc_now()
    db.commit()
    db.refresh(user)

    token = create_multiuser_session_token(
        user_id=user.id,
        session_version=user.session_version,
        secret=(settings.auth_session_secret or "").strip(),
        ttl_days=settings.auth_session_ttl_days,
    )
    set_session_cookie(response, token, settings)
    return AuthStatusResponse(
        auth_mode="multiuser",
        authenticated=True,
        user=_to_auth_user_read(user),
        byok_enabled=settings.is_byok_enabled(),
    )


@router.post("/logout", response_model=AuthStatusResponse, response_model_exclude_none=True)
def post_logout(
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> AuthStatusResponse:
    """Clear the session cookie idempotently."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode == "local":
        return AuthStatusResponse(auth_mode="local", authenticated=True)

    clear_session_cookie(response, settings)
    if settings.auth_mode == "password":
        return AuthStatusResponse(auth_mode="password", authenticated=False)
    return AuthStatusResponse(
        auth_mode="multiuser",
        authenticated=False,
        byok_enabled=settings.is_byok_enabled(),
    )


@router.post("/request-invite", response_model=GenericMessageResponse)
async def post_request_invite(
    payload: InviteRequestCreate,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    """Public invite request form (rate-limited, anti-enumeration, alerts admin by email)."""
    response.headers["Cache-Control"] = "no-store"
    _require_multiuser_mode(settings)

    email = normalize_email(payload.email)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter a valid email address.",
        )

    client_ip = extract_client_ip(request, request.app.state.trusted_proxies)
    invite_limiter = request.app.state.invite_rate_limiter
    for key in (f"invite-ip:{client_ip}", f"invite-email:{email}"):
        allowed, retry_after = invite_limiter.consume(key)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "rate_limited",
                    "message": _format_wait_message(retry_after, action="invite requests"),
                    "retry_after_sec": retry_after,
                },
                headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
            )

    cleaned_handle: str | None = None
    if payload.chesscom_username and payload.chesscom_username.strip():
        raw_handle = payload.chesscom_username.strip()
        try:
            normalize_chesscom_username(raw_handle)
            cleaned_handle = raw_handle[:100]
        except ChessComError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    cleaned_note = (payload.note or "").strip()[:500] or None

    generic_ok = GenericMessageResponse(
        ok=True,
        message=(
            "Thanks! Your invite request has been received. "
            "If approved, you'll receive an invite link by email."
        ),
    )

    # Anti-enumeration: silently succeed if email already belongs to a user or recent pending req
    existing_user = db.scalar(select(User.id).where(User.email == email))
    if existing_user is not None:
        return generic_ok

    existing_pending = db.scalar(
        select(InviteRequest).where(
            InviteRequest.email == email,
            InviteRequest.status == "pending",
        )
    )
    if existing_pending is not None:
        return generic_ok

    invite_req = InviteRequest(
        email=email,
        chesscom_username=cleaned_handle,
        note=cleaned_note,
        status="pending",
    )
    db.add(invite_req)
    db.commit()

    notify_email = settings.effective_admin_notify_email()
    if not notify_email:
        notify_email = db.scalar(
            select(User.email)
            .where(User.role == "admin", User.is_active.is_(True), User.email.is_not(None))
            .order_by(User.id.asc())
            .limit(1)
        )

    if notify_email:
        await send_invite_request_alert(
            request.app.state.email_sender,
            admin_email=notify_email,
            requester_email=email,
            chesscom_username=cleaned_handle,
            note=cleaned_note,
            app_url=settings.normalized_public_url(),
        )

    return generic_ok


@router.get("/invite/{token}", response_model=InvitePreviewResponse)
def get_invite_preview(
    response: Response,
    token: str = Path(..., min_length=16, max_length=256),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> InvitePreviewResponse:
    """Inspect whether an invite link is valid without consuming it."""
    response.headers["Cache-Control"] = "no-store"
    _require_multiuser_mode(settings)

    now = utc_now()
    row = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(token),
            AuthToken.purpose == "invite",
        )
    )
    if (
        row is None
        or row.consumed_at is not None
        or ensure_utc(row.expires_at) <= now
    ):
        return InvitePreviewResponse(valid=False)

    existing_user = db.scalar(select(User.id).where(User.email == row.email))
    if existing_user is not None:
        return InvitePreviewResponse(valid=False)

    return InvitePreviewResponse(
        valid=True,
        email=row.email,
        prefill_chesscom_username=row.prefill_chesscom_username,
        expires_at=ensure_utc(row.expires_at),
    )


@router.post("/accept-invite", response_model=AcceptInviteResponse)
async def post_accept_invite(
    payload: AcceptInviteRequest,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    adapter: PlatformAdapter = Depends(get_platform_adapter),
) -> AcceptInviteResponse:
    """Consume a single-use invite token, create the user, sign in & optionally link Chess.com."""
    response.headers["Cache-Control"] = "no-store"
    _require_multiuser_mode(settings)

    if not (
        MIN_MULTIUSER_PASSWORD_LENGTH <= len(payload.password) <= MAX_MULTIUSER_PASSWORD_LENGTH
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Password must be between {MIN_MULTIUSER_PASSWORD_LENGTH} and "
                f"{MAX_MULTIUSER_PASSWORD_LENGTH} characters."
            ),
        )

    now = utc_now()
    token_row = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(payload.token),
            AuthToken.purpose == "invite",
        )
    )
    if (
        token_row is None
        or token_row.consumed_at is not None
        or ensure_utc(token_row.expires_at) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_invite_token",
                "message": "This invite link is invalid or has expired.",
            },
            headers={"Cache-Control": "no-store"},
        )

    existing_user = db.scalar(select(User.id).where(User.email == token_row.email))
    if existing_user is not None:
        token_row.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "account_exists",
                "message": "An account with this email already exists. Please sign in instead.",
            },
            headers={"Cache-Control": "no-store"},
        )

    raw_display = (payload.display_name or "").strip()
    if not raw_display:
        raw_display = token_row.email.split("@", 1)[0]
    display_name = raw_display[:120]

    new_user = User(
        slug=f"u-{secrets.token_hex(6)}",
        display_name=display_name,
        email=token_row.email,
        password_hash=hash_password(payload.password),
        role="member",
        is_active=True,
        session_version=1,
        last_login_at=now,
    )
    db.add(new_user)
    db.flush()

    token_row.consumed_at = now
    token_row.user_id = new_user.id
    if token_row.invite_request_id is not None:
        inv_req = db.get(InviteRequest, token_row.invite_request_id)
        if inv_req is not None and inv_req.status == "pending":
            inv_req.status = "approved"
            inv_req.reviewed_at = now

    db.commit()
    db.refresh(new_user)

    # Optional graceful Chess.com auto-link (never fails account creation)
    auto_linked_username: str | None = None
    auto_link_note: str | None = None
    candidate_handle = (
        (payload.chesscom_username or "").strip()
        or (token_row.prefill_chesscom_username or "").strip()
    )
    if candidate_handle:
        try:
            async with adapter:
                profile = await adapter.validate_player(candidate_handle)
            linked = LinkedAccount(
                user_id=new_user.id,
                platform=profile.platform,
                normalized_username=profile.normalized_username,
                display_username=profile.display_username,
                platform_profile_url=profile.profile_url,
            )
            db.add(linked)
            db.commit()
            auto_linked_username = profile.display_username
        except Exception as exc:
            db.rollback()
            logger.info("Skipping auto-link for %s during invite accept: %s", candidate_handle, exc)
            auto_link_note = (
                f"Account created, but we couldn't auto-link '{candidate_handle}' right now — "
                "you can connect your Chess.com username from the home screen."
            )

    session_token = create_multiuser_session_token(
        user_id=new_user.id,
        session_version=new_user.session_version,
        secret=(settings.auth_session_secret or "").strip(),
        ttl_days=settings.auth_session_ttl_days,
    )
    set_session_cookie(response, session_token, settings)
    return AcceptInviteResponse(
        auth_mode="multiuser",
        authenticated=True,
        user=_to_auth_user_read(new_user),
        byok_enabled=settings.is_byok_enabled(),
        auto_linked_username=auto_linked_username,
        auto_link_note=auto_link_note,
    )


@router.post("/forgot-password", response_model=GenericMessageResponse)
async def post_forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    """Self-service password reset request (anti-enumeration + IP/email rate-limited)."""
    response.headers["Cache-Control"] = "no-store"
    _require_multiuser_mode(settings)

    email = normalize_email(payload.email)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter a valid email address.",
        )

    client_ip = extract_client_ip(request, request.app.state.trusted_proxies)
    reset_limiter = request.app.state.reset_rate_limiter
    for key in (f"reset-ip:{client_ip}", f"reset-email:{email}"):
        allowed, retry_after = reset_limiter.consume(key)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "rate_limited",
                    "message": _format_wait_message(retry_after, action="password reset requests"),
                    "retry_after_sec": retry_after,
                },
                headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
            )

    generic_ok = GenericMessageResponse(
        ok=True,
        message=(
            "If an active account matches that email, we've sent a password reset link."
        ),
    )

    user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None:
        return generic_ok

    now = utc_now()
    # Invalidate older unconsumed reset tokens for this user
    old_tokens = db.scalars(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == "password_reset",
            AuthToken.consumed_at.is_(None),
        )
    ).all()
    for old in old_tokens:
        old.consumed_at = now

    raw_token, digest = generate_single_use_token()
    db.add(
        AuthToken(
            token_hash=digest,
            purpose="password_reset",
            email=email,
            user_id=user.id,
            expires_at=now + timedelta(minutes=settings.reset_token_ttl_minutes),
        )
    )
    db.commit()

    reset_url = (
        f"{settings.normalized_public_url()}/reset-password?{urlencode({'token': raw_token})}"
    )
    await send_password_reset_email(
        request.app.state.email_sender,
        to_email=email,
        reset_url=reset_url,
        ttl_minutes=settings.reset_token_ttl_minutes,
    )
    return generic_ok


@router.post("/reset-password", response_model=GenericMessageResponse)
def post_reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    """Consume a single-use password reset token, update password & revoke all active sessions."""
    response.headers["Cache-Control"] = "no-store"
    _require_multiuser_mode(settings)

    if not (
        MIN_MULTIUSER_PASSWORD_LENGTH <= len(payload.new_password) <= MAX_MULTIUSER_PASSWORD_LENGTH
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Password must be between {MIN_MULTIUSER_PASSWORD_LENGTH} and "
                f"{MAX_MULTIUSER_PASSWORD_LENGTH} characters."
            ),
        )

    now = utc_now()
    token_row = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(payload.token),
            AuthToken.purpose == "password_reset",
        )
    )
    if (
        token_row is None
        or token_row.consumed_at is not None
        or ensure_utc(token_row.expires_at) <= now
        or token_row.user_id is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_reset_token",
                "message": "This password reset link is invalid or has expired.",
            },
            headers={"Cache-Control": "no-store"},
        )

    user = db.get(User, token_row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_reset_token",
                "message": "This password reset link is invalid or has expired.",
            },
            headers={"Cache-Control": "no-store"},
        )

    user.password_hash = hash_password(payload.new_password)
    user.session_version += 1
    token_row.consumed_at = now
    db.commit()

    clear_session_cookie(response, settings)
    return GenericMessageResponse(
        ok=True,
        message="Your password has been reset. You can sign in with your new password now.",
    )
