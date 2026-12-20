"""Authenticated at-rest encryption & SSRF URL validation for user BYOK LLM credentials."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken

_BLOCKED_HOST_SUFFIXES = (".local", ".localhost", ".internal", ".arpa")


class ByokCryptoError(ValueError):
    """Raised when BYOK encryption/decryption or key configuration fails."""


class ByokUrlValidationError(ValueError):
    """Raised when a user-supplied BYOK base URL fails HTTPS/SSRF validation."""


def generate_byok_key() -> str:
    """Generate a fresh URL-safe base64 32-byte Fernet encryption key."""
    return Fernet.generate_key().decode("ascii")


def _build_fernet(master_key: str) -> Fernet:
    cleaned = (master_key or "").strip()
    if not cleaned:
        raise ByokCryptoError("BYOK encryption key is not configured.")
    try:
        return Fernet(cleaned.encode("ascii"))
    except Exception as exc:
        raise ByokCryptoError("BYOK encryption key is invalid.") from exc


def validate_byok_master_key(master_key: str) -> None:
    """Validate that a configured BYOK_ENCRYPTION_KEY is a valid Fernet key."""
    _build_fernet(master_key)


def encrypt_api_key(plaintext: str, master_key: str) -> str:
    """Encrypt a user-supplied LLM API key using authenticated Fernet encryption."""
    cleaned = (plaintext or "").strip()
    if not cleaned:
        raise ByokCryptoError("API key must not be empty.")
    if len(cleaned) > 512:
        raise ByokCryptoError("API key exceeds maximum allowed length.")
    fernet = _build_fernet(master_key)
    return fernet.encrypt(cleaned.encode("utf-8")).decode("ascii")


def decrypt_api_key(ciphertext: str, master_key: str) -> str:
    """Decrypt a stored BYOK API key; raises ByokCryptoError on mismatch or corruption."""
    fernet = _build_fernet(master_key)
    try:
        raw = fernet.decrypt((ciphertext or "").strip().encode("ascii"))
    except (InvalidToken, ValueError) as exc:
        raise ByokCryptoError("Unable to decrypt stored API key.") from exc
    return raw.decode("utf-8")


def mask_key_hint(plaintext: str) -> str:
    """Return a non-sensitive key hint (last 4 characters only when length >= 8)."""
    cleaned = (plaintext or "").strip()
    if len(cleaned) < 8:
        return "****"
    return f"...{cleaned[-4:]}"


def _is_public_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return bool(
        addr.is_global
        and not addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_reserved
        and not addr.is_unspecified
    )


def validate_byok_base_url(raw_url: str, *, resolve_dns: bool = True) -> str:
    """Validate an OpenAI-compatible BYOK base URL strictly against SSRF & plaintext HTTP."""
    cleaned = (raw_url or "").strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ByokUrlValidationError("Enter a valid HTTPS API base URL.")
    if len(cleaned) > 500:
        raise ByokUrlValidationError("API base URL is too long.")

    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise ByokUrlValidationError("Enter a valid HTTPS API base URL.") from exc

    if parsed.scheme.lower() != "https":
        raise ByokUrlValidationError("Custom API base URL must use https://.")
    if parsed.username is not None or parsed.password is not None:
        raise ByokUrlValidationError("Custom API base URL must not include credentials.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ByokUrlValidationError("Custom API base URL must include a valid hostname.")
    if host == "localhost" or any(host.endswith(suffix) for suffix in _BLOCKED_HOST_SUFFIXES):
        raise ByokUrlValidationError("Local or internal hostnames are not allowed.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
    except ValueError:
        is_literal_ip = False
    else:
        is_literal_ip = True

    if is_literal_ip:
        if not _is_public_ip(host):
            raise ByokUrlValidationError("Private, loopback, or link-local IPs are not allowed.")
        return cleaned.rstrip("/")

    if resolve_dns:
        port = parsed.port or 443
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ByokUrlValidationError(
                "Could not resolve custom API base URL hostname."
            ) from exc
        if not infos:
            raise ByokUrlValidationError("Could not resolve custom API base URL hostname.")
        for info in infos:
            resolved_ip = str(info[4][0])
            if not _is_public_ip(resolved_ip):
                raise ByokUrlValidationError(
                    "Custom API base URL resolves to a private or non-public IP address."
                )

    return cleaned.rstrip("/")
