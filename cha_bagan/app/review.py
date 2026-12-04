"""A person's say on an incident: confirm or decline the cause, take over from the agent, resume, reopen."""

from __future__ import annotations

from typing import Any

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType
from cha_bagan.core.lifecycle import Trigger
from cha_bagan.core.models import (
    ActionDecision,
    ActionState,
    Attribution,
    BlastRadius,
    ConsideredLevel,
    GateVerdict,
    IncidentState,
    LadderLevel,
    Plan,
    Severity,
    to_jsonable,
)

from .autonomy import run_by_agent
from .change import Change, Refused
from .corrections import remember as remember_correction
from .decode import from_json
from .investigate import approval_note
from .part2 import is_72_hour, observe_72h
from .settings import slo_config

# ------------------------------------------------------------------- attribution


def _plan_again(store: Store, incident: dict[str, Any]) -> tuple[Plan | None, Trigger | None]:
    """A gated plan for the cause on record, or nothing when the chain ends here (PLAN.md 6.7)."""
    from .investigate import propose

    run = store.get_run(incident["run_id"])
    config = slo_config(store)
    # Without the 72-hour analysis the planner cannot see that a cause was already undone, and would undo it twice
    observed = observe_72h(store, run, config) if is_72_hour(run) else None
    plan, trigger = propose(
        store, run, config, from_json(Attribution, incident["attribution"]),
        from_json(BlastRadius, incident["blast_radius"]), from_json(Severity, incident["severity"]), incident["id"],
        analysis=getattr(observed, "analysis", None),
    )
    if plan is None:
        return None, None
    history = store.incident_events(incident["id"])
    ran = sum(e.event_type is EventType.ACTION_EXECUTED for e in history)
    if ran and ran >= config.safety.max_remediation_attempts:
        why = (f"A fix already ran on this incident and did not hold (limit {config.safety.max_remediation_attempts}). "
               "A failed fix is never retried automatically: a person takes it from here")
        plan.actions, plan.state, trigger = [], "escalated", Trigger.PLAN_REFUSED
        plan.considered.append(ConsideredLevel(LadderLevel.ESCALATE, "not_applicable", why))
    earlier = sum(e.event_type is EventType.PLAN_PROPOSED for e in history)
    if earlier:
        # A later plan has its own ID and keys, so no approval and no run of an earlier one counts for it
        plan.id = f"{plan.id}-{earlier + 1}"
        for action in plan.actions:
            action.idempotency_key = f"{action.idempotency_key}:{earlier + 1}"
    return plan, trigger


def _take_plan(change: Change, plan: Plan, trigger: Trigger) -> None:
    """Put a newly gated plan on an incident that is in PLANNING, and move on as the plan says."""
    change.incident["plan"] = to_jsonable(plan)
    change.incident["labels"]["remediation"] = "simulated"
    change.event(EventType.PLAN_PROPOSED, f"{len(plan.actions)} action(s), {plan.state}", plan=to_jsonable(plan))
    refusals = []
    for action in plan.actions:
        if action.decision is ActionDecision.REFUSED:
            reason = next((g.reason for g in action.gates if g.verdict is GateVerdict.REFUSE), "refused")
            refusals.append(reason)
            change.event(EventType.ACTION_REFUSED, reason, action_id=action.id, gate=action.stopped_at)
    if trigger is Trigger.PLAN_HELD:
        change.move(trigger, approval_note(plan))
    elif trigger is Trigger.PLAN_REFUSED:
        change.move(trigger, "; ".join(refusals or [c.reason for c in plan.considered[-2:]]))
    else:
        change.event(EventType.STATUS_CHANGED, "The plan is ready to run")


def decide_attribution(store: Store, incident_id: str, decision: str, note: str, actor: str, role: str) -> None:
    attribution = _decide_attribution(store, incident_id, decision, note, actor, role)
    # Kept for later runs (R14), once the decision itself is committed. A refused decision raised above.
    remember_correction(store, incident_id, decision, attribution, note=note, actor=actor, role=role)


