"""The raw records behind a run: services, observations and revisions. Owner: Tomal."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from fastapi import APIRouter, Depends, Query

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.settings import slo_config
from cha_bagan.core.models import Outcome, RequestObservation, Run, to_jsonable
from cha_bagan.core.sli import compute_sli

from ..errors import not_found, validation_error
from ..store import get_store

router = APIRouter(tags=["observations"])


class Kind(StrEnum):
    REQUESTS = "requests"
    METRICS = "metrics"
    COUNTERS = "counters"
    LOGS = "logs"
    SPANS = "spans"
    REVISIONS = "revisions"
    CHANGES = "changes"


def _run(store: Store, run_id: str) -> Run:
    run = store.get_run(run_id)
    if run is None:
        raise not_found("run", run_id)
    return run


@router.get("/services")
def services(run_id: str, store: Store = Depends(get_store)) -> list[dict[str, Any]]:
    return [
        {"id": s["id"], "owner": s.get("owner"), "edge_path": bool(s.get("edge_path", False))}
        for s in _run(store, run_id).context.get("services") or []
        if isinstance(s, dict) and "id" in s
    ]


def _by_rule(requests: list[RequestObservation], rule_id: str, store: Store) -> list[RequestObservation]:
    """The requests this rule removed, or with "counted" the ones no enabled rule removed.

    A request counts for the first enabled rule that matches it.
    """
    rules = slo_config(store).exclusions
    if rule_id != "counted" and rule_id not in {rule.id for rule in rules}:
        raise not_found("exclusion rule", rule_id)

    def removed_by(request: RequestObservation) -> str:
        results = compute_sli([request], rules).exclusions
        return next((r.rule_id for r in results if r.removed_requests), "counted")

    return [request for request in requests if removed_by(request) == rule_id]


@router.get("/observations")
def observations(
    run_id: str,
    kind: Kind = Kind.REQUESTS,
    rule: str | None = None,
    outcome: Outcome | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    store: Store = Depends(get_store),
) -> dict[str, Any]:
    _run(store, run_id)
    if kind is not Kind.REQUESTS and (rule or outcome):
        raise validation_error("kind", "rule and outcome filter requests only")
    read = {
        Kind.REQUESTS: store.requests,
        Kind.METRICS: store.series,
        Kind.COUNTERS: store.counters,
        Kind.LOGS: lambda run: store.logs(run, limit=None),
        Kind.SPANS: store.spans,
        Kind.REVISIONS: store.revisions,
        Kind.CHANGES: store.changes,
    }[kind]
    records = read(run_id)
    if outcome:
        records = [r for r in records if r.outcome is outcome]
    if rule:
        records = _by_rule(records, rule, store)
    return {"total": len(records), "limit": limit, "offset": offset, "items": to_jsonable(records[offset : offset + limit])}


@router.get("/revisions")
def revisions(run_id: str, path: str | None = None, store: Store = Depends(get_store)) -> list[dict[str, Any]]:
    _run(store, run_id)
    return to_jsonable(store.revisions(run_id, path=path))
