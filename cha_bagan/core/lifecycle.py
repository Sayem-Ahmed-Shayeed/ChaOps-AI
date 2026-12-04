"""Incident status flow (PLAN.md section 6.7, statement section 9). Owner: Araf.

The table below is the statement's lifecycle. Any move that is not in it raises
InvalidTransition, which the API maps to 409 INVALID_TRANSITION with the current status.
"""

from __future__ import annotations

from enum import StrEnum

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
