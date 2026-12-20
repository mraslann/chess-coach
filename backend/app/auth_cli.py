"""CLI helper for generating scrypt password hashes, secrets, BYOK keys & admin setup.

Usage:
  python -m app.auth_cli hash-password [--stdin]
  python -m app.auth_cli generate-secret
  python -m app.auth_cli generate-byok-key
  python -m app.auth_cli setup-admin --email you@example.com [--display-name "Your Name"] [--stdin]
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import sys
from collections.abc import Sequence

from app.auth.byok_crypto import generate_byok_key
from app.auth.passwords import MAX_PASSWORD_LENGTH, hash_password

MIN_PASSPHRASE_LENGTH = 12
MIN_MULTIUSER_PASSWORD_LENGTH = 8


def _cmd_hash_password(*, from_stdin: bool) -> int:
    if from_stdin:
        raw_line = sys.stdin.readline()
        password = raw_line.rstrip("\r\n")
    else:
        try:
            password = getpass.getpass("Passphrase (min 12 chars): ")
            confirm = getpass.getpass("Confirm passphrase: ")
        except (EOFError, KeyboardInterrupt):
            print("Aborted.", file=sys.stderr)
            return 1
        if password != confirm:
            print("Error: passphrases do not match.", file=sys.stderr)
            return 1

    if len(password) < MIN_PASSPHRASE_LENGTH:
        print(
            f"Error: passphrase must be at least {MIN_PASSPHRASE_LENGTH} characters.",
            file=sys.stderr,
        )
        return 1
    if len(password) > MAX_PASSWORD_LENGTH:
        print(
            f"Error: passphrase must be at most {MAX_PASSWORD_LENGTH} characters.",
            file=sys.stderr,
        )
        return 1

    print(hash_password(password))
    return 0


def _cmd_generate_secret() -> int:
    print(secrets.token_urlsafe(32))
    return 0


def _cmd_generate_byok_key() -> int:
    print(generate_byok_key())
    return 0


def _cmd_setup_admin(*, email: str, display_name: str | None, from_stdin: bool) -> int:
    cleaned_email = (email or "").strip().lower()
    if not cleaned_email or "@" not in cleaned_email:
        print("Error: enter a valid email address.", file=sys.stderr)
        return 1

    if from_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        try:
            password = getpass.getpass("Admin password (min 8 chars): ")
            confirm = getpass.getpass("Confirm admin password: ")
        except (EOFError, KeyboardInterrupt):
            print("Aborted.", file=sys.stderr)
            return 1
        if password != confirm:
            print("Error: passwords do not match.", file=sys.stderr)
            return 1

    if len(password) < MIN_MULTIUSER_PASSWORD_LENGTH:
        print(
            f"Error: password must be at least {MIN_MULTIUSER_PASSWORD_LENGTH} characters.",
            file=sys.stderr,
        )
        return 1
    if len(password) > MAX_PASSWORD_LENGTH:
        print(
            f"Error: password must be at most {MAX_PASSWORD_LENGTH} characters.",
            file=sys.stderr,
        )
        return 1

    from app.api import promote_or_create_admin
    from app.db import get_session_factory

    pw_hash = hash_password(password)
    session_factory = get_session_factory()
    with session_factory() as db:
        admin = promote_or_create_admin(
            db,
            email=cleaned_email,
            password_hash=pw_hash,
            display_name=display_name,
        )
    print(f"Admin ready: id={admin.id} email={admin.email} slug={admin.slug} role={admin.role}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.auth_cli",
        description="ChessCoach authentication & admin credential helper.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    hp = sub.add_parser(
        "hash-password",
        help="Generate a $-free scrypt hash for AUTH_PASSWORD_HASH (never accepts argv password).",
    )
    hp.add_argument(
        "--stdin",
        action="store_true",
        help="Read passphrase from first line of stdin instead of interactive prompt.",
    )

    sub.add_parser(
        "generate-secret",
        help="Generate a URL-safe 256-bit random secret for session or DB credentials.",
    )

    sub.add_parser(
        "generate-byok-key",
        help="Generate a Fernet encryption key for BYOK_ENCRYPTION_KEY.",
    )

    sa = sub.add_parser(
        "setup-admin",
        help="Promote the existing local owner (preserving all games) or create an admin account.",
    )
    sa.add_argument("--email", required=True, help="Admin login email address.")
    sa.add_argument("--display-name", default=None, help="Optional display name.")
    sa.add_argument(
        "--stdin",
        action="store_true",
        help="Read password from first line of stdin instead of interactive prompt.",
    )

    args = parser.parse_args(argv)
    if args.command == "hash-password":
        return _cmd_hash_password(from_stdin=bool(args.stdin))
    if args.command == "generate-secret":
        return _cmd_generate_secret()
    if args.command == "generate-byok-key":
        return _cmd_generate_byok_key()
    if args.command == "setup-admin":
        return _cmd_setup_admin(
            email=str(args.email),
            display_name=args.display_name,
            from_stdin=bool(args.stdin),
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
