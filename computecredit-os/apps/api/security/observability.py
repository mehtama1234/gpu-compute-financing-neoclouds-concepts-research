"""Pure-ASGI structured JSON observability and request-latency telemetry middleware.

Never logs authorization headers, workspace assertions, or request/response bodies.
Exposes non-sensitive operational counters (uptime, request count, 5xx count, latency)
for /health/metrics scrapers.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from uuid import uuid4

logger = logging.getLogger("computecredit.http")
_VALID_REQ_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

_LOCK = threading.Lock()
_STARTED_AT = time.monotonic()
_COUNTERS: dict[str, int | float] = {
    "requests_total": 0,
    "errors_5xx_total": 0,
    "errors_4xx_total": 0,
    "latency_ms_sum": 0.0,
}


def get_metrics_snapshot() -> dict[str, int | float]:
    with _LOCK:
        total = int(_COUNTERS["requests_total"])
        avg_ms = round(float(_COUNTERS["latency_ms_sum"]) / total, 2) if total else 0.0
        return {
            "uptime_seconds": round(time.monotonic() - _STARTED_AT, 1),
            "requests_total": total,
            "errors_4xx_total": int(_COUNTERS["errors_4xx_total"]),
            "errors_5xx_total": int(_COUNTERS["errors_5xx_total"]),
            "avg_latency_ms": avg_ms,
        }


def reset_metrics_for_testing() -> None:
    with _LOCK:
        _COUNTERS["requests_total"] = 0
        _COUNTERS["errors_4xx_total"] = 0
        _COUNTERS["errors_5xx_total"] = 0
        _COUNTERS["latency_ms_sum"] = 0.0


def _resolve_request_id(headers: list[tuple[bytes, bytes]]) -> str:
    for name, value in headers:
        if name.lower() == b"x-request-id":
            raw = value.decode("latin-1", errors="ignore").strip()
            if _VALID_REQ_ID.match(raw):
                return raw
            break
    return str(uuid4())


class ObservabilityMiddleware:
    """Attach X-Request-ID + X-Response-Time-Ms and emit structured JSON logs."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        request_id = _resolve_request_id(scope.get("headers") or [])
        status_code = 500

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}
                if b"x-request-id" not in existing:
                    headers.append((b"x-request-id", request_id.encode("ascii")))
                headers.append((b"x-response-time-ms", f"{duration_ms:.2f}".encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            with _LOCK:
                _COUNTERS["requests_total"] = int(_COUNTERS["requests_total"]) + 1
                _COUNTERS["latency_ms_sum"] = float(_COUNTERS["latency_ms_sum"]) + duration_ms
                if status_code >= 500:
                    _COUNTERS["errors_5xx_total"] = int(_COUNTERS["errors_5xx_total"]) + 1
                elif status_code >= 400:
                    _COUNTERS["errors_4xx_total"] = int(_COUNTERS["errors_4xx_total"]) + 1

            if os.getenv("LOG_FORMAT") == "json":
                logger.info(
                    json.dumps(
                        {
                            "event": "http_request",
                            "request_id": request_id,
                            "method": scope.get("method", ""),
                            "path": scope.get("path", ""),
                            "status": status_code,
                            "duration_ms": duration_ms,
                        },
                        separators=(",", ":"),
                    )
                )
