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


# --------------------------------------------------------------------------- history events and results (Araf)

from datetime import datetime, timezone  # noqa: E402

from cha_bagan.core.events import EventType  # noqa: E402
from cha_bagan.core.lifecycle import advance, attribution_trigger, replay_status  # noqa: E402
from cha_bagan.core.saga import Step, run_saga  # noqa: E402

from .brain import run  # noqa: E402

AT = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)


def drive(*triggers: Trigger):
    state, history = S.DETECTED, []
    for number, trigger in enumerate(triggers, start=1):
        state, events = advance(state, trigger, incident_id="INC-1", actor="demo.sre", role="sre", at=AT, note=f"step {number}")
        history.extend(events)
    for seq, event in enumerate(history, start=1):
        event.seq = seq
    return state, history


def test_scenario_a_waits_for_approval_and_the_history_says_so() -> None:
    brain = run("A")
    state, history = drive(Trigger.START_ATTRIBUTION, attribution_trigger(brain.attribution), Trigger.START_PLANNING,
                           __import__("cha_bagan.core.lifecycle", fromlist=["plan_trigger"]).plan_trigger(brain.plan))
    assert state is S.AWAITING_APPROVAL
    types = [e.event_type for e in history]
    assert EventType.CAUSE_ATTRIBUTED in types and EventType.APPROVAL_REQUESTED in types
    assert replay_status(history) is state


def test_scenario_h_escalates_with_the_required_event() -> None:
    from cha_bagan.core.lifecycle import plan_trigger

    state, history = drive(Trigger.START_ATTRIBUTION, Trigger.CAUSE_ATTRIBUTED, Trigger.START_PLANNING,
                           plan_trigger(run("H").plan))
    assert state is S.ESCALATED
    assert history[-1].event_type is EventType.INCIDENT_ESCALATED


def test_a_full_close_writes_resolved_and_a_reopen_keeps_the_closure() -> None:
    state, history = drive(Trigger.START_ATTRIBUTION, Trigger.CAUSE_ATTRIBUTED, Trigger.START_PLANNING, Trigger.PLAN_HELD,
                           Trigger.APPROVED, Trigger.ACTION_COMPLETED, Trigger.CLOSED_BY_HUMAN, Trigger.REOPENED)
    assert state is S.ATTRIBUTING
    types = [e.event_type for e in history]
    assert types.index(EventType.INCIDENT_RESOLVED) < types.index(EventType.INCIDENT_REOPENED)
    assert all(e.note for e in history)


def test_an_invalid_move_writes_no_event() -> None:
    with pytest.raises(InvalidTransition):
        advance(S.DETECTED, Trigger.CLOSED_BY_HUMAN, incident_id="INC-1", actor="a", role="sre", at=AT)


def test_a_timed_out_approval_escalates_and_never_approves() -> None:
    state, history = drive(Trigger.START_ATTRIBUTION, Trigger.CAUSE_ATTRIBUTED, Trigger.START_PLANNING, Trigger.PLAN_HELD,
                           Trigger.APPROVAL_TIMED_OUT)
    assert state is S.ESCALATED
    assert EventType.APPROVAL_GRANTED not in [e.event_type for e in history]


def test_the_saga_undoes_in_reverse_and_records_every_step() -> None:
    log: list[tuple[str, str]] = []
    done: list[str] = []

    def step(name: str, fail: bool = False) -> Step:
        def execute() -> None:
            if fail:
                raise RuntimeError("CI failed")
            done.append(name)

        return Step(name, lambda: True, execute, lambda: done.remove(name))

    result = run_saga([step("open_pr"), step("ci"), step("merge", fail=True)], record=lambda k, s, _d: log.append((k, s)))
    assert not result.ok and result.failed_step == "merge"
    assert result.compensated == ["ci", "open_pr"] and done == []
    assert log == [("executed", "open_pr"), ("executed", "ci"), ("failed", "merge"),
                   ("compensated", "ci"), ("compensated", "open_pr")]


# --------------------------------------------------------------------------- an agent that stopped and escalated (R)


import dataclasses  # noqa: E402

from cha_bagan.core.lifecycle import agent_stop_path  # noqa: E402
from cha_bagan.core.models import AttributionStatus  # noqa: E402


def _end(triggers: tuple[Trigger, ...]) -> S:
    return walk(S.ATTRIBUTING, *triggers)


def test_a_budget_breach_with_a_named_cause_escalates_through_the_statements_own_moves() -> None:
    path = agent_stop_path("escalated", run("A").attribution)
    assert path == (Trigger.CAUSE_ATTRIBUTED, Trigger.START_PLANNING, Trigger.PLAN_REFUSED)
    assert _end(path) is S.ESCALATED
    assert transition(S.ESCALATED, Trigger.HUMAN_RESUMED) is S.PLANNING  # a human picks it up


def test_a_budget_breach_without_a_cause_goes_to_review() -> None:
    declined = dataclasses.replace(run("A").attribution, status=AttributionStatus.DECLINED)
    assert _end(agent_stop_path("escalated", declined)) is S.NEEDS_REVIEW


@pytest.mark.parametrize("status", ["attributed", "needs_review", "stopped", "done"])
def test_any_other_agent_status_takes_the_usual_attribution_move(status: str) -> None:
    attribution = run("A").attribution
    assert agent_stop_path(status, attribution) == (attribution_trigger(attribution),)


def test_still_only_the_statements_moves() -> None:
    assert len(TRANSITIONS) == 18 and (S.ATTRIBUTING, Trigger.PLAN_REFUSED) not in TRANSITIONS
