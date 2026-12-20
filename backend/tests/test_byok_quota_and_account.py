"""Tests for BYOK encryption API, shared daily AI quota bypass, password change & self-deletion."""

from __future__ import annotations

import json
import socket

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.byok_crypto import generate_byok_key
from app.auth.passwords import hash_password
from app.coaching.providers.base import LLMMessage, LLMToolDefinition, LLMTurnResponse
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import AIUsageDaily, LinkedAccount, User, UserLLMCredential
from app.notifications.email import ConsoleEmailSender

_SECRET = "k9P2mX7vQ4wR8tL1nB6cF3jH5dG0sZ2yA9uE4iO7pW1q"
_ORIGIN = {"Origin": "http://testserver"}


class _RecordingCoachProvider:
    provider_label = "gemini"

    def __init__(self, settings: Settings, seen_keys: list[str | None]) -> None:
        self._settings = settings
        self.model_name = settings.resolved_llm_model() or "gemini-test"
        self._seen_keys = seen_keys

    async def generate_turn(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        timeout_sec: float,
        max_output_tokens: int,
    ) -> LLMTurnResponse:
        key = self._settings.gemini_api_key or self._settings.effective_openai_api_key()
        self._seen_keys.append(key)
        payload = {"answer": "Focus on central control.", "book_lines": [], "drilldowns": []}
        return LLMTurnResponse(
            text=json.dumps(payload),
            tool_calls=[],
        )


def _setup_byok_app(
    member_daily_quota: int = 1,
) -> tuple[TestClient, sessionmaker, list[str | None]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    seen_keys: list[str | None] = []

    with sf() as db:
        admin = User(
            slug="local",
            display_name="Owner",
            email="owner@chesscoach.app",
            password_hash=hash_password("ownerpass123"),
            role="admin",
            is_active=True,
            session_version=1,
        )
        member = User(
            slug="u-member1",
            display_name="Member One",
            email="member@example.com",
            password_hash=hash_password("memberpass123"),
            role="member",
            is_active=True,
            session_version=1,
        )
        db.add_all([admin, member])
        db.flush()
        db.add(
            LinkedAccount(
                user_id=member.id,
                platform="chesscom",
                normalized_username="memberchess",
                display_username="MemberChess",
            )
        )
        db.commit()

    settings = Settings(
        auth_mode="multiuser",
        auth_session_secret=_SECRET,
        auth_cookie_secure=False,
        byok_encryption_key=generate_byok_key(),
        gemini_api_key="SHARED_SERVER_KEY_0000",
        member_daily_ai_quota=member_daily_quota,
    )
    app = create_app(
        settings=settings,
        session_factory=sf,
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
        coach_provider_factory=lambda s: _RecordingCoachProvider(s, seen_keys),
        email_sender=ConsoleEmailSender(),
    )
    client = TestClient(app)
    client.__enter__()
    return client, sf, seen_keys


def test_byok_encryption_quota_enforcement_and_bypass(monkeypatch: pytest.MonkeyPatch) -> None:
    client, sf, seen_keys = _setup_byok_app(member_daily_quota=1)
    try:
        # Sign in as member
        r = client.post(
            "/api/auth/login",
            json={"email": "member@example.com", "password": "memberpass123"},
            headers=_ORIGIN,
        )
        assert r.status_code == 200

        # 1. Check initial AI settings: shared quota 0/1 used
        ai_st = client.get("/api/account/ai-settings").json()
        assert ai_st["byok_enabled"] is True
        assert ai_st["has_byok"] is False
        assert ai_st["daily_quota"] == 1
        assert ai_st["remaining_today"] == 1

        # 2. First coach call uses shared server key and succeeds
        ask1 = client.post(
            "/api/coach/overview/ask",
            json={"question": "How is my endgame?"},
            headers=_ORIGIN,
        )
        assert ask1.status_code == 200
        assert seen_keys[-1] == "SHARED_SERVER_KEY_0000"

        # 3. Second coach call hits 429 daily_ai_quota_exceeded
        ask2 = client.post(
            "/api/coach/overview/ask",
            json={"question": "One more question?"},
            headers=_ORIGIN,
        )
        assert ask2.status_code == 429
        assert ask2.json()["detail"]["code"] == "daily_ai_quota_exceeded"

        # 4. SSRF check: saving private/metadata OpenAI base_url is rejected
        bad_byok = client.put(
            "/api/account/ai-settings/byok",
            json={
                "provider": "openai_compatible",
                "api_key": "sk-user-secret-9999",
                "base_url": "http://169.254.169.254/v1",
            },
            headers=_ORIGIN,
        )
        assert bad_byok.status_code == 422

        # 5. Save personal Gemini BYOK key -> never returned in plaintext, bypasses daily quota!
        save_byok = client.put(
            "/api/account/ai-settings/byok",
            json={
                "provider": "gemini",
                "api_key": "AIzaUserPersonalKey7777",
                "model": "gemini-2.5-flash",
            },
            headers=_ORIGIN,
        )
        assert save_byok.status_code == 200
        body = save_byok.json()
        assert body["has_byok"] is True
        assert body["byok_key_hint"] == "...7777"
        assert body["is_unlimited"] is True
        assert "AIzaUserPersonalKey7777" not in json.dumps(body)

        # Stored ciphertext in DB is encrypted (not plaintext)
        with sf() as db:
            cred = db.scalar(select(UserLLMCredential))
            assert cred is not None
            assert "AIzaUserPersonalKey7777" not in cred.api_key_encrypted

        # Coach call now succeeds using user's BYOK key!
        ask3 = client.post(
            "/api/coach/overview/ask",
            json={"question": "What about my openings?"},
            headers=_ORIGIN,
        )
        assert ask3.status_code == 200
        assert seen_keys[-1] == "AIzaUserPersonalKey7777"

        # Removing BYOK reverts to shared quota
        del_byok = client.delete("/api/account/ai-settings/byok", headers=_ORIGIN)
        assert del_byok.status_code == 200
        assert del_byok.json()["has_byok"] is False

        # Public DNS mock succeeds for openai_compatible BYOK
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, type=0: [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.7.192", 443))
            ],
        )
        ok_oai = client.put(
            "/api/account/ai-settings/byok",
            json={
                "provider": "openai_compatible",
                "api_key": "sk-user-openai-5555",
                "base_url": "https://api.openai.com/v1",
            },
            headers=_ORIGIN,
        )
        assert ok_oai.status_code == 200
        assert ok_oai.json()["byok_provider"] == "openai_compatible"
    finally:
        client.__exit__(None, None, None)


