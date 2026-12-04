"""Health, readiness and identity. Owner: Tomal."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from cha_bagan.paths import fixtures_dir

from ..identity import Identity, get_identity

router = APIRouter(tags=["platform"])


@router.get("/health")
def health() -> dict[str, str]:
    """The process is alive. It says nothing about its dependencies."""
    return {"status": "ok"}


@router.get("/ready")
def ready() -> JSONResponse:
    """Can this copy do useful work? 503 when it cannot, so the load balancer skips it.

    TODO(Tomal): add the database, the worker heartbeat age and the AI breaker state.
    """
    fixtures_ok = fixtures_dir().is_dir()
    checks = {
        "fixtures": "ok" if fixtures_ok else "missing",
        "db": "not_configured",
        "worker_heartbeat_age_s": None,
        "llm_breaker": "not_configured",
        "telemetry": "fixture",
    }
    return JSONResponse(status_code=200 if fixtures_ok else 503, content={"ready": fixtures_ok, "checks": checks})


@router.get("/whoami")
def whoami(identity: Identity = Depends(get_identity)) -> dict[str, str]:
    """The identity the API sees for this request. Used by the role switcher."""
    return {"actor": identity.actor, "role": identity.role.value}
