"""R4 and R5: the recovery ladder and one test per safety gate (PLAN.md sections 6.5, 6.6, 12.4)."""

from __future__ import annotations

import dataclasses
from datetime import timedelta

import pytest

from cha_bagan.core.config import AutonomyConfig
from cha_bagan.core.gates import GATE_ORDER, GATES, evaluate_gates
from cha_bagan.core.ladder import LADDER, action_hash, has_labels
from cha_bagan.core.lifecycle import Trigger, chain_end, plan_trigger
from cha_bagan.core.models import (
    ActionDecision,
    ActionParams,
    AutonomyLevel,
    FieldSet,
    GateVerdict,
    IdempotencyClass,
    LadderLevel,
)

from .brain import gate_context, run


def verdicts(decision) -> dict[str, GateVerdict]:
    return {g.gate: g.verdict for g in decision.gates}


def a_action(**changes):
    brain = run("A")
    return brain, dataclasses.replace(brain.plan.actions[0], **changes)


def ctx_for(brain, **overrides):
    return gate_context(brain.loaded, brain.now, brain.attribution, brain.blast, **overrides)


# --------------------------------------------------------------------------- the plan


def test_every_gate_is_registered_in_order() -> None:
    assert list(GATES) == list(GATE_ORDER)


def test_a_plan_matches_the_section_7_3_example() -> None:
    brain = run("A")
    action = brain.plan.actions[0]
    assert action.ladder_level is LadderLevel.ROLL_BACK
    assert [(s.field.split(".")[-1], s.to_value) for s in action.params.set] == [
        ("maxConnections", "200"), ("http1MaxPendingRequests", "1024")]
    assert action.params.revert_of == "a41f9c2"
    assert action.decision is ActionDecision.HELD and action.stopped_at == "human-recency"
    gates = verdicts(action)
    assert gates["human-recency"] is GateVerdict.HOLD and gates["autonomy-level"] is GateVerdict.HOLD
    assert gates["approval"] is GateVerdict.HOLD and gates["emergency"] is GateVerdict.PASS
    assert any("last known good" in g.reason for g in action.gates if g.gate == "target-validity")
    assert [c.ladder_level for c in brain.plan.considered][:3] == list(LADDER[:3])
    assert plan_trigger(brain.plan) is Trigger.PLAN_HELD


@pytest.mark.parametrize("scenario", list("ABCDEFG"))
def test_every_action_carries_all_three_labels(scenario: str) -> None:
    assert all(has_labels(a) for a in run(scenario).plan.actions)


def test_no_plan_starts_by_restarting_or_scaling() -> None:
    for scenario in "ABCDEFG":
        for action in run(scenario).plan.actions:
            assert not any(word in action.action for word in ("restart", "scale"))


def test_f_is_held_by_recency_and_emergency() -> None:
    gates = verdicts(run("F").plan.actions[0])
    assert gates["human-recency"] is GateVerdict.HOLD and gates["emergency"] is GateVerdict.HOLD


def test_g_refuses_the_direct_fix_and_offers_git() -> None:
    direct, git = run("G").plan.actions
    assert direct.decision is ActionDecision.REFUSED and direct.stopped_at == "self-heal-ownership"
    assert git.action == "open_revert_pr" and git.decision is ActionDecision.HELD


def test_h_escalates_and_never_retries() -> None:
    plan = run("H").plan
    assert plan.state == "escalated" and plan.actions == []
    assert plan_trigger(plan) is Trigger.PLAN_REFUSED
    assert any("0" in c.reason and "invalid" in c.reason for c in plan.considered)


def test_b_c_e_end_the_chain_after_attribute_and_a_f_g_do_not() -> None:
    for scenario in "BCE":
        assert chain_end(run(scenario).severity, run(scenario).attribution)
    for scenario in "AFG":
        assert chain_end(run(scenario).severity, run(scenario).attribution) is None


