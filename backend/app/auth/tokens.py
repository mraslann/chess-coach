"""Single-use hashed auth token & email normalization helpers (Spec 011)."""

from __future__ import annotations

import hashlib
import re
import secrets

from app.auth.passwords import hash_password

MIN_MULTIUSER_PASSWORD_LENGTH = 8
MAX_MULTIUSER_PASSWORD_LENGTH = 256

_EMAIL_FORMAT_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

# Pre-computed dummy scrypt hash used to equalize timing when login email does not exist.
DUMMY_SCRYPT_HASH = hash_password("chesscoach-dummy-anti-enumeration-secret")


def normalize_email(raw: str | None) -> str | None:
    """Normalize and validate an email address; return lowercase string or None."""
    cleaned = (raw or "").strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_FORMAT_RE.match(cleaned):
        return None
    return cleaned


def generate_single_use_token() -> tuple[str, str]:
    """Generate `(raw_token, sha256_hex_digest)` — only the digest is stored in Postgres."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw_token: str) -> str:
    """Return canonical lowercase SHA-256 hex digest of a raw single-use token."""
    return hashlib.sha256((raw_token or "").strip().encode("utf-8")).hexdigest()
