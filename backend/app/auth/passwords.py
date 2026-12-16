"""Zero-dependency scrypt password hashing & verification with $-free .env format."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from typing import Literal

DEFAULT_SCRYPT_N = 16384  # 2**14 (~16 MiB)
DEFAULT_SCRYPT_R = 8
DEFAULT_SCRYPT_P = 1
DEFAULT_SALT_BYTES = 16
DERIVED_KEY_BYTES = 32
MIN_SCRYPT_N = 16384
MAX_SCRYPT_N = 32768
MIN_SCRYPT_R = 8
MAX_SCRYPT_R = 16
MIN_SCRYPT_P = 1
MAX_SCRYPT_P = 4
MIN_SALT_BYTES = 16
MAX_SALT_BYTES = 64
MAX_SCRYPT_MEMORY_BUDGET = 32 * 1024 * 1024  # 128 * n * r <= 32 MiB
SCRYPT_MAXMEM = 64 * 1024 * 1024  # 64 MiB OpenSSL headroom above 32 MiB budget
MAX_PASSWORD_LENGTH = 256

_PHC_PARAMS_RE = re.compile(r"^n=(\d+),r=(\d+),p=(\d+)$")
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class PasswordHashRecord:
    algorithm: Literal["scrypt"]
    n: int
    r: int
    p: int
    salt: bytes
    derived_key: bytes


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(encoded: str) -> bytes:
    if not encoded or not _B64URL_RE.match(encoded):
        raise ValueError("Invalid base64url segment in password hash.")
    padded = encoded + ("=" * (-len(encoded) % 4))
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception as exc:
        raise ValueError("Invalid base64url segment in password hash.") from exc


def _is_power_of_two(value: int) -> bool:
    return value > 0 and (value & (value - 1)) == 0


def _validate_scrypt_params(n: int, r: int, p: int) -> None:
    if not _is_power_of_two(n) or not (MIN_SCRYPT_N <= n <= MAX_SCRYPT_N):
        raise ValueError(
            f"scrypt n={n} must be a power of 2 in [{MIN_SCRYPT_N}, {MAX_SCRYPT_N}]."
        )
    if not (MIN_SCRYPT_R <= r <= MAX_SCRYPT_R):
        raise ValueError(f"scrypt r={r} must be in [{MIN_SCRYPT_R}, {MAX_SCRYPT_R}].")
    if not (MIN_SCRYPT_P <= p <= MAX_SCRYPT_P):
        raise ValueError(f"scrypt p={p} must be in [{MIN_SCRYPT_P}, {MAX_SCRYPT_P}].")
    if 128 * n * r > MAX_SCRYPT_MEMORY_BUDGET:
        raise ValueError(
            f"scrypt memory cost 128*n*r exceeds maximum {MAX_SCRYPT_MEMORY_BUDGET} bytes."
        )


def parse_password_hash(encoded: str) -> PasswordHashRecord:
    """Parse and strictly validate a serialized scrypt password hash.

    Supports canonical $-free colon format `scrypt:<n>:<r>:<p>:<salt>:<dk>`
    and optional PHC-style `scrypt$n=<n>,r=<r>,p=<p>$<salt>$<dk>`.
    """
    raw = (encoded or "").strip()
    if not raw:
        raise ValueError("AUTH_PASSWORD_HASH must be non-empty.")

    if raw.startswith("scrypt:"):
        parts = raw.split(":")
        if len(parts) != 6:
            raise ValueError(
                "Malformed AUTH_PASSWORD_HASH: expected scrypt:<n>:<r>:<p>:<salt>:<dk>."
            )
        _, n_str, r_str, p_str, salt_b64, dk_b64 = parts
    elif raw.startswith("scrypt$") or raw.startswith("$scrypt$"):
        trimmed = raw[1:] if raw.startswith("$") else raw
        parts = trimmed.split("$")
        if len(parts) != 4 or parts[0] != "scrypt":
            raise ValueError("Malformed PHC scrypt AUTH_PASSWORD_HASH.")
        match = _PHC_PARAMS_RE.match(parts[1])
        if not match:
            raise ValueError("Malformed scrypt parameters in AUTH_PASSWORD_HASH.")
        n_str, r_str, p_str = match.group(1), match.group(2), match.group(3)
        salt_b64, dk_b64 = parts[2], parts[3]
    else:
        raise ValueError("Unsupported AUTH_PASSWORD_HASH format; expected scrypt.")

    try:
        n = int(n_str)
        r = int(r_str)
        p = int(p_str)
    except ValueError as exc:
        raise ValueError("Non-integer scrypt parameters in AUTH_PASSWORD_HASH.") from exc

    _validate_scrypt_params(n, r, p)

    salt = _b64url_decode(salt_b64)
    derived_key = _b64url_decode(dk_b64)

    if not (MIN_SALT_BYTES <= len(salt) <= MAX_SALT_BYTES):
        raise ValueError(
            f"scrypt salt length {len(salt)} must be between {MIN_SALT_BYTES} and {MAX_SALT_BYTES}."
        )
    if len(derived_key) != DERIVED_KEY_BYTES:
        raise ValueError(f"scrypt derived key must be exactly {DERIVED_KEY_BYTES} bytes.")

    return PasswordHashRecord(
        algorithm="scrypt",
        n=n,
        r=r,
        p=p,
        salt=salt,
        derived_key=derived_key,
    )


def hash_password(
    password: str,
    *,
    n: int = DEFAULT_SCRYPT_N,
    r: int = DEFAULT_SCRYPT_R,
    p: int = DEFAULT_SCRYPT_P,
) -> str:
    """Hash a plaintext passphrase into canonical $-free colon-delimited scrypt format."""
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Passphrase length must be between 1 and {MAX_PASSWORD_LENGTH} chars.")
    _validate_scrypt_params(n, r, p)
    salt = secrets.token_bytes(DEFAULT_SALT_BYTES)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        maxmem=SCRYPT_MAXMEM,
        dklen=DERIVED_KEY_BYTES,
    )
    encoded = f"scrypt:{n}:{r}:{p}:{_b64url_encode(salt)}:{_b64url_encode(dk)}"
    parse_password_hash(encoded)
    return encoded


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify plaintext password against stored scrypt hash in constant time."""
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        return False
    try:
        record = parse_password_hash(encoded_hash)
    except ValueError:
        return False

    candidate = hashlib.scrypt(
        password.encode("utf-8"),
        salt=record.salt,
        n=record.n,
        r=record.r,
        p=record.p,
        maxmem=SCRYPT_MAXMEM,
        dklen=DERIVED_KEY_BYTES,
    )
    return hmac.compare_digest(candidate, record.derived_key)
