"""Respectful Chess.com Published-Data API HTTP adapter (FR-011 to FR-014, Principle VII)."""

from __future__ import annotations

import asyncio
import re
import time
import weakref
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.config import USER_AGENT_WARNING_MESSAGE, Settings
from app.ingestion.base import (
    ArchiveFetchResult,
    ArchiveInfo,
    PlayerProfile,
    sanitize_chesscom_web_url,
)

_ARCHIVE_YM_RE = re.compile(r"/games/(\d{4})/(\d{2})/?$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_MAX_RETRY_AFTER_SEC = 60.0
_MAX_SAME_ORIGIN_REDIRECTS = 3
_REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})


class _SharedOutboundPacer:
    """Process-wide outbound Chess.com request pacer shared across all user syncs."""

    def __init__(self) -> None:
        self._locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )
        self._last_request_at: float | None = None

    def get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[loop] = lock
        return lock

    async def wait_slot(
        self,
        *,
        min_interval: float,
        sleep_fn: Callable[[float], Awaitable[None]],
        monotonic_fn: Callable[[], float],
    ) -> None:
        if self._last_request_at is not None and min_interval > 0.0:
            wait_for = min_interval - (monotonic_fn() - self._last_request_at)
            if wait_for > 0.0:
                await sleep_fn(wait_for)

    def mark_sent(self, monotonic_fn: Callable[[], float]) -> None:
        self._last_request_at = monotonic_fn()


_GLOBAL_CHESSCOM_PACER = _SharedOutboundPacer()


class ChessComError(Exception):
    """Base error for Chess.com ingestion adapter."""


class UserAgentNotConfiguredError(ChessComError):
    """Raised when CHESSCOM_USER_AGENT is empty or contains placeholder contact info."""


class InvalidUsernameError(ChessComError):
    """Raised when submitted username is empty or contains invalid characters."""


class PlayerNotFoundError(ChessComError):
    """Raised when Chess.com returns 404 for a username."""


class RateLimitExceededError(ChessComError):
    """Raised when Chess.com returns 429 and bounded retries are exhausted."""


class UpstreamServiceError(ChessComError):
    """Raised when Chess.com returns persistent 5xx or network failures."""


def normalize_chesscom_username(username: str) -> str:
    cleaned = (username or "").strip()
    if not cleaned or not _USERNAME_RE.match(cleaned):
        raise InvalidUsernameError(
            "Enter a valid Chess.com username (letters, numbers, underscores, or hyphens)."
        )
    return cleaned.lower()


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
        if seconds >= 0.0:
            return min(seconds, _MAX_RETRY_AFTER_SEC)
    except ValueError:
        return None
    return None


def _extract_display_username(
    payload: dict[str, Any], submitted_username: str, normalized_username: str
) -> str:
    profile_url = payload.get("url")
    if isinstance(profile_url, str) and "/member/" in profile_url:
        member_slug = profile_url.rsplit("/member/", 1)[-1].strip("/")
        if member_slug.lower() == normalized_username:
            return member_slug

    api_username = payload.get("username")
    if isinstance(api_username, str) and api_username.strip().lower() == normalized_username:
        submitted_clean = submitted_username.strip()
        # Preserve submitted casing if API returned all-lowercase and user supplied mixed case
        if api_username == normalized_username and submitted_clean != normalized_username:
            return submitted_clean
        return api_username.strip()

    return submitted_username.strip()


def _parse_json_response(response: httpx.Response, context: str) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamServiceError(
            f"Invalid JSON response from Chess.com while {context}."
        ) from exc


