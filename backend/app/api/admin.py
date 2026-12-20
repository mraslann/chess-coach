"""Admin Console REST endpoints for invite review, direct invites & member management."""

from __future__ import annotations

from datetime import timedelta
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import get_app_settings, get_db_session, require_admin
from app.auth.tokens import generate_single_use_token, normalize_email
from app.config import Settings
from app.ingestion.chesscom import ChessComError, normalize_chesscom_username
from app.models import (
    AIUsageDaily,
    AuthToken,
    Game,
    InviteRequest,
    LinkedAccount,
    User,
    UserLLMCredential,
    utc_now,
)
from app.notifications.email import send_invite_email, send_password_reset_email
from app.schemas import (
    AdminResetLinkResponse,
    AdminUserListResponse,
    AdminUserRead,
    AdminUserUpdateRequest,
    ApproveInviteResponse,
    DirectInviteRequest,
    DirectInviteResponse,
    InviteRequestListResponse,
    InviteRequestRead,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _build_invite_url(settings: Settings, raw_token: str) -> str:
    return f"{settings.normalized_public_url()}/invite?{urlencode({'token': raw_token})}"


def _build_reset_url(settings: Settings, raw_token: str) -> str:
    return f"{settings.normalized_public_url()}/reset-password?{urlencode({'token': raw_token})}"


@router.get("/invite-requests", response_model=InviteRequestListResponse)
def list_invite_requests(
    status_filter: Literal["all", "pending", "approved", "declined"] = Query(
        default="all", alias="status"
    ),
    db: Session = Depends(get_db_session),
    _admin: User = Depends(require_admin),
) -> InviteRequestListResponse:
    stmt = select(InviteRequest).order_by(InviteRequest.created_at.desc(), InviteRequest.id.desc())
    if status_filter != "all":
        stmt = stmt.where(InviteRequest.status == status_filter)
    rows = list(db.scalars(stmt.limit(200)).all())
    return InviteRequestListResponse(
        items=[InviteRequestRead.model_validate(row) for row in rows]
    )


@router.post("/invite-requests/{request_id}/approve", response_model=ApproveInviteResponse)
async def approve_invite_request(
    request: Request,
    request_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    admin: User = Depends(require_admin),
    settings: Settings = Depends(get_app_settings),
) -> ApproveInviteResponse:
    inv_req = db.get(InviteRequest, request_id)
    if inv_req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invite request not found."
        )

    existing_user = db.scalar(select(User.id).where(User.email == inv_req.email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user account with this email already exists.",
        )

    now = utc_now()
    # Invalidate older unused invite tokens for the same email
    prior_tokens = db.scalars(
        select(AuthToken).where(
            AuthToken.email == inv_req.email,
            AuthToken.purpose == "invite",
            AuthToken.consumed_at.is_(None),
        )
    ).all()
    for prior in prior_tokens:
        prior.consumed_at = now

    raw_token, digest = generate_single_use_token()
    inv_req.status = "approved"
    inv_req.reviewed_at = now
    inv_req.reviewed_by_user_id = admin.id

    db.add(
        AuthToken(
            token_hash=digest,
            purpose="invite",
            email=inv_req.email,
            invite_request_id=inv_req.id,
            prefill_chesscom_username=inv_req.chesscom_username,
            expires_at=now + timedelta(days=settings.invite_token_ttl_days),
            created_by_user_id=admin.id,
        )
    )
    db.commit()
    db.refresh(inv_req)

    invite_url = _build_invite_url(settings, raw_token)
    send_result = await send_invite_email(
        request.app.state.email_sender,
        to_email=inv_req.email,
        invite_url=invite_url,
        ttl_days=settings.invite_token_ttl_days,
    )
    return ApproveInviteResponse(
        request=InviteRequestRead.model_validate(inv_req),
        invite_url=invite_url,
        email_sent=send_result.sent,
        email_error=send_result.error,
    )


@router.post("/invite-requests/{request_id}/decline", response_model=InviteRequestRead)
def decline_invite_request(
    request_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    admin: User = Depends(require_admin),
) -> InviteRequestRead:
    inv_req = db.get(InviteRequest, request_id)
    if inv_req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invite request not found."
        )
    inv_req.status = "declined"
    inv_req.reviewed_at = utc_now()
    inv_req.reviewed_by_user_id = admin.id
    db.commit()
    db.refresh(inv_req)
    return InviteRequestRead.model_validate(inv_req)


