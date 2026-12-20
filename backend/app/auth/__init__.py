"""Personal authentication package & fail-closed startup configuration validation."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.auth.byok_crypto import validate_byok_master_key
from app.auth.passwords import parse_password_hash
from app.auth.rate_limit import parse_trusted_proxies

if TYPE_CHECKING:
    from app.config import Settings

_COOKIE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SECRET_PLACEHOLDER_MARKERS = (
    "changeme",
    "replace-me",
    "replace_me",
    "placeholder",
    "example",
    "secret",
)


def _validate_session_secret(settings: Settings) -> None:
    secret = (settings.auth_session_secret or "").strip()
    if len(secret) < 32:
        raise ValueError(
            f"AUTH_MODE={settings.auth_mode} requires AUTH_SESSION_SECRET with at least "
            "32 characters. Generate one with: python -m app.auth_cli generate-secret"
        )

    secret_lower = secret.lower()
    if any(marker in secret_lower for marker in _SECRET_PLACEHOLDER_MARKERS):
        raise ValueError(
            "AUTH_SESSION_SECRET appears to contain a placeholder value. "
            "Generate a random secret with: python -m app.auth_cli generate-secret"
        )


def validate_auth_settings(settings: Settings) -> None:
    """Validate HTTP authentication configuration fail-closed inside create_app().

    Intentionally NOT invoked inside Settings.__init__ so non-HTTP processes
    (`worker`, `alembic`, `auth_cli`) do not require HTTP auth secrets.
    """
    if not _COOKIE_NAME_RE.match(settings.auth_cookie_name or ""):
        raise ValueError(
            "AUTH_COOKIE_NAME must match ^[A-Za-z0-9_-]{1,64}$."
        )

    parse_trusted_proxies(settings.auth_trusted_proxies)

    if (settings.byok_encryption_key or "").strip():
        validate_byok_master_key(settings.byok_encryption_key or "")

    if settings.auth_mode == "local":
        return

    if settings.auth_mode == "password":
        raw_hash = (settings.auth_password_hash or "").strip()
        if not raw_hash:
            raise ValueError(
                "AUTH_MODE=password requires AUTH_PASSWORD_HASH. "
                "Generate one with: python -m app.auth_cli hash-password"
            )
        parse_password_hash(raw_hash)
        _validate_session_secret(settings)
        return

    if settings.auth_mode == "multiuser":
        _validate_session_secret(settings)
        if (settings.admin_password_hash or "").strip():
            parse_password_hash(settings.admin_password_hash or "")
        return
