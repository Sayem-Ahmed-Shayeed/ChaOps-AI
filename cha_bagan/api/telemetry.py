"""The API's own request counts (R13), per process, for GET /metrics and the platform page. Owner: Tomal."""

from __future__ import annotations

import threading
import time
from collections import Counter

from fastapi import FastAPI, Request

_lock = threading.Lock()
requests: Counter[tuple[str, str, int]] = Counter()  # (method, route template, status) -> count
seconds: Counter[tuple[str, str]] = Counter()  # (method, route template) -> total seconds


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
                seconds[(request.method, route)] += time.perf_counter() - started


def totals() -> dict[str, int]:
    with _lock:
        total = sum(requests.values())
        server_errors = sum(n for (_, _, status), n in requests.items() if status >= 500)
    return {"requests": total, "server_errors": server_errors}


def snapshot() -> tuple[dict[tuple[str, str, int], int], dict[tuple[str, str], float]]:
    with _lock:
        return dict(requests), dict(seconds)
