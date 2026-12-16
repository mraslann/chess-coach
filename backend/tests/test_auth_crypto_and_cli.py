"""Unit tests for Spec 010 auth crypto primitives, proxy parsing, rate limiting, and CLI."""

from __future__ import annotations

import base64
import io
from types import SimpleNamespace

import pytest

from app.auth import validate_auth_settings
from app.auth.passwords import (
    DEFAULT_SCRYPT_N,
    DEFAULT_SCRYPT_P,
    DEFAULT_SCRYPT_R,
    MAX_PASSWORD_LENGTH,
    hash_password,
    parse_password_hash,
    verify_password,
)
from app.auth.rate_limit import (
    LoginRateLimiter,
    extract_client_ip,
    extract_effective_origin,
    parse_trusted_proxies,
)
from app.auth.session import (
    create_session_token,
    verify_session_token,
)
from app.auth_cli import main as auth_cli_main
from app.config import Settings

STRONG_SECRET = "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2"


class _FakeRequest:
    """Minimal ASGI request stub for pure trusted-proxy unit tests."""

    def __init__(
        self,
        *,
        client_host: str | None = "127.0.0.1",
        scheme: str = "http",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.client = SimpleNamespace(host=client_host) if client_host is not None else None
        self.url = SimpleNamespace(scheme=scheme)
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}


def test_password_hash_and_verify_colon_format() -> None:
    encoded = hash_password("correct-horse-battery-staple")
    assert encoded.startswith(f"scrypt:{DEFAULT_SCRYPT_N}:{DEFAULT_SCRYPT_R}:{DEFAULT_SCRYPT_P}:")
    assert "$" not in encoded

    parsed = parse_password_hash(encoded)
    assert parsed.algorithm == "scrypt"
    assert parsed.n == DEFAULT_SCRYPT_N
    assert parsed.r == DEFAULT_SCRYPT_R
    assert parsed.p == DEFAULT_SCRYPT_P
    assert len(parsed.salt) == 16
    assert len(parsed.derived_key) == 32

    assert verify_password("correct-horse-battery-staple", encoded) is True
    assert verify_password("wrong-passphrase", encoded) is False
    assert verify_password("", encoded) is False


def test_password_verify_rejects_oversized_password_before_kdf() -> None:
    encoded = hash_password("valid-passphrase-1234")
    oversized = "x" * (MAX_PASSWORD_LENGTH + 1)
    assert verify_password(oversized, encoded) is False


def test_password_parser_accepts_phc_dollar_format_compat() -> None:
    encoded = hash_password("compat-passphrase-1234")
    _, n_str, r_str, p_str, salt_b64, dk_b64 = encoded.split(":")
    phc = f"scrypt$n={n_str},r={r_str},p={p_str}${salt_b64}${dk_b64}"
    assert verify_password("compat-passphrase-1234", phc) is True
    assert verify_password("wrong", phc) is False


def test_password_parser_enforces_memory_and_work_factor_bounds() -> None:
    salt_b64 = base64.urlsafe_b64encode(b"0" * 16).decode("ascii").rstrip("=")
    dk_b64 = base64.urlsafe_b64encode(b"1" * 32).decode("ascii").rstrip("=")

    # Weak n < 16384 rejected
    with pytest.raises(ValueError):
        parse_password_hash(f"scrypt:8192:8:1:{salt_b64}:{dk_b64}")

    # Non-power-of-two n rejected
    with pytest.raises(ValueError):
        parse_password_hash(f"scrypt:20000:8:1:{salt_b64}:{dk_b64}")

    # Exceeding 32 MiB memory budget (128 * 32768 * 16 = 64 MiB > 32 MiB) rejected at startup
    with pytest.raises(ValueError):
        parse_password_hash(f"scrypt:32768:16:1:{salt_b64}:{dk_b64}")

    # n > 32768 rejected
    with pytest.raises(ValueError):
        parse_password_hash(f"scrypt:65536:8:1:{salt_b64}:{dk_b64}")

    # Short salt rejected
    short_salt = base64.urlsafe_b64encode(b"short").decode("ascii").rstrip("=")
    with pytest.raises(ValueError):
        parse_password_hash(f"scrypt:16384:8:1:{short_salt}:{dk_b64}")

    # Non-base64url characters rejected strictly
    with pytest.raises(ValueError):
        parse_password_hash(f"scrypt:16384:8:1:{salt_b64}!:{dk_b64}")

    # hash_password validates n/r/p BEFORE running scrypt
    with pytest.raises(ValueError):
        hash_password("valid-passphrase-1234", n=8192, r=8, p=1)
    with pytest.raises(ValueError):
        hash_password("valid-passphrase-1234", n=32768, r=16, p=1)


