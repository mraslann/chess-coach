"""Stateless HMAC-SHA256 signed session cookie creation, verification & HTTP cookie helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from fastapi import Response

    from app.config import Settings

TOKEN_VERSION: Literal[1] = 1
MULTIUSER_TOKEN_VERSION: Literal[2] = 2
CLOCK_SKEW_TOLERANCE_SEC = 60
MAX_TOKEN_BYTES = 1024
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class SessionTokenPayload:
    version: Literal[1]
    subject: str
    issued_at: int
    expires_at: int


@dataclass(frozen=True)
class MultiUserSessionPayload:
    version: Literal[2]
    user_id: int
    session_version: int
    issued_at: int
    expires_at: int


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(encoded: str) -> bytes:
    if not encoded or not _B64URL_RE.match(encoded):
        raise ValueError("Invalid base64url segment.")
    padded = encoded + ("=" * (-len(encoded) % 4))
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def derive_signing_key(*, secret: str, password_hash: str) -> bytes:
    """Derive a domain-separated key bound to BOTH session secret and password hash digest.

    Rotating either AUTH_SESSION_SECRET or AUTH_PASSWORD_HASH automatically invalidates
    all previously issued session cookies across all devices.
    """
    pw_digest = hashlib.sha256(password_hash.encode("utf-8")).digest()
    return hmac.new(
        secret.encode("utf-8"),
        b"chesscoach-session-v1:" + pw_digest,
        hashlib.sha256,
    ).digest()


def create_session_token(
    *,
    subject: str,
    secret: str,
    password_hash: str,
    ttl_days: int,
    now: int | None = None,
) -> str:
    """Create a signed stateless `<payload_b64url>.<sig_b64url>` session token."""
    cleaned_sub = subject.strip()
    if not (1 <= len(cleaned_sub) <= 64):
        raise ValueError("Session subject must be between 1 and 64 characters.")

    iat = int(time.time()) if now is None else int(now)
    exp = iat + int(ttl_days) * 86400
    payload_json = json.dumps(
        {"v": TOKEN_VERSION, "sub": cleaned_sub, "iat": iat, "exp": exp},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    payload_b64 = _b64url_encode(payload_json)

    signing_key = derive_signing_key(secret=secret, password_hash=password_hash)
    signature = hmac.new(signing_key, payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = _b64url_encode(signature)
    return f"{payload_b64}.{sig_b64}"


def verify_session_token(
    token: str | None,
    *,
    secret: str,
    password_hash: str,
    now: int | None = None,
) -> SessionTokenPayload | None:
    """Verify signature, schema, and expiry of a session token; return payload or None."""
    if not token or len(token) > MAX_TOKEN_BYTES or "." not in token:
        return None

    parts = token.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    if not payload_b64 or not sig_b64:
        return None

    try:
        provided_sig = _b64url_decode(sig_b64)
        payload_bytes = _b64url_decode(payload_b64)
    except Exception:
        return None

    signing_key = derive_signing_key(secret=secret, password_hash=password_hash)
    expected_sig = hmac.new(signing_key, payload_b64.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None

    try:
        data = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return None

    if not isinstance(data, dict):
        return None

    version = data.get("v")
    subject = data.get("sub")
    iat = data.get("iat")
    exp = data.get("exp")

    if (
        version != TOKEN_VERSION
        or not isinstance(subject, str)
        or not (1 <= len(subject) <= 64)
        or type(iat) is not int
        or type(exp) is not int
    ):
        return None

    current = int(time.time()) if now is None else int(now)
    if iat > current + CLOCK_SKEW_TOLERANCE_SEC:
        return None
    if exp <= current or exp < iat:
        return None

    return SessionTokenPayload(
        version=TOKEN_VERSION,
        subject=subject,
        issued_at=iat,
        expires_at=exp,
    )


def derive_multiuser_signing_key(*, secret: str) -> bytes:
    """Derive a domain-separated signing key for v2 multi-user session cookies."""
    return hmac.new(
        secret.encode("utf-8"),
        b"chesscoach-multiuser-session-v2",
        hashlib.sha256,
    ).digest()


def create_multiuser_session_token(
    *,
    user_id: int,
    session_version: int,
    secret: str,
    ttl_days: int,
    now: int | None = None,
) -> str:
    """Create a signed v2 session cookie bound to `(user_id, session_version)`."""
    if user_id < 1 or session_version < 1:
        raise ValueError("user_id and session_version must be positive integers.")

    iat = int(time.time()) if now is None else int(now)
    exp = iat + int(ttl_days) * 86400
    payload_json = json.dumps(
        {
            "v": MULTIUSER_TOKEN_VERSION,
            "uid": int(user_id),
            "sv": int(session_version),
            "iat": iat,
            "exp": exp,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    payload_b64 = _b64url_encode(payload_json)
    signing_key = derive_multiuser_signing_key(secret=secret)
    signature = hmac.new(signing_key, payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(signature)}"


def verify_multiuser_session_token(
    token: str | None,
    *,
    secret: str,
    now: int | None = None,
) -> MultiUserSessionPayload | None:
    """Verify a v2 multi-user session token's signature, schema, and expiry."""
    if not token or len(token) > MAX_TOKEN_BYTES or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    if not payload_b64 or not sig_b64:
        return None

    try:
        provided_sig = _b64url_decode(sig_b64)
        payload_bytes = _b64url_decode(payload_b64)
    except Exception:
        return None

    signing_key = derive_multiuser_signing_key(secret=secret)
    expected_sig = hmac.new(signing_key, payload_b64.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None

    try:
        data = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None

    version = data.get("v")
    uid = data.get("uid")
    sv = data.get("sv")
    iat = data.get("iat")
    exp = data.get("exp")

    if (
        version != MULTIUSER_TOKEN_VERSION
        or type(uid) is not int
        or uid < 1
        or type(sv) is not int
        or sv < 1
        or type(iat) is not int
        or type(exp) is not int
    ):
        return None

    current = int(time.time()) if now is None else int(now)
    if iat > current + CLOCK_SKEW_TOLERANCE_SEC:
        return None
    if exp <= current or exp < iat:
        return None

    return MultiUserSessionPayload(
        version=MULTIUSER_TOKEN_VERSION,
        user_id=uid,
        session_version=sv,
        issued_at=iat,
        expires_at=exp,
    )


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    """Attach host-only HttpOnly SameSite=Lax session cookie to an HTTP response."""
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_ttl_days * 86400,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """Clear the session cookie using identical scope/security attributes."""
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
    )