class ChessComAdapter:
    """Serial, rate-limited, cache-aware Chess.com Published-Data API client."""

    platform: str = "chesscom"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
        base_backoff_sec: float = 1.0,
        timeout_sec: float = 20.0,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._base_backoff_sec = base_backoff_sec
        self._timeout_sec = timeout_sec
        self._use_global_pacer = (
            transport is None and sleep_fn is asyncio.sleep and monotonic_fn is time.monotonic
        )
        self._request_lock = asyncio.Lock()
        self._last_request_at: float | None = None
        self._client: httpx.AsyncClient | None = None

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self._transport,
            timeout=self._timeout_sec,
            follow_redirects=False,
        )

    async def __aenter__(self) -> ChessComAdapter:
        if self._client is None:
            self._client = self._build_client()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._client is not None:
            client = self._client
            self._client = None
            await client.aclose()

    def _backoff_delay(self, attempt: int) -> float:
        return self._base_backoff_sec * (2**attempt)

    def _pub_url(self, path: str) -> str:
        return f"{self._settings.chesscom_api_base_url.rstrip('/')}{path}"

    def _matches_api_origin(self, candidate_url: str) -> bool:
        """Verify candidate_url has the exact scheme, host, and port of chesscom_api_base_url."""
        cleaned = (candidate_url or "").strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return False
        try:
            base = urlparse(self._settings.chesscom_api_base_url.strip())
            cand = urlparse(cleaned)
        except ValueError:
            return False
        if not base.scheme or not base.hostname:
            return False
        if cand.username is not None or cand.password is not None:
            return False
        return (
            cand.scheme.lower() == base.scheme.lower()
            and (cand.hostname or "").lower() == base.hostname.lower()
            and cand.port == base.port
        )

    def _is_allowed_archive_url(self, archive_url: str) -> bool:
        if not self._matches_api_origin(archive_url):
            return False
        path = urlparse(archive_url).path
        return path.startswith("/pub/player/") and bool(_ARCHIVE_YM_RE.search(path))

    def ensure_user_agent_configured(self) -> str:
        """Guard outbound requests when User-Agent is missing or still a placeholder."""
        if not self._settings.is_user_agent_configured():
            raise UserAgentNotConfiguredError(USER_AGENT_WARNING_MESSAGE)
        return self._settings.chesscom_user_agent.strip()

    async def _execute_request_loop(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: dict[str, str],
    ) -> httpx.Response:
        max_retries = self._settings.chesscom_max_retries
        min_interval = self._settings.chesscom_min_request_interval_sec

        current_url = url
        redirects_followed = 0

        for attempt in range(max_retries + 1):
            lock = (
                _GLOBAL_CHESSCOM_PACER.get_lock()
                if self._use_global_pacer
                else self._request_lock
            )
            async with lock:
                if self._use_global_pacer:
                    await _GLOBAL_CHESSCOM_PACER.wait_slot(
                        min_interval=min_interval,
                        sleep_fn=self._sleep,
                        monotonic_fn=self._monotonic,
                    )
                elif self._last_request_at is not None and min_interval > 0.0:
                    wait_for = min_interval - (self._monotonic() - self._last_request_at)
                    if wait_for > 0.0:
                        await self._sleep(wait_for)

                try:
                    response = await client.get(current_url, headers=headers)
                    if self._use_global_pacer:
                        _GLOBAL_CHESSCOM_PACER.mark_sent(self._monotonic)
                    else:
                        self._last_request_at = self._monotonic()
                except httpx.RequestError as exc:
                    if self._use_global_pacer:
                        _GLOBAL_CHESSCOM_PACER.mark_sent(self._monotonic)
                    else:
                        self._last_request_at = self._monotonic()
                    if attempt < max_retries:
                        await self._sleep(self._backoff_delay(attempt))
                        continue
                    raise UpstreamServiceError(
                        f"Network error contacting Chess.com after {max_retries + 1} attempts: "
                        f"{exc}"
                    ) from exc

            status_code = response.status_code

            if status_code in _REDIRECT_STATUS_CODES:
                location = (response.headers.get("location") or "").strip()
                resolved_target = urljoin(current_url, location) if location else ""
                if (
                    not resolved_target
                    or not self._matches_api_origin(resolved_target)
                    or redirects_followed >= _MAX_SAME_ORIGIN_REDIRECTS
                ):
                    raise UpstreamServiceError(
                        "Chess.com returned an unsafe or excessive redirect."
                    )
                current_url = resolved_target
                redirects_followed += 1
                continue

            if status_code == 429:
                if attempt < max_retries:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    delay = (
                        retry_after
                        if retry_after is not None
                        else self._backoff_delay(attempt)
                    )
                    await self._sleep(delay)
                    continue
                raise RateLimitExceededError(
                    "Chess.com rate limit (HTTP 429) exceeded after retries. "
                    "Already-synced archives have been saved; try Sync Now again shortly."
                )

            if status_code >= 500:
                if attempt < max_retries:
                    await self._sleep(self._backoff_delay(attempt))
                    continue
                raise UpstreamServiceError(
                    f"Chess.com returned HTTP {status_code} after retries."
                )

            return response

        raise UpstreamServiceError("Chess.com request failed unexpectedly.")

    async def _request_with_pacing_and_retry(
        self,
        url: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        user_agent = self.ensure_user_agent_configured()
        headers = {
            "User-Agent": user_agent,
            "Accept": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)

        if self._client is not None:
            return await self._execute_request_loop(self._client, url, headers)

        async with self._build_client() as client:
            return await self._execute_request_loop(client, url, headers)

    async def validate_player(self, username: str) -> PlayerProfile:
        normalized = normalize_chesscom_username(username)
        url = self._pub_url(f"/pub/player/{normalized}")

        response = await self._request_with_pacing_and_retry(url)
        if response.status_code == 404:
            raise PlayerNotFoundError(
                f"Chess.com username '{username.strip()}' could not be found."
            )
        if response.status_code >= 400:
            raise UpstreamServiceError(
                f"Unexpected HTTP {response.status_code} from Chess.com while verifying username."
            )

        data = _parse_json_response(response, "verifying username")
        if not isinstance(data, dict):
            raise UpstreamServiceError(
                "Unexpected non-object JSON payload from Chess.com while verifying username."
            )
        display_username = _extract_display_username(data, username, normalized)
        profile_url = sanitize_chesscom_web_url(data.get("url"))
        return PlayerProfile(
            platform=self.platform,
            normalized_username=normalized,
            display_username=display_username,
            profile_url=profile_url,
        )

    async def list_archives(self, normalized_username: str) -> list[ArchiveInfo]:
        url = self._pub_url(f"/pub/player/{normalized_username}/games/archives")

        response = await self._request_with_pacing_and_retry(url)
        if response.status_code == 404:
            raise PlayerNotFoundError(
                f"Chess.com archives for '{normalized_username}' could not be found."
            )
        if response.status_code >= 400:
            raise UpstreamServiceError(
                f"Unexpected HTTP {response.status_code} fetching Chess.com archive index."
            )

        payload = _parse_json_response(response, "fetching archive index")
        raw_archives = payload.get("archives", []) if isinstance(payload, dict) else []

        seen_urls: set[str] = set()
        archives: list[ArchiveInfo] = []
        for entry in raw_archives:
            if not isinstance(entry, str):
                continue
            archive_url = entry.strip()
            if not archive_url or archive_url in seen_urls:
                continue
            if not self._is_allowed_archive_url(archive_url):
                continue
            match = _ARCHIVE_YM_RE.search(urlparse(archive_url).path)
            if not match:
                continue
            year, month = int(match.group(1)), int(match.group(2))
            if not (1990 <= year <= 2100 and 1 <= month <= 12):
                continue
            seen_urls.add(archive_url)
            archives.append(ArchiveInfo(archive_url=archive_url, year=year, month=month))

        # Newest-to-oldest so recent games appear first (FR-013)
        archives.sort(key=lambda item: (item.year, item.month), reverse=True)
        return archives

    async def fetch_archive(
        self,
        archive_url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> ArchiveFetchResult:
        if not self._is_allowed_archive_url(archive_url):
            raise UpstreamServiceError("Refusing to fetch archive from an unexpected host or path.")

        extra_headers: dict[str, str] = {}
        if etag:
            extra_headers["If-None-Match"] = etag
        if last_modified:
            extra_headers["If-Modified-Since"] = last_modified

        response = await self._request_with_pacing_and_retry(
            archive_url,
            extra_headers=extra_headers,
        )

        resp_etag = response.headers.get("etag")
        resp_last_modified = response.headers.get("last-modified")

        if response.status_code == 304:
            return ArchiveFetchResult(
                archive_url=archive_url,
                not_modified=True,
                raw_games=[],
                etag=resp_etag or etag,
                last_modified=resp_last_modified or last_modified,
            )

        if response.status_code >= 400:
            raise UpstreamServiceError(
                f"Unexpected HTTP {response.status_code} fetching archive {archive_url}."
            )

        payload = _parse_json_response(response, f"fetching archive {archive_url}")
        raw_games = payload.get("games", []) if isinstance(payload, dict) else []
        if not isinstance(raw_games, list):
            raw_games = []

        return ArchiveFetchResult(
            archive_url=archive_url,
            not_modified=False,
            raw_games=raw_games,
            etag=resp_etag,
            last_modified=resp_last_modified,
        )
