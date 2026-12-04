"""The plan and its safety gates, used by the pipeline, an approval and the worker. Owner: Tomal."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.core.config import AgentConfig, SloConfig
from cha_bagan.core.gates import GateContext, apply_decision, evaluate_gates, known_values
from cha_bagan.core.models import (
    BlastRadius,
    Cause,
    ChangeSource,
    EvidenceBundle,
    GateDecision,
    PlanAction,
    Run,
)

# These put drift back on every interval, whether or not the file calls it self-heal (Flux)
_INTERVAL_KINDS = ("Kustomization", "HelmRelease")
_SELF_HEAL_SECONDS = 30  # Argo CD, when the file does not say (statement, corrected reading)
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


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
    """Where the causal object is declared: from its revision, or from the Git change that is the cause."""
    if evidence.revisions:
        return evidence.revisions[0].repository
    named = cause.change_event if cause else None
    return next((c.data.get("repo") for c in evidence.changes if c.id == named and c.source is ChangeSource.GIT), None)


def _seconds(duration: Any) -> int:
    """"10m" or "1h30m" in seconds, and 0 for anything else."""
    parts = re.findall(r"(\d+)([smhd])", str(duration or ""))
    return sum(int(number) * _UNITS[unit] for number, unit in parts)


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


def _daily_start(window: Mapping[str, Any], now: datetime) -> datetime | None:
    """The last start of a "minute hour * * *" schedule at or before now. Other schedules are not read."""
    fields = str(window.get("schedule") or "").split()
    if len(fields) != 5 or fields[2:] != ["*", "*", "*"]:
        return None
    try:
        local = now.astimezone(ZoneInfo(str(window.get("timezone") or "UTC")))
        start = local.replace(hour=int(fields[1]), minute=int(fields[0]), second=0, microsecond=0)
    except (ValueError, KeyError):
        return None
    return start if start <= local else start - timedelta(days=1)


def sync_windows(context: Mapping[str, Any], now: datetime) -> list[dict[str, Any]]:
    """The sync windows that apply to this run's controllers, with the times each covers today."""
    apps = {c.get("app") for c in context.get("controllers") or [] if c.get("app")}
    windows = []
    for raw in context.get("sync_windows") or []:
        window = dict(raw)
        if apps and window.get("applications") and not apps & set(window["applications"]):
            continue
        start, length = _daily_start(window, now), _seconds(window.get("duration"))
        if start and length:
            window |= {"start": start, "end": start + timedelta(seconds=length)}
        elif window.get("active_at_end"):
            window |= {"start": now, "end": now + timedelta(seconds=length or 3600)}
        windows.append(window)
    return windows


def deny_window_active(context: Mapping[str, Any], now: datetime) -> bool:
    return any(
        str(w.get("kind", "deny")).lower() == "deny" and w.get("start") and w["start"] <= now < w["end"]
        for w in sync_windows(context, now)
    )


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
        sync_windows=sync_windows(context, now),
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
