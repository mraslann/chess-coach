"""Respectful Lichess Public API HTTP adapter (NDJSON streaming, incremental since cursor)."""

from __future__ import annotations

import asyncio
import json
import re
import time
import weakref
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlencode, urljoin, urlparse

import httpx

from app.config import Settings
from app.ingestion.base import PlayerProfile, sanitize_lichess_web_url
from app.ingestion.chesscom import (
    InvalidUsernameError,
    PlayerNotFoundError,
    RateLimitExceededError,
    UpstreamServiceError,
)

_LICHESS_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,30}$")
_MAX_RETRY_AFTER_SEC = 60.0
_MAX_SAME_ORIGIN_REDIRECTS = 3
_REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
_STANDARD_PERF_TYPES = "ultraBullet,bullet,blitz,rapid,classical,correspondence"


def normalize_lichess_username(username: str) -> str:
    cleaned = (username or "").strip()
    if not cleaned or not _LICHESS_USERNAME_RE.match(cleaned):
        raise InvalidUsernameError(
            "Enter a valid Lichess username (2–30 letters, numbers, underscores, or hyphens)."
        )
    return cleaned.lower()


class _SharedLichessPacer:
    """Process-wide outbound Lichess request pacer shared across concurrent user syncs."""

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


_GLOBAL_LICHESS_PACER = _SharedLichessPacer()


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


class LichessAdapter:
    """Respectful, SSRF-locked public Lichess API client (zero OAuth required)."""

    platform: str = "lichess"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
        base_backoff_sec: float = 2.0,
        timeout_sec: float = 60.0,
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

    async def __aenter__(self) -> LichessAdapter:
        if self._client is None:
            self._client = self._build_client()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._client is not None:
            client = self._client
            self._client = None
            await client.aclose()

    def _api_url(self, path: str) -> str:
        return f"{self._settings.lichess_api_base_url.rstrip('/')}{path}"

    def _matches_api_origin(self, candidate_url: str) -> bool:
        cleaned = (candidate_url or "").strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return False
        try:
            base = urlparse(self._settings.lichess_api_base_url.strip())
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

    def _user_agent(self) -> str:
        ua = (self._settings.chesscom_user_agent or "").strip()
        return ua or "ChessCoach/0.1"

    async def _request_with_pacing_and_retry(
        self,
        url: str,
        *,
        accept: str = "application/json",
    ) -> httpx.Response:
        if not self._matches_api_origin(url):
            raise UpstreamServiceError("Refusing to fetch Lichess URL from an unexpected host.")

        headers = {
            "User-Agent": self._user_agent(),
            "Accept": accept,
        }
        max_retries = self._settings.lichess_max_retries
        min_interval = self._settings.lichess_min_request_interval_sec
        client = self._client
        owned_client = False
        if client is None:
            client = self._build_client()
            owned_client = True

        try:
            current_url = url
            redirects = 0
            for attempt in range(max_retries + 1):
                lock = (
                    _GLOBAL_LICHESS_PACER.get_lock()
                    if self._use_global_pacer
                    else self._request_lock
                )
                async with lock:
                    if self._use_global_pacer:
                        await _GLOBAL_LICHESS_PACER.wait_slot(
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
                            _GLOBAL_LICHESS_PACER.mark_sent(self._monotonic)
                        else:
                            self._last_request_at = self._monotonic()
                    except httpx.RequestError as exc:
                        if self._use_global_pacer:
                            _GLOBAL_LICHESS_PACER.mark_sent(self._monotonic)
                        else:
                            self._last_request_at = self._monotonic()
                        if attempt < max_retries:
                            await self._sleep(self._base_backoff_sec * (2**attempt))
                            continue
                        raise UpstreamServiceError(
                            f"Network error contacting Lichess after {max_retries + 1} attempts."
                        ) from exc

                code = response.status_code
                if code in _REDIRECT_STATUS_CODES:
                    loc = (response.headers.get("location") or "").strip()
                    resolved = urljoin(current_url, loc) if loc else ""
                    if (
                        not resolved
                        or not self._matches_api_origin(resolved)
                        or redirects >= _MAX_SAME_ORIGIN_REDIRECTS
                    ):
                        raise UpstreamServiceError(
                            "Lichess returned an unsafe or excessive redirect."
                        )
                    current_url = resolved
                    redirects += 1
                    continue

                if code == 429:
                    if attempt < max_retries:
                        retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                        await self._sleep(
                            retry_after
                            if retry_after is not None
                            else max(3.0, self._base_backoff_sec * (2**attempt))
                        )
                        continue
                    raise RateLimitExceededError(
                        "Lichess rate limit (HTTP 429) exceeded. "
                        "Please wait a minute and try Sync again."
                    )

                if code >= 500:
                    if attempt < max_retries:
                        await self._sleep(self._base_backoff_sec * (2**attempt))
                        continue
                    raise UpstreamServiceError(f"Lichess returned HTTP {code} after retries.")

                return response

            raise UpstreamServiceError("Lichess request failed unexpectedly.")
        finally:
            if owned_client:
                await client.aclose()

    async def validate_player(self, username: str) -> PlayerProfile:
        normalized = normalize_lichess_username(username)
        url = self._api_url(f"/api/user/{normalized}")
        response = await self._request_with_pacing_and_retry(url, accept="application/json")
        if response.status_code == 404:
            raise PlayerNotFoundError(
                f"Lichess username '{username.strip()}' could not be found."
            )
        if response.status_code >= 400:
            raise UpstreamServiceError(
                f"Unexpected HTTP {response.status_code} from Lichess while verifying username."
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise UpstreamServiceError("Invalid JSON response from Lichess.") from exc
        if not isinstance(data, dict) or data.get("disabled") or data.get("closed"):
            raise PlayerNotFoundError(
                f"Lichess account '{username.strip()}' is closed or unavailable."
            )
        display_username = str(data.get("username") or username.strip()).strip()
        raw_profile_url = data.get("url")
        if not isinstance(raw_profile_url, str) or not raw_profile_url.strip():
            raw_profile_url = f"https://lichess.org/@/{display_username}"
        return PlayerProfile(
            platform="lichess",
            normalized_username=normalized,
            display_username=display_username,
            profile_url=sanitize_lichess_web_url(raw_profile_url),
        )

    async def fetch_games_ndjson(
        self,
        normalized_username: str,
        *,
        since_ms: int | None = None,
        max_games: int | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch Lichess public games as parsed NDJSON dicts (newest first)."""
        params: dict[str, str | int] = {
            "pgnInJson": "true",
            "clocks": "true",
            "opening": "true",
            "perfType": _STANDARD_PERF_TYPES,
            "sort": "dateDesc",
        }
        if since_ms is not None and since_ms > 0:
            params["since"] = int(since_ms)
        if max_games is not None and max_games > 0:
            params["max"] = int(max_games)

        url = self._api_url(f"/api/games/user/{normalized_username}?{urlencode(params)}")
        response = await self._request_with_pacing_and_retry(
            url, accept="application/x-ndjson"
        )
        if response.status_code == 404:
            raise PlayerNotFoundError(
                f"Lichess user '{normalized_username}' could not be found."
            )
        if response.status_code >= 400:
            raise UpstreamServiceError(
                f"Unexpected HTTP {response.status_code} fetching Lichess games."
            )

        games: list[dict[str, Any]] = []
        for raw_line in response.text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                games.append(obj)
        return games
