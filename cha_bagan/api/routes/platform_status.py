"""GET /platform: how the platform itself is doing (signature move 7, R13). Owner: Tomal (first version by Sayem).

Measured here: this API copy (process id and uptime), the database (a timed ping and the file size) and the
job queue (jobs by status, and how long the oldest waiting job has waited), and this copy's own request counts.
GET /alerts: the three alerts of app/alerts.py with their history. GET /metrics: all of it in the Prometheus
text format, so the platform can be scraped like any other service (R13).
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from cha_bagan import __version__
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app import alerts, watch
from cha_bagan.app.live_state import HEARTBEAT_KEY, LLM_BREAKER_KEY

from .. import telemetry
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
        "http": telemetry.totals(),
        "queue": {
            **{state: jobs.get(state, {}).get("count", 0) for state in JOB_STATES},
            "oldest_queued_age_s": _age_s(queued.get("oldest_queued_at"), now),
        },
        "watch": {"mode": watch.mode(store), "open_alerts": len(watch.snapshot(store)["open_alerts"])},
    }


@router.get("/alerts")
def platform_alerts(store: Store = Depends(get_store)) -> dict[str, Any]:
    return alerts.snapshot(store)


def _label(value: object) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(store: Store = Depends(get_store)) -> str:
    """The Prometheus text format (version 0.0.4)."""
    now = datetime.now(UTC)
    lines: list[str] = []

    def family(name: str, kind: str, help_text: str, samples: list[tuple[dict[str, object], float]]) -> None:
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            text = ",".join(f'{k}="{_label(v)}"' for k, v in labels.items())
            lines.append(f"{name}{{{text}}} {value}" if text else f"{name} {value}")

    db_ok = store.ping()
    family("chabagan_up", "gauge", "This API copy answers.", [({}, 1)])
    family("chabagan_uptime_seconds", "gauge", "Seconds since this API copy started.", [({}, round(time.monotonic() - _STARTED))])
    family("chabagan_db_up", "gauge", "1 when the database answers a ping.", [({}, int(db_ok))])
    requests, seconds = telemetry.snapshot()
    family("chabagan_http_requests_total", "counter", "Requests this API copy answered. route: the route template under /api.",
           [({"method": m, "route": r, "code": c}, n) for (m, r, c), n in sorted(requests.items())])
    family("chabagan_http_request_seconds_total", "counter", "Time spent answering, per route.",
           [({"method": m, "route": r}, round(t, 6)) for (m, r), t in sorted(seconds.items())])
    lat = telemetry.latency()
    at = [(q, lat[f"p{q}_ms"]) for q in telemetry.QUANTILES]
    family("chabagan_http_latency_seconds", "gauge",
           f"Answer time at each quantile over the last {telemetry.RECENT} requests, measured inside the API.",
           [({"quantile": q / 100}, round(ms / 1000, 6)) for q, ms in at if ms is not None])
    if db_ok:
        jobs = store.job_summary()
        family("chabagan_jobs", "gauge", "Analysis jobs by status.",
               [({"status": s}, jobs.get(s, {}).get("count", 0)) for s in JOB_STATES])
        waiting = _age_s(jobs.get("queued", {}).get("oldest_queued_at"), now)
        family("chabagan_queue_oldest_wait_seconds", "gauge", "How long the oldest waiting job has waited.",
               [({}, waiting or 0)])
        beat = store.get_state(HEARTBEAT_KEY)
        if beat is not None:
            family("chabagan_worker_heartbeat_age_seconds", "gauge", "Seconds since the worker's last heartbeat.",
                   [({}, round((now - beat[1]).total_seconds(), 1))])
        breaker = store.get_state(LLM_BREAKER_KEY)
        state = breaker[0].get("state", "closed") if breaker else "closed"
        family("chabagan_llm_breaker_state", "gauge", "The AI circuit breaker, one series per state.",
               [({"state": s}, int(s == state)) for s in ("closed", "open", "half_open")])
        by_status: dict[str, int] = {}
        for incident in store.incidents():
            by_status[incident.get("status", "?")] = by_status.get(incident.get("status", "?"), 0) + 1
        family("chabagan_incidents", "gauge", "Incidents by status.", [({"status": k}, v) for k, v in sorted(by_status.items())])
        family("chabagan_alert_firing", "gauge", "1 while the alert fires.",
               [({"alert": a.name}, int(a.firing)) for a in alerts.evaluate(store, now)])
    return "\n".join(lines) + "\n"
