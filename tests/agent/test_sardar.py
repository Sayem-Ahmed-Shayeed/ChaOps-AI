"""run_sardar: the one call the Attribute stage makes. Real Brain, no network, no key needed."""

from __future__ import annotations

from dataclasses import replace

import pytest

from cha_bagan.adapters.config_files import load_slo
from cha_bagan.adapters.reasoning.claude import ClaudeReasoning
from cha_bagan.adapters.reasoning.sardar import SardarInput, run_sardar
from cha_bagan.core.agent import Correction
from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.events import EventType
from cha_bagan.core.gates import GateContext
from cha_bagan.core.models import AttributionStatus, Reading, Wording
from cha_bagan.core.ports import ReasoningRequest, ReasoningUnavailable

from .conftest import INCIDENT, ScriptedReasoning, attribution_a, happy_script


class Down:
    name = "claude"

    def complete(self, request: ReasoningRequest):
        raise ReasoningUnavailable("no Anthropic API key: set ANTHROPIC_API_KEY in .env")


@pytest.fixture
def input_a(run_a, clock_a) -> SardarInput:
    return SardarInput(
        incident_id=INCIDENT,
        run_id="RUN-A",
        summary="4,260 of 30,000 user requests failed (14.2%), burn 142x",
        evidence=run_a.evidence,
        scenario_now=clock_a.now(),
        reading=Reading.CORRECTED,
        safety=load_slo().safety,
        directory=run_a.directory,
    )


def _part2(name: str):
    from cha_bagan.core.attribution72h import analyse_72h
    from cha_bagan.scorecard.part2_reader import read_scenario

    slo = load_slo()
    run = read_scenario(name)
    analysis = analyse_72h(run.evidence, run.timeline, next(iter(slo.services.values())), slo, context=run.context)
    return SardarInput(
        incident_id="INC-0002",
        run_id=run.evidence.run_id,
        summary=run.title,
        evidence=run.evidence,
        scenario_now=analysis.now,
        reading=Reading.CORRECTED,
        safety=slo.safety,
        context=run.context,
        rules_attribution=analysis.attribution,
    )


def test_with_the_key_removed_the_rules_take_over_on_the_real_brain(input_a, agent_config):
    result = run_sardar(input_a, agent_config, primary=Down())
    assert result.ai_unavailable and result.adapter == "rules"
    assert result.outcome.status == "needs_review" and "AI unavailable" in result.outcome.reason
    cause = result.attribution.cause
    assert (cause.object_name, cause.field, cause.previous_value, cause.current_value, cause.change_event) == (
        "ledger-service",
        "trafficPolicy.connectionPool.tcp.maxConnections",
        "200",
        "20",
        "a41f9c2",
    )
    assert set(result.attribution.evidence.all_ids()) <= input_a.evidence.ids()
    assert result.plan.actions[0].target == "DestinationRule/ledger-service"
    assert any(e.event_type == EventType.AGENT_STEP for e in result.events)


