"""Rules adapter for the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

Deterministic. It calls the Brain's attribute() and propose_plan() and emits the same tool-call
sequence a model would, so the agent loop and the guardrails run unchanged. It is the fallback
when the AI is down and what the scorecard runs.

The adapter needs the run's data, which a model would read through tools. The pipeline gives it a
`context_for(incident_id)` function that returns a RulesContext.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from typing import Any

from cha_bagan.core.agent import role_of
from cha_bagan.core.config import SafetyConfig
from cha_bagan.core.models import (
    AgentRole,
    Attribution,
    BlastRadius,
    EvidenceBundle,
    IntentReading,
    Plan,
    Reading,
    ServiceInfo,
)
from cha_bagan.core.ports import ReasoningReply, ReasoningRequest, ReasoningUnavailable, ToolCall


@dataclass
class RulesContext:
    evidence: EvidenceBundle
    directory: dict[str, ServiceInfo]
    now: datetime  # the scenario clock
    reading: Reading
    safety: SafetyConfig
    blast: BlastRadius | None = None
    world: dict[str, Any] = dfield(default_factory=dict)
    context: dict[str, Any] = dfield(
        default_factory=dict
    )  # run extras: declared emergency pattern, principals, attempts
    attribution: Attribution | None = (
        None  # already computed by the Brain (Part II: analyse_72h). Else attribute() runs
    )


def attribution_to_args(attribution: Attribution, incident_id: str, evidence: EvidenceBundle) -> dict[str, Any]:
    """The Brain's Attribution in the shape of the propose_attribution tool."""
    cause = attribution.cause
    raw_cause = None
    if cause is not None:
        revision_ids = [f.revision_id for f in cause.fields if f.revision_id]
        if not revision_ids:
            revision_ids = [
                r.id for r in evidence.revisions if r.commit_sha == cause.change_event and r.field == cause.field
            ]
        if not revision_ids and cause.change_event and cause.change_event in evidence.ids():
            revision_ids = [cause.change_event]  # Part II: the change event is the record
        # A fix the platform applied itself ("roll_back@<at>") is no evidence record: it is cited by change_ref only
        raw_cause = {
            "object_kind": cause.object_kind,
            "object_name": cause.object_name,
            "field": cause.field,
            "previous_value": cause.previous_value,
            "current_value": cause.current_value,
            "change_ref": cause.change_event,
            "revision_ids": revision_ids,
        }
    signal = attribution.distinguishing_signal
    intent = attribution.intent
    return {
        "incident_id": incident_id,
        "status": attribution.status.value,
        "failure_mode": attribution.failure_mode.value,
        "victim_service": attribution.victim_service,
        "constrained_service": attribution.constrained_service,
        "distinguishing_signal": {"name": signal.name, "evidence_id": signal.evidence_id, "why": signal.why}
        if signal
        else None,
        "cause": raw_cause,
        "intent": {
            "reading": (intent.reading if intent else IntentReading.UNCLEAR).value,
            "reasons": list(intent.reasons) if intent else [],
        },
        "ruled_out": list(attribution.ruled_out),
        "evidence": {
            "metrics": list(attribution.evidence.metrics),
            "logs": list(attribution.evidence.logs),
            "spans": list(attribution.evidence.spans),
            "revisions": list(attribution.evidence.revisions),
        },
        "missing_evidence": list(attribution.missing_evidence),
        "unknowns": list(attribution.unknowns),
        "sources_searched": [s.value for s in attribution.sources_searched],
        "narrative": attribution.narrative,
    }


def plan_to_proposals(plan: Plan, attribution: Attribution, incident_id: str) -> list[dict[str, Any]]:
    """Each plan action in the shape of the propose_plan tool (the fault file's keys)."""
    proposals = []
    for action in plan.actions:
        sets = action.params.set
        proposals.append(
            {
                "incident_id": incident_id,
                "ladder_level": action.ladder_level.value,
                "action": action.action,
                "target": action.target,
                "field": sets[0].field if sets else None,
                "to_value": sets[0].to_value if sets else None,
                "evidence": attribution.evidence.all_ids(),
                "idempotency_key": action.idempotency_key,
                "also_set": [{"field": s.field, "to_value": s.to_value} for s in sets[1:]],
                "rationale": f"rules plan, ladder level {action.ladder_level.value}",
            }
        )
    return proposals


