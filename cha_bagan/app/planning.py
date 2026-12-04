"""The plan and its safety gates, used by the pipeline, an approval and the worker. Owner: Tomal."""

from __future__ import annotations

from collections.abc import Iterable

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.core.attribution72h import git_repository
from cha_bagan.core.config import AgentConfig, SloConfig
from cha_bagan.core.gates import GateContext, apply_decision, evaluate_gates, known_values
from cha_bagan.core.models import BlastRadius, Cause, EvidenceBundle, GateDecision, PlanAction, Run


def world(run: Run, config: SloConfig, evidence: EvidenceBundle) -> dict:
    context = run.context
    return {
        "controllers": context.get("controllers"),
        "metrics": evidence.metrics,
        "repository": repository(evidence),
        "remediation_attempts": 1 if context.get("remediation_attempt") else 0,
        "max_remediation_attempts": config.safety.max_remediation_attempts,
        "canary_routes": context.get("active_canary_routes"),
    }


def repository(evidence: EvidenceBundle, cause: Cause | None = None) -> str | None:
    """Where the causal object is declared: the config revisions (Part I), else the cause's Git change (Part II)."""
    if evidence.revisions:
        return evidence.revisions[0].repository
    return git_repository(evidence.changes, cause.change_event if cause else None)


def gate(
    action: PlanAction,
    run: Run,
    config: SloConfig,
    agent: AgentConfig,
    cause: Cause | None,
    blast: BlastRadius | None,
    evidence: EvidenceBundle,
    approved_hashes: Iterable[str] = (),
) -> GateDecision:
    """Run every gate for one action as things stand now, and copy the result onto it."""
    context = run.context
    good, bad = known_values(cause)
    canary = {str(r["route"]) for r in context.get("active_canary_routes") or [] if isinstance(r, dict) and r.get("route")}
    gate_context = GateContext(
        now=ScenarioClock.for_run(run).now(),
        safety=config.safety,
        autonomy=agent.autonomy,
        cause=cause,
        controllers=list(context.get("controllers") or []),
        blast_radius=blast,
        known_good_values=good,
        known_bad_values=bad,
        approved_hashes=set(approved_hashes),
        human_principals=context.get("human_principals"),
        declared_emergency_pattern=context.get("declared_emergency_pattern"),
        repository=repository(evidence, cause),
        sync_windows=list(context.get("sync_windows") or []),
        in_scope_objects=canary,
    )
    decision = evaluate_gates(action, gate_context)
    apply_decision(action, decision)
    return decision
