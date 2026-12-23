"""Authenticated user account management, encrypted BYOK AI keys & self-deletion (Spec 011)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.weekly_digest import build_weekly_digest, render_weekly_digest_email
from app.api import get_app_settings, get_current_user, get_db_session, get_sync_manager
from app.auth.byok_crypto import (
    ByokCryptoError,
    ByokUrlValidationError,
    encrypt_api_key,
    mask_key_hint,
    validate_byok_base_url,
)
from app.auth.passwords import hash_password, verify_password
from app.auth.session import (
    clear_session_cookie,
    create_multiuser_session_token,
    set_session_cookie,
)
from app.auth.tokens import MAX_MULTIUSER_PASSWORD_LENGTH, MIN_MULTIUSER_PASSWORD_LENGTH
from app.config import Settings
from app.ingestion.sync_service import SyncManager
from app.models import AIUsageDaily, LinkedAccount, User, UserLLMCredential, utc_now
from app.schemas import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    GenericMessageResponse,
    SaveByokRequest,
    UserAiSettingsResponse,
    UserPreferencesResponse,
    UserPreferencesUpdateRequest,
    WeeklyDigestSendTestResponse,
)

router = APIRouter(prefix="/api/account", tags=["account"])


def _build_user_ai_settings(
    db: Session,
    *,
    user: User,
    settings: Settings,
) -> UserAiSettingsResponse:
    cred = db.get(UserLLMCredential, user.id)
    today = utc_now().date()
    used_today = int(
        db.scalar(
            select(AIUsageDaily.request_count).where(
                AIUsageDaily.user_id == user.id,
                AIUsageDaily.usage_date == today,
            )
        )
        or 0
    )
    has_byok = cred is not None and settings.is_byok_enabled()
    is_admin_or_single = settings.auth_mode != "multiuser" or user.role == "admin"
    is_unlimited = has_byok or is_admin_or_single

    daily_quota: int | None = None
    remaining_today: int | None = None
    if not is_unlimited:
        daily_quota = (
            user.ai_daily_quota_override
            if user.ai_daily_quota_override is not None
            else settings.member_daily_ai_quota
        )
        remaining_today = max(0, daily_quota - used_today)

    byok_provider: Literal["gemini", "openai_compatible"] | None = None
    if cred is not None:
        byok_provider = "gemini" if cred.provider == "gemini" else "openai_compatible"

    return UserAiSettingsResponse(
        byok_enabled=settings.is_byok_enabled(),
        has_byok=has_byok,
        byok_provider=byok_provider if has_byok else None,
        byok_key_hint=cred.key_hint if (cred is not None and has_byok) else None,
        byok_base_url=cred.base_url if (cred is not None and has_byok) else None,
        byok_model=cred.model if (cred is not None and has_byok) else None,
        shared_ai_available=settings.is_ai_configured(),
        is_unlimited=is_unlimited,
        daily_quota=daily_quota,
        used_today=used_today,
        remaining_today=remaining_today,
    )


@router.post("/change-password", response_model=GenericMessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    """Change current user's password, revoke all other sessions & issue fresh cookie."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode != "multiuser":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password changes are only available in multi-user mode.",
        )

    if not user.password_hash or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    if not (
        MIN_MULTIUSER_PASSWORD_LENGTH <= len(payload.new_password) <= MAX_MULTIUSER_PASSWORD_LENGTH
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"New password must be between {MIN_MULTIUSER_PASSWORD_LENGTH} and "
                f"{MAX_MULTIUSER_PASSWORD_LENGTH} characters."
            ),
        )

    user.password_hash = hash_password(payload.new_password)
    user.session_version += 1
    db.commit()
    db.refresh(user)

    token = create_multiuser_session_token(
        user_id=user.id,
        session_version=user.session_version,
        secret=(settings.auth_session_secret or "").strip(),
        ttl_days=settings.auth_session_ttl_days,
    )
    set_session_cookie(response, token, settings)
    return GenericMessageResponse(
        ok=True,
        message="Password updated and all other sessions signed out.",
    )


