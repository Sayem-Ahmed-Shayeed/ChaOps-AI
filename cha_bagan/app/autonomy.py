"""What the agent does on its own: start a fix that passes every gate (L3), and check waiting fixes again."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.gates import autonomy_key
from cha_bagan.core.lifecycle import Trigger
from cha_bagan.core.models import (
    ActionDecision,
    ActionState,
    GateResult,
    GateVerdict,
    IncidentState,
    PlanAction,
    to_jsonable,
)

from .change import WORKER, Change
from .decode import from_json
from .gating import approved_hashes, gate_action, queue_action
from .settings_values import agent_config

_STEPPED_IN = (EventType.TAKEOVER, EventType.INCIDENT_REOPENED)  # from then on only a person starts a fix


def run_by_agent(store: Store, incident: dict[str, Any], tx: sqlite3.Connection) -> list[HistoryEvent]:
    """L3: queue the first just-planned action that passes every gate on its own (PLAN.md 6.7, 7, 8.6).

    Changes `incident` and returns the events, for the caller to save in `tx`. Nothing runs here.
    Whenever the agent does not start an action, a person still can.
    """
    change = Change(store, incident["id"], *WORKER, tx, incident=incident)
    plan = incident.get("plan") or {}
    action = next(
        (a for a in plan.get("actions", []) if a["decision"] == "ready" and a["state"] == ActionState.PROPOSED.value),
        None,
    )
    if action is None or change.status is not IncidentState.PLANNING:
        return []
    if any(e.event_type in _STEPPED_IN for e in store.incident_events(incident["id"])):
        change.event(EventType.STATUS_CHANGED, "A person stepped in on this incident, so a person runs the fix")
        return change.events
    limit = agent_config(store).budgets.max_actions_per_hour
    started = store.agent_runs_since(WallClock().now() - timedelta(hours=1))
    if started >= limit:
        change.event(EventType.STATUS_CHANGED,
                     f"The agent has started {started} fixes in the last hour, its limit. A person can run this one")
        return change.events
    change.move(Trigger.PLAN_READY, "every gate passed: the agent runs it")
    queue_action(change, plan["id"], action, action["idempotency_key"])
    return change.events


_WAITING = (IncidentState.PLANNING, IncidentState.AWAITING_APPROVAL)
_NOT_RUN_YET = (ActionState.PROPOSED.value, ActionState.HELD.value, ActionState.REFUSED.value)


def recheck_waiting(store: Store, actor: str, role: str) -> None:
    """The settings or the SLO changed: run the gates again on what has not run yet (PLAN.md 7.1).

    This starts nothing. A person may be about to decide, so the agent acts only on what it plans next.
    """
    for summary in store.incidents():
        if IncidentState(summary["status"]) not in _WAITING or not summary.get("plan"):
            continue
        with store.transaction() as tx:
            change = Change(store, summary["id"], actor, role, tx)
            if change.status in _WAITING and _recheck(store, change):
                _ask_for_approval_if_held(change)
                change.save()


def _ask_for_approval_if_held(change: Change) -> None:
    """A fix that was ready and is now held moves to the approval step, or nobody could approve it."""
    plan = change.incident["plan"]
    decisions = {a["decision"] for a in plan["actions"] if a["state"] in _NOT_RUN_YET}
    held_only = ActionDecision.HELD.value in decisions and ActionDecision.READY.value not in decisions
    if change.status is IncidentState.PLANNING and held_only:
        plan["state"] = "awaiting_approval"
        change.move(Trigger.PLAN_HELD, "approval needed: the settings changed")


def _recheck(store: Store, change: Change) -> bool:
    hashes = approved_hashes(store, change.incident)
    changed = False
    for action in change.incident["plan"]["actions"]:
        if action["state"] not in _NOT_RUN_YET:
            continue
        candidate = from_json(PlanAction, action)
        gate_action(store, change.incident, candidate, hashes)
        note = ""
        if candidate.decision is ActionDecision.READY and change.status is IncidentState.AWAITING_APPROVAL:
            # The statement's status table leaves this state for EXECUTING only on an approval, so ask for one
            note = (f"{autonomy_key(candidate)} is allowed now, but a fix that is already waiting cannot start by itself: "
                    "approve it to run it")
            candidate.decision, candidate.state = ActionDecision.HELD, ActionState.HELD
            candidate.requires_approval, candidate.stopped_at = True, "approval"
            candidate.gates = [
                GateResult(g.gate, GateVerdict.HOLD, note) if g.gate == "approval" else g for g in candidate.gates
            ]
        fresh = to_jsonable(candidate)
        if fresh == action:
            continue
        reason = next((g.reason for g in candidate.gates if g.verdict is not GateVerdict.PASS), "every gate passes")
        event_type = EventType.ACTION_REFUSED if candidate.decision is ActionDecision.REFUSED else EventType.CONFIG_CHANGED
        summary = f"gates checked again, {autonomy_key(candidate)} is now {candidate.decision.value}: {reason}"
        change.event(event_type, note or summary, action_id=action["id"])
        action.update(fresh)
        changed = True
    return changed
