"""GET /platform: how the platform itself is doing (signature move 7, R13). Owner: Tomal (first version by Sayem).

Measured here: this API copy (process id and uptime), the database (a timed ping and the file size) and the
job queue (jobs by status, and how long the oldest waiting job has waited). The worker heartbeat and the AI
breaker come from GET /ready once they exist.
TODO(Tomal): the three alerts with firing and clearing history, and the dead-man's switch (PLAN.md section 10.3).
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends

from cha_bagan import __version__
from cha_bagan.adapters.store.sqlite import Store

from ..store import get_store

router = APIRouter(tags=["platform"])

STARTED_AT = datetime.now(UTC)
_STARTED = time.monotonic()
JOB_STATES = ("queued", "running", "done", "failed")


def _age_s(iso: str | None, now: datetime) -> float | None:
    if not iso:
        return None
    try:
        at = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return round(max(0.0, (now - at).total_seconds()), 1)


def _db_bytes(store: Store) -> int | None:
    files = [store.path, store.path.with_name(store.path.name + "-wal")]
    sizes = [f.stat().st_size for f in files if f.is_file()]
    return sum(sizes) if sizes else None


@router.get("/platform")
def platform_status(store: Store = Depends(get_store)) -> dict[str, Any]:
    now = datetime.now(UTC)
    started = time.perf_counter()
    db_ok = store.ping()
    ping_ms = round((time.perf_counter() - started) * 1000, 1)

    jobs = store.job_summary() if db_ok else {}
    queued = jobs.get("queued", {})
    return {
        "at": now.isoformat(),
        "api": {
            "pid": os.getpid(),
            "version": __version__,
            "started_at": STARTED_AT.isoformat(),
            "uptime_s": round(time.monotonic() - _STARTED),
        },
        "db": {"ok": db_ok, "ping_ms": ping_ms, "size_bytes": _db_bytes(store)},
        "queue": {
            **{state: jobs.get(state, {}).get("count", 0) for state in JOB_STATES},
            "oldest_queued_age_s": _age_s(queued.get("oldest_queued_at"), now),
        },
    }