@router.post("/invites", response_model=DirectInviteResponse, status_code=status.HTTP_201_CREATED)
async def create_direct_invite(
    payload: DirectInviteRequest,
    request: Request,
    db: Session = Depends(get_db_session),
    admin: User = Depends(require_admin),
    settings: Settings = Depends(get_app_settings),
) -> DirectInviteResponse:
    """Create and email a direct single-use invite link without waiting for a request."""
    email = normalize_email(payload.email)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter a valid email address.",
        )

    existing_user = db.scalar(select(User.id).where(User.email == email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user account with this email already exists.",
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

    now = utc_now()
    prior_tokens = db.scalars(
        select(AuthToken).where(
            AuthToken.email == email,
            AuthToken.purpose == "invite",
            AuthToken.consumed_at.is_(None),
        )
    ).all()
    for prior in prior_tokens:
        prior.consumed_at = now

    raw_token, digest = generate_single_use_token()
    db.add(
        AuthToken(
            token_hash=digest,
            purpose="invite",
            email=email,
            prefill_chesscom_username=cleaned_handle,
            expires_at=now + timedelta(days=settings.invite_token_ttl_days),
            created_by_user_id=admin.id,
        )
    )
    db.commit()

    invite_url = _build_invite_url(settings, raw_token)
    send_result = await send_invite_email(
        request.app.state.email_sender,
        to_email=email,
        invite_url=invite_url,
        ttl_days=settings.invite_token_ttl_days,
    )
    return DirectInviteResponse(
        email=email,
        invite_url=invite_url,
        email_sent=send_result.sent,
        email_error=send_result.error,
    )


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    db: Session = Depends(get_db_session),
    _admin: User = Depends(require_admin),
    settings: Settings = Depends(get_app_settings),
) -> AdminUserListResponse:
    users = list(db.scalars(select(User).order_by(User.created_at.asc(), User.id.asc())).all())
    today = utc_now().date()

    accounts_by_uid: dict[int, str] = {}
    for uid, username in db.execute(
        select(LinkedAccount.user_id, LinkedAccount.display_username).order_by(
            LinkedAccount.id.asc()
        )
    ).all():
        accounts_by_uid.setdefault(int(uid), str(username))

    games_by_uid = {
        int(uid): int(cnt)
        for uid, cnt in db.execute(select(Game.user_id, func.count(Game.id)).group_by(Game.user_id))
    }
    usage_by_uid = {
        int(uid): int(cnt)
        for uid, cnt in db.execute(
            select(AIUsageDaily.user_id, AIUsageDaily.request_count).where(
                AIUsageDaily.usage_date == today
            )
        )
    }
    byok_uids = set(db.scalars(select(UserLLMCredential.user_id)).all())

    items: list[AdminUserRead] = []
    for u in users:
        role: Literal["admin", "member"] = "admin" if u.role == "admin" else "member"
        eff_quota = (
            None
            if role == "admin"
            else (
                u.ai_daily_quota_override
                if u.ai_daily_quota_override is not None
                else settings.member_daily_ai_quota
            )
        )
        items.append(
            AdminUserRead(
                id=u.id,
                slug=u.slug,
                email=u.email,
                display_name=u.display_name,
                role=role,
                is_active=bool(u.is_active),
                linked_username=accounts_by_uid.get(u.id),
                games_count=games_by_uid.get(u.id, 0),
                ai_requests_today=usage_by_uid.get(u.id, 0),
                ai_daily_quota_override=u.ai_daily_quota_override,
                effective_daily_quota=eff_quota,
                has_byok=u.id in byok_uids,
                last_login_at=u.last_login_at,
                created_at=u.created_at,
            )
        )
    return AdminUserListResponse(items=items)


@router.patch("/users/{user_id}", response_model=AdminUserRead)
def update_user_admin(
    payload: AdminUserUpdateRequest,
    user_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    _admin: User = Depends(require_admin),
    settings: Settings = Depends(get_app_settings),
) -> AdminUserRead:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.is_active is False and target.role == "admin":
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
                detail="Cannot suspend the last active administrator.",
            )

    if payload.is_active is not None:
        if target.is_active and not payload.is_active:
            target.session_version += 1
        target.is_active = payload.is_active

    if payload.clear_quota_override:
        target.ai_daily_quota_override = None
    elif payload.ai_daily_quota_override is not None:
        target.ai_daily_quota_override = payload.ai_daily_quota_override

    db.commit()
    db.refresh(target)

    today = utc_now().date()
    linked_username = db.scalar(
        select(LinkedAccount.display_username)
        .where(LinkedAccount.user_id == target.id)
        .order_by(LinkedAccount.id.asc())
        .limit(1)
    )
    games_count = int(
        db.scalar(select(func.count(Game.id)).where(Game.user_id == target.id)) or 0
    )
    used_today = int(
        db.scalar(
            select(AIUsageDaily.request_count).where(
                AIUsageDaily.user_id == target.id,
                AIUsageDaily.usage_date == today,
            )
        )
        or 0
    )
    has_byok = (
        db.scalar(
            select(UserLLMCredential.user_id).where(UserLLMCredential.user_id == target.id)
        )
        is not None
    )
    role: Literal["admin", "member"] = "admin" if target.role == "admin" else "member"
    eff_quota = (
        None
        if role == "admin"
        else (
            target.ai_daily_quota_override
            if target.ai_daily_quota_override is not None
            else settings.member_daily_ai_quota
        )
    )
    return AdminUserRead(
        id=target.id,
        slug=target.slug,
        email=target.email,
        display_name=target.display_name,
        role=role,
        is_active=bool(target.is_active),
        linked_username=linked_username,
        games_count=games_count,
        ai_requests_today=used_today,
        ai_daily_quota_override=target.ai_daily_quota_override,
        effective_daily_quota=eff_quota,
        has_byok=has_byok,
        last_login_at=target.last_login_at,
        created_at=target.created_at,
    )


@router.post("/users/{user_id}/reset-password", response_model=AdminResetLinkResponse)
async def send_admin_password_reset(
    request: Request,
    user_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_session),
    admin: User = Depends(require_admin),
    settings: Settings = Depends(get_app_settings),
) -> AdminResetLinkResponse:
    target = db.get(User, user_id)
    if target is None or not target.email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User with a configured email address was not found.",
        )

    now = utc_now()
    old_tokens = db.scalars(
        select(AuthToken).where(
            AuthToken.user_id == target.id,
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
            email=target.email,
            user_id=target.id,
            expires_at=now + timedelta(minutes=settings.reset_token_ttl_minutes),
            created_by_user_id=admin.id,
        )
    )
    db.commit()

    reset_url = _build_reset_url(settings, raw_token)
    send_result = await send_password_reset_email(
        request.app.state.email_sender,
        to_email=target.email,
        reset_url=reset_url,
        ttl_minutes=settings.reset_token_ttl_minutes,
    )
    return AdminResetLinkResponse(
        email=target.email,
        reset_url=reset_url,
        email_sent=send_result.sent,
        email_error=send_result.error,
    )
