"""Incidents, their history and the evidence behind them. Owner: Tomal."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.catalog import current_catalog, incident_catalog_block
from cha_bagan.core.events import EventType
from cha_bagan.core.models import to_jsonable

from ..errors import not_found
from ..store import get_store

router = APIRouter(tags=["incidents"])


@router.get("/incidents")
def list_incidents(
    status: str | None = None,
    severity: str | None = None,
    service: str | None = None,
    store: Store = Depends(get_store),
) -> list[dict[str, Any]]:
    return store.incidents(status=status, severity=severity, service=service)


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: str, store: Store = Depends(get_store)) -> dict[str, Any]:
    incident = store.incident(incident_id)
    if incident is None:
        raise not_found("incident", incident_id)
    block = incident_catalog_block(current_catalog(store), incident)
    return incident if block is None else incident | {"catalog": block}  # no key at all while the catalog is off


@router.get("/incidents/{incident_id}/trajectory")
def trajectory(incident_id: str, store: Store = Depends(get_store)) -> list[dict[str, Any]]:
    """The agent's steps, in order, for the replay."""
    if store.incident(incident_id) is None:
        raise not_found("incident", incident_id)
    return [e.data for e in store.incident_events(incident_id) if e.event_type is EventType.AGENT_STEP]


@router.get("/history/{entity_id}")
def history(entity_id: str, store: Store = Depends(get_store)) -> list[dict[str, Any]]:
    events = store.history(entity_id)
    if not events:
        raise not_found("history", entity_id)
    return to_jsonable(events)


@router.get("/evidence/{run_id}/{evidence_id}")
def evidence(run_id: str, evidence_id: str, store: Store = Depends(get_store)) -> dict[str, Any]:
    record = store.evidence(run_id, evidence_id)
    if record is None:
        raise not_found(f"evidence record in run {run_id}", evidence_id)
    return to_jsonable(record)
