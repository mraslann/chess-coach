"""Tests for Spec 011 multi-user schema, cascades, constraints & Alembic migration 0009."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.models import (
    AIUsageDaily,
    AuthToken,
    InviteRequest,
    User,
    UserLLMCredential,
    utc_now,
)


def test_alembic_0009_upgrades_existing_local_user_without_data_loss(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "migration_test.sqlite3"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    # Upgrade to 0008, insert an existing local user, then upgrade to 0009 head
    command.upgrade(alembic_cfg, "0008_mistake_drills_loop")

    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO users (slug, display_name, created_at) "
            "VALUES ('local', 'Local Player', '2026-12-01 00:00:00')"
        )

    command.upgrade(alembic_cfg, "head")

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"invite_requests", "auth_tokens", "user_llm_credentials", "ai_usage_daily"} <= tables

    with Session(engine) as db:
        user = db.scalar(select(User).where(User.slug == "local"))
        assert user is not None
        assert user.display_name == "Local Player"
        assert user.role == "member"
        assert user.is_active is True
        assert user.session_version == 1
        assert user.email is None

        # Verify cascading delete removes BYOK credential, AI usage & auth tokens
        db.add(
            UserLLMCredential(
                user_id=user.id,
                provider="gemini",
                api_key_encrypted="enc-blob",
                key_hint="...1234",
            )
        )
        db.add(AIUsageDaily(user_id=user.id, usage_date=date(2026, 12, 20), request_count=3))
        db.add(
            AuthToken(
                token_hash="a" * 64,
                purpose="password_reset",
                email="owner@example.com",
                user_id=user.id,
                expires_at=utc_now() + timedelta(hours=1),
            )
        )
        req = InviteRequest(
            email="friend@example.com",
            chesscom_username="FriendChess",
            note="Hey!",
            status="pending",
            created_at=datetime(2026, 12, 20, tzinfo=UTC),
        )
        db.add(req)
        db.commit()

        db.delete(user)
        db.commit()

        assert db.scalar(select(UserLLMCredential)) is None
        assert db.scalar(select(AIUsageDaily)) is None
        assert db.scalar(select(AuthToken)) is None
        # InviteRequest stays intact even if reviewer user is deleted
        assert db.scalar(select(InviteRequest)) is not None

    # Clean downgrade back to 0008
    command.downgrade(alembic_cfg, "0008_mistake_drills_loop")
    tables_after = set(inspect(engine).get_table_names())
    assert "invite_requests" not in tables_after
    assert "user_llm_credentials" not in tables_after
    engine.dispose()
