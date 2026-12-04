"""What a person or the agent may ask for on an incident (PLAN.md sections 6.7, 7). Owner: Tomal.

Each command changes the incident and appends its events in one transaction. A refusal is
recorded and raised as `Refused`; nothing else changes.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.config_files import load_app
from cha_bagan.adapters.simulator import near_limit, simulate
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.budget import burn_rate
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.lifecycle import Trigger, advance
from cha_bagan.core.models import (
    ActionState,
    Attribution,
    BlastRadius,
    GateVerdict,
    IncidentState,
    PlanAction,
    Severity,
    SimResult,
    SimVerdict,
    to_jsonable,
)

from .decode import from_json
from .planning import gate, repository
from .settings import slo_config
from .settings_values import agent_config

WORKER = ("cha-bagan-ops", "auto_agent")


class Refused(Exception):
    def __init__(self, code: str, detail: str, **data: Any) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.data = data


class Change:
    """One incident being changed: the new JSON and the events, saved together."""

    def __init__(self, store: Store, incident_id: str, actor: str, role: str, tx: sqlite3.Connection) -> None:
        self.store, self.actor, self.role, self.tx = store, actor, role, tx
        self.incident = store.incident(incident_id)
        self.events: list[HistoryEvent] = []

    @property
    def status(self) -> IncidentState:
        return IncidentState(self.incident["status"])

    def event(self, event_type: EventType, note: str, **data: Any) -> None:
        self.events.append(
            HistoryEvent(
                event_type=event_type, entity_type="incident", entity_id=self.incident["id"],
                incident_id=self.incident["id"], actor=self.actor, role=self.role, at=WallClock().now(),
                note=note, data=data,
            )
        )

    def move(self, trigger: Trigger, note: str = "") -> None:
        status, events = advance(
            self.status, trigger, incident_id=self.incident["id"], actor=self.actor, role=self.role,
            at=WallClock().now(), note=note,
        )
        self.incident["status"] = status.value
        self.events.extend(events)

    def save(self) -> None:
        self.incident["version"] += 1
        self.store.update_incident(self.incident, self.tx)
        for item in self.events:
            self.store.append(item, tx=self.tx)


def find_action(incident: dict[str, Any], plan_id: str, action_id: str) -> dict[str, Any] | None:
    plan = incident.get("plan")
    if not plan or plan["id"] != plan_id:
        return None
    return next((a for a in plan["actions"] if a["id"] == action_id), None)


def approved_hashes(store: Store, incident_id: str) -> set[str]:
    return {
        e.data["action_hash"]
        for e in store.incident_events(incident_id)
        if e.event_type is EventType.APPROVAL_GRANTED and "action_hash" in e.data
    }


def _gate(store: Store, incident: dict[str, Any], action: PlanAction, hashes: set[str]):
    run = store.get_run(incident["run_id"])
    attribution = from_json(Attribution, incident["attribution"])
    return gate(
        action, run, slo_config(store), agent_config(store), attribution.cause,
        from_json(BlastRadius, incident["blast_radius"]), store.evidence_bundle(run.run_id), hashes,
    )


# ------------------------------------------------------------------- attribution


def decide_attribution(store: Store, incident_id: str, decision: str, note: str, actor: str, role: str) -> None:
    from .investigate import propose

    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        incident = change.incident
        if decision == "decline":
            if change.status not in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED):
                raise Refused("INVALID_TRANSITION", change.status.value)
            change.event(EventType.CAUSE_DECLINED, note or "declined by the reviewer")
            change.save()
            return
        if not incident["attribution"] or not incident["attribution"]["cause"]:
            raise Refused("NO_CAUSE", "there is no proposed cause to confirm")
        if change.status not in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED):
            raise Refused("INVALID_TRANSITION", change.status.value)
        change.event(EventType.ATTRIBUTION_CONFIRMED, note or "confirmed by the reviewer")
        if change.status is IncidentState.NEEDS_REVIEW:
            change.move(Trigger.REVIEW_INPUT, "a reviewer confirmed the cause")
            change.move(Trigger.CAUSE_ATTRIBUTED, note)
            run = store.get_run(incident["run_id"])
            attribution = from_json(Attribution, incident["attribution"])
            blast = from_json(BlastRadius, incident["blast_radius"])
            plan, trigger = propose(
                store, run, slo_config(store), attribution, blast, from_json(Severity, incident["severity"]), incident_id
            )
            if plan is not None:
                change.move(Trigger.START_PLANNING)
                incident["plan"] = to_jsonable(plan)
                incident["labels"]["remediation"] = "simulated"
                change.event(EventType.PLAN_PROPOSED, f"{len(plan.actions)} action(s), {plan.state}", plan=to_jsonable(plan))
                if trigger is not Trigger.PLAN_READY:
                    change.move(trigger, "approval needed" if trigger is Trigger.PLAN_HELD else "the plan was refused")
        change.save()


# ------------------------------------------------------------------- approval


def decide_approval(
    store: Store, incident_id: str, plan_id: str, action_id: str, decision: str, action_hash: str,
    rationale: str, actor: str, role: str,
) -> dict[str, Any]:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        action = find_action(change.incident, plan_id, action_id)
        if change.status is not IncidentState.AWAITING_APPROVAL:
            raise Refused("INVALID_TRANSITION", change.status.value)
        record = {"action_id": action_id, "plan_id": plan_id, "decision": decision, "action_hash": action_hash,
                  "actor": actor, "role": role, "rationale": rationale}
        if decision == "approve":
            if agent_config(store).autonomy.kill_switch:
                raise Refused("KILL_SWITCH_ON", "the kill switch is on")
            candidate = from_json(PlanAction, action)
            result = _gate(store, change.incident, candidate, approved_hashes(store, incident_id) | {action_hash})
            if result.decision.value != "ready":
                reason = next(g.reason for g in result.gates if g.verdict is not GateVerdict.PASS)
                raise Refused("ACTION_REFUSED", reason)
            candidate.state = ActionState.APPROVED
            action.update(to_jsonable(candidate))
            change.incident["plan"]["state"] = "approved"
            change.move(Trigger.APPROVED, rationale)
            # `advance` writes approval_granted: the hash it covers goes with it
            for item in change.events:
                if item.event_type is EventType.APPROVAL_GRANTED:
                    item.data |= record
        else:
            action["state"] = ActionState.REJECTED.value
            change.incident["plan"]["state"] = "rejected"
            change.move(Trigger.REJECTED, rationale)
            if decision == "escalate":
                change.event(EventType.INCIDENT_ESCALATED, rationale)
        change.save()
    return record


# ------------------------------------------------------------------- execution


def _body_hash(incident_id: str, plan_id: str, action_id: str) -> str:
    return hashlib.sha256(json.dumps([incident_id, plan_id, action_id]).encode()).hexdigest()


def replay_of(store: Store, incident_id: str, plan_id: str, action_id: str, key: str, actor: str, role: str):
    """The original outcome when this key was already used for this request, otherwise None."""
    used = store.idempotency(key)
    if used is None:
        return None
    if used["body_hash"] != _body_hash(incident_id, plan_id, action_id):
        raise Refused("IDEMPOTENCY_KEY_REUSED", used["action_id"])
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        change.event(EventType.ACTION_REPLAYED, "duplicate submission suppressed", action_id=action_id, key=key)
        store.append(change.events[0], tx=tx)
    action = find_action(store.incident(incident_id), plan_id, action_id)
    return {"action_id": action_id, "state": action["state"], "replayed": True}


def _record_refusal(store: Store, incident_id: str, action_id: str, reason: str, actor: str, role: str) -> None:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        change.event(EventType.ACTION_REFUSED, reason, action_id=action_id)
        store.append(change.events[0], tx=tx)


def check_runnable(store: Store, incident_id: str, action: dict[str, Any], actor: str, role: str) -> None:
    """Raise Refused, and record why, unless this action may be queued now."""

    def refuse(code: str, detail: str) -> None:
        _record_refusal(store, incident_id, action["id"], detail, actor, role)
        raise Refused(code, detail)

    if agent_config(store).autonomy.kill_switch:
        refuse("KILL_SWITCH_ON", "the kill switch is on")
    for item in action["gates"]:
        if item["verdict"] == "refuse":
            code = "CONTROLLER_CONFLICT" if item["gate"] == "self-heal-ownership" else "ACTION_REFUSED"
            refuse(code, item["reason"])
    approved = action["state"] == ActionState.APPROVED.value
    ready = action["decision"] == "ready" and action["state"] == ActionState.PROPOSED.value
    if not approved and not ready:
        recent = next((g for g in action["gates"] if g["gate"] == "human-recency" and g["verdict"] == "hold"), None)
        if recent and role == "auto_agent":
            refuse("RECENT_HUMAN_CHANGE", recent["reason"])
        refuse("APPROVAL_REQUIRED", "no recorded approval for this action")
    if role == "auto_agent" and not ready:
        refuse("APPROVAL_REQUIRED", "the agent runs only actions that pass every gate on their own")


def request_action(store: Store, incident_id: str, plan_id: str, action_id: str, key: str, actor: str, role: str):
    """Write the action to the outbox. The worker runs it: no fix runs inside a request."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        action = find_action(change.incident, plan_id, action_id)
        # Looked up again under the write lock: another copy may have queued it just now
        used = store.idempotency(key)
        if used and used["body_hash"] == _body_hash(incident_id, plan_id, action_id):
            change.event(EventType.ACTION_REPLAYED, "duplicate submission suppressed", action_id=action_id, key=key)
            store.append(change.events[0], tx=tx)
            return {"action_id": action_id, "state": action["state"], "replayed": True}
        if change.status is IncidentState.PLANNING and action["decision"] == "ready":
            change.move(Trigger.PLAN_READY, "every gate passed")
        if change.status is not IncidentState.EXECUTING or action["state"] == ActionState.QUEUED.value:
            raise Refused("INVALID_TRANSITION", change.status.value)
        action["state"] = ActionState.QUEUED.value
        store.add_to_outbox(key, _body_hash(incident_id, plan_id, action_id), incident_id, plan_id, action_id,
                            actor, role, tx)
        change.save()
    return {"action_id": action_id, "state": ActionState.QUEUED.value, "replayed": False}


