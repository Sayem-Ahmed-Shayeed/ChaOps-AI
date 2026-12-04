"""The incident status flow of PLAN.md section 6.7."""

from __future__ import annotations

import pytest

from cha_bagan.core.lifecycle import TRANSITIONS, InvalidTransition, Trigger, allowed_triggers, transition
from cha_bagan.core.models import IncidentState as S


def walk(start: S, *triggers: Trigger) -> S:
    state = start
    for trigger in triggers:
        state = transition(state, trigger)
    return state


def test_the_table_has_the_eighteen_moves_of_the_statement() -> None:
    assert len(TRANSITIONS) == 18


def test_happy_path_with_an_approval() -> None:
    end = walk(
        S.DETECTED,
        Trigger.START_ATTRIBUTION,
        Trigger.CAUSE_ATTRIBUTED,
        Trigger.START_PLANNING,
        Trigger.PLAN_HELD,
        Trigger.APPROVED,
        Trigger.ACTION_COMPLETED,
        Trigger.CLOSED_BY_HUMAN,
    )
    assert end is S.RESOLVED


def test_declined_cause_goes_to_review_and_back() -> None:
    assert walk(S.ATTRIBUTING, Trigger.CAUSE_DECLINED) is S.NEEDS_REVIEW
    assert walk(S.NEEDS_REVIEW, Trigger.REVIEW_INPUT) is S.ATTRIBUTING


def test_an_approval_that_times_out_escalates_and_never_executes() -> None:
    assert transition(S.AWAITING_APPROVAL, Trigger.APPROVAL_TIMED_OUT) is S.ESCALATED


def test_a_failed_action_escalates() -> None:
    assert transition(S.EXECUTING, Trigger.ACTION_FAILED) is S.ESCALATED


def test_an_incident_cannot_be_closed_before_verifying() -> None:
    for state in S:
        if state is S.VERIFYING:
            continue
        with pytest.raises(InvalidTransition):
            transition(state, Trigger.CLOSED_BY_HUMAN)


def test_execution_cannot_start_without_a_plan_or_an_approval() -> None:
    with pytest.raises(InvalidTransition) as info:
        transition(S.ATTRIBUTED, Trigger.APPROVED)
    assert info.value.current is S.ATTRIBUTED
    assert "ATTRIBUTED" in str(info.value)


def test_a_resolved_incident_can_only_be_reopened() -> None:
    assert allowed_triggers(S.RESOLVED) == ["reopened"]
    assert transition(S.RESOLVED, Trigger.REOPENED) is S.ATTRIBUTING


def test_an_escalated_incident_resumes_at_planning() -> None:
    assert transition(S.ESCALATED, Trigger.HUMAN_RESUMED) is S.PLANNING