def test_change_password_logout_all_and_cascading_account_deletion() -> None:
    client, sf, _seen = _setup_byok_app()
    try:
        # Two browser sessions for the same member
        other_device = TestClient(client.app)
        for c in (client, other_device):
            assert (
                c.post(
                    "/api/auth/login",
                    json={"email": "member@example.com", "password": "memberpass123"},
                    headers=_ORIGIN,
                ).status_code
                == 200
            )

        # Change password on device 1 -> device 1 stays logged in, device 2 is revoked!
        chg = client.post(
            "/api/account/change-password",
            json={"current_password": "memberpass123", "new_password": "brandnew88"},
            headers=_ORIGIN,
        )
        assert chg.status_code == 200
        assert client.get("/api/games").status_code == 200
        assert other_device.get("/api/games").status_code == 401

        # Wrong password cannot delete account
        bad_del = client.request(
            "DELETE",
            "/api/account",
            json={"password": "wrongpassword"},
            headers=_ORIGIN,
        )
        assert bad_del.status_code == 400

        # Correct password permanently deletes member + linked accounts + usage
        ok_del = client.request(
            "DELETE",
            "/api/account",
            json={"password": "brandnew88"},
            headers=_ORIGIN,
        )
        assert ok_del.status_code == 200
        assert client.get("/api/games").status_code == 401

        with sf() as db:
            assert db.scalar(select(User).where(User.email == "member@example.com")) is None
            assert db.scalar(select(LinkedAccount)) is None
            assert db.scalar(select(AIUsageDaily)) is None

        # Last active admin cannot self-delete
        admin_c = TestClient(client.app)
        assert (
            admin_c.post(
                "/api/auth/login",
                json={"email": "owner@chesscoach.app", "password": "ownerpass123"},
                headers=_ORIGIN,
            ).status_code
            == 200
        )
        admin_del = admin_c.request(
            "DELETE",
            "/api/account",
            json={"password": "ownerpass123"},
            headers=_ORIGIN,
        )
        assert admin_del.status_code == 409
    finally:
        client.__exit__(None, None, None)