def test_session_token_sign_verify_expiry_and_revocation() -> None:
    pw_hash = hash_password("study-passphrase-1234")
    token = create_session_token(
        subject="local",
        secret=STRONG_SECRET,
        password_hash=pw_hash,
        ttl_days=30,
        now=1_700_000_000,
    )

    payload = verify_session_token(
        token,
        secret=STRONG_SECRET,
        password_hash=pw_hash,
        now=1_700_000_100,
    )
    assert payload is not None
    assert payload.version == 1
    assert payload.subject == "local"
    assert payload.expires_at == 1_700_000_000 + 30 * 86400

    # Expired token fails
    assert (
        verify_session_token(
            token,
            secret=STRONG_SECRET,
            password_hash=pw_hash,
            now=payload.expires_at + 1,
        )
        is None
    )

    # Rotating AUTH_SESSION_SECRET revokes token immediately
    assert (
        verify_session_token(
            token,
            secret=STRONG_SECRET + "-rotated",
            password_hash=pw_hash,
            now=1_700_000_100,
        )
        is None
    )

    # Rotating AUTH_PASSWORD_HASH revokes token immediately
    pw_hash_2 = hash_password("different-passphrase-9999")
    assert (
        verify_session_token(
            token,
            secret=STRONG_SECRET,
            password_hash=pw_hash_2,
            now=1_700_000_100,
        )
        is None
    )

    # Tampered signature or payload fails
    p_b64, sig_b64 = token.split(".")
    tampered = f"{p_b64}.{'A' * len(sig_b64)}"
    assert (
        verify_session_token(
            tampered,
            secret=STRONG_SECRET,
            password_hash=pw_hash,
            now=1_700_000_100,
        )
        is None
    )


def test_trusted_proxy_ip_peeling_and_effective_origin() -> None:
    trusted = parse_trusted_proxies("127.0.0.1,::1,172.16.0.0/12")

    # Direct untrusted peer attempting to spoof X-Forwarded-For -> ignored!
    spoof_req = _FakeRequest(
        client_host="203.0.113.50",
        scheme="http",
        headers={
            "host": "chess.example.com",
            "x-forwarded-for": "198.51.100.99",
            "x-forwarded-proto": "https",
            "x-forwarded-host": "spoofed.example.com",
        },
    )
    assert extract_client_ip(spoof_req, trusted) == "203.0.113.50"
    assert extract_effective_origin(spoof_req, trusted) == "http://chess.example.com"

    # Trusted proxy (Docker bridge Caddy) forwarding right-to-left chain + comma-separated proto
    proxy_req = _FakeRequest(
        client_host="172.18.0.4",
        scheme="http",
        headers={
            "host": "backend:8000",
            "x-forwarded-for": "1.2.3.4, 198.51.100.77, 172.18.0.2",
            "x-forwarded-proto": "https, http",
            "x-forwarded-host": "chess.example.com:443",
        },
    )
    assert extract_client_ip(proxy_req, trusted) == "198.51.100.77"
    assert extract_effective_origin(proxy_req, trusted) == "https://chess.example.com"