def what_if(store: Store, incident: dict[str, Any], action: dict[str, Any]) -> SimResult:
    run = store.get_run(incident["run_id"])
    healthy = float(load_app().simulator.get("healthy_error_rate", 0.0007))
    attribution = from_json(Attribution, incident["attribution"])
    evidence = store.evidence_bundle(run.run_id)
    return simulate(
        from_json(PlanAction, action),
        attribution.cause,
        broken_rate=incident["indicator"]["user_visible"]["error_rate"] or 0.0,
        healthy_rate=healthy,
        controllers=run.context.get("controllers"),
        repository=repository(evidence),
        intent=attribution.intent,
        saturated=near_limit(evidence.spans),
    )


def execute(store: Store, item: dict[str, Any]) -> None:
    """Run one queued action once: gates again, the simulated change, then the verification."""
    incident_id = item["incident_id"]
    with store.transaction() as tx:
        if not store.outbox_pending(item["id"], tx):
            return
        change = Change(store, incident_id, *WORKER, tx)
        incident = change.incident
        action = find_action(incident, item["plan_id"], item["action_id"])
        candidate = from_json(PlanAction, action)
        decision = _gate(store, incident, candidate, approved_hashes(store, incident_id))
        if decision.decision.value != "ready":
            reason = next(g.reason for g in decision.gates if g.verdict is not GateVerdict.PASS)
            action.update(to_jsonable(candidate) | {"state": ActionState.REFUSED.value})
            change.event(EventType.ACTION_REFUSED, reason, action_id=action["id"])
            change.move(Trigger.ACTION_FAILED, f"refused at execution time: {reason}")
            change.save()
            store.finish_outbox(item["id"], tx)
            return

        result = what_if(store, incident, action)
        action["state"] = ActionState.EXECUTED.value
        incident["plan"]["state"] = "executed"
        change.event(
            EventType.ACTION_EXECUTED, f"{action['action']} on {action['target']} (simulated)", action_id=action["id"],
            requested_by=item["actor"], before={"error_rate": incident["indicator"]["user_visible"]["error_rate"]},
            after={"error_rate": result.final_error_rate}, simulated=to_jsonable(result),
        )
        change.move(Trigger.ACTION_COMPLETED)
        _verify(store, change, result)
        change.save()
        store.finish_outbox(item["id"], tx)


