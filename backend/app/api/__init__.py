"""Shared API dependencies for Chess Coach endpoints."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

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


def get_local_user(db: Session = Depends(get_db_session)) -> User:
    return ensure_default_local_user(db)
