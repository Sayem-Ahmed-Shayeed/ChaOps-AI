"""Runs: load a scenario and look at what was loaded. Owner: Tomal."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from cha_bagan.adapters.fixtures.catalog import find_scenario
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.runs import start_run
from cha_bagan.app.settings import slo_config
from cha_bagan.core.models import Reading, Run, to_jsonable

from ..errors import not_found, validation_error
from ..identity import OPERATORS, Identity, check_role, get_identity
from ..store import get_store

router = APIRouter(tags=["runs"])


class RunRequest(BaseModel):
    scenario: str
    reading: Reading | None = None


def _summary(store: Store, run: Run) -> dict[str, Any]:
    return to_jsonable(run) | {
        "counts": store.counts(run.run_id),
        "analysis": store.job_status(run.run_id),
        "incident_ids": store.incident_ids(run.run_id),
        "reason": store.job_reason(run.run_id),
    }


@router.post("/runs", status_code=201)
def create_run(
    body: RunRequest,
    identity: Identity = Depends(get_identity),
    store: Store = Depends(get_store),
) -> dict[str, str]:
    # Validation order: fields, then identifiers, then role
    reading = body.reading or slo_config(store).reading
    info = find_scenario(body.scenario, reading.value)
    if info is None:
        raise not_found("scenario", body.scenario)
    if info.part == "agentic":
        raise validation_error("scenario", f"{body.scenario!r} is a model fault test, not a telemetry run")
    check_role(identity, OPERATORS)
    return {"run_id": start_run(store, info), "status": "queued"}


@router.get("/runs")
def list_runs(store: Store = Depends(get_store)) -> list[dict[str, Any]]:
    return [_summary(store, run) for run in store.runs()]


@router.get("/runs/{run_id}")
def get_run(run_id: str, store: Store = Depends(get_store)) -> dict[str, Any]:
    run = store.get_run(run_id)
    if run is None:
        raise not_found("run", run_id)
    return _summary(store, run)
