"""Integration & security tests for Spec 010 personal authentication, CSRF, rate limit & health."""

from __future__ import annotations

import inspect
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api.auth import post_login
from app.auth.passwords import hash_password
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.main import create_app

STRONG_SECRET = "s3cr3t-session-key-0123456789-abcdefghijklmnopqrstuvwxyz"
TEST_PASSPHRASE = "MyStrongStudyPassphrase2026!"
TEST_ORIGIN = "http://testserver"


def _make_password_settings(
    *,
    passphrase: str = TEST_PASSPHRASE,
    secret: str = STRONG_SECRET,
    rate_limit_max: int = 5,
    cookie_secure: bool = False,
    cors_origins: str = "",
    auth_allowed_origins: str = "",
    enable_api_docs: bool | None = None,
    trusted_proxies: str = "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16",
) -> Settings:
    return Settings(
        auth_mode="password",
        auth_password_hash=hash_password(passphrase),
        auth_session_secret=secret,
        auth_cookie_secure=cookie_secure,
        auth_rate_limit_max_attempts=rate_limit_max,
        auth_rate_limit_window_sec=900,
        auth_trusted_proxies=trusted_proxies,
        cors_origins=cors_origins,
        auth_allowed_origins=auth_allowed_origins,
        enable_api_docs=enable_api_docs,
        chesscom_user_agent="ChessCoachTest/1.0 (contact: test@chesscoach.dev)",
    )


def _build_app(
    session_factory: sessionmaker[Session],
    settings: Settings,
    engine_health_fn: Callable[[], EngineHealthResult] | None = None,
):
    return create_app(
        settings=settings,
        session_factory=session_factory,
        engine_health_fn=engine_health_fn
        or (
            lambda: EngineHealthResult(
                ok=True, name="Stockfish 17.1", path="/usr/games/stockfish", error=None
            )
        ),
    )


def test_login_endpoint_is_synchronous_for_threadpool_scrypt() -> None:
    assert not inspect.iscoroutinefunction(post_login)


def test_create_app_fails_closed_when_password_mode_misconfigured(
    session_factory: sessionmaker[Session],
) -> None:
    bad_settings = Settings(auth_mode="password", auth_password_hash=None, auth_session_secret=None)
    with pytest.raises(ValueError, match="AUTH_PASSWORD_HASH"):
        _build_app(session_factory, bad_settings)


def test_local_mode_zero_friction_and_docs_enabled(
    session_factory: sessionmaker[Session],
) -> None:
    app = _build_app(session_factory, Settings(auth_mode="local"))
    with TestClient(app) as client:
        status_resp = client.get("/api/auth/status")
        assert status_resp.status_code == 200
        assert status_resp.json() == {"auth_mode": "local", "authenticated": True}

        assert client.get("/api/accounts").status_code == 200
        assert client.get("/api/coach/status").status_code == 200
        assert client.get("/docs").status_code == 200

        login_resp = client.post("/api/auth/login", json={"password": "anything"})
        assert login_resp.status_code == 400
        assert login_resp.json()["detail"]["code"] == "auth_not_enabled"


def test_password_mode_protects_all_private_routes_including_previously_open_ones(
    session_factory: sessionmaker[Session],
) -> None:
    settings = _make_password_settings()
    app = _build_app(session_factory, settings)

    with TestClient(app) as client:
        # API docs disabled by default in password mode
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404

        # Public auth status reports unauthenticated
        st = client.get("/api/auth/status")
        assert st.status_code == 200
        assert st.json() == {"auth_mode": "password", "authenticated": False}
        assert st.headers.get("cache-control") == "no-store"

        # Every private GET endpoint returns 401
        for path in (
            "/api/accounts",
            "/api/games",
            "/api/overview",
            "/api/overview/habits",
            "/api/analysis/status",
            "/api/coach/status",
            "/api/study/profile",
            "/api/study/guides",
            "/api/training/queue",
            "/api/training/impact",
        ):
            r = client.get(path)
            assert r.status_code == 401, f"Expected 401 for GET {path}, got {r.status_code}"
            assert r.json()["detail"]["code"] == "auth_required"

        # Previously open mutating endpoints MUST return 401 when unauthenticated (even w/ Origin)
        for path, body in (
            ("/api/accounts/chesscom", {"username": "magnuscarlsen"}),
            (
                "/api/analysis/evaluate-position",
                {
                    "root_fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    "moves_uci": [],
                },
            ),
        ):
            r = client.post(path, json=body, headers={"Origin": TEST_ORIGIN})
            assert r.status_code == 401, f"Expected 401 for POST {path}, got {r.status_code}"