def fail_action(store: Store, item: dict[str, Any], reason: str) -> None:
    """An action the worker could not run. Its transaction rolled back, so nothing was applied."""
    with store.transaction() as tx:
        change = Change(store, item["incident_id"], *WORKER, tx)
        action = find_action(change.incident, item["plan_id"], item["action_id"])
        if action is not None:
            action["state"] = ActionState.FAILED.value
        if change.status is IncidentState.EXECUTING:
            change.move(Trigger.ACTION_FAILED, f"the action could not run and nothing was applied: {reason}")
        change.save()
        store.finish_outbox(item["id"], tx, status="failed")


# ------------------------------------------------------------------- verification and closure


def _verify(store: Store, change: Change, result: SimResult) -> None:
    """Measure the simulated data after the fix over the verify window, past the hold period."""
    incident = change.incident
    run = store.get_run(incident["run_id"])
    config = slo_config(store)
    slo = config.services[incident["service"]]
    total = int(config.verify.window_seconds * (run.requests_per_second or 100))
    errors = round(total * result.final_error_rate)
    rate = errors / total
    burn = burn_rate(rate, slo)
    recovered = result.verdict is SimVerdict.RECOVERS and burn <= config.verify.recovered_max_burn
    start = ScenarioClock.for_run(run).now()
    end = ScenarioClock(start, config.verify.hold_seconds).now()
    note = result.explanation + f". Held for {config.verify.hold_seconds} simulated seconds"
    incident["verification"] = {
        "id": f"VER-{incident['id']}", "incident_id": incident["id"], "recovered": recovered,
        "cause_removed": result.verdict is SimVerdict.RECOVERS, "symptom_resolved": burn <= config.verify.recovered_max_burn,
        "burn_after": burn, "error_rate_after": rate, "window": to_jsonable({"start": start, "end": end}),
        "simulated": True, "note": note, "at": to_jsonable(WallClock().now()),
    }
    if recovered:
        change.event(EventType.RECOVERY_VERIFIED, note, burn=burn)
    else:
        change.move(Trigger.RECOVERY_FAILED, f"not recovered: {note}")


def close(store: Store, incident_id: str, recovery_note: str, actor: str, role: str) -> None:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        verification = change.incident["verification"]
        if not verification or not verification["recovered"]:
            change.event(EventType.CLOSURE_REFUSED, "no recorded verification of a recovery")
            store.append(change.events[0], tx=tx)
            refused = True
        else:
            refused = False
            change.move(Trigger.CLOSED_BY_HUMAN, recovery_note)
            budget = (change.incident["burn"] or {}).get("budget") or {}
            change.incident["closure"] = {
                "closed_by": actor, "role": role, "at": to_jsonable(WallClock().now()),
                "recovery_note": recovery_note, "verification_id": verification["id"],
                "budget_consumed_fraction": budget.get("consumed_fraction"),
            }
            change.save()
    if refused:
        raise Refused("VERIFICATION_REQUIRED", "record a verification of the recovery first")

