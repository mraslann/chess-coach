"""Single-source-of-truth trusted-proxy parsing & bounded sliding-window login rate limiter."""

from __future__ import annotations

import ipaddress
import math
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
MAX_TRACKED_IPS = 10_000


def parse_trusted_proxies(raw: str) -> tuple[IPNetwork, ...]:
    """Parse comma-separated IP/CIDR entries into IPNetwork objects; raise on invalid input."""
    networks: list[IPNetwork] = []
    for token in (raw or "").split(","):
        cleaned = token.strip()
        if not cleaned:
            continue
        try:
            networks.append(ipaddress.ip_network(cleaned, strict=False))
        except ValueError as exc:
            raise ValueError(f"Invalid CIDR/IP in AUTH_TRUSTED_PROXIES: {cleaned!r}") from exc
    return tuple(networks)


def is_trusted_proxy_ip(host: str | None, trusted_proxies: tuple[IPNetwork, ...]) -> bool:
    """Return True iff host is a valid IP address belonging to any trusted proxy network."""
    if not host or not trusted_proxies:
        return False
    try:
        addr = ipaddress.ip_address(host.strip())
    except ValueError:
        return False
    return any(addr in net for net in trusted_proxies)


def extract_client_ip(request: Any, trusted_proxies: tuple[IPNetwork, ...]) -> str:
    """Extract client IP using right-to-left X-Forwarded-For peeling only from trusted peers."""
    peer_host = getattr(getattr(request, "client", None), "host", None) or "unknown"
    if not is_trusted_proxy_ip(peer_host, trusted_proxies):
        return peer_host

    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if not xff:
        return peer_host

    hops = [part.strip() for part in xff.split(",") if part.strip()]
    for hop in reversed(hops):
        if not is_trusted_proxy_ip(hop, trusted_proxies):
            return hop
    return hops[0] if hops else peer_host


def normalize_origin(raw: str | None) -> str | None:
    """Normalize an origin/URL string into `scheme://host[:non-default-port]` or None."""
    text = (raw or "").strip()
    if not text or text.lower() == "null":
        return None
    parsed = urlparse(text)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def extract_effective_origin(request: Any, trusted_proxies: tuple[IPNetwork, ...]) -> str | None:
    """Compute effective request target origin from peer/proxy headers (single source of truth)."""
    peer_host = getattr(getattr(request, "client", None), "host", None)
    trusted = is_trusted_proxy_ip(peer_host, trusted_proxies)

    scheme = (getattr(getattr(request, "url", None), "scheme", None) or "http").lower()
    if trusted:
        xf_proto = (request.headers.get("x-forwarded-proto") or "").strip()
        if xf_proto:
            first_proto = xf_proto.split(",")[0].strip().lower()
            if first_proto in {"http", "https"}:
                scheme = first_proto

    host = ""
    if trusted:
        xf_host = (request.headers.get("x-forwarded-host") or "").strip()
        if xf_host:
            host = xf_host.split(",")[0].strip()
    if not host:
        host = (request.headers.get("host") or "").strip()
    if not host:
        return None

    return normalize_origin(f"{scheme}://{host}")


class LoginRateLimiter:
    """Thread-safe, memory-bounded per-IP sliding-window lockout tracker for failed logins."""

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        window_sec: int = 900,
        max_tracked_ips: int = MAX_TRACKED_IPS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self.max_tracked_ips = max_tracked_ips
        self._clock = clock
        self._lock = threading.Lock()
        self.entries: dict[str, deque[float]] = {}

    def _prune_locked(self, client_ip: str, now: float) -> deque[float] | None:
        dq = self.entries.get(client_ip)
        if dq is None:
            return None
        cutoff = now - self.window_sec
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if not dq:
            self.entries.pop(client_ip, None)
            return None
        return dq

    def _sweep_if_full_locked(self, now: float) -> None:
        if len(self.entries) < self.max_tracked_ips:
            return
        cutoff = now - self.window_sec
        expired = [ip for ip, dq in self.entries.items() if not dq or dq[-1] <= cutoff]
        for ip in expired:
            self.entries.pop(ip, None)
        while len(self.entries) >= self.max_tracked_ips:
            oldest_ip = min(self.entries, key=lambda ip: self.entries[ip][-1])
            self.entries.pop(oldest_ip, None)

    def check(self, client_ip: str) -> tuple[bool, int]:
        """Return `(allowed, retry_after_sec)` BEFORE running password hashing."""
        with self._lock:
            now = self._clock()
            dq = self._prune_locked(client_ip, now)
            if dq is None or len(dq) < self.max_attempts:
                return True, 0
            retry_after = max(1, math.ceil(dq[0] + self.window_sec - now))
            return False, retry_after

    def record_failure(self, client_ip: str) -> None:
        """Record a failed login timestamp for client_ip."""
        with self._lock:
            now = self._clock()
            dq = self._prune_locked(client_ip, now)
            if dq is None:
                self._sweep_if_full_locked(now)
                dq = deque()
                self.entries[client_ip] = dq
            dq.append(now)

    def reset(self, client_ip: str) -> None:
        """Clear failure history upon successful login."""
        with self._lock:
            self.entries.pop(client_ip, None)


class SlidingWindowRateLimiter:
    """Thread-safe, memory-bounded general sliding-window rate limiter (Spec 011)."""

    def __init__(
        self,
        *,
        max_requests: int,
        window_sec: int,
        max_tracked_keys: int = MAX_TRACKED_IPS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_sec = max(1, int(window_sec))
        self.max_tracked_keys = max_tracked_keys
        self._clock = clock
        self._lock = threading.Lock()
        self.entries: dict[str, deque[float]] = {}

    def _prune_locked(self, key: str, now: float) -> deque[float] | None:
        dq = self.entries.get(key)
        if dq is None:
            return None
        cutoff = now - self.window_sec
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if not dq:
            self.entries.pop(key, None)
            return None
        return dq

    def _sweep_if_full_locked(self, now: float) -> None:
        if len(self.entries) < self.max_tracked_keys:
            return
        cutoff = now - self.window_sec
        expired = [k for k, dq in self.entries.items() if not dq or dq[-1] <= cutoff]
        for k in expired:
            self.entries.pop(k, None)
        while len(self.entries) >= self.max_tracked_keys:
            oldest_key = min(self.entries, key=lambda k: self.entries[k][-1])
            self.entries.pop(oldest_key, None)

    def consume(self, key: str) -> tuple[bool, int]:
        """Consume one request slot for `key`, returning `(allowed, retry_after_sec)`."""
        with self._lock:
            now = self._clock()
            dq = self._prune_locked(key, now)
            if dq is not None and len(dq) >= self.max_requests:
                retry_after = max(1, math.ceil(dq[0] + self.window_sec - now))
                return False, retry_after
            if dq is None:
                self._sweep_if_full_locked(now)
                dq = deque()
                self.entries[key] = dq
            dq.append(now)
            return True, 0
