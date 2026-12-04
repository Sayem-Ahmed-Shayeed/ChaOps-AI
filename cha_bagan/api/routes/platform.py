"""Health, readiness and identity. Owner: Tomal."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.live_state import HEARTBEAT_KEY, LLM_BREAKER_KEY
from cha_bagan.paths import fixtures_dir

from ..identity import Identity, get_identity
from ..store import get_store

router = APIRouter(tags=["platform"])


@router.get("/health")
def health() -> dict[str, str]:
    """The process is alive. It says nothing about its dependencies."""
    return {"status": "ok"}


@router.get("/ready")
def ready(store: Store = Depends(get_store)) -> JSONResponse:
    """Can this copy do useful work? 503 when it cannot, so the load balancer skips it.

    Ready needs the fixtures and the database. The worker heartbeat (written every 2 s) and the AI breaker
    (saved after every analysis) are shown, not required: without a worker this copy still serves reads.
    `worker_heartbeat_age_s` is None until a worker has started. `llm_breaker` is "closed" until one opens.
    """
    fixtures_ok = fixtures_dir().is_dir()
    db_ok = store.ping()
    heartbeat = store.get_state(HEARTBEAT_KEY) if db_ok else None
    breaker = store.get_state(LLM_BREAKER_KEY) if db_ok else None
    now = datetime.now(UTC)
    checks = {
        "fixtures": "ok" if fixtures_ok else "missing",
        "db": "ok" if db_ok else "unreachable",
        "worker_heartbeat_age_s": round((now - heartbeat[1]).total_seconds(), 1) if heartbeat else None,
        "llm_breaker": breaker[0].get("state", "closed") if breaker else "closed",
        "telemetry": "fixture",
    }
    ok = fixtures_ok and db_ok
    return JSONResponse(status_code=200 if ok else 503, content={"ready": ok, "checks": checks})


@router.get("/whoami")
def whoami(identity: Identity = Depends(get_identity)) -> dict[str, str]:
    """The identity the API sees for this request. Used by the role switcher."""
    return {"actor": identity.actor, "role": identity.role.value}
