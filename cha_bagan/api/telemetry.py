"""The API's own request counts (R13), per process, for GET /metrics and the platform page. Owner: Tomal."""

from __future__ import annotations

import math
import threading
import time
from collections import Counter, deque

from fastapi import FastAPI, Request

_lock = threading.Lock()
requests: Counter[tuple[str, str, int]] = Counter()  # (method, route template, status) -> count
seconds: Counter[tuple[str, str]] = Counter()  # (method, route template) -> total seconds
RECENT = 1000
recent_ms: deque[float] = deque(maxlen=RECENT)  # how long each of the last RECENT requests took, in ms
QUANTILES = (50, 80, 95, 99)


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def count(request: Request, call_next):
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", None) or "unmatched"
            with _lock:
                requests[(request.method, route, status)] += 1
                took = time.perf_counter() - started
                seconds[(request.method, route)] += took
                recent_ms.append(took * 1000)


def percentile(sorted_ms: list[float], p: float) -> float:
    """Nearest rank: the smallest value with at least p% of the values at or below it."""
    return sorted_ms[max(0, math.ceil(p / 100 * len(sorted_ms)) - 1)]


def latency() -> dict[str, float | int | None]:
    """p50, p80, p95 and p99 of the last RECENT requests, measured inside the API (no network), in ms."""
    with _lock:
        values = sorted(recent_ms)
    out: dict[str, float | int | None] = {"window": len(values)}
    for q in QUANTILES:
        out[f"p{q}_ms"] = round(percentile(values, q), 1) if values else None
    out["max_ms"] = round(values[-1], 1) if values else None
    return out


def totals() -> dict[str, object]:
    with _lock:
        total = sum(requests.values())
        server_errors = sum(n for (_, _, status), n in requests.items() if status >= 500)
    return {"requests": total, "server_errors": server_errors, "latency": latency()}


def snapshot() -> tuple[dict[tuple[str, str, int], int], dict[tuple[str, str], float]]:
    with _lock:
        return dict(requests), dict(seconds)