def test_rate_limiter_sliding_window_reset_and_bounded_memory() -> None:
    now = [1000.0]
    limiter = LoginRateLimiter(
        max_attempts=3,
        window_sec=60,
        max_tracked_ips=5,
        clock=lambda: now[0],
    )

    assert limiter.check("198.51.100.1") == (True, 0)
    limiter.record_failure("198.51.100.1")
    limiter.record_failure("198.51.100.1")
    assert limiter.check("198.51.100.1") == (True, 0)

    limiter.record_failure("198.51.100.1")
    allowed, retry_after = limiter.check("198.51.100.1")
    assert allowed is False
    assert retry_after == 60

    # Advancing time past window unlocks
    now[0] += 61.0
    assert limiter.check("198.51.100.1") == (True, 0)

    # Reset clears failures
    limiter.record_failure("198.51.100.2")
    limiter.record_failure("198.51.100.2")
    limiter.reset("198.51.100.2")
    assert "198.51.100.2" not in limiter.entries

    # Bounded memory cap never exceeds max_tracked_ips
    for i in range(20):
        limiter.record_failure(f"198.51.100.{i}")
    assert len(limiter.entries) <= 5


def test_fail_closed_validation_only_in_validate_auth_settings_not_settings_init() -> None:
    # Worker/CLI can instantiate Settings(auth_mode="password") without HTTP secrets
    s_missing = Settings(auth_mode="password", auth_password_hash=None, auth_session_secret=None)
    assert s_missing.auth_mode == "password"

    # Fail-closed validation catches missing hash/secret, weak secret, placeholder, malformed CIDR
    with pytest.raises(ValueError, match="AUTH_PASSWORD_HASH"):
        validate_auth_settings(s_missing)

    valid_hash = hash_password("valid-study-passphrase")

    with pytest.raises(ValueError, match="AUTH_SESSION_SECRET"):
        validate_auth_settings(
            Settings(
                auth_mode="password",
                auth_password_hash=valid_hash,
                auth_session_secret="too-short",
            )
        )

    with pytest.raises(ValueError, match="placeholder"):
        validate_auth_settings(
            Settings(
                auth_mode="password",
                auth_password_hash=valid_hash,
                auth_session_secret="changeme-please-replace-me-with-real-secret",
            )
        )

    with pytest.raises(ValueError, match="AUTH_TRUSTED_PROXIES"):
        validate_auth_settings(
            Settings(
                auth_mode="password",
                auth_password_hash=valid_hash,
                auth_session_secret=STRONG_SECRET,
                auth_trusted_proxies="not-a-valid-cidr/999",
            )
        )

    # Valid password-mode config passes cleanly
    validate_auth_settings(
        Settings(
            auth_mode="password",
            auth_password_hash=valid_hash,
            auth_session_secret=STRONG_SECRET,
        )
    )

    # Local mode needs zero secrets
    validate_auth_settings(Settings(auth_mode="local"))


def test_auth_cli_generate_secret_and_hash_password_stdin(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = auth_cli_main(["generate-secret"])
    assert rc == 0
    secret = capsys.readouterr().out.strip()
    assert len(secret) >= 32
    assert "$" not in secret

    # Too-short passphrase rejected
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    rc_short = auth_cli_main(["hash-password", "--stdin"])
    assert rc_short != 0
    assert "12" in capsys.readouterr().err

    # Valid passphrase outputs $-free scrypt hash
    monkeypatch.setattr("sys.stdin", io.StringIO("MyPersonalStudyPass123!\n"))
    rc_ok = auth_cli_main(["hash-password", "--stdin"])
    assert rc_ok == 0
    out_hash = capsys.readouterr().out.strip()
    assert out_hash.startswith("scrypt:16384:8:1:")
    assert "$" not in out_hash
    assert verify_password("MyPersonalStudyPass123!", out_hash) is True
