"""The plan and its safety gates, used by the pipeline, an approval and the worker. Owner: Tomal."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.core.attribution72h import git_repository
from cha_bagan.core.config import AgentConfig, ConfigError, SloConfig, parse_duration
from cha_bagan.core.gates import GateContext, apply_decision, evaluate_gates, known_values, window_span
from cha_bagan.core.models import BlastRadius, Cause, EvidenceBundle, GateDecision, PlanAction, Run

# These put drift back on every interval, whether or not the file calls it self-heal (Flux)
_INTERVAL_KINDS = ("Kustomization", "HelmRelease")
_SELF_HEAL_SECONDS = 30  # Argo CD, when the file does not say (statement, corrected reading)


def world(run: Run, config: SloConfig, evidence: EvidenceBundle, cause: Cause | None = None) -> dict:
    context = run.context
    return {
        "controllers": controllers(context),
        "metrics": evidence.metrics,
        "repository": repository(evidence, cause),
        "remediation_attempts": 1 if context.get("remediation_attempt") else 0,
        "max_remediation_attempts": config.safety.max_remediation_attempts,
        "canary_routes": context.get("active_canary_routes"),
    }


def repository(evidence: EvidenceBundle, cause: Cause | None = None) -> str | None:
    """Where the causal object is declared: the config revisions (Part I), else the cause's Git change (Part II)."""
    if evidence.revisions:
        return evidence.revisions[0].repository
    return git_repository(evidence.changes, cause.change_event if cause else None)


def controllers(context: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The run's controllers, each with how soon it puts a direct change back."""
    found = []
    for raw in context.get("controllers") or []:
        controller = dict(raw)
        every = _seconds(controller.get("interval"))
        if controller.get("kind") in _INTERVAL_KINDS and every:
            controller.setdefault("self_heal", True)
            controller.setdefault("revert_within_seconds", every)
            controller.setdefault("self_heal_backoff_seconds", [0])  # it reverts once, on its next turn
        elif controller.get("self_heal"):
            controller.setdefault("revert_within_seconds", _SELF_HEAL_SECONDS)
        found.append(controller)
    return found


def _seconds(duration: Any) -> int:
    try:
        return parse_duration(str(duration))
    except ConfigError:
        return 0


def sync_windows(context: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The run's sync windows that apply to its controllers' applications."""
    apps = {c.get("app") for c in context.get("controllers") or [] if c.get("app")}
    return [
        dict(w) for w in context.get("sync_windows") or []
        if not apps or not w.get("applications") or apps & set(w["applications"])
    ]


def deny_window_active(context: Mapping[str, Any], now: datetime) -> bool:
    """The same reading of a window as the sync-window gate (core/gates.py)."""
    for window in sync_windows(context):
        if str(window.get("kind", "deny")).lower() != "deny":
            continue
        span = window_span(window, now)
        if span and span[0] <= now < span[1]:
            return True
        if span is None and window.get("active_at_end"):
            return True
    return False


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
    now = ScenarioClock.for_run(run).now()
    good, bad = known_values(cause)
    canary = {str(r["route"]) for r in context.get("active_canary_routes") or [] if isinstance(r, dict) and r.get("route")}
    gate_context = GateContext(
        now=now,
        safety=config.safety,
        autonomy=agent.autonomy,
        cause=cause,
        controllers=controllers(context),
        sync_windows=sync_windows(context),
        blast_radius=blast,
        known_good_values=good,
        known_bad_values=bad,
        approved_hashes=set(approved_hashes),
        human_principals=context.get("human_principals"),
        declared_emergency_pattern=context.get("declared_emergency_pattern"),
        repository=repository(evidence, cause),
        in_scope_objects=canary,
    )
    decision = evaluate_gates(action, gate_context)
    apply_decision(action, decision)
    return decision
