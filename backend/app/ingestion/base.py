"""Platform-neutral ingestion protocol and canonical parsed dataclasses (Spec 007 seam)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, Self
from urllib.parse import urlparse


def sanitize_chesscom_web_url(raw_url: str | None) -> str | None:
    """Allow only clean https://[*.]chess.com URLs without credentials or control characters."""
    if not isinstance(raw_url, str):
        return None
    cleaned = raw_url.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https":
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    host = (parsed.hostname or "").lower()
    if host != "chess.com" and not host.endswith(".chess.com"):
        return None
    return cleaned[:500]


def sanitize_lichess_web_url(raw_url: str | None) -> str | None:
    """Allow only clean https://lichess.org URLs without credentials or control characters."""
    if not isinstance(raw_url, str):
        return None
    cleaned = raw_url.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https":
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    host = (parsed.hostname or "").lower()
    if host != "lichess.org" and not host.endswith(".lichess.org"):
        return None
    return cleaned[:500]


@dataclass(frozen=True)
class PlayerProfile:
    platform: str
    normalized_username: str
    display_username: str
    profile_url: str | None = None


@dataclass(frozen=True)
class ArchiveInfo:
    archive_url: str
    year: int
    month: int


@dataclass(frozen=True)
class ArchiveFetchResult:
    archive_url: str
    not_modified: bool
    raw_games: list[dict[str, Any]] = field(default_factory=list)
    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class ParsedPly:
    ply_number: int
    side_to_move: str
    san: str
    uci: str
    fen: str
    clock_remaining_sec: float | None
    time_spent_sec: float | None


@dataclass(frozen=True)
class ParsedGame:
    platform: str
    external_game_id: str
    external_url: str
    played_at: datetime
    time_class: str
    time_control: str
    rated: bool
    rules: str
    initial_fen: str | None
    player_color: str
    white_username: str
    white_rating: int | None
    black_username: str
    black_rating: int | None
    player_result: str
    termination: str
    eco_code: str | None
    opening_name: str | None
    ply_count: int
    pgn: str
    plies: list[ParsedPly] = field(default_factory=list)
    opening_family_key: str = "unclassified"
    started_at: datetime | None = None


class PlatformAdapter(Protocol):
    """Protocol isolating external chess platform ingestion (Chess.com now, Lichess in Spec 007)."""

    platform: str

    async def __aenter__(self) -> Self: ...

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None: ...

    async def validate_player(self, username: str) -> PlayerProfile: ...

    async def list_archives(self, normalized_username: str) -> list[ArchiveInfo]: ...

    async def fetch_archive(
        self,
        archive_url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> ArchiveFetchResult: ...