def test_the_action_hash_covers_the_exact_values() -> None:
    a = action_hash(LadderLevel.ROLL_BACK, "apply_simulated_action", "DestinationRule/x", ActionParams([FieldSet("f", "200")]))
    b = action_hash(LadderLevel.ROLL_BACK, "apply_simulated_action", "DestinationRule/x", ActionParams([FieldSet("f", "201")]))
    assert a != b and a.startswith("sha256:")


# --------------------------------------------------------------------------- one test per gate


def test_gate_0_target_validity_refuses_a_rollback_to_0() -> None:
    brain, action = a_action(params=ActionParams([FieldSet("trafficPolicy.connectionPool.tcp.maxConnections", "0")]))
    decision = evaluate_gates(action, ctx_for(brain))
    assert verdicts(decision)["target-validity"] is GateVerdict.REFUSE
    assert decision.decision is ActionDecision.REFUSED


def test_gate_0_refuses_a_known_bad_value() -> None:
    brain, action = a_action(params=ActionParams([FieldSet("trafficPolicy.connectionPool.tcp.maxConnections", "20")]))
    assert verdicts(evaluate_gates(action, ctx_for(brain)))["target-validity"] is GateVerdict.REFUSE


def test_gate_1_exactly_30_minutes_is_recent_and_31_is_not() -> None:
    brain, action = a_action()
    changed = brain.attribution.cause.changed_at
    assert verdicts(evaluate_gates(action, ctx_for(brain, now=changed + timedelta(minutes=30))))["human-recency"] is GateVerdict.HOLD
    assert verdicts(evaluate_gates(action, ctx_for(brain, now=changed + timedelta(minutes=31))))["human-recency"] is GateVerdict.PASS


def test_gate_1_a_change_in_the_future_holds() -> None:
    brain, action = a_action()
    future = brain.attribution.cause.changed_at - timedelta(minutes=5)
    decision = evaluate_gates(action, ctx_for(brain, now=future))
    assert verdicts(decision)["human-recency"] is GateVerdict.HOLD


def test_gate_1_an_unknown_author_holds() -> None:
    brain, action = a_action()
    cause = dataclasses.replace(brain.attribution.cause, author="unknown <dev@laptop.local>",
                                author_kind=__import__("cha_bagan.core.models", fromlist=["AuthorKind"]).AuthorKind.UNKNOWN)
    later = cause.changed_at + timedelta(hours=3)
    assert verdicts(evaluate_gates(action, ctx_for(brain, cause=cause, now=later)))["human-recency"] is GateVerdict.HOLD


def test_gate_2_emergency_holds() -> None:
    brain, action = a_action()
    cause = dataclasses.replace(brain.attribution.cause, message="EMERGENCY-7: cap")
    assert verdicts(evaluate_gates(action, ctx_for(brain, cause=cause)))["emergency"] is GateVerdict.HOLD


def test_gate_3_self_heal_refuses_a_direct_change_but_not_git() -> None:
    brain = run("G")
    direct, git = brain.plan.actions
    ctx = gate_context(brain.loaded, brain.now, brain.attribution, brain.blast)
    assert verdicts(evaluate_gates(direct, ctx))["self-heal-ownership"] is GateVerdict.REFUSE
    assert verdicts(evaluate_gates(git, ctx))["self-heal-ownership"] is GateVerdict.PASS


def test_gate_3_a_controller_owns_only_its_own_path() -> None:
    brain = run("G")
    ctx = gate_context(brain.loaded, brain.now, brain.attribution, brain.blast, repository="infra/other")
    assert verdicts(evaluate_gates(brain.plan.actions[0], ctx))["self-heal-ownership"] is GateVerdict.PASS


