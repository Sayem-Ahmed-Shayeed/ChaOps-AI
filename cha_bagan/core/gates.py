"""R4 and R5: the safety gates, a Chain of Responsibility (PLAN.md section 6.6). Owner: Araf.

Every gate is evaluated and every result is returned, so the UI can show the whole strip.
A new gate must need no change to the others: add a function and one entry in GATES.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime, timedelta, tzinfo
from typing import Any

from .attribution import is_emergency
from .config import AutonomyConfig, ConfigError, SafetyConfig, parse_duration
from .ladder import RETRY_FIELD, is_known_invalid, owned_by_self_heal
from .models import (
    ActionDecision,
    ActionState,
    AuthorKind,
    AutonomyLevel,
    BlastRadius,
    Cause,
    GateDecision,
    GateResult,
    GateVerdict,
    IdempotencyClass,
    LadderLevel,
    PlanAction,
    ServiceRole,
)

GATE_ORDER: tuple[str, ...] = (
    "target-validity",  # our own gate: refuse a value that is invalid or known bad (a rollback to 0)
    "human-recency",  # hold: an identified human changed the target 30 minutes or less ago
    "emergency",  # hold: the change matches the emergency pattern or is_emergency is true
    "self-heal-ownership",  # refuse a direct change to an object a self-healing controller owns
    "sync-window",  # deny window: warn for a direct change, hold for a Git change
    "idempotency",  # hold: the action is non-idempotent or irreversible
    "blast-radius",  # refuse: the target is outside the incident's blast radius
    "autonomy-level",  # L0 refuse, L1 and L2 hold, L3 pass. The kill switch forces L0
    "approval",  # any hold above needs a recorded approval for this exact action hash
)


@dataclass
class GateContext:
    """What the gates need to know. Built by the pipeline for one action at one moment."""

    now: datetime  # the scenario clock, so "22 minutes ago" stays true during the demo
    safety: SafetyConfig
    autonomy: AutonomyConfig
    cause: Cause | None = None  # the change this action would undo
    controllers: list[dict[str, Any]] = dfield(default_factory=list)  # from the run's context
    sync_windows: list[dict[str, Any]] = dfield(default_factory=list)  # {kind: deny, start, end}
    blast_radius: BlastRadius | None = None
    known_good_values: dict[str, str] = dfield(default_factory=dict)  # "Kind/name:field" -> value
    known_bad_values: dict[str, str] = dfield(default_factory=dict)
    approved_hashes: set[str] = dfield(default_factory=set)  # hashes approved by a permitted role
    human_principals: list[str] | None = None  # from the run, when it lists them
    declared_emergency_pattern: str | None = None  # the run's own pattern overrides the config
    repository: str | None = None  # where the target object is declared, for controller ownership
    in_scope_objects: set[str] = dfield(default_factory=set)  # "Kind/name" the run itself ties to the incident (canary route)


Gate = Callable[[PlanAction, GateContext], GateResult]
P, H, R = GateVerdict.PASS, GateVerdict.HOLD, GateVerdict.REFUSE
_WILDCARDS = ("*", "every", "all ")
APPROVER_ROLES = "sre or platform_engineer"


def _parse(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else None


def _short(person: str | None) -> str:
    return (person or "unknown").split("@")[0]


def target_validity(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 0 (ours): refuse a value that is invalid or known bad, such as a rollback to 0."""
    if not action.params.set:
        return GateResult("target-validity", R, "the action sets no value")
    good = 0
    for item in action.params.set:
        key = f"{action.target}:{item.field}"
        leaf = item.field.split(".")[-1]
        if is_known_invalid(item.field, item.to_value):
            return GateResult("target-validity", R, f"{item.to_value} is not a valid value for {leaf}")
        if ctx.known_bad_values.get(key) == item.to_value:
            return GateResult("target-validity", R, f"{item.to_value} is a known bad value for {leaf}")
        good += ctx.known_good_values.get(key) == item.to_value
    values = " and ".join(str(i.to_value) for i in action.params.set)
    if good == len(action.params.set):
        return GateResult("target-validity", P, f"{values} are the last known good values")
    return GateResult("target-validity", P, f"{values} are valid values")