def _decide_attribution(
    store: Store, incident_id: str, decision: str, note: str, actor: str, role: str
) -> Attribution | None:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        incident = change.incident
        attribution = from_json(Attribution, incident["attribution"]) if incident.get("attribution") else None
        if decision == "decline":
            if change.status not in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED):
                raise Refused("INVALID_TRANSITION", change.status.value)
            change.event(EventType.CAUSE_DECLINED, note or "declined by the reviewer")
            change.save()
            return attribution
        if not incident["attribution"] or not incident["attribution"]["cause"]:
            raise Refused("NO_CAUSE", "there is no proposed cause to confirm")
        if change.status not in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED):
            raise Refused("INVALID_TRANSITION", change.status.value)
        change.event(EventType.ATTRIBUTION_CONFIRMED, note or "confirmed by the reviewer")
        if change.status is IncidentState.NEEDS_REVIEW:
            change.move(Trigger.REVIEW_INPUT, "a reviewer confirmed the cause")
            change.move(Trigger.CAUSE_ATTRIBUTED, note)
            plan, trigger = _plan_again(store, incident)
            if plan is not None:
                change.move(Trigger.START_PLANNING)
                _take_plan(change, plan, trigger)
                change.events += run_by_agent(store, incident, tx)
        change.save()
        return attribution


# ------------------------------------------------------------------- take over, resume, reopen

# The status table's way from each of these to a person
_TAKEOVER = {
    IncidentState.PLANNING: Trigger.PLAN_REFUSED,
    IncidentState.AWAITING_APPROVAL: Trigger.REJECTED,
    IncidentState.EXECUTING: Trigger.ACTION_FAILED,
}
_STILL_OPEN = (ActionState.PROPOSED.value, ActionState.HELD.value, ActionState.APPROVED.value, ActionState.QUEUED.value)


def take_over(store: Store, incident_id: str, note: str, actor: str, role: str) -> None:
    """A person takes the incident from the agent. What has not run will not run."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        status = change.status
        if status not in _TAKEOVER:
            raise Refused("INVALID_TRANSITION", status.value)
        cancelled = store.cancel_outbox(incident_id, tx)
        change.event(EventType.TAKEOVER, note, status=status.value, cancelled=cancelled)
        plan = change.incident.get("plan")
        if plan:
            for action in plan["actions"]:
                if action["state"] in _STILL_OPEN:
                    action["state"] = ActionState.REJECTED.value
            plan["state"] = "rejected"
        change.move(_TAKEOVER[status], note)
        change.save()


def resume(store: Store, incident_id: str, note: str, actor: str, role: str) -> None:
    """A person hands an escalated incident back: a new plan, and nothing starts by itself."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        change.move(Trigger.HUMAN_RESUMED, note)  # InvalidTransition from any other status
        plan, trigger = _plan_again(store, change.incident)
        if plan is None:
            change.event(EventType.STATUS_CHANGED, "No plan was made: a person decides")
        else:
            _take_plan(change, plan, trigger)
        change.save()


def reopen(store: Store, incident_id: str, reason: str, actor: str, role: str) -> None:
    """A recovery did not hold. Back to ATTRIBUTING with the closure kept, then to a person."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        record = {key: change.incident[key] for key in ("closure", "verification")}
        change.move(Trigger.REOPENED, reason)  # InvalidTransition unless it is resolved
        for item in change.events:
            if item.event_type is EventType.INCIDENT_REOPENED:
                item.data |= record
        change.move(Trigger.CAUSE_DECLINED, "Reopened: a person confirms the cause before another plan")
        # The cause is still named, so the history does not say it was declined (as in the pipeline)
        change.events = [e for e in change.events if e.event_type is not EventType.CAUSE_DECLINED]
        change.incident["verification"] = None  # "recovered" is what turned out to be wrong
        change.save()
