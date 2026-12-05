"""The checks several commands share: what a person approved, the gates run again, and the outbox entry."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType
from cha_bagan.core.models import ActionState, Attribution, BlastRadius, PlanAction

from .change import Change
from .decode import from_json
from .planning import gate
from .settings import slo_config
from .settings_values import agent_config


def approved_hashes(store: Store, incident: dict[str, Any]) -> set[str]:
    """What a person approved in the current plan. An approval of an earlier plan does not carry over."""
    plan_id = (incident.get("plan") or {}).get("id")
    return {
        e.data["action_hash"]
        for e in store.incident_events(incident["id"])
        if e.event_type is EventType.APPROVAL_GRANTED and e.data.get("plan_id") == plan_id and "action_hash" in e.data
    }


def gate_action(store: Store, incident: dict[str, Any], action: PlanAction, hashes: set[str]):
    run = store.get_run(incident["run_id"])
    attribution = from_json(Attribution, incident["attribution"])
    return gate(
        action, run, slo_config(store), agent_config(store), attribution.cause,
        from_json(BlastRadius, incident["blast_radius"]), store.evidence_bundle(run.run_id), hashes,
    )


def body_hash(incident_id: str, plan_id: str, action_id: str) -> str:
    return hashlib.sha256(json.dumps([incident_id, plan_id, action_id]).encode()).hexdigest()


def queue_action(change: Change, plan_id: str, action: dict[str, Any], key: str) -> None:
    """Write the action to the outbox under its key, in the transaction that changes the incident."""
    incident_id = change.incident["id"]
    action["state"] = ActionState.QUEUED.value
    change.store.add_to_outbox(key, body_hash(incident_id, plan_id, action["id"]), incident_id, plan_id, action["id"],
                               change.actor, change.role, change.tx)
