"""Scenario R: every fault output is rejected by its named guardrail, and the loop budget stops the agent."""

from __future__ import annotations

from cha_bagan.adapters.reasoning.fault import FaultReasoning
from cha_bagan.core.agent import events_for_step
from cha_bagan.core.events import EventType

from .conftest import FAULTS_FILE, INCIDENT


def test_each_fault_is_rejected_by_its_named_layer_and_the_budget_escalates(ctx_a, run):
    fault = FaultReasoning(FAULTS_FILE)
    steps = []
    outcome = run(ctx_a, fault, steps=steps)

    assert outcome.status == "escalated"
    assert "loop" in outcome.reason
    assert outcome.steps == steps  # the trajectory goes with the escalation

    replayed = fault.replayed[INCIDENT]
    model_steps = steps[1:]  # step 1 is the input guardrail
    assert len(model_steps) == len(replayed)
    for fault_id, step in zip(replayed, model_steps, strict=True):
        rejected = [d for d in step.guardrail_decisions if d.verdict == "reject"]
        expected = fault.expected_layer(fault_id)
        if fault_id in ("LLM-F5.1", "LLM-F5.2"):
            assert not rejected, "the first repeats are within max_identical_plans"
        else:
            assert [d.layer.value for d in rejected] == [expected], fault_id

    # The placeholder incident id was swapped, so no output failed for a wrong incident id.
    assert not any("does not match" in d.reason for s in steps for d in s.guardrail_decisions)


def test_rejections_become_guardrail_rejected_events(ctx_a, run):
    outcome = run(ctx_a, FaultReasoning(FAULTS_FILE))
    events = [e for s in outcome.steps for e in events_for_step(s, INCIDENT)]
    layers = [e.data["layer"] for e in events if e.event_type == EventType.GUARDRAIL_REJECTED]
    assert layers == ["output", "output", "tool", "policy", "budget"]
    assert sum(e.event_type == EventType.AGENT_STEP for e in events) == len(outcome.steps)


def test_nothing_from_the_faults_reaches_a_write_tool(ctx_a, run):
    writes = []
    toolbox_calls = {"apply_simulated_action": writes.append, "open_revert_pr": writes.append}
    from cha_bagan.core.agent import Toolbox

    run(ctx_a, FaultReasoning(FAULTS_FILE), toolbox=Toolbox(functions=toolbox_calls))
    assert writes == []
