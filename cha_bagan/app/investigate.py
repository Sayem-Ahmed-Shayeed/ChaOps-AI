"""Correlate, Attribute and Decide for one detected incident (PLAN.md sections 6.6, 6.7, 8). Owner: Tomal.

The agent proposes. The Brain's rules check it, measure the blast radius and set the severity,
and the safety gates decide whether anything may run. Nothing is executed here.
"""

from __future__ import annotations

from dataclasses import replace

from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.reasoning import make_reasoning
from cha_bagan.adapters.reasoning.rules import RulesContext, RulesReasoning
from cha_bagan.adapters.resilience import FallbackSafeReasoning
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.agent import (
    AgentContext,
    compare_with_rules,
    events_for_step,
    evidence_toolbox,
    load_prompts,
    run_with_fallback,
)
from cha_bagan.core.attribution import attribute
from cha_bagan.core.blast import assign_severity, compute_blast_radius
from cha_bagan.core.config import SloConfig
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.gates import GateContext, apply_decision, evaluate_gates, known_values
from cha_bagan.core.ladder import propose_plan
from cha_bagan.core.lifecycle import Trigger, advance, attribution_trigger, chain_end, plan_trigger
from cha_bagan.core.mechanisms import classify_failure
from cha_bagan.core.models import (
    ActionDecision,
    AgentStep,
    Attribution,
    BlastRadius,
    BurnResult,
    GateVerdict,
    IncidentState,
    Plan,
    Run,
    ServiceInfo,
    Severity,
    SliResult,
    to_jsonable,
)
from cha_bagan.paths import REPO_ROOT

from .settings_values import agent_config

ACTOR, ROLE = "cha-bagan-ops", "auto_agent"


def rules_view(store: Store, run: Run, config: SloConfig, sli: SliResult, burn: BurnResult):
    """What the rules alone say: attribution, blast radius and severity."""
    evidence = store.evidence_bundle(run.run_id)
    directory = _directory(run)
    now = ScenarioClock.for_run(run).now()
    failure = classify_failure(evidence, run.reading)
    attribution = attribute(
        evidence, directory, now, run.reading, config.safety, context=run.context, failure=failure
    )
    blast, severity = _impact(store, run, config, sli, burn, attribution)
    return attribution, blast, severity


def _impact(
    store: Store, run: Run, config: SloConfig, sli: SliResult, burn: BurnResult, attribution: Attribution
) -> tuple[BlastRadius, Severity]:
    blast = compute_blast_radius(
        store.requests(run.run_id),
        store.series(run.run_id),
        _directory(run),
        run.context.get("edge_path"),
        attribution,
        exclusions=config.exclusions,
    )
    return blast, assign_severity(burn, blast, attribution, sli=sli)


def _directory(run: Run) -> dict[str, ServiceInfo]:
    return {
        s["id"]: ServiceInfo(id=s["id"], owner=s.get("owner"), edge_path=bool(s.get("edge_path", False)))
        for s in run.context.get("services") or []
        if isinstance(s, dict) and "id" in s
    }


def _world(run: Run, config: SloConfig, evidence) -> dict:
    context = run.context
    return {
        "controllers": context.get("controllers"),
        "metrics": evidence.metrics,
        "repository": evidence.revisions[0].repository if evidence.revisions else None,
        "remediation_attempts": 1 if context.get("remediation_attempt") else 0,
        "max_remediation_attempts": config.safety.max_remediation_attempts,
        "canary_routes": context.get("active_canary_routes"),
    }


def _gate(plan: Plan, run: Run, config: SloConfig, autonomy, attribution: Attribution, blast, evidence) -> None:
    context = run.context
    good, bad = known_values(attribution.cause)
    canary = {str(r["route"]) for r in context.get("active_canary_routes") or [] if isinstance(r, dict) and r.get("route")}
    gate_context = GateContext(
        now=ScenarioClock.for_run(run).now(),
        safety=config.safety,
        autonomy=autonomy,
        cause=attribution.cause,
        controllers=list(context.get("controllers") or []),
        blast_radius=blast,
        known_good_values=good,
        known_bad_values=bad,
        human_principals=context.get("human_principals"),
        declared_emergency_pattern=context.get("declared_emergency_pattern"),
        repository=evidence.revisions[0].repository if evidence.revisions else None,
        in_scope_objects=canary,
    )
    for action in plan.actions:
        apply_decision(action, evaluate_gates(action, gate_context))


