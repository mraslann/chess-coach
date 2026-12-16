"""CLI helper for generating scrypt password hashes and session secrets.

Usage:
  python -m app.auth_cli hash-password [--stdin]
  python -m app.auth_cli generate-secret
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import sys
from collections.abc import Sequence

from app.auth.passwords import MAX_PASSWORD_LENGTH, hash_password

MIN_PASSPHRASE_LENGTH = 12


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.auth_cli",
        description="ChessCoach authentication credential generator.",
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

    args = parser.parse_args(argv)
    if args.command == "hash-password":
        return _cmd_hash_password(from_stdin=bool(args.stdin))
    if args.command == "generate-secret":
        return _cmd_generate_secret()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
