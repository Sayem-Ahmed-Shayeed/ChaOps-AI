"""Incident status flow (PLAN.md section 6.7, statement section 9). Owner: Araf.

The table below is the statement's lifecycle. Any move that is not in it raises
InvalidTransition, which the API maps to 409 INVALID_TRANSITION with the current status.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from .events import EventType, HistoryEvent
from .models import ActionDecision, Attribution, AttributionStatus, Plan, Severity, SeverityLevel, Wording
from .models import IncidentState as S


class Trigger(StrEnum):
    START_ATTRIBUTION = "start_attribution"
    CAUSE_ATTRIBUTED = "cause_attributed"  # object, field and value named with evidence
    CAUSE_DECLINED = "cause_declined"  # evidence is insufficient
    REVIEW_INPUT = "review_input"  # a reviewer supplied input
    START_PLANNING = "start_planning"
    PLAN_HELD = "plan_held"  # the plan has an action that needs approval
    PLAN_READY = "plan_ready"
    PLAN_REFUSED = "plan_refused"  # the platform refuses or cannot proceed
    APPROVED = "approved"
    REJECTED = "rejected"
    APPROVAL_TIMED_OUT = "approval_timed_out"  # escalates. It never approves
    ACTION_COMPLETED = "action_completed"
    ACTION_FAILED = "action_failed"  # failed, or refused at execution time
    CLOSED_BY_HUMAN = "closed_by_human"  # recovered, verification recorded, a human closed
    NOT_RECOVERED = "not_recovered"
    RECOVERY_FAILED = "recovery_failed"
    HUMAN_RESUMED = "human_resumed"  # the escalation reason is kept
    REOPENED = "reopened"  # the original closure is kept


TRANSITIONS: dict[tuple[S, Trigger], S] = {
    (S.DETECTED, Trigger.START_ATTRIBUTION): S.ATTRIBUTING,
    (S.ATTRIBUTING, Trigger.CAUSE_ATTRIBUTED): S.ATTRIBUTED,
    (S.ATTRIBUTING, Trigger.CAUSE_DECLINED): S.NEEDS_REVIEW,
    (S.NEEDS_REVIEW, Trigger.REVIEW_INPUT): S.ATTRIBUTING,
    (S.ATTRIBUTED, Trigger.START_PLANNING): S.PLANNING,
    (S.PLANNING, Trigger.PLAN_HELD): S.AWAITING_APPROVAL,
    (S.PLANNING, Trigger.PLAN_READY): S.EXECUTING,
    (S.PLANNING, Trigger.PLAN_REFUSED): S.ESCALATED,
    (S.AWAITING_APPROVAL, Trigger.APPROVED): S.EXECUTING,
    (S.AWAITING_APPROVAL, Trigger.REJECTED): S.NEEDS_REVIEW,
    (S.AWAITING_APPROVAL, Trigger.APPROVAL_TIMED_OUT): S.ESCALATED,
    (S.EXECUTING, Trigger.ACTION_COMPLETED): S.VERIFYING,
    (S.EXECUTING, Trigger.ACTION_FAILED): S.ESCALATED,
    (S.VERIFYING, Trigger.CLOSED_BY_HUMAN): S.RESOLVED,
    (S.VERIFYING, Trigger.NOT_RECOVERED): S.PLANNING,
    (S.VERIFYING, Trigger.RECOVERY_FAILED): S.ESCALATED,
    (S.ESCALATED, Trigger.HUMAN_RESUMED): S.PLANNING,
    (S.RESOLVED, Trigger.REOPENED): S.ATTRIBUTING,
}


class InvalidTransition(Exception):
    def __init__(self, current: S, trigger: Trigger) -> None:
        self.current = current
        self.trigger = trigger
        allowed = ", ".join(allowed_triggers(current)) or "none"
        super().__init__(f"'{trigger}' is not valid while the incident is {current}. Valid now: {allowed}")


def allowed_triggers(current: S) -> list[str]:
    return [trigger.value for (state, trigger) in TRANSITIONS if state is current]


def transition(current: S, trigger: Trigger) -> S:
    """The next status, or InvalidTransition. The caller changes nothing when this raises."""
    try:
        return TRANSITIONS[(current, trigger)]
    except KeyError:
        raise InvalidTransition(current, trigger) from None


# --------------------------------------------------------------------------- deciding the trigger from a result


def attribution_trigger(attribution: Attribution) -> Trigger:
    """ATTRIBUTING -> ATTRIBUTED only for a named cause with the full evidence. Anything else goes to review."""
    if attribution.status is AttributionStatus.ATTRIBUTED and attribution.wording is Wording.CAUSED_BY:
        return Trigger.CAUSE_ATTRIBUTED
    return Trigger.CAUSE_DECLINED


def agent_stop_path(agent_status: str, attribution: Attribution) -> tuple[Trigger, ...]:
    """The statement's own moves, from ATTRIBUTING, for an agent that stopped and escalated (PLAN.md 8.4).

    A budget breach (a loop, too many steps or tokens) stops the agent and escalates with its step log.
    The statement has no ATTRIBUTING -> ESCALATED move, so:
    - with a supported cause, the stop happened while planning: ATTRIBUTED -> PLANNING -> ESCALATED,
      "the platform cannot proceed". A human resumes from ESCALATED with the reason kept.
    - without one, nothing can be planned: NEEDS_REVIEW, as for any declined cause.
    Any other agent status takes the usual `attribution_trigger`.
    """
    named = attribution_trigger(attribution) is Trigger.CAUSE_ATTRIBUTED
    if agent_status == "escalated" and named:
        return (Trigger.CAUSE_ATTRIBUTED, Trigger.START_PLANNING, Trigger.PLAN_REFUSED)
    if agent_status == "escalated":
        return (Trigger.CAUSE_DECLINED,)
    return (attribution_trigger(attribution),)


def plan_trigger(plan: Plan) -> Trigger:
    """PLANNING -> EXECUTING when an action is ready, AWAITING_APPROVAL when one is held, else ESCALATED."""
    if plan.state == "escalated" or not plan.actions:
        return Trigger.PLAN_REFUSED
    decisions = {action.decision for action in plan.actions}
    if ActionDecision.READY in decisions:
        return Trigger.PLAN_READY
    if ActionDecision.HELD in decisions:
        return Trigger.PLAN_HELD
    return Trigger.PLAN_REFUSED


def chain_end(severity: Severity, attribution: Attribution | None) -> str | None:
    """Why the pipeline stops after Attribute, or None to go on to Decide (PLAN.md sections 1 and 10.3).

    The chain ends when users are below the page threshold: a canary (B), a deliberate shed (C)
    or one pod (E). The incident stays open in ATTRIBUTED with this reason recorded, and a human
    may still ask for a plan. Nothing pages and nothing is changed automatically.
    """
    if severity.level is SeverityLevel.SEV1:
        return None
    if attribution is None or attribution.status is not AttributionStatus.ATTRIBUTED:
        return f"{severity.level}: no supported cause and no page-level impact. Recorded for review, no action"
    return f"{severity.level}: {severity.reason}. Users are below the page threshold, so no fix runs automatically"


# --------------------------------------------------------------------------- moving an incident, with its history


# Statement event types written beside `status_changed` when an incident enters these states.
_ENTRY_EVENTS: dict[S, EventType] = {
    S.ESCALATED: EventType.INCIDENT_ESCALATED,
    S.RESOLVED: EventType.INCIDENT_RESOLVED,
    S.AWAITING_APPROVAL: EventType.APPROVAL_REQUESTED,
}
_TRIGGER_EVENTS: dict[Trigger, EventType] = {
    Trigger.CAUSE_ATTRIBUTED: EventType.CAUSE_ATTRIBUTED,
    Trigger.CAUSE_DECLINED: EventType.CAUSE_DECLINED,
    Trigger.APPROVED: EventType.APPROVAL_GRANTED,
    Trigger.REJECTED: EventType.APPROVAL_REJECTED,
    Trigger.APPROVAL_TIMED_OUT: EventType.APPROVAL_TIMED_OUT,
    Trigger.NOT_RECOVERED: EventType.VERIFICATION_FAILED,
    Trigger.RECOVERY_FAILED: EventType.VERIFICATION_FAILED,
    Trigger.REOPENED: EventType.INCIDENT_REOPENED,
}


def advance(
    current: S,
    trigger: Trigger,
    *,
    incident_id: str,
    actor: str,
    role: str,
    at: datetime,
    note: str = "",
) -> tuple[S, list[HistoryEvent]]:
    """The next status and the history events to append in the same transaction.

    Raises InvalidTransition and returns nothing when the move is not in the table, so the caller
    writes no event and changes nothing. The reason (`note`) is kept on every event: an escalation
    reason and an original closure are never overwritten, a later event is added instead.
    """
    new = transition(current, trigger)
    common = dict(entity_type="incident", entity_id=incident_id, incident_id=incident_id, actor=actor, role=role, at=at,
                  note=note)
    events: list[HistoryEvent] = []
    if trigger in _TRIGGER_EVENTS:
        events.append(HistoryEvent(event_type=_TRIGGER_EVENTS[trigger], data={"trigger": trigger.value}, **common))
    events.append(HistoryEvent(event_type=EventType.STATUS_CHANGED, before={"status": current.value},
                               after={"status": new.value}, data={"trigger": trigger.value}, **common))
    if new in _ENTRY_EVENTS and _ENTRY_EVENTS[new] not in {e.event_type for e in events}:
        events.append(HistoryEvent(event_type=_ENTRY_EVENTS[new], data={"trigger": trigger.value}, **common))
    return new, events


def replay_status(events: list[HistoryEvent]) -> S | None:
    """Rebuild the current status from the history alone (the projection test of PLAN.md section 6.8)."""
    status = None
    for event in sorted(events, key=lambda e: (e.seq is None, e.seq or 0)):
        if event.event_type is EventType.STATUS_CHANGED and event.after:
            status = S(event.after["status"])
    return status


def severity_event(
    previous: Severity | None,
    current: Severity,
    *,
    incident_id: str,
    actor: str,
    role: str,
    at: datetime,
    because: str,
) -> HistoryEvent | None:
    """A severity_changed event with the old and new level and both reasons, or None when nothing changed.

    `because` says what triggered the reassessment (a cause found, an objective changed). Every
    change of level or reason is recorded; the earlier value is never overwritten.
    """
    if previous is not None and previous.level == current.level and previous.reason == current.reason:
        return None

    def shape(sev: Severity) -> dict:
        return {"level": sev.level.value, "reason": sev.reason, "threshold_shown": sev.threshold_shown}

    moved = "set" if previous is None else (
        "unchanged level, new reason" if previous.level == current.level else f"{previous.level.value} -> {current.level.value}")
    return HistoryEvent(
        event_type=EventType.SEVERITY_CHANGED, entity_type="incident", entity_id=incident_id, incident_id=incident_id,
        actor=actor, role=role, at=at, note=f"severity {moved}: {because}. {current.reason}",
        before=None if previous is None else shape(previous), after=shape(current), data={"because": because},
    )