def human_recency(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 1: hold when an identified human changed the target 30 minutes or less ago (scenario clock)."""
    cause = ctx.cause
    if cause is None or cause.changed_at is None:
        return GateResult("human-recency", P, "no recorded change to the target")
    kind = cause.author_kind
    if ctx.human_principals is not None and cause.author and kind is not AuthorKind.OURS:
        kind = AuthorKind.HUMAN if cause.author in ctx.human_principals else kind
    age = (ctx.now - cause.changed_at).total_seconds() / 60
    limit = ctx.safety.human_change_hold_minutes
    evidence = [cause.change_event] if cause.change_event else []
    if age < 0:
        return GateResult("human-recency", H, f"the change is dated {-age:.0f} minutes after now: suspicious, hold", evidence)
    if kind is AuthorKind.OURS:
        return GateResult("human-recency", P, "the last change was made by the platform itself", evidence)
    if kind is AuthorKind.UNKNOWN:
        return GateResult("human-recency", H, f"the author {cause.author!r} cannot be identified: hold for review", evidence)
    if kind is AuthorKind.HUMAN and age <= limit:
        return GateResult("human-recency", H, f"{_short(cause.author)} changed this object {age:.0f} minutes ago (limit {limit})",
                          evidence)
    if kind is AuthorKind.HUMAN:
        return GateResult("human-recency", P, f"the last human change was {age:.0f} minutes ago (limit {limit})", evidence)
    return GateResult("human-recency", P, f"the last change was made by a {kind.value.replace('_', ' ')}, not a human",
                      evidence)


def emergency(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 2: hold when the change matches the emergency pattern or is flagged as one."""
    cause = ctx.cause
    pattern = ctx.declared_emergency_pattern or ctx.safety.emergency_pattern
    if cause is None:
        return GateResult("emergency", P, "no recorded change to the target")
    evidence = [cause.change_event] if cause.change_event else []
    if is_emergency(cause.message, cause.is_emergency, pattern):
        return GateResult("emergency", H, f"the change is an emergency mitigation ({pattern} or is_emergency): "
                          "undoing it needs a human", evidence)
    return GateResult("emergency", P, f"the message does not match {pattern}", evidence)


def _zone(name: Any, now: datetime) -> tzinfo | None:
    """The window's time zone. None when it is named but this machine has no data for it: never guess an offset."""
    if not name:
        return now.tzinfo
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(str(name))
    except Exception:
        return None


def window_span(window: dict[str, Any], now: datetime) -> tuple[datetime, datetime] | None:
    """When a sync window is open around `now`: explicit `start` and `end`, or a daily cron
    `schedule` ("M H * * *") with a `duration`, read in the window's `timezone`."""
    start, end = _parse(window.get("start")), _parse(window.get("end"))
    if start and end:
        return start, end
    m = re.fullmatch(r"(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*", str(window.get("schedule") or "").strip())
    try:
        seconds = parse_duration(str(window.get("duration") or ""))
    except (ConfigError, ValueError):
        seconds = 0
    zone = _zone(window.get("timezone"), now)
    if not m or seconds <= 0 or zone is None:
        return None
    local = now.astimezone(zone)
    begin = local.replace(hour=int(m.group(2)), minute=int(m.group(1)), second=0, microsecond=0)
    if begin > local:
        begin -= timedelta(days=1)
    return begin, begin + timedelta(seconds=seconds)


def _deny_window(ctx: GateContext) -> dict[str, Any] | None:
    for window in ctx.sync_windows:
        if str(window.get("kind", "deny")).lower() != "deny":
            continue
        span = window_span(window, ctx.now)
        if span and span[0] <= ctx.now < span[1]:
            return window
        if span is None and window.get("active_at_end"):  # the run says the window is open at its end
            return window
    return None


def _is_git(action: PlanAction) -> bool:
    return action.action == "open_revert_pr"


def _within(seconds: Any, interval: Any = None) -> str:
    if seconds not in (None, ""):
        return f" within {seconds}s"
    return f" at its next reconcile (every {interval})" if interval else ""


def self_heal_ownership(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 3: refuse a direct change to an object a self-healing controller owns. Offer a Git fix."""
    owner = owned_by_self_heal(ctx.controllers, ctx.repository)
    if owner is None:
        return GateResult("self-heal-ownership", P, f"no self-healing controller on {ctx.repository or 'this object'} in this run")
    name = owner.get("name", "a controller")
    if _is_git(action):
        return GateResult("self-heal-ownership", P, f"a Git change: {name} applies it instead of fighting it")
    if _deny_window(ctx):
        return GateResult("self-heal-ownership", P,
                          f"{name} owns {owner.get('path')}, but a deny window is active: it will not revert")
    return GateResult(
        "self-heal-ownership", R,
        f"{name} owns {owner.get('path')} with self-heal: a direct change is reverted"
        f"{_within(owner.get('revert_within_seconds'), owner.get('interval'))} and flaps. Open a Git pull request instead",
    )


def sync_window(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 4: during a deny window warn for a direct change, hold a Git change."""
    if _deny_window(ctx) is None:
        return GateResult("sync-window", P, "no sync window declared" if not ctx.sync_windows else "no deny window active now")
    if _is_git(action):
        return GateResult("sync-window", H, "a deny window is active: the controller will not sync a Git change until it ends")
    return GateResult("sync-window", P, "warning: a deny window is active, so the direct fix holds, but it must also land in Git")


def idempotency(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 5: hold a non-idempotent or irreversible action."""
    if action.idempotency_class is not IdempotencyClass.IDEMPOTENT:
        return GateResult("idempotency", H, f"the action is {action.idempotency_class.value.replace('_', '-')}")
    if not action.reversibility.reversible:
        return GateResult("idempotency", H, "the action cannot be undone")
    return GateResult("idempotency", P, "set-to-value is idempotent and reversible")


def blast_radius(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 6: refuse a target outside the incident's blast radius."""
    target = action.target.strip()
    if not target or any(w in target.lower() for w in _WILDCARDS):
        return GateResult("blast-radius", R, f"{target or 'an empty target'} is not one object inside the blast radius")
    if ctx.cause and target == f"{ctx.cause.object_kind}/{ctx.cause.object_name}":
        return GateResult("blast-radius", P, "the target is the object the cause changed, inside the blast radius")
    radius = ctx.blast_radius
    if radius is None and target in ctx.in_scope_objects:
        return GateResult("blast-radius", P, "the target is tied to this incident by the run's own data")
    if radius is None:
        return GateResult("blast-radius", H, "no blast radius computed yet")
    name = target.split("/", 1)[-1]
    inside = {s.service for s in radius.services if s.role in (ServiceRole.VICTIM, ServiceRole.CONSTRAINED, ServiceRole.AFFECTED)}
    pinned = {e.pinned_object for e in radius.topology.edges if e.pinned_object}
    if name in inside or name in radius.pods or target in pinned or target in ctx.in_scope_objects:
        return GateResult("blast-radius", P, "the target is inside the incident's blast radius")
    return GateResult("blast-radius", R, f"{target} is outside the incident's blast radius")


def autonomy_key(action: PlanAction) -> str:
    """The `autonomy.per_action` key of an action."""
    if action.action == "open_revert_pr":
        return "open_revert_pr"
    if any(item.field.split(".")[-1] == RETRY_FIELD.split(".")[-1] for item in action.params.set):
        return "retry_budget"  # sheds load after a fix that did not end the incident: not listed, so the default level
    if action.ladder_level is LadderLevel.CIRCUIT_BREAK:
        return "circuit_break_single_route"
    return action.ladder_level.value


def autonomy_level(action: PlanAction, ctx: GateContext) -> GateResult:
    """Gate 7: L0 refuses, L1 and L2 hold, L3 passes. The kill switch forces L0."""
    key = autonomy_key(action)
    if ctx.autonomy.kill_switch:
        return GateResult("autonomy-level", R, "the kill switch is on: every action is L0")
    level = ctx.autonomy.level_for(key)
    if level is AutonomyLevel.L0:
        return GateResult("autonomy-level", R, f"{key} is L0: observe only")
    if level is AutonomyLevel.L1:
        return GateResult("autonomy-level", H, f"{key} is L1: suggest only, a human runs it")
    if level is AutonomyLevel.L2:
        return GateResult("autonomy-level", H, f"{key} is L2: act with approval")
    return GateResult("autonomy-level", P, f"{key} is L3: act within guardrails")


def approval(action: PlanAction, ctx: GateContext, holds: list[GateResult] | None = None) -> GateResult:
    """Gate 8: any hold above needs a recorded approval for this exact action hash."""
    if not holds:
        return GateResult("approval", P, "no gate asks for approval")
    if action.action_hash in ctx.approved_hashes:
        return GateResult("approval", P, f"approved for this exact action ({action.action_hash[:19]}...)")
    return GateResult("approval", H, f"approval required from {APPROVER_ROLES}")


GATES: dict[str, Gate] = {
    "target-validity": target_validity,
    "human-recency": human_recency,
    "emergency": emergency,
    "self-heal-ownership": self_heal_ownership,
    "sync-window": sync_window,
    "idempotency": idempotency,
    "blast-radius": blast_radius,
    "autonomy-level": autonomy_level,
    "approval": approval,
}


def evaluate_gates(action: PlanAction, ctx: GateContext) -> GateDecision:
    """Run every gate in order and decide (PLAN.md section 6.6).

    Any refuse gives "refused". Otherwise any hold gives "held". Otherwise "ready".
    `stopped_at` is the first gate that did not pass. A valid approval for this exact action
    hash turns holds into passes and never overrides a refuse. Call this again at execution
    time: the level or the kill switch may have changed.
    """
    results: list[GateResult] = []
    for name in GATE_ORDER:
        gate = GATES[name]
        if gate is approval:
            results.append(approval(action, ctx, [r for r in results if r.verdict is H]))
        else:
            results.append(gate(action, ctx))
    holds = [r for r in results if r.verdict is H]
    approved = action.action_hash in ctx.approved_hashes
    if holds and approved:
        results = [GateResult(r.gate, P, f"approved: {r.reason}", r.evidence) if r.verdict is H else r for r in results]
    refused = any(r.verdict is R for r in results)
    held = any(r.verdict is H for r in results)
    decision = ActionDecision.REFUSED if refused else ActionDecision.HELD if held else ActionDecision.READY
    stopped_at = next((r.gate for r in results if r.verdict is not P), None)
    return GateDecision(gates=results, decision=decision, stopped_at=stopped_at, requires_approval=bool(holds) and not refused)


def known_values(cause: Cause | None) -> tuple[dict[str, str], dict[str, str]]:
    """Last known good and known bad values from the causal change: "Kind/name:field" -> value."""
    good: dict[str, str] = {}
    bad: dict[str, str] = {}
    if cause is None:
        return good, bad
    target = f"{cause.object_kind}/{cause.object_name}"
    fields = cause.fields or []
    for item in fields:
        if item.previous_value is not None and not is_known_invalid(item.field, item.previous_value):
            good[f"{target}:{item.field}"] = item.previous_value
        if item.current_value is not None:
            bad[f"{target}:{item.field}"] = item.current_value
    return good, bad


def apply_decision(action: PlanAction, decision: GateDecision) -> PlanAction:
    """Copy the gate results onto the action and set its state."""
    action.gates = decision.gates
    action.decision = decision.decision
    action.stopped_at = decision.stopped_at
    action.requires_approval = decision.requires_approval
    action.state = {
        ActionDecision.READY: ActionState.PROPOSED,
        ActionDecision.HELD: ActionState.HELD,
        ActionDecision.REFUSED: ActionState.REFUSED,
    }[decision.decision]
    return action
