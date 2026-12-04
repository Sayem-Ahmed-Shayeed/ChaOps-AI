"""One call for the pipeline's Attribute stage: run Sardar and get back everything to store. Owner: Muhon.

    result = run_sardar(SardarInput(...), agent_config)
    store the result.attribution, result.plan and result.events; set flags.ai_unavailable

What it does, in order (PLAN.md section 8):

1. Picks the adapter named in config/agent.yaml (llm, rules or fault).
2. Runs the agent loop. If the AI is unavailable (no key, timeout, open breaker), the rules adapter
   takes over and the result is flagged for manual review. So the app works with the key removed.
3. When the AI answered, asks the rules for their answer too. If the two disagree, the incident goes
   to review with one question that shows both.
4. Optionally runs the Brain's safety gates on each proposed action (when a GateContext is given).
5. Turns every agent step into history events: agent_step, guardrail_rejected, injection_flagged.

The core stays pure: this module lives in adapters/ because it chooses adapters.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from cha_bagan.core.agent import (
    AgentContext,
    Correction,
    compare_with_rules,
    events_for_step,
    evidence_toolbox,
    load_prompts,
    run_agent,
    run_with_fallback,
)
from cha_bagan.core.config import AgentConfig, SafetyConfig
from cha_bagan.core.events import HistoryEvent
from cha_bagan.core.models import (
    AgentOutcome,
    AgentStep,
    Attribution,
    BlastRadius,
    EvidenceBundle,
    Plan,
    Reading,
    ServiceInfo,
)
from cha_bagan.core.ports import Reasoning, ReasoningUnavailable
from cha_bagan.paths import REPO_ROOT

from . import make_reasoning
from .rules import RulesContext, RulesReasoning


@dataclass
class SardarInput:
    incident_id: str
    run_id: str
    summary: str  # the impact line: "4,260 of 30,000 user requests failed (14.2%), burn 142x"
    evidence: EvidenceBundle
    scenario_now: datetime  # the scenario clock: "9 minutes ago" is measured against it
    reading: Reading
    safety: SafetyConfig
    directory: dict[str, ServiceInfo] = field(default_factory=dict)
    blast: BlastRadius | None = None
    world: dict[str, Any] = field(default_factory=dict)  # controllers, breakers: what propose_plan reads
    context: dict[str, Any] = field(default_factory=dict)  # the run's own extras (emergency pattern, principals)
    rules_attribution: Attribution | None = None  # Part II: the Brain's analyse_72h answer, when already computed
    corrections: list[Correction] = field(default_factory=list)  # stored operator decisions (R14)
    actions_this_hour: int = 0


@dataclass
class SardarResult:
    outcome: AgentOutcome
    ai_unavailable: bool
    adapter: str  # the adapter that produced the result: claude, rules or fault
    rules_agree: bool | None
    question: str | None  # one question for the operator, when there is one
    events: list[HistoryEvent]
    duration_ms: int

    @property
    def attribution(self) -> Attribution | None:
        return self.outcome.attribution

    @property
    def plan(self) -> Plan | None:
        return self.outcome.plan

    @property
    def steps(self) -> list[AgentStep]:
        return self.outcome.steps


class _Clock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def run_sardar(
    data: SardarInput,
    config: AgentConfig,
    *,
    primary: Reasoning | None = None,
    breaker: Any = None,
    faults_file: Path | None = None,
    should_stop: Callable[[], bool] = lambda: False,
    on_step: Callable[[AgentStep], None] = lambda step: None,
    gate_context: Any = None,
    prompts_dir: Path | None = None,
) -> SardarResult:
    """Run the agent for one incident. Never raises because the AI is down."""
    started = time.monotonic()
    rules_ctx = RulesContext(
        evidence=data.evidence,
        directory=data.directory,
        now=data.scenario_now,
        reading=data.reading,
        safety=data.safety,
        blast=data.blast,
        world=data.world,
        context=data.context,
        attribution=data.rules_attribution,
    )
    rules = RulesReasoning(lambda incident_id: rules_ctx)
    primary = primary or make_reasoning(
        config.reasoning, context_for=lambda incident_id: rules_ctx, faults_file=faults_file, breaker=breaker
    )
    principals = data.context.get("human_principals")
    ctx = AgentContext(
        incident_id=data.incident_id,
        run_id=data.run_id,
        summary=data.summary,
        evidence=data.evidence,
        safety=data.safety,
        actions_this_hour=data.actions_this_hour,
        human_principals=list(principals) if isinstance(principals, list) else None,
        prior_corrections=list(data.corrections),
        run_context=dict(data.context),
    )
    clock = _Clock(data.scenario_now)
    kwargs: dict[str, Any] = dict(
        toolbox=evidence_toolbox(ctx, config.tools, clock.now),
        budgets=config.budgets,
        autonomy=config.autonomy,
        tools=config.tools,
        clock=clock,
        on_step=on_step,
        should_stop=should_stop,
        prompts=load_prompts(prompts_dir or REPO_ROOT / "prompts"),
    )

    if primary.name == "rules":
        outcome, ai_unavailable, adapter = run_agent(ctx, primary, **kwargs), False, "rules"
    else:
        outcome, ai_unavailable = run_with_fallback(ctx, primary, rules, **kwargs)
        adapter = "rules" if ai_unavailable else primary.name

    rules_agree, question = None, None
    if adapter not in ("rules", "fault") and outcome.attribution is not None:
        try:
            rules_answer = rules.attribution_for(data.incident_id)
        except ReasoningUnavailable:
            rules_answer = None
        rules_agree, question = compare_with_rules(outcome.attribution, rules_answer)
        outcome.attribution.rules_agree = rules_agree
        if rules_agree is False and outcome.status == "completed":
            outcome.status, outcome.reason = "needs_review", question or "the AI and the rules disagree"
    if question is None and outcome.status == "needs_review":
        question = outcome.reason

    if gate_context is not None and outcome.plan is not None:
        outcome.plan = gated_plan(outcome.plan, outcome.attribution, gate_context)

    events = [e for step in outcome.steps for e in events_for_step(step, data.incident_id)]
    return SardarResult(
        outcome=outcome,
        ai_unavailable=ai_unavailable,
        adapter=adapter,
        rules_agree=rules_agree,
        question=question,
        events=events,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def gated_plan(plan: Plan, attribution: Attribution | None, gate_context: Any) -> Plan:
    """Run the Brain's safety gates on every action. The gates, not the model, decide what may run."""
    from cha_bagan.core.gates import apply_decision, evaluate_gates

    gctx = replace(gate_context, cause=attribution.cause if attribution else None)
    actions = [apply_decision(action, evaluate_gates(action, gctx)) for action in plan.actions]
    return replace(plan, actions=actions)