@router.post("/logout-all", response_model=GenericMessageResponse)
def logout_all_devices(
    response: Response,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    """Increment session_version to invalidate all active cookies across all devices."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode == "multiuser":
        user.session_version += 1
        db.commit()
    if settings.auth_mode != "local":
        clear_session_cookie(response, settings)
    return GenericMessageResponse(ok=True, message="Signed out from all devices.")


@router.delete("", response_model=GenericMessageResponse)
async def delete_my_account(
    payload: DeleteAccountRequest,
    response: Response,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> GenericMessageResponse:
    """Permanently delete the signed-in user and all cascaded games, drills & credentials."""
    response.headers["Cache-Control"] = "no-store"
    if settings.auth_mode != "multiuser":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account deletion is only available in multi-user mode.",
        )

    if not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect password. Account was not deleted.",
        )

    if user.role == "admin":
        active_admins = int(
            db.scalar(
                select(func.count(User.id)).where(
                    User.role == "admin",
                    User.is_active.is_(True),
                )
            )
            or 0
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot delete the last active administrator account.",
            )

    account_ids = list(
        db.scalars(select(LinkedAccount.id).where(LinkedAccount.user_id == user.id)).all()
    )
    for aid in account_ids:
        await sync_manager.cancel_account_sync(aid)

    db.delete(user)
    db.commit()
    clear_session_cookie(response, settings)
    return GenericMessageResponse(
        ok=True,
        message="Your account and all associated chess data have been permanently deleted.",
    )


@router.get("/ai-settings", response_model=UserAiSettingsResponse)
def get_user_ai_settings(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> UserAiSettingsResponse:
    """Return non-secret BYOK key hint & daily shared AI quota status."""
    return _build_user_ai_settings(db, user=user, settings=settings)


@router.put("/ai-settings/byok", response_model=UserAiSettingsResponse)
def save_user_byok(
    payload: SaveByokRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> UserAiSettingsResponse:
    """Encrypt and store a personal Gemini or OpenAI-compatible API key for the current user."""
    if not settings.is_byok_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Personal API keys (BYOK) are not enabled on this server.",
        )

    validated_base_url: str | None = None
    if payload.provider == "openai_compatible":
        raw_base = (payload.base_url or "").strip() or "https://api.openai.com/v1"
        try:
            validated_base_url = validate_byok_base_url(raw_base, resolve_dns=True)
        except ByokUrlValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    try:
        encrypted = encrypt_api_key(payload.api_key, settings.byok_encryption_key or "")
    except ByokCryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    cleaned_model = (payload.model or "").strip()[:120] or None
    hint = mask_key_hint(payload.api_key)
    now = utc_now()

    cred = db.get(UserLLMCredential, user.id)
    if cred is None:
        cred = UserLLMCredential(
            user_id=user.id,
            provider=payload.provider,
            api_key_encrypted=encrypted,
            key_hint=hint,
            base_url=validated_base_url,
            model=cleaned_model,
            updated_at=now,
        )
        db.add(cred)
    else:
        cred.provider = payload.provider
        cred.api_key_encrypted = encrypted
        cred.key_hint = hint
        cred.base_url = validated_base_url
        cred.model = cleaned_model
        cred.updated_at = now

    db.commit()
    return _build_user_ai_settings(db, user=user, settings=settings)


@router.delete("/ai-settings/byok", response_model=UserAiSettingsResponse)
def delete_user_byok(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> UserAiSettingsResponse:
    """Delete the current user's stored BYOK API key and revert to shared beta quota."""
    cred = db.get(UserLLMCredential, user.id)
    if cred is not None:
        db.delete(cred)
        db.commit()
    return _build_user_ai_settings(db, user=user, settings=settings)


def _serialize_preferences(user: User, settings: Settings) -> UserPreferencesResponse:
    email_available = settings.auth_mode == "multiuser" and bool((user.email or "").strip())
    return UserPreferencesResponse(
        auto_sync_enabled=bool(user.auto_sync_enabled),
        weekly_digest_enabled=bool(user.weekly_digest_enabled) if email_available else False,
        weekly_digest_day=int(user.weekly_digest_day),
        weekly_digest_last_sent_at=user.weekly_digest_last_sent_at,
        email_digest_available=email_available,
        user_email=user.email if email_available else None,
    )


@router.get("/preferences", response_model=UserPreferencesResponse)
def get_user_preferences(
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> UserPreferencesResponse:
    """Return auto-sync and opt-in weekly digest email preferences for the current user."""
    return _serialize_preferences(user, settings)


@router.patch("/preferences", response_model=UserPreferencesResponse)
def update_user_preferences(
    payload: UserPreferencesUpdateRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> UserPreferencesResponse:
    """Update auto-sync and opt-in weekly digest preferences."""
    if payload.auto_sync_enabled is not None:
        user.auto_sync_enabled = payload.auto_sync_enabled
    if payload.weekly_digest_enabled is not None:
        if payload.weekly_digest_enabled and (
            settings.auth_mode != "multiuser" or not (user.email or "").strip()
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Weekly digest emails require an account email address in multi-user mode.",
            )
        user.weekly_digest_enabled = payload.weekly_digest_enabled
    if payload.weekly_digest_day is not None:
        user.weekly_digest_day = payload.weekly_digest_day
    db.commit()
    db.refresh(user)
    return _serialize_preferences(user, settings)


@router.post("/weekly-digest/send-test", response_model=WeeklyDigestSendTestResponse)
async def send_test_weekly_digest(
    request: Request,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> WeeklyDigestSendTestResponse:
    """Send the current user's real 7-day Weekly Coaching Digest immediately (rate-limited)."""
    recipient = (user.email or "").strip()
    if settings.auth_mode != "multiuser" or not recipient:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Weekly digest emails require an account email address in multi-user mode.",
        )

    limiter = getattr(request.app.state, "digest_test_rate_limiter", None)
    if limiter is not None:
        allowed, retry_after = limiter.consume(f"digest-test:u:{user.id}")
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Too many test digest emails requested. "
                    f"Try again in {max(1, retry_after // 60)} minutes."
                ),
            )

    digest = build_weekly_digest(db, user_id=user.id)
    email_payload = render_weekly_digest_email(
        digest,
        to_email=recipient,
        display_name=user.display_name,
        app_url=settings.app_public_url,
    )
    sender = request.app.state.email_sender
    result = await sender.send(email_payload)
    return WeeklyDigestSendTestResponse(
        sent=result.sent,
        provider=result.provider,
        recipient=recipient,
        error=result.error,
    )