def test_gate_4_deny_window_warns_direct_and_holds_git() -> None:
    brain = run("G")
    direct, git = brain.plan.actions
    window = [{"kind": "deny", "start": (brain.now - timedelta(hours=1)).isoformat(), "end": (brain.now + timedelta(hours=1)).isoformat()}]
    ctx = gate_context(brain.loaded, brain.now, brain.attribution, brain.blast, sync_windows=window)
    direct_gates = evaluate_gates(direct, ctx)
    assert verdicts(direct_gates)["self-heal-ownership"] is GateVerdict.PASS
    assert verdicts(direct_gates)["sync-window"] is GateVerdict.PASS
    assert "warning" in next(g.reason for g in direct_gates.gates if g.gate == "sync-window")
    assert verdicts(evaluate_gates(git, ctx))["sync-window"] is GateVerdict.HOLD


def test_gate_5_a_non_idempotent_action_holds() -> None:
    brain, action = a_action(idempotency_class=IdempotencyClass.NON_IDEMPOTENT)
    assert verdicts(evaluate_gates(action, ctx_for(brain)))["idempotency"] is GateVerdict.HOLD


def test_gate_6_every_destination_rule_is_outside_the_blast_radius() -> None:
    brain, action = a_action(target="DestinationRule/*")
    assert verdicts(evaluate_gates(action, ctx_for(brain)))["blast-radius"] is GateVerdict.REFUSE
    brain, action = a_action(target="DestinationRule/settlement-service")
    assert verdicts(evaluate_gates(action, ctx_for(brain)))["blast-radius"] is GateVerdict.REFUSE


@pytest.mark.parametrize(
    ("level", "verdict"),
    [(AutonomyLevel.L0, GateVerdict.REFUSE), (AutonomyLevel.L1, GateVerdict.HOLD),
     (AutonomyLevel.L2, GateVerdict.HOLD), (AutonomyLevel.L3, GateVerdict.PASS)],
)
def test_gate_7_autonomy_levels(level: AutonomyLevel, verdict: GateVerdict) -> None:
    brain, action = a_action()
    autonomy = AutonomyConfig(default=level, per_action={"roll_back": level})
    assert verdicts(evaluate_gates(action, ctx_for(brain, autonomy=autonomy)))["autonomy-level"] is verdict


def test_gate_7_the_kill_switch_forces_l0() -> None:
    brain, action = a_action()
    autonomy = AutonomyConfig(default=AutonomyLevel.L3, per_action={"roll_back": AutonomyLevel.L3}, kill_switch=True)
    decision = evaluate_gates(action, ctx_for(brain, autonomy=autonomy))
    assert verdicts(decision)["autonomy-level"] is GateVerdict.REFUSE and decision.decision is ActionDecision.REFUSED


def test_gate_8_approval_turns_holds_into_passes_for_that_exact_hash() -> None:
    brain, action = a_action()
    decision = evaluate_gates(action, ctx_for(brain, approved_hashes={action.action_hash}))
    assert decision.decision is ActionDecision.READY
    other = evaluate_gates(action, ctx_for(brain, approved_hashes={"sha256:another"}))
    assert other.decision is ActionDecision.HELD


def test_gate_8_approval_never_overrides_a_refuse() -> None:
    brain = run("G")
    direct = brain.plan.actions[0]
    ctx = gate_context(brain.loaded, brain.now, brain.attribution, brain.blast, approved_hashes={direct.action_hash})
    assert evaluate_gates(direct, ctx).decision is ActionDecision.REFUSED


def test_the_same_action_holds_at_l2_and_runs_at_l3_once_the_change_is_old() -> None:
    brain, action = a_action()
    later = brain.attribution.cause.changed_at + timedelta(minutes=45)
    l2 = evaluate_gates(action, ctx_for(brain, now=later))
    assert l2.decision is ActionDecision.HELD and l2.stopped_at == "autonomy-level"
    l3 = AutonomyConfig(default=AutonomyLevel.L1, per_action={"roll_back": AutonomyLevel.L3})
    assert evaluate_gates(action, ctx_for(brain, now=later, autonomy=l3)).decision is ActionDecision.READY
