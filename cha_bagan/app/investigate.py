"""Correlate, Attribute and Decide for one detected incident (PLAN.md sections 6.6, 6.7, 8). Owner: Tomal.

The agent proposes. The Brain's rules check it, measure the blast radius and set the severity,
and the safety gates decide whether anything may run. Nothing is executed here.
"""

from __future__ import annotations

from dataclasses import replace

from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.reasoning import make_reasoning
from cha_bagan.adapters.reasoning.rules import RulesContext, RulesReasoning
from cha_bagan.adapters.resilience import FallbackSafeReasoning, breaker_for, bulkhead_for, retry_budget_for
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.live_state import LLM_BREAKER_KEY
from cha_bagan.core.agent import (
    AgentContext,
    compare_with_rules,
    events_for_step,
    evidence_toolbox,
    load_prompts,
    run_with_fallback,
)
from cha_bagan.core.attribution import attribute
from cha_bagan.core.attribution72h import Analysis72h, plan_inputs
from cha_bagan.core.blast import assign_severity, compute_blast_radius
from cha_bagan.core.config import SloConfig
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.ladder import propose_plan
from cha_bagan.core.lifecycle import Trigger, advance, agent_stop_path, attribution_trigger, chain_end, plan_trigger
from cha_bagan.core.mechanisms import classify_failure
from cha_bagan.core.models import (
    ActionDecision,
    AgentStep,
    Attribution,
    AttributionStatus,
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

from .corrections import stored as stored_corrections
from .part2 import blast_72h, is_72_hour
from .planning import gate, world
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
    if is_72_hour(run):
        blast = blast_72h(run, sli, attribution, _directory(run))
    else:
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


def propose(
    store: Store,
    run: Run,
    config: SloConfig,
    attribution: Attribution,
    blast: BlastRadius,
    severity: Severity,
    incident_id: str,
    agent_plan: Plan | None = None,
    analysis: Analysis72h | None = None,
) -> tuple[Plan | None, Trigger | None]:
    """The gated plan for an attributed cause, or nothing when the chain ends here.

    A 72-hour run plans through the same ladder and gates. Its verification can say the cause is
    already removed while the symptom persists: then only the rules' plan counts, so no agent
    can propose a second revert (the loop of scenario M).
    """
    if chain_end(severity, attribution):
        return None, None
    evidence = store.evidence_bundle(run.run_id)
    inputs = world(run, config, evidence, attribution.cause) | plan_inputs(analysis)
    rules_plan = propose_plan(incident_id, attribution, blast, inputs)
    plan = rules_plan
    if inputs.get("cause_removed"):
        agent_plan = None
    if rules_plan.state != "escalated" and agent_plan is not None and agent_plan.actions:
        plan = agent_plan
        plan.considered = plan.considered or rules_plan.considered
    agent = agent_config(store)
    for action in plan.actions:
        gate(action, run, config, agent, attribution.cause, blast, evidence)
    trigger = plan_trigger(plan)
    plan.state = {
        Trigger.PLAN_HELD: "awaiting_approval",
        Trigger.PLAN_REFUSED: "escalated",
        Trigger.PLAN_READY: "ready",
    }[trigger]
    return plan, trigger


def investigate(
    store: Store,
    incident_id: str,
    config: SloConfig,
    sli: SliResult,
    burn: BurnResult,
    analysis: Analysis72h | None = None,
) -> None:
    """Take a DETECTED incident as far as the gates allow. The model runs outside any transaction."""
    incident = store.incident(incident_id)
    run = store.get_run(incident["run_id"])
    evidence = store.evidence_bundle(run.run_id)
    agent = agent_config(store)
    clock = ScenarioClock.for_run(run)
    if analysis is None:
        rules, rules_blast, _ = rules_view(store, run, config, sli, burn)
    else:
        rules = analysis.attribution
        rules_blast, _ = _impact(store, run, config, sli, burn, rules)

    rules_context = RulesContext(
        evidence=evidence,
        directory=_directory(run),
        now=clock.now(),
        reading=run.reading,
        safety=config.safety,
        blast=rules_blast,
        world=world(run, config, evidence, rules.cause) | plan_inputs(analysis),
        context=run.context,
        attribution=rules if analysis else None,
    )
    agent_context = AgentContext(
        incident_id,
        run.run_id,
        incident["summary"],
        evidence,
        safety=config.safety,
        human_principals=run.context.get("human_principals"),
        run_context=run.context,
        prior_corrections=stored_corrections(store),  # R14: earlier reviewer decisions, cited when relevant
    )
    steps: list[AgentStep] = []

    def on_step(step: AgentStep) -> None:
        # numbered here: the input check and a fallback run each restart their own count
        steps.append(replace(step, step_no=len(steps) + 1, at=WallClock().now()))

    def should_stop() -> bool:
        return agent_config(store).autonomy.kill_switch

    context_for = lambda _id: rules_context  # noqa: E731
    llm_breaker = breaker_for("llm")  # shared by every job in this process (PLAN.md 8.7)
    outcome, ai_unavailable = run_with_fallback(
        agent_context,
        FallbackSafeReasoning(
            make_reasoning(
                agent.reasoning, context_for=context_for, breaker=llm_breaker,
                bulkhead=bulkhead_for("llm"), retry_budget=retry_budget_for("llm"),
            )
        ),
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

    store.put_state(LLM_BREAKER_KEY, llm_breaker.snapshot(), WallClock().now())

    # The agent's answer when it gave one, otherwise the rules'
    attribution = outcome.attribution or rules
    agrees, question = compare_with_rules(outcome.attribution, rules)
    attribution.rules_agree = agrees
    blast, severity = _impact(store, run, config, sli, burn, attribution)
    if analysis is not None:
        severity = analysis.severity  # judged on the 72-hour ladder, not one window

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
    # An agent that stopped and escalated (a budget breach, PLAN.md 8.4) takes the statement's own moves
    # from ATTRIBUTING: ATTRIBUTED -> PLANNING -> ESCALATED with a named cause, NEEDS_REVIEW without one.
    stop_path = agent_stop_path(outcome.status, attribution) if outcome.status == "escalated" else ()
    if stop_path:
        trigger = stop_path[0]
    else:
        trigger = Trigger.CAUSE_DECLINED if review_reason else attribution_trigger(attribution)
    move(
        trigger,
        attribution.narrative if len(stop_path) > 1 else (review_reason or attribution.narrative),
        evidence=to_jsonable(attribution.evidence),
        cause=to_jsonable(attribution.cause),
        ruled_out=attribution.ruled_out,
    )
    for later in stop_path[1:]:
        move(later, f"The agent stopped: {outcome.reason}")
    # Sent to review with a cause still named is not a refusal to attribute
    if attribution.status is AttributionStatus.ATTRIBUTED:
        history = [e for e in history if e.event_type is not EventType.CAUSE_DECLINED]
    event(EventType.SEVERITY_CHANGED, severity.reason, level=severity.level.value)

    if status is IncidentState.ATTRIBUTED:
        plan, next_step = propose(
            store, run, config, attribution, blast, severity, incident_id, outcome.plan, analysis=analysis
        )
        if plan is None:
            event(EventType.STATUS_CHANGED, chain_end(severity, attribution) or "no plan: a human decides")
        else:
            move(Trigger.START_PLANNING)
            event(EventType.PLAN_PROPOSED, f"{len(plan.actions)} action(s), {plan.state}", plan=to_jsonable(plan))
            for action in plan.actions:
                if action.decision is ActionDecision.REFUSED:
                    reason = next((g.reason for g in action.gates if g.verdict is GateVerdict.REFUSE), "refused")
                    event(EventType.ACTION_REFUSED, reason, action_id=action.id, gate=action.stopped_at)
            if next_step is Trigger.PLAN_READY:
                event(EventType.STATUS_CHANGED, "The plan is ready to run")
            else:
                refusals = [g.reason for a in plan.actions for g in a.gates if g.verdict is GateVerdict.REFUSE]
                why = refusals or [c.reason for c in plan.considered[-2:]]
                move(next_step, "; ".join(why) if next_step is Trigger.PLAN_REFUSED else approval_note(plan))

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
        from .commands import run_by_agent  # commands imports this module, so it is imported here

        history += run_by_agent(store, current, tx)
        store.update_incident(current, tx)
        for item in history:
            store.append(item, tx=tx)


def approval_note(plan: Plan) -> str:
    """Why a person must approve: the held step and the gate that holds it, in the event's note."""
    held = next((a for a in plan.actions if a.decision is not ActionDecision.REFUSED), None)
    if held is None:
        return "approval needed"
    reason = next((g.reason for g in held.gates if g.verdict is GateVerdict.HOLD), "")
    return f"approval needed: {held.ladder_level.value} on {held.target}" + (
        f", held by {held.stopped_at} ({reason})" if held.stopped_at and reason else ""
    )
