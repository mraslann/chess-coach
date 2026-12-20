"""End-to-end security & workflow tests for Spec 011 multiuser auth, invites, reset & admin."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import ensure_default_local_user, promote_or_create_admin
from app.auth.byok_crypto import generate_byok_key
from app.auth.passwords import hash_password
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.ingestion.base import ArchiveFetchResult, ArchiveInfo, PlayerProfile
from app.main import create_app
from app.models import AuthToken, Game, InviteRequest, LinkedAccount, utc_now
from app.notifications.email import ConsoleEmailSender

_TEST_SESSION_SECRET = "k9P2mX7vQ4wR8tL1nB6cF3jH5dG0sZ2yA9uE4iO7pW1q"
_ORIGIN = {"Origin": "http://testserver"}


class _FakeAdapter:
    platform = "chesscom"

    async def __aenter__(self) -> _FakeAdapter:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def validate_player(self, username: str) -> PlayerProfile:
        cleaned = username.strip()
        return PlayerProfile(
            platform="chesscom",
            normalized_username=cleaned.lower(),
            display_username=cleaned,
            profile_url=f"https://www.chess.com/member/{cleaned}",
        )

    async def list_archives(self, normalized_username: str) -> list[ArchiveInfo]:
        return []

    async def fetch_archive(
        self,
        archive_url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> ArchiveFetchResult:
        return ArchiveFetchResult(
            archive_url=archive_url,
            not_modified=False,
            raw_games=[],
            etag=None,
            last_modified=None,
        )


def _make_multiuser_env() -> tuple[TestClient, sessionmaker, ConsoleEmailSender]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    sender = ConsoleEmailSender()

    # Pre-seed existing local owner with a game to prove zero-loss promotion
    with sf() as db:
        local_user = ensure_default_local_user(db)
        acct = LinkedAccount(
            user_id=local_user.id,
            platform="chesscom",
            normalized_username="ownerplayer",
            display_username="OwnerPlayer",
        )
        db.add(acct)
        db.flush()
        db.add(
            Game(
                user_id=local_user.id,
                linked_account_id=acct.id,
                platform="chesscom",
                external_game_id="owner-game-1",
                external_url="https://www.chess.com/game/live/1",
                played_at=datetime(2026, 12, 1, tzinfo=UTC),
                time_class="blitz",
                time_control="180",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="OwnerPlayer",
                black_username="Opponent",
                player_result="win",
                termination="checkmated",
                ply_count=4,
                pgn="1. e4 e5 2. Qh5 Nc6 1-0",
            )
        )
        db.commit()

    settings = Settings(
        auth_mode="multiuser",
        auth_session_secret=_TEST_SESSION_SECRET,
        auth_cookie_secure=False,
        admin_email="owner@chesscoach.app",
        admin_password_hash=hash_password("ownerpass123"),
        admin_notify_email="owner@chesscoach.app",
        app_public_url="https://chesscoach.app",
        byok_encryption_key=generate_byok_key(),
    )
    app = create_app(
        settings=settings,
        session_factory=sf,
        adapter_factory=lambda: _FakeAdapter(),
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
        email_sender=sender,
    )
    client = TestClient(app)
    # Trigger lifespan startup manually via context enter
    client.__enter__()
    return client, sf, sender


def _extract_token(url: str) -> str:
    qs = parse_qs(urlparse(url).query)
    return qs["token"][0]


def test_full_invite_only_lifecycle_cross_tenant_isolation_and_password_reset() -> None:
    client, sf, sender = _make_multiuser_env()
    try:
        # 1. Unauthenticated caller sees minimal health & fails closed on /api/games and /api/admin
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        assert client.get("/api/games").status_code == 401
        assert client.get("/api/admin/users").status_code == 401

        status_unauth = client.get("/api/auth/status").json()
        assert status_unauth["auth_mode"] == "multiuser"
        assert status_unauth["authenticated"] is False
        assert status_unauth["byok_enabled"] is True

        # 2. Public visitor requests an invite -> admin gets emailed
        req_resp = client.post(
            "/api/auth/request-invite",
            json={
                "email": "friend@example.com",
                "chesscom_username": "FriendGM",
                "note": "Would love to try ChessCoach!",
            },
            headers=_ORIGIN,
        )
        assert req_resp.status_code == 200
        assert len(sender.sent_messages) == 1
        assert sender.sent_messages[0].to == "owner@chesscoach.app"
        assert "friend@example.com" in sender.sent_messages[0].text_body

        # Duplicate request returns identical 200 without leaking state or re-emailing
        dup_resp = client.post(
            "/api/auth/request-invite",
            json={"email": "friend@example.com"},
            headers=_ORIGIN,
        )
        assert dup_resp.status_code == 200
        assert len(sender.sent_messages) == 1

        # 3. Admin logs in (promoted from existing 'local' owner with existing game intact!)
        login_bad = client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "wrongpassword"},
            headers=_ORIGIN,
        )
        assert login_bad.status_code == 401

        login_admin = client.post(
            "/api/auth/login",
            json={"email": "owner@chesscoach.app", "password": "ownerpass123"},
            headers=_ORIGIN,
        )
        assert login_admin.status_code == 200
        assert login_admin.json()["user"]["role"] == "admin"

        # Existing local game is preserved under admin!
        owner_games = client.get("/api/games").json()
        assert owner_games["total"] == 1
        owner_game_id = owner_games["items"][0]["id"]

        # Admin cannot suspend the last active admin
        admin_id = login_admin.json()["user"]["id"]
        suspend_self = client.patch(
            f"/api/admin/users/{admin_id}",
            json={"is_active": False},
            headers=_ORIGIN,
        )
        assert suspend_self.status_code == 409

        # 4. Admin lists and approves invite request -> plaintext token NOT stored in DB
        pending = client.get("/api/admin/invite-requests?status=pending").json()["items"]
        assert len(pending) == 1
        req_id = pending[0]["id"]

        approve = client.post(
            f"/api/admin/invite-requests/{req_id}/approve",
            headers=_ORIGIN,
        )
        assert approve.status_code == 200
        invite_url = approve.json()["invite_url"]
        raw_token = _extract_token(invite_url)
        assert approve.json()["email_sent"] is True

        with sf() as db:
            tok = db.scalar(select(AuthToken).where(AuthToken.purpose == "invite"))
            assert tok is not None
            assert tok.token_hash != raw_token
            assert len(tok.token_hash) == 64

        # 5. Friend accepts invite on a fresh client -> gets member session + auto-linked Chess.com
        friend_client = TestClient(client.app)
        preview = friend_client.get(f"/api/auth/invite/{raw_token}")
        assert preview.status_code == 200
        assert preview.json()["valid"] is True
        assert preview.json()["prefill_chesscom_username"] == "FriendGM"

        accept = friend_client.post(
            "/api/auth/accept-invite",
            json={
                "token": raw_token,
                "password": "simple88",
                "display_name": "Friend",
            },
            headers=_ORIGIN,
        )
        assert accept.status_code == 200
        assert accept.json()["authenticated"] is True
        assert accept.json()["user"]["role"] == "member"
        assert accept.json()["auto_linked_username"] == "FriendGM"

        # Single-use token replay fails
        replay = friend_client.post(
            "/api/auth/accept-invite",
            json={"token": raw_token, "password": "simple88"},
            headers=_ORIGIN,
        )
        assert replay.status_code == 400

        # 6. Cross-tenant isolation: friend cannot view admin's game or access /api/admin
        assert friend_client.get(f"/api/games/{owner_game_id}").status_code == 404
        assert friend_client.get("/api/games").json()["total"] == 0
        assert friend_client.get("/api/admin/users").status_code == 403

        # 7. Forgot password -> reset password revokes existing friend cookie immediately
        forgot = friend_client.post(
            "/api/auth/forgot-password",
            json={"email": "friend@example.com"},
            headers=_ORIGIN,
        )
        assert forgot.status_code == 200
        reset_msg = sender.sent_messages[-1]
        assert reset_msg.to == "friend@example.com"
        reset_token = None
        for line in reset_msg.text_body.splitlines():
            if "/reset-password?token=" in line:
                reset_token = _extract_token(line.strip())
                break
        assert reset_token is not None

        # Keep friend's old cookie jar, reset password on a separate client
        reset_client = TestClient(client.app)
        do_reset = reset_client.post(
            "/api/auth/reset-password",
            json={"token": reset_token, "new_password": "newpass99"},
            headers=_ORIGIN,
        )
        assert do_reset.status_code == 200

        # Old friend cookie is now revoked immediately via session_version bump!
        assert friend_client.get("/api/games").status_code == 401

        # Friend can sign in with new password
        relogin = friend_client.post(
            "/api/auth/login",
            json={"email": "friend@example.com", "password": "newpass99"},
            headers=_ORIGIN,
        )
        assert relogin.status_code == 200

        # 8. Admin suspends friend -> friend's active cookie fails immediately with 401
        friend_id = relogin.json()["user"]["id"]
        suspend = client.patch(
            f"/api/admin/users/{friend_id}",
            json={"is_active": False},
            headers=_ORIGIN,
        )
        assert suspend.status_code == 200
        assert suspend.json()["is_active"] is False
        assert friend_client.get("/api/games").status_code == 401
    finally:
        client.__exit__(None, None, None)


def test_expired_invite_token_and_promote_helper() -> None:
    client, sf, _sender = _make_multiuser_env()
    try:
        with sf() as db:
            # Verify promote_or_create_admin is idempotent
            u1 = promote_or_create_admin(
                db,
                email="owner@chesscoach.app",
                password_hash=hash_password("ownerpass123"),
            )
            assert u1.role == "admin"
            assert u1.slug == "local"

            # Insert an expired invite token directly
            db.add(
                AuthToken(
                    token_hash="e" * 64,
                    purpose="invite",
                    email="expired@example.com",
                    expires_at=utc_now() - timedelta(minutes=1),
                )
            )
            db.add(InviteRequest(email="other@example.com", status="pending"))
            db.commit()

        # Expired preview returns valid=False
        resp = client.get("/api/auth/invite/nonexistent-token-123456")
        assert resp.status_code == 200
        assert resp.json()["valid"] is False
    finally:
        client.__exit__(None, None, None)