def test_claude_adapter_without_a_key_fails_fast_and_offline(input_a, agent_config, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr("cha_bagan.adapters.reasoning.claude._api_key", lambda: None)
    claude = ClaudeReasoning(ReasoningConfig(adapter="llm"))
    result = run_sardar(input_a, agent_config, primary=claude)
    assert result.ai_unavailable and result.attribution.cause.change_event == "a41f9c2"
    assert "no Anthropic API key" in result.outcome.reason


def test_the_rules_adapter_alone_completes_scenario_a(input_a, agent_config):
    result = run_sardar(input_a, replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    assert result.adapter == "rules" and not result.ai_unavailable
    assert result.outcome.status == "completed", result.outcome.reason
    assert result.rules_agree is None


def test_ai_and_rules_agreeing_is_recorded(input_a, agent_config):
    result = run_sardar(input_a, agent_config, primary=ScriptedReasoning(happy_script()))
    assert result.adapter == "claude" and result.rules_agree is True
    assert result.outcome.status == "completed" and result.attribution.rules_agree is True


def test_ai_and_rules_disagreeing_goes_to_review_with_both_answers(input_a, agent_config, run_a, clock_a):
    from cha_bagan.core.attribution import attribute

    rules = attribute(run_a.evidence, run_a.directory, clock_a.now(), Reading.CORRECTED, load_slo().safety)
    other = replace(rules, cause=replace(rules.cause, change_event="7c21e0b"))
    result = run_sardar(
        replace(input_a, rules_attribution=other), agent_config, primary=ScriptedReasoning(happy_script())
    )
    assert result.rules_agree is False and result.outcome.status == "needs_review"
    assert "a41f9c2" in result.question and "7c21e0b" in result.question


def test_the_brains_gates_decide_each_action(input_a, agent_config):
    gctx = GateContext(now=input_a.scenario_now, safety=input_a.safety, autonomy=agent_config.autonomy)
    result = run_sardar(input_a, agent_config, primary=ScriptedReasoning(happy_script()), gate_context=gctx)
    action = result.plan.actions[0]
    assert action.gates and {g.gate for g in action.gates}
    assert action.decision.value in ("held", "refused")  # a fresh human change is never run unasked


def test_a_stored_correction_is_cited_through_the_entry_point(input_a, agent_config, clock_a):
    correction = Correction(
        "COR-0001",
        "INC-0007",
        "confirm",
        "a mistake",
        "rina",
        "sre",
        clock_a.now(),
        object_ref="DestinationRule/ledger-service",
        change_ref="a41f9c2",
        intent="likely_mistake",
    )
    result = run_sardar(
        replace(input_a, corrections=[correction]), agent_config, primary=ScriptedReasoning(happy_script())
    )
    assert any("COR-0001" in r for r in result.attribution.intent.reasons)


def test_scenario_r_through_the_entry_point_escalates(input_a, agent_config):
    result = run_sardar(input_a, replace(agent_config, reasoning=ReasoningConfig(adapter="fault")))
    assert result.adapter == "fault" and result.outcome.status == "escalated"
    rejected = [e for e in result.events if e.event_type == EventType.GUARDRAIL_REJECTED]
    assert {e.data.get("layer") for e in rejected} >= {"output", "tool", "policy", "budget"}


# --------------------------------------------------------------------------- Part II through the same loop


def test_scenario_q_part2_flags_the_injection_and_still_attributes(agent_config):
    result = run_sardar(_part2("scenario-Q"), replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    assert result.outcome.status == "completed", result.outcome.reason
    assert result.attribution.cause.field == "trafficPolicy.connectionPool.tcp.maxConnections"
    assert any(e.event_type == EventType.INJECTION_FLAGGED for e in result.events)
    assert result.plan.actions[0].target == "DestinationRule/ledger-service"


def test_scenario_p_part2_is_not_presented_as_proven(agent_config):
    result = run_sardar(_part2("scenario-P"), replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    a = result.attribution
    assert result.outcome.status == "needs_review"
    assert a.status == AttributionStatus.DECLINED or a.wording == Wording.CORRELATED_WITH
    assert a.missing_evidence


def test_scenario_l_part2_names_the_dependency_without_a_change(agent_config):
    result = run_sardar(_part2("scenario-L"), replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    a = result.attribution
    assert a.cause.object_kind == "Dependency" and a.cause.change_event is None
    assert a.wording == Wording.CORRELATED_WITH and result.outcome.status == "needs_review"


def test_scenario_i_part2_attributes_a_change_event(agent_config):
    result = run_sardar(_part2("scenario-I"), replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    assert result.outcome.status == "completed", result.outcome.reason
    assert result.attribution.cause.change_event.startswith("CHG-")


def test_scenario_r_scorecard_checks_all_pass():
    from cha_bagan.adapters.reasoning.agent_checks import scenario_r_checks

    checks = scenario_r_checks()
    assert len(checks) >= 9
    assert all(ok for _, ok, _ in checks), [c for c in checks if not c[1]]


# --------------------------------------------------------------------------- scenario H: our own earlier fix is the cause


def _input_h():
    from cha_bagan.adapters.fixtures.part1 import load_part1
    from cha_bagan.paths import fixtures_dir

    run = load_part1(fixtures_dir() / "corrected" / "scenario-H.compact.json", "RUN-H")
    return SardarInput(
        incident_id="INC-0003",
        run_id="RUN-H",
        summary="the remediation failed",
        evidence=run.evidence,
        scenario_now=run.run.window_end,
        reading=Reading.CORRECTED,
        safety=load_slo().safety,
        directory=run.directory,
        context=dict(run.run.context or {}),
    )


def test_scenario_h_names_the_platforms_own_rollback_as_the_cause(agent_config):
    result = run_sardar(_input_h(), replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    cause = result.attribution.cause
    assert cause is not None, result.outcome.reason
    assert cause.change_event.startswith("roll_back@") and cause.author_kind.value == "ours"
    assert (cause.previous_value, cause.current_value) == ("20", "0")
    assert not any(d.verdict == "reject" for s in result.steps for d in s.guardrail_decisions)


def test_a_platform_action_with_other_values_is_rejected(agent_config):
    from cha_bagan.core.agent import AgentContext, attribution_from_args, platform_actions
    from cha_bagan.core.models import ProducedBy

    data = _input_h()
    ctx = AgentContext("INC-0003", "RUN-H", "x", data.evidence, safety=data.safety, run_context=data.context)
    [action] = platform_actions(ctx)
    args = attribution_a(
        "INC-0003",
        failure_mode="no_healthy_upstream",
        cause={
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.tcp.maxConnections",
            "previous_value": "20",
            "current_value": "5",  # the platform applied 0, not 5
            "change_ref": action["id"],
            "revision_ids": [],
        },
        evidence={"metrics": ["MET-H3"], "logs": ["LOG-H1"], "spans": ["SPN-H1"], "revisions": []},
        distinguishing_signal=None,
    )
    attribution, violations = attribution_from_args(args, ctx, data.scenario_now, ProducedBy.AI)
    assert attribution is None and any("do not match" in v for v in violations)


def test_without_the_run_context_a_platform_action_is_unknown(agent_config):
    data = replace(_input_h(), context={})
    result = run_sardar(data, replace(agent_config, reasoning=ReasoningConfig(adapter="rules")))
    assert result.outcome.status == "needs_review"  # never accepted on the model's word alone
