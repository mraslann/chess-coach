"""Linked account management and Chess.com sync endpoints."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.partitioning import ensure_utc
from app.api import (
    get_app_settings,
    get_current_user,
    get_db_session,
    get_db_session_factory,
    get_lichess_adapter,
    get_platform_adapter,
    get_sync_manager,
)
from app.config import USER_AGENT_WARNING_MESSAGE, Settings
from app.ingestion.base import PlatformAdapter
from app.ingestion.chesscom import (
    InvalidUsernameError,
    PlayerNotFoundError,
    RateLimitExceededError,
    UpstreamServiceError,
    UserAgentNotConfiguredError,
    normalize_chesscom_username,
)
from app.ingestion.lichess import LichessAdapter, normalize_lichess_username
from app.ingestion.sync_service import ACTIVE_SYNC_STATUSES, SyncManager
from app.models import Game, LinkedAccount, SyncRun, User, utc_now
from app.schemas import (
    AutoSyncResponse,
    AutoSyncSkippedAccount,
    ConnectChessComRequest,
    ConnectLichessRequest,
    LinkedAccountListResponse,
    LinkedAccountRead,
    SyncRunRead,
    SyncTriggerRequest,
    SyncTriggerResponse,
)

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def _require_configured_user_agent(settings: Settings) -> None:
    if not settings.is_user_agent_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=USER_AGENT_WARNING_MESSAGE,
        )


def _get_latest_sync_run(db: Session, account_id: int) -> SyncRun | None:
    return db.scalar(
        select(SyncRun)
        .where(SyncRun.linked_account_id == account_id)
        .order_by(SyncRun.id.desc())
        .limit(1)
    )


def _serialize_linked_account(
    db: Session,
    account: LinkedAccount,
    sync_manager: SyncManager,
    *,
    latest_run: SyncRun | None = None,
    games_count: int | None = None,
) -> LinkedAccountRead:
    if games_count is None:
        games_count = int(
            db.scalar(
                select(func.count(Game.id)).where(Game.linked_account_id == account.id)
            )
            or 0
        )
    if latest_run is None:
        latest_run = _get_latest_sync_run(db, account.id)

    return LinkedAccountRead(
        id=account.id,
        platform=account.platform,
        normalized_username=account.normalized_username,
        display_username=account.display_username,
        platform_profile_url=account.platform_profile_url,
        last_synced_at=account.last_synced_at,
        games_count=games_count,
        active_sync=sync_manager.is_account_syncing(db, account.id),
        latest_sync_run=SyncRunRead.model_validate(latest_run) if latest_run is not None else None,
    )


def _get_user_account_or_404(db: Session, user_id: int, account_id: int) -> LinkedAccount:
    account = db.scalar(
        select(LinkedAccount).where(
            LinkedAccount.id == account_id,
            LinkedAccount.user_id == user_id,
        )
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked account not found.",
        )
    return account


@router.get("", response_model=LinkedAccountListResponse)
def list_accounts(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> LinkedAccountListResponse:
    accounts = db.scalars(
        select(LinkedAccount)
        .where(
            LinkedAccount.user_id == user.id,
            LinkedAccount.platform.in_(("chesscom", "lichess")),
        )
        .order_by(LinkedAccount.id.asc())
    ).all()
    return LinkedAccountListResponse(
        accounts=[_serialize_linked_account(db, acc, sync_manager) for acc in accounts]
    )


@router.post(
    "/chesscom",
    response_model=LinkedAccountRead,
    status_code=status.HTTP_201_CREATED,
)
async def connect_chesscom_account(
    payload: ConnectChessComRequest,
    user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_db_session_factory),
    settings: Settings = Depends(get_app_settings),
    adapter: PlatformAdapter = Depends(get_platform_adapter),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> LinkedAccountRead:
    _require_configured_user_agent(settings)

    try:
        normalize_chesscom_username(payload.username)
    except InvalidUsernameError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def _precheck_existing_account() -> int:
        with session_factory() as db:
            existing_account = db.scalar(
                select(LinkedAccount)
                .where(
                    LinkedAccount.user_id == user.id,
                    LinkedAccount.platform == "chesscom",
                )
                .limit(1)
            )
            if existing_account is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unlink the current account before connecting another.",
                )
            return user.id

    user_id = await asyncio.to_thread(_precheck_existing_account)

    try:
        async with adapter:
            profile = await adapter.validate_player(payload.username)
    except (UserAgentNotConfiguredError, InvalidUsernameError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except UpstreamServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    with session_factory() as db:
        existing_account = db.scalar(
            select(LinkedAccount)
            .where(
                LinkedAccount.user_id == user_id,
                LinkedAccount.platform == "chesscom",
            )
            .limit(1)
        )
        if existing_account is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unlink the current account before connecting another.",
            )

        account = LinkedAccount(
            user_id=user_id,
            platform=profile.platform,
            normalized_username=profile.normalized_username,
            display_username=profile.display_username,
            platform_profile_url=profile.profile_url,
        )
        db.add(account)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unlink the current account before connecting another.",
            ) from exc
        db.refresh(account)

        sync_run, _ = sync_manager.start_sync(
            db,
            user_id=user_id,
            linked_account_id=account.id,
            mode="incremental",
        )

        return _serialize_linked_account(
            db,
            account,
            sync_manager,
            latest_run=sync_run,
            games_count=0,
        )


@router.post(
    "/lichess",
    response_model=LinkedAccountRead,
    status_code=status.HTTP_201_CREATED,
)
async def connect_lichess_account(
    payload: ConnectLichessRequest,
    user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_db_session_factory),
    lichess_adapter: LichessAdapter = Depends(get_lichess_adapter),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> LinkedAccountRead:
    """Connect a public Lichess account (zero OAuth) and launch initial sync."""
    try:
        normalize_lichess_username(payload.username)
    except InvalidUsernameError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def _precheck_existing_lichess() -> int:
        with session_factory() as db:
            existing = db.scalar(
                select(LinkedAccount)
                .where(
                    LinkedAccount.user_id == user.id,
                    LinkedAccount.platform == "lichess",
                )
                .limit(1)
            )
            if existing is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unlink your current Lichess account before connecting another.",
                )
            return user.id

    user_id = await asyncio.to_thread(_precheck_existing_lichess)

    try:
        async with lichess_adapter:
            profile = await lichess_adapter.validate_player(payload.username)
    except InvalidUsernameError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except UpstreamServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    with session_factory() as db:
        existing = db.scalar(
            select(LinkedAccount)
            .where(
                LinkedAccount.user_id == user_id,
                LinkedAccount.platform == "lichess",
            )
            .limit(1)
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unlink your current Lichess account before connecting another.",
            )

        account = LinkedAccount(
            user_id=user_id,
            platform=profile.platform,
            normalized_username=profile.normalized_username,
            display_username=profile.display_username,
            platform_profile_url=profile.profile_url,
        )
        db.add(account)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unlink your current Lichess account before connecting another.",
            ) from exc
        db.refresh(account)

        sync_run, _ = sync_manager.start_sync(
            db,
            user_id=user_id,
            linked_account_id=account.id,
            mode="incremental",
        )

        return _serialize_linked_account(
            db,
            account,
            sync_manager,
            latest_run=sync_run,
            games_count=0,
        )


@router.post(
    "/{account_id}/sync",
    response_model=SyncTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_account_sync(
    account_id: int,
    response: Response,
    payload: SyncTriggerRequest | None = Body(default=None),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> SyncTriggerResponse:
    account = _get_user_account_or_404(db, user.id, account_id)
    if account.platform == "chesscom":
        _require_configured_user_agent(settings)
    if account.platform not in ("chesscom", "lichess"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Manual PGN uploads do not support remote sync.",
        )
    mode = payload.mode if payload is not None else "incremental"

    try:
        sync_run, already_running = sync_manager.start_sync(
            db,
            user_id=user.id,
            linked_account_id=account.id,
            mode=mode,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked account not found.",
        ) from exc
    response.status_code = status.HTTP_200_OK if already_running else status.HTTP_202_ACCEPTED

    base = SyncRunRead.model_validate(sync_run)
    return SyncTriggerResponse(**base.model_dump(), already_running=already_running)


@router.get("/{account_id}/sync-runs/latest", response_model=SyncRunRead | None)
def get_latest_sync_run(
    account_id: int,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> SyncRunRead | None:
    account = _get_user_account_or_404(db, user.id, account_id)
    latest_run = _get_latest_sync_run(db, account.id)
    if latest_run is None:
        return None
    return SyncRunRead.model_validate(latest_run)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    account_id: int,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> Response:
    account = _get_user_account_or_404(db, user.id, account_id)
    if not sync_manager.delete_account_if_idle(db, account):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot unlink account while a sync is in progress. "
                "Wait for the sync to finish and try again."
            ),
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auto-sync", response_model=AutoSyncResponse)
async def trigger_auto_sync(
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    sync_manager: SyncManager = Depends(get_sync_manager),
) -> AutoSyncResponse:
    """Silently trigger incremental sync on stale connected accounts (respects cooldown & prefs)."""
    if not user.auto_sync_enabled:
        return AutoSyncResponse(auto_sync_enabled=False)

    accounts = db.scalars(
        select(LinkedAccount)
        .where(
            LinkedAccount.user_id == user.id,
            LinkedAccount.platform.in_(("chesscom", "lichess")),
        )
        .order_by(LinkedAccount.id.asc())
    ).all()

    now = utc_now()
    cooldown = timedelta(hours=settings.auto_sync_min_interval_hours)
    triggered: list[int] = []
    skipped: list[AutoSyncSkippedAccount] = []

    for acc in accounts:
        if acc.platform == "chesscom" and not settings.is_user_agent_configured():
            skipped.append(
                AutoSyncSkippedAccount(
                    account_id=acc.id,
                    platform=acc.platform,
                    reason="user_agent_not_configured",
                )
            )
            continue

        latest = _get_latest_sync_run(db, acc.id)
        is_active = sync_manager.is_account_syncing(db, acc.id) or (
            latest is not None and latest.status in ACTIVE_SYNC_STATUSES
        )
        if is_active:
            skipped.append(
                AutoSyncSkippedAccount(
                    account_id=acc.id,
                    platform=acc.platform,
                    reason="already_syncing",
                )
            )
            continue

        last_ts = acc.last_synced_at
        if last_ts is not None and (now - ensure_utc(last_ts)) < cooldown:
            skipped.append(
                AutoSyncSkippedAccount(
                    account_id=acc.id,
                    platform=acc.platform,
                    reason="recently_synced",
                )
            )
            continue

        try:
            _, already_running = sync_manager.start_sync(
                db,
                user_id=user.id,
                linked_account_id=acc.id,
                mode="incremental",
            )
            if already_running:
                skipped.append(
                    AutoSyncSkippedAccount(
                        account_id=acc.id,
                        platform=acc.platform,
                        reason="already_syncing",
                    )
                )
            else:
                triggered.append(acc.id)
        except LookupError:
            continue

    return AutoSyncResponse(
        auto_sync_enabled=True,
        triggered_account_ids=triggered,
        skipped=skipped,
    )