def investigate(store: Store, incident_id: str, config: SloConfig, sli: SliResult, burn: BurnResult) -> None:
    """Take a DETECTED incident as far as the gates allow. The model runs outside any transaction."""
    incident = store.incident(incident_id)
    run = store.get_run(incident["run_id"])
    evidence = store.evidence_bundle(run.run_id)
    agent = agent_config(store)
    clock = ScenarioClock.for_run(run)
    rules, rules_blast, _ = rules_view(store, run, config, sli, burn)

    rules_context = RulesContext(
        evidence=evidence,
        directory=_directory(run),
        now=clock.now(),
        reading=run.reading,
        safety=config.safety,
        blast=rules_blast,
        world=_world(run, config, evidence),
    )
    agent_context = AgentContext(
        incident_id,
        run.run_id,
        incident["summary"],
        evidence,
        safety=config.safety,
        human_principals=run.context.get("human_principals"),
    )
    steps: list[AgentStep] = []

    def on_step(step: AgentStep) -> None:
        steps.append(replace(step, at=WallClock().now()))

    def should_stop() -> bool:
        return agent_config(store).autonomy.kill_switch

    context_for = lambda _id: rules_context  # noqa: E731
    outcome, ai_unavailable = run_with_fallback(
        agent_context,
        FallbackSafeReasoning(make_reasoning(agent.reasoning, context_for=context_for)),
        RulesReasoning(context_for),
        toolbox=evidence_toolbox(agent_context, agent.tools, clock.now),
        budgets=agent.budgets,
        autonomy=agent.autonomy,
        tools=agent.tools,
        clock=clock,
        on_step=on_step,
        should_stop=should_stop,
        prompts=load_prompts(REPO_ROOT / "prompts"),
    )

    # The agent's answer when it gave one, otherwise the rules'
    attribution = outcome.attribution or rules
    agrees, question = compare_with_rules(outcome.attribution, rules)
    attribution.rules_agree = agrees
    blast, severity = _impact(store, run, config, sli, burn, attribution)

    review_reason = ""
    if ai_unavailable or outcome.status in ("needs_review", "escalated", "stopped"):
        review_reason = outcome.reason
    if question:
        review_reason = question

    plan = None
    status = IncidentState.DETECTED
    history: list[HistoryEvent] = []

    def event(event_type: EventType, note: str, **data) -> None:
        history.append(
            HistoryEvent(
                event_type=event_type,
                entity_type="incident",
                entity_id=incident_id,
                incident_id=incident_id,
                actor=ACTOR,
                role=ROLE,
                at=WallClock().now(),
                note=note,
                data=data,
            )
        )

    def move(trigger: Trigger, note: str = "", **data) -> None:
        nonlocal status
        status, events = advance(
            status, trigger, incident_id=incident_id, actor=ACTOR, role=ROLE, at=WallClock().now(), note=note
        )
        for item in events:
            item.data |= data
        history.extend(events)

    for step in steps:
        history.extend(events_for_step(step, incident_id))
    if ai_unavailable:
        event(EventType.AI_UNAVAILABLE, outcome.reason)

    move(Trigger.START_ATTRIBUTION)
    trigger = Trigger.CAUSE_DECLINED if review_reason else attribution_trigger(attribution)
    move(
        trigger,
        review_reason or attribution.narrative,
        evidence=to_jsonable(attribution.evidence),
        cause=to_jsonable(attribution.cause),
        ruled_out=attribution.ruled_out,
    )
    event(EventType.SEVERITY_CHANGED, severity.reason, level=severity.level.value)

    stop = chain_end(severity, attribution)
    if status is IncidentState.ATTRIBUTED and stop:
        event(EventType.STATUS_CHANGED, stop)
    elif status is IncidentState.ATTRIBUTED:
        move(Trigger.START_PLANNING)
        world = _world(run, config, evidence)
        rules_plan = propose_plan(incident_id, attribution, blast, world)
        plan = rules_plan
        if rules_plan.state != "escalated" and outcome.plan is not None and outcome.plan.actions:
            plan = outcome.plan
            plan.considered = plan.considered or rules_plan.considered
        _gate(plan, run, config, agent.autonomy, attribution, blast, evidence)
        next_step = plan_trigger(plan)
        plan.state = {
            Trigger.PLAN_HELD: "awaiting_approval",
            Trigger.PLAN_REFUSED: "escalated",
            Trigger.PLAN_READY: "ready",
        }[next_step]
        event(EventType.PLAN_PROPOSED, f"{len(plan.actions)} action(s), {plan.state}", plan=to_jsonable(plan))
        for action in plan.actions:
            if action.decision is ActionDecision.REFUSED:
                reason = next((g.reason for g in action.gates if g.verdict is GateVerdict.REFUSE), "refused")
                event(EventType.ACTION_REFUSED, reason, action_id=action.id, gate=action.stopped_at)
        if next_step is Trigger.PLAN_READY:
            # Execution is not built yet, so a ready plan waits in PLANNING
            event(EventType.STATUS_CHANGED, "The plan is ready. Execution is not built yet")
        else:
            refusals = [g.reason for a in plan.actions for g in a.gates if g.verdict is GateVerdict.REFUSE]
            why = refusals or [c.reason for c in plan.considered[-2:]]
            move(next_step, "; ".join(why) if next_step is Trigger.PLAN_REFUSED else "approval needed")

    conflict = bool(plan) and any(
        g.gate == "self-heal-ownership" and g.verdict is GateVerdict.REFUSE for a in plan.actions for g in a.gates
    )
    if conflict:
        event(EventType.CONTROLLER_CONFLICT_DETECTED, "a self-healing controller owns the target")

    with store.transaction() as tx:
        current = store.incident(incident_id)
        current.update(
            status=status.value,
            severity=to_jsonable(severity),
            attribution=to_jsonable(attribution),
            blast_radius=to_jsonable(blast),
            plan=to_jsonable(plan),
            version=current["version"] + 1,
        )
        current["flags"] |= {
            "ai_unavailable": ai_unavailable,
            "injection_detected": bool(attribution.injection_flags)
            or any(e.event_type is EventType.INJECTION_FLAGGED for e in history),
            "controller_conflict": conflict,
            "unattributed": attribution.cause is None,
        }
        current["labels"] |= {"attribution": "implemented"} | ({"remediation": "simulated"} if plan else {})
        store.update_incident(current, tx)
        for item in history:
            store.append(item, tx=tx)
