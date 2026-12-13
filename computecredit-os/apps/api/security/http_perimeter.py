"""HTTP security-header perimeter and bounded principal rate limiter.

Pure ASGI middlewares so WebSocket and lifespan scopes pass through untouched
without response buffering.
"""

from __future__ import annotations

from collections import OrderedDict, deque
import json
import math
import os
import threading
import time
from typing import Any, Callable

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_BASE_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (
        b"content-security-policy",
        b"default-src 'none'; frame-ancestors 'none'",
    ),
)

_HSTS_HEADER: tuple[bytes, bytes] = (
    b"strict-transport-security",
    b"max-age=63072000; includeSubDomains",
)


def _hsts_enabled() -> bool:
    return (
        os.getenv("COMPUTECREDIT_MODE") == "production"
        or os.getenv("ENABLE_HSTS") == "1"
    )


class SecurityHeadersMiddleware:
    """Pure ASGI middleware that injects institutional HTTP security headers.

    WebSocket and lifespan scopes pass through untouched without buffering.
    Existing response headers of the same name are preserved.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in raw_headers}
                for name, value in _BASE_SECURITY_HEADERS:
                    if name not in present:
                        raw_headers.append((name, value))
                        present.add(name)
                if _hsts_enabled() and _HSTS_HEADER[0] not in present:
                    raw_headers.append(_HSTS_HEADER)
                message = {**message, "headers": raw_headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class PrincipalRateLimiter:
    """Thread-safe / async-safe bounded sliding-window rate limiter.

    Tracks per-key request timestamps within ``window_seconds`` and bounds
    memory to at most ``max_buckets`` distinct keys by evicting expired buckets
    first and then the least-recently-used buckets.
    """

    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        *,
        max_buckets: int = 10_000,
    ) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if max_buckets <= 0:
            raise ValueError("max_buckets must be positive")
        self.max_requests = int(max_requests)
        self.window_seconds = int(window_seconds)
        self.max_buckets = int(max_buckets)
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    @property
    def bucket_count(self) -> int:
        with self._lock:
            return len(self._buckets)

    def _evict_for_capacity(self, cutoff: float) -> None:
        expired = [
            key
            for key, timestamps in self._buckets.items()
            if not timestamps or timestamps[-1] <= cutoff
        ]
        for key in expired:
            del self._buckets[key]
        while len(self._buckets) >= self.max_buckets:
            self._buckets.popitem(last=False)

    def check(self, key: str, *, now: float | None = None) -> tuple[bool, int]:
        """Record a request attempt for ``key`` and return ``(allowed, retry_after_seconds)``."""
        ts = time.monotonic() if now is None else float(now)
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is not None:
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                self._buckets.move_to_end(key)
            else:
                if len(self._buckets) >= self.max_buckets:
                    self._evict_for_capacity(cutoff)
                bucket = deque()
                self._buckets[key] = bucket

            if len(bucket) >= self.max_requests:
                remaining = (bucket[0] + self.window_seconds) - ts
                retry_after = max(1, math.ceil(remaining))
                return False, retry_after

            bucket.append(ts)
            return True, 0


def _parse_non_negative_int(raw: str | None, default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return max(0, value)


def _header_map(scope: Scope) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw_name, raw_value in scope.get("headers", []):
        name = raw_name.decode("latin-1").lower()
        if name not in headers:
            headers[name] = raw_value.decode("latin-1").strip()
    return headers


def _extract_rate_limit_key(scope: Scope) -> str:
    method = str(scope.get("method", "POST")).upper()
    headers = _header_map(scope)
    state: dict[str, Any] = scope.get("state") or {}

    workspace_id = (
        state.get("workspace_id")
        or headers.get("x-workspace-id")
        or os.getenv("COMPUTECREDIT_WORKSPACE_ID")
        or "default"
    )
    client = scope.get("client")
    client_ip = str(client[0]) if client and client[0] else "unknown"
    actor = (
        state.get("actor")
        or headers.get("x-actor")
        or headers.get("x-test-actor")
        or client_ip
    )
    return f"{method}:{workspace_id}:{actor}"


def effective_per_worker_limit(max_requests: int, workers: int) -> int:
    """Split a global rate-limit budget evenly across Uvicorn worker processes."""
    if max_requests <= 0:
        return 0
    return max(1, int(max_requests) // max(1, int(workers)))


class RateLimitMiddleware:
    """Pure ASGI middleware enforcing per-principal rate limits on POST requests.

    Activates ONLY when ``max_requests > 0`` (reading
    ``COMPUTECREDIT_RATE_LIMIT_MAX`` with default ``0`` when not explicitly
    supplied), so existing test suites are never throttled unless configured.
    When ``UVICORN_WORKERS > 1`` and using env configuration, the global budget
    is divided evenly per worker so multi-worker scaling does not multiply burst.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_requests: int | None = None,
        window_seconds: int | None = None,
        max_buckets: int = 10_000,
        limiter: PrincipalRateLimiter | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.app = app
        self._explicit_limiter = limiter
        self._explicit_max_requests = max_requests
        self._explicit_window_seconds = window_seconds
        self._max_buckets = max_buckets
        self._clock = clock
        self._config_lock = threading.Lock()
        self._cached_config: tuple[int, int] | None = None
        self._cached_limiter: PrincipalRateLimiter | None = None

        if limiter is None and max_requests is not None and max_requests > 0:
            win = window_seconds if window_seconds is not None else 60
            self._cached_config = (max_requests, win)
            self._cached_limiter = PrincipalRateLimiter(
                max_requests=max_requests,
                window_seconds=win,
                max_buckets=max_buckets,
            )

    def _active_limiter(self) -> PrincipalRateLimiter | None:
        if self._explicit_limiter is not None:
            return self._explicit_limiter
        if self._explicit_max_requests is not None:
            return self._cached_limiter

        max_req = _parse_non_negative_int(
            os.getenv("COMPUTECREDIT_RATE_LIMIT_MAX"), 0
        )
        if max_req <= 0:
            return None
        workers = max(1, _parse_non_negative_int(os.getenv("UVICORN_WORKERS"), 1))
        per_worker_max = effective_per_worker_limit(max_req, workers)
        win_sec = (
            self._explicit_window_seconds
            if self._explicit_window_seconds is not None
            else max(
                1,
                _parse_non_negative_int(
                    os.getenv("COMPUTECREDIT_RATE_LIMIT_WINDOW_SECONDS"), 60
                ),
            )
        )
        cfg = (per_worker_max, win_sec)
        with self._config_lock:
            if self._cached_config != cfg or self._cached_limiter is None:
                self._cached_config = cfg
                self._cached_limiter = PrincipalRateLimiter(
                    max_requests=per_worker_max,
                    window_seconds=win_sec,
                    max_buckets=self._max_buckets,
                )
            return self._cached_limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if str(scope.get("method", "")).upper() != "POST":
            await self.app(scope, receive, send)
            return

        limiter = self._active_limiter()
        if limiter is None:
            await self.app(scope, receive, send)
            return

        key = _extract_rate_limit_key(scope)
        now = self._clock() if self._clock is not None else None
        allowed, retry_after = limiter.check(key, now=now)
        limit_header = (
            b"x-ratelimit-limit",
            str(limiter.max_requests).encode("ascii"),
        )
        if not allowed:
            body = json.dumps({"detail": "Rate limit exceeded"}).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"retry-after", str(retry_after).encode("ascii")),
                        limit_header,
                    ],
                }
            )
            await send(
                {
                    "type": "http.response.body",
                    "body": body,
                    "more_body": False,
                }
            )
            return

        async def send_with_limit(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                raw_headers.append(limit_header)
                message = {**message, "headers": raw_headers}
            await send(message)

        await self.app(scope, receive, send_with_limit)
