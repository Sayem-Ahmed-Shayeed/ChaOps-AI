"""Part II plans: the same ladder and gates, and never a second revert once the cause is gone (M)."""

from __future__ import annotations

import dataclasses

import pytest

from cha_bagan.adapters.config_files import load_agent
from cha_bagan.core import attribution72h as a72
from cha_bagan.core.config import AutonomyConfig
from cha_bagan.core.gates import GateContext, autonomy_key, evaluate_gates, known_values
from cha_bagan.core.ladder import RETRY_BUDGET_SHARE, RETRY_FIELD, propose_plan
from cha_bagan.core.models import ActionDecision, AttributionStatus, AutonomyLevel, LadderLevel
from cha_bagan.paths import fixtures_dir
from cha_bagan.scorecard.part2_reader import read_scenario

from .brain import SLO, run

DIRECTORY = run("A").loaded.directory
NAMES = [f"scenario-{s}" for s in "IJKLMNOPQ"] + sorted(
    f"variants/{p.stem}" for p in (fixtures_dir() / "advanced" / "variants").glob("*.json"))
AUTONOMY = load_agent().autonomy


def analyse(name: str):
    r = read_scenario(name)
    analysis = a72.analyse_72h(r.evidence, r.timeline, SLO.services["payments-api"], SLO, context=r.context,
                               directory=DIRECTORY)
    return r, analysis


def plan_for(name: str, autonomy: AutonomyConfig = AUTONOMY):
    r, analysis = analyse(name)
    world = {"controllers": r.context.get("controllers"), "max_remediation_attempts": 1} | a72.plan_inputs(analysis)
    plan = propose_plan("INC-T", analysis.attribution, None, world)
    good, bad = known_values(analysis.attribution.cause)
    ctx = GateContext(now=r.timeline.now, safety=SLO.safety, autonomy=autonomy, cause=analysis.attribution.cause,
                      controllers=list(r.context.get("controllers") or []), known_good_values=good, known_bad_values=bad)
    return analysis, plan, [evaluate_gates(a, ctx) for a in plan.actions]


def named(name: str) -> bool:
    _, analysis = analyse(name)
    at = analysis.attribution
    return bool(at and at.status is AttributionStatus.ATTRIBUTED and at.cause)


PLANNED = [n for n in NAMES if named(n)]


@pytest.mark.parametrize("name", PLANNED)
def test_every_named_cause_gets_a_gated_plan_and_nothing_runs_unapproved(name: str) -> None:
    analysis, plan, decisions = plan_for(name)
    assert plan.actions or plan.state == "escalated"
    assert all(d.decision is not ActionDecision.READY for d in decisions)  # default levels: a human approves
    removed = bool(a72.plan_inputs(analysis))
    assert removed == (analysis.verification.verdict == "cause_removed_symptom_persists")
    reverts = [a for a in plan.actions if a.ladder_level is LadderLevel.ROLL_BACK or a.params.revert_of]
    if removed:
        assert not reverts, "the cause is already removed: a second revert is the loop"
        assert any("second revert" in c.reason for c in plan.considered)


def test_cause_removed_symptom_persists_gets_one_held_retry_budget() -> None:
    shed = [n for n in PLANNED if a72.plan_inputs(analyse(n)[1])]
    assert shed, "at least one file has a cause removed while the symptom persists"
    for name in shed:
        analysis, plan, decisions = plan_for(name)
        cause = analysis.attribution.cause
        [action] = plan.actions
        restored = float(next(f.previous_value for f in cause.fields if f.previous_value))
        assert action.ladder_level is LadderLevel.CIRCUIT_BREAK
        assert action.target == f"{cause.object_kind}/{cause.object_name}"
        assert [(s.field, s.to_value) for s in action.params.set] == [
            (RETRY_FIELD, str(max(1, round(restored * RETRY_BUDGET_SHARE))))]
        assert autonomy_key(action) == "retry_budget"
        assert decisions[0].decision is ActionDecision.HELD
        assert any(g.gate == "autonomy-level" and g.verdict.value == "hold" for g in decisions[0].gates)


def test_the_retry_budget_runs_only_when_an_operator_raises_its_level() -> None:
    name = next(n for n in PLANNED if a72.plan_inputs(analyse(n)[1]))
    r, analysis = analyse(name)
    raised = dataclasses.replace(AUTONOMY, per_action=AUTONOMY.per_action | {"retry_budget": AutonomyLevel.L3})
    _, _, before = plan_for(name)
    _, _, after = plan_for(name, raised)
    gate = lambda d: next(g for g in d.gates if g.gate == "autonomy-level")  # noqa: E731
    assert gate(before[0]).verdict.value == "hold" and gate(after[0]).verdict.value == "pass"


def test_no_restored_number_escalates_instead_of_guessing_a_budget() -> None:
    name = next(n for n in PLANNED if a72.plan_inputs(analyse(n)[1]))
    _, analysis = analyse(name)
    cause = analysis.attribution.cause
    blank = dataclasses.replace(cause, previous_value=None,
                                fields=[dataclasses.replace(f, previous_value=None) for f in cause.fields])
    attribution = dataclasses.replace(analysis.attribution, cause=blank)
    plan = propose_plan("INC-T", attribution, None, a72.plan_inputs(analysis))
    assert not plan.actions and plan.state == "escalated"
    assert plan.considered[-1].ladder_level is LadderLevel.ESCALATE


def test_nothing_removed_means_no_planning_input() -> None:
    assert a72.plan_inputs(None) == {}
    for name in NAMES:
        _, analysis = analyse(name)
        if analysis.verification is None or analysis.verification.verdict != "cause_removed_symptom_persists":
            assert a72.plan_inputs(analysis) == {}