def test_health_redaction_head_support_and_ttl_probe_cache(
    session_factory: sessionmaker[Session],
) -> None:
    calls = {"count": 0}

    def counted_probe() -> EngineHealthResult:
        calls["count"] += 1
        return EngineHealthResult(
            ok=True, name="Stockfish 17.1", path="/usr/games/stockfish", error=None
        )

    settings = _make_password_settings()
    app = _build_app(session_factory, settings, engine_health_fn=counted_probe)

    with TestClient(app) as client:
        # Unauthenticated GET /api/health returns strictly minimal payload
        r1 = client.get("/api/health")
        assert r1.status_code == 200
        assert r1.json() == {"status": "ok"}

        # Unauthenticated HEAD /api/health succeeds and hits TTL cache (still 1 probe total!)
        r_head = client.head("/api/health")
        assert r_head.status_code == 200
        assert calls["count"] == 1

        # Repeated unauthenticated probes do NOT re-spawn Stockfish within 30s TTL
        for _ in range(5):
            assert client.get("/api/health").status_code == 200
        assert calls["count"] == 1

        # Sign in -> GET /api/health now returns full diagnostics
        login_r = client.post(
            "/api/auth/login",
            json={"password": TEST_PASSPHRASE},
            headers={"Origin": TEST_ORIGIN},
        )
        assert login_r.status_code == 200
        r_auth = client.get("/api/health")
        assert r_auth.status_code == 200
        body = r_auth.json()
        assert body["status"] == "ok"
        assert body["database"]["ok"] is True
        assert body["engine"]["name"] == "Stockfish 17.1"
        assert "chesscom_user_agent" in body
        assert "ai_configured" in body


def test_login_logout_cookie_attributes_and_session_revocation(
    session_factory: sessionmaker[Session],
) -> None:
    settings = _make_password_settings(cookie_secure=False)
    app = _build_app(session_factory, settings)

    with TestClient(app) as client:
        # Login sets HttpOnly SameSite=Lax cookie
        r_login = client.post(
            "/api/auth/login",
            json={"password": TEST_PASSPHRASE},
            headers={"Origin": TEST_ORIGIN},
        )
        assert r_login.status_code == 200
        assert r_login.json() == {"auth_mode": "password", "authenticated": True}
        set_cookie = r_login.headers.get("set-cookie", "")
        assert "chesscoach_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "samesite=lax" in set_cookie.lower()
        cookie_val = client.cookies.get("chesscoach_session")
        assert cookie_val

        # Authenticated requests succeed
        assert client.get("/api/auth/status").json() == {
            "auth_mode": "password",
            "authenticated": True,
        }
        assert client.get("/api/accounts").status_code == 200
        assert client.get("/api/coach/status").status_code == 200

        # Logout clears cookie and revokes browser session
        r_logout = client.post("/api/auth/logout", headers={"Origin": TEST_ORIGIN})
        assert r_logout.status_code == 200
        assert r_logout.json() == {"auth_mode": "password", "authenticated": False}
        assert client.get("/api/accounts").status_code == 401

    # Rotating AUTH_PASSWORD_HASH or AUTH_SESSION_SECRET invalidates old cookie immediately
    rotated_app = _build_app(
        session_factory,
        _make_password_settings(passphrase="RotatedPassphrase9999!", cookie_secure=False),
    )
    with TestClient(rotated_app) as client_rotated:
        client_rotated.cookies.set("chesscoach_session", cookie_val)
        assert client_rotated.get("/api/accounts").status_code == 401
        assert client_rotated.get("/api/auth/status").json() == {
            "auth_mode": "password",
            "authenticated": False,
        }


def test_csrf_origin_defense_and_cors_preflight_order(
    session_factory: sessionmaker[Session],
) -> None:
    settings = _make_password_settings(cors_origins="https://app.example.com")
    app = _build_app(session_factory, settings)

    with TestClient(app) as client:
        # Cross-origin POST rejected with 403
        bad = client.post(
            "/api/auth/login",
            json={"password": TEST_PASSPHRASE},
            headers={"Origin": "https://evil.example"},
        )
        assert bad.status_code == 403
        assert bad.json()["detail"]["code"] == "csrf_origin_rejected"

        # Missing Origin, Referer, and Sec-Fetch-Site rejected with 403
        missing = client.post("/api/auth/login", json={"password": TEST_PASSPHRASE})
        assert missing.status_code == 403

        # Sec-Fetch-Site: same-origin fallback accepted when Origin/Referer omitted
        sfs = client.post(
            "/api/auth/login",
            json={"password": TEST_PASSPHRASE},
            headers={"Sec-Fetch-Site": "same-origin"},
        )
        assert sfs.status_code == 200

        # CORS preflight OPTIONS handled by outermost CORSMiddleware (not 401 from AuthMiddleware)
        opt = client.options(
            "/api/accounts",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert opt.status_code == 200
        assert opt.headers.get("access-control-allow-origin") == "https://app.example.com"


def test_rate_limiting_lockout_and_trusted_proxy_spoof_immunity(
    session_factory: sessionmaker[Session],
) -> None:
    settings = _make_password_settings(rate_limit_max=3, trusted_proxies="127.0.0.1,172.16.0.0/12")
    app = _build_app(session_factory, settings)

    with TestClient(app) as client:
        # TestClient peer is "testclient" (untrusted) -> spoofed X-Forwarded-For is ignored!
        for i in range(3):
            resp = client.post(
                "/api/auth/login",
                json={"password": "wrong-password"},
                headers={
                    "Origin": TEST_ORIGIN,
                    "X-Forwarded-For": f"198.51.100.{i + 10}",
                },
            )
            assert resp.status_code == 401

        # 4th attempt is locked out even with a brand new spoofed X-Forwarded-For header!
        locked = client.post(
            "/api/auth/login",
            json={"password": TEST_PASSPHRASE},
            headers={
                "Origin": TEST_ORIGIN,
                "X-Forwarded-For": "203.0.113.99",
            },
        )
        assert locked.status_code == 429
        assert int(locked.headers["retry-after"]) >= 1
        assert locked.json()["detail"]["code"] == "rate_limited"
        assert locked.json()["detail"]["retry_after_sec"] >= 1