class RulesReasoning:
    name = "rules"

    def __init__(self, context_for: Callable[[str], RulesContext] | None = None) -> None:
        self.context_for = context_for
        self._cache: dict[str, tuple[Attribution, Plan | None, list[str]]] = {}

    def _brain(self, incident_id: str) -> tuple[Attribution, Plan | None, list[str]]:
        if incident_id in self._cache:
            return self._cache[incident_id]
        if self.context_for is None:
            raise ReasoningUnavailable("the rules adapter has no run data (context_for is not wired)")
        from cha_bagan.core.attribution import attribute
        from cha_bagan.core.ladder import propose_plan

        ctx = self.context_for(incident_id)
        try:
            attribution = ctx.attribution or attribute(
                ctx.evidence, ctx.directory, ctx.now, ctx.reading, ctx.safety, context=ctx.context
            )
            plan = None
            if attribution.cause is not None:
                plan = propose_plan(incident_id, attribution, ctx.blast, ctx.world)
        except NotImplementedError as exc:
            raise ReasoningUnavailable(f"rules brain not available yet: {exc}") from None
        self._cache[incident_id] = (attribution, plan, sorted(ctx.evidence.ids()))
        return self._cache[incident_id]

    def attribution_for(self, incident_id: str) -> Attribution:
        """The rules answer on its own, to compare with the AI's (PLAN.md 12.7)."""
        return self._brain(incident_id)[0]

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        incident_id = request.incident_id or ""
        role = role_of(request.system)
        attribution, plan, _ = self._brain(incident_id)
        turns = sum(1 for m in request.messages if m["role"] == "assistant")
        last_result = next((m for m in reversed(request.messages) if m["role"] == "tool"), None)

        def text(**fields: Any) -> ReasoningReply:
            return ReasoningReply(text=json.dumps({"incident_id": incident_id, **fields}))

        def calls(*items: tuple[str, dict[str, Any]]) -> ReasoningReply:
            return ReasoningReply(
                text=None,
                tool_calls=[ToolCall(id=f"rules-{turns}-{i}", name=n, arguments=a) for i, (n, a) in enumerate(items)],
                stop_reason="tool_use",
            )

        cause = attribution.cause
        headline = (
            f"{attribution.failure_mode.value}: {cause.object_kind}/{cause.object_name} {cause.field} "
            f"{cause.previous_value} -> {cause.current_value} ({cause.change_event})"
            if cause
            else f"{attribution.failure_mode.value}: no supported cause"
        )
        if role == AgentRole.TRIAGE:
            return text(summary=f"Rules triage. {headline}", hypothesis=attribution.failure_mode.value)
        if role == AgentRole.ATTRIBUTION:
            if turns == 0:
                ctx = self.context_for(incident_id) if self.context_for else None
                evidence = ctx.evidence if ctx else EvidenceBundle(run_id="")
                return calls(("propose_attribution", attribution_to_args(attribution, incident_id, evidence)))
            if last_result is not None and '"error"' in last_result["content"]:
                return calls(
                    (
                        "ask_operator",
                        {"question": f"The rules attribution was rejected: {last_result['content'][:300]}"},
                    )
                )
            return text(summary=f"Rules attribution. {headline}")
        if role == AgentRole.PLANNER:
            if turns == 0 and plan is not None and plan.actions:
                return calls(*(("propose_plan", p) for p in plan_to_proposals(plan, attribution, incident_id)))
            return text(summary="Rules plan proposed." if plan and plan.actions else "No recovery action proposed.")
        return text(
            summary="Rules verifier: the plan follows from the rules attribution.",
            agree=True,
            concerns=[],
            question=None,
        )
