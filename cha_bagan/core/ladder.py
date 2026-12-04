"""R4: the recovery ladder and the safety labels of each action (PLAN.md section 6.5). Owner: Araf."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dfield
from typing import Any

from .models import (
    ActionDecision,
    ActionParams,
    Attribution,
    AttributionStatus,
    AuthorKind,
    BlastRadius,
    CauseField,
    ConsideredLevel,
    FailureMode,
    FieldSet,
    IdempotencyClass,
    LadderLevel,
    Plan,
    PlanAction,
    ProducedBy,
    Reversibility,
    to_jsonable,
)

# Least invasive first. A plan never starts with "restart or scale the service that looks broken".
LADDER: tuple[LadderLevel, ...] = (
    LadderLevel.RETRY_WITH_BACKOFF,
    LadderLevel.REFRESH,
    LadderLevel.CIRCUIT_BREAK,
    LadderLevel.FALL_BACK,
    LadderLevel.ROLL_BACK,
    LadderLevel.QUARANTINE,
    LadderLevel.ESCALATE,
)


def action_hash(ladder_level: LadderLevel, action: str, target: str, params: ActionParams) -> str:
    """A stable hash of exactly what would run. An approval covers one hash and nothing else."""
    payload = json.dumps(
        {"ladder_level": ladder_level.value, "action": action, "target": target, "params": to_jsonable(params)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


# Fields whose value 0 (or below) is never valid: a pool or bucket of zero serves nothing.
POSITIVE_FIELDS: tuple[str, ...] = ("maxConnections", "MaxPendingRequests", "MaxRequests", "tokens_per_fill", "max_tokens")


def is_known_invalid(field: str, value: str | None) -> bool:
    if value is None:
        return True
    try:
        number = float(value)
    except ValueError:
        return False
    return number <= 0 and any(key in field for key in POSITIVE_FIELDS)


def owned_by_self_heal(controllers: Any, repository: str | None) -> dict[str, Any] | None:
    """The self-healing controller whose path holds this repository, if any. A controller owns only its own path.

    `self_heal: true` heals (Argo CD). A controller that reconciles on an `interval` (Flux) corrects drift on every
    run unless it says `self_heal: false`.
    """
    for controller in controllers or []:
        if not isinstance(controller, Mapping):
            continue
        heals = controller.get("self_heal")
        if not (heals or (heals is None and controller.get("interval"))):
            continue
        path = str(controller.get("path", ""))
        if repository and path and (repository == path or repository.startswith(path.rstrip("/") + "/")):
            return dict(controller)
    return None


def _breaker_open(world: Mapping[str, Any]) -> str | None:
    for metric in world.get("metrics") or []:
        if "circuit_breakers" in metric.name and metric.name.endswith("_open") and metric.value > 0:
            return metric.id
    return None


@dataclass
class _Builder:
    incident_id: str
    victim: str | None
    actions: list[PlanAction] = dfield(default_factory=list)

    def add(
        self,
        level: LadderLevel,
        action: str,
        target: str,
        params: ActionParams,
        *,
        idempotency: IdempotencyClass = IdempotencyClass.IDEMPOTENT,
        reversibility: Reversibility,
        blast: str | None = None,
    ) -> PlanAction:
        action_id = f"ACT-{len(self.actions) + 1:04d}"
        item = PlanAction(
            id=action_id,
            ladder_level=level,
            action=action,
            target=target,
            params=params,
            idempotency_class=idempotency,
            reversibility=reversibility,
            blast_radius=blast or f"{target} only. Caller: {self.victim or 'unknown'}",
            action_hash=action_hash(level, action, target, params),
            idempotency_key=f"{self.incident_id}:{action_id}",
        )
        if not has_labels(item):
            raise ValueError(f"{action_id}: an action without all three safety labels cannot be proposed")
        self.actions.append(item)
        return item


def has_labels(action: PlanAction) -> bool:
    """Idempotency class, reversibility and blast radius are all present."""
    return bool(action.idempotency_class and action.reversibility and action.reversibility.how and action.blast_radius)


def _considered(level: LadderLevel, reason: str) -> ConsideredLevel:
    return ConsideredLevel(level, "not_applicable", reason)


def propose_plan(incident_id: str, attribution: Attribution, blast: BlastRadius | None, world: dict) -> Plan:
    """The rules-only plan: walk the ladder from the least invasive level.

    `world` keys (all optional): `controllers` (the run's GitOps controllers), `metrics` (the run's
    metric series), `repository` (where the causal object is declared), `remediation_attempts`
    (actions already tried on this incident), `max_remediation_attempts`, `canary_routes`,
    `cause_removed` (`{change, by, at}`: the cause is already undone but the symptom persists).
    """
    mode = attribution.failure_mode
    cause = attribution.cause
    plan = Plan(id=f"PLAN-{incident_id}", incident_id=incident_id, created_by=ProducedBy.RULES, state="proposed")
    build = _Builder(incident_id, attribution.victim_service)
    considered = plan.considered

    # No supported cause: nothing to undo. A human decides.
    if attribution.status is not AttributionStatus.ATTRIBUTED or cause is None:
        considered.append(_considered(LadderLevel.ROLL_BACK, "no supported cause, so there is nothing to roll back"))
        plan.state = "escalated"
        return plan

    removal = world.get("cause_removed")
    if isinstance(removal, Mapping) and removal.get("change"):
        _shed_retries(build, considered, attribution, removal,
                      owned_by_self_heal(world.get("controllers"), world.get("repository")))
        plan.actions = build.actions
        if not plan.actions:
            plan.state = "escalated"
        return plan

    attempts = int(world.get("remediation_attempts", 0) or 0)
    max_attempts = int(world.get("max_remediation_attempts", 1) or 1)
    fields = cause.fields or [CauseField(cause.field, cause.previous_value, cause.current_value, None)]
    target = f"{cause.object_kind}/{cause.object_name}"

    if cause.author_kind is AuthorKind.OURS or attempts >= max_attempts:
        bad = [f for f in fields if is_known_invalid(f.field, f.current_value)]
        if bad:
            considered.append(_considered(
                LadderLevel.ROLL_BACK,
                f"the value {bad[0].current_value} for {bad[0].field.split('.')[-1]} is invalid and it is what the last "
                "rollback applied. The prior revision is also broken",
            ))
        considered.append(_considered(
            LadderLevel.ROLL_BACK,
            f"{max(attempts, 1)} remediation already tried on this incident (limit {max_attempts}). "
            "A failed fix is never retried automatically",
        ))
        considered.append(_considered(LadderLevel.ESCALATE, "escalate to a human with the full evidence bundle"))
        plan.state = "escalated"
        return plan

    def rollback(level: LadderLevel = LadderLevel.ROLL_BACK) -> None:
        sets = [FieldSet(f.field, f.previous_value) for f in fields if f.previous_value is not None]
        params = ActionParams(set=sets, revert_of=cause.change_event)
        values = " and ".join(f"{s.to_value}" for s in sets)
        controller = owned_by_self_heal(world.get("controllers"), world.get("repository"))
        reversibility = Reversibility(True, f"set the values of {cause.change_event} again")
        if controller:
            # A direct change would be reverted by the controller (it flaps). Offer it so the gate
            # strip shows the conflict, and offer the Git pull request that the controller will not fight.
            build.add(level, "apply_simulated_action", target, params, reversibility=reversibility)
            build.add(level, "open_revert_pr", target, params,
                      reversibility=Reversibility(True, f"revert the pull request that restores {values}"))
        else:
            build.add(level, "apply_simulated_action", target, params, reversibility=reversibility)

    if mode is FailureMode.POOL_OVERFLOW:
        considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, "retries add load to a pool that is already overflowing"))
        considered.append(_considered(LadderLevel.REFRESH, "nothing stale to refresh: the limit is in the declared config"))
        breaker = _breaker_open(world)
        considered.append(_considered(
            LadderLevel.CIRCUIT_BREAK,
            f"the pool breaker is already open ({breaker})" if breaker else "the pool already sheds the overflow; a breaker refuses the same calls",
        ))
        considered.append(_considered(LadderLevel.FALL_BACK, f"no fallback declared for calls to {attribution.constrained_service}"))
        rollback()
    elif mode is FailureMode.RETRY_EXHAUSTED:
        considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, "retries are the amplifier: more of them add load"))
        considered.append(_considered(LadderLevel.REFRESH, "nothing stale to refresh"))
        considered.append(_considered(LadderLevel.CIRCUIT_BREAK,
                                      "breaking the route fails every call, including the ones that succeed today"))
        considered.append(_considered(LadderLevel.FALL_BACK, f"no fallback declared for calls to {attribution.constrained_service}"))
        rollback()
    elif mode is FailureMode.RATE_LIMITED:
        considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, "retrying shed requests feeds the limiter"))
        considered.append(_considered(LadderLevel.REFRESH, "nothing stale to refresh"))
        considered.append(_considered(LadderLevel.CIRCUIT_BREAK, "the limiter already sheds; a breaker sheds more"))
        considered.append(_considered(LadderLevel.FALL_BACK, "no fallback path at the edge"))
        rollback()
    elif mode is FailureMode.CANARY_FAILURE:
        considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, "the canary fails every call: retries add load and still fail"))
        considered.append(_considered(LadderLevel.REFRESH, "nothing stale to refresh"))
        routes = [r for r in world.get("canary_routes") or [] if isinstance(r, Mapping) and r.get("route")]
        if routes:
            route = routes[0]
            subset = str(route.get("subset", "canary"))
            params = ActionParams(set=[FieldSet(f"route[subset={subset}].weight", "0")])
            build.add(
                LadderLevel.CIRCUIT_BREAK, "apply_simulated_action", str(route["route"]), params,
                reversibility=Reversibility(True, f"set the {subset} weight back to {route.get('weight_percent')}"),
                blast=f"{route['route']}, {subset} subset only. Stable traffic is untouched",
            )
        else:
            rollback()
    elif mode is FailureMode.POD_CRASH and cause.object_kind == "Pod":
        considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, "the mesh already retries other replicas"))
        considered.append(_considered(LadderLevel.REFRESH, "a restart is what the pod already does, in a crash loop"))
        considered.append(_considered(LadderLevel.CIRCUIT_BREAK, "outlier detection already keeps the pod out of rotation"))
        considered.append(_considered(LadderLevel.FALL_BACK, "the other replicas are the fallback and they serve"))
        considered.append(_considered(LadderLevel.ROLL_BACK, "no config change to roll back: a workload fault"))
        build.add(
            LadderLevel.QUARANTINE, "apply_simulated_action", target,
            ActionParams(set=[FieldSet("metadata.labels.quarantine", "true")]),
            reversibility=Reversibility(True, "remove the quarantine label"),
            blast=f"{target} only. The other replicas keep serving",
        )
    else:
        considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, f"retries do not remove {mode.value}"))
        rollback()

    plan.actions = build.actions
    if not plan.actions:
        considered.append(_considered(LadderLevel.ESCALATE, "no safe action on the ladder"))
        plan.state = "escalated"
    return plan


# Envoy's default retry budget: retries in flight may be at most 20% of the requests in flight.
RETRY_BUDGET_SHARE = 0.2
RETRY_FIELD = "trafficPolicy.connectionPool.http.maxRetries"


def _shed_retries(build: _Builder, considered: list[ConsideredLevel], attribution: Attribution,
                  removal: Mapping[str, Any], controller: Mapping[str, Any] | None = None) -> None:
    """The cause is gone but retries keep the callee saturated (metastable, R12). Never revert twice.

    The one step is a retry budget on the object the cause changed: it sheds the retries that
    sustain the overload while first attempts still go through. It is held for a human, because
    the fix that removed the cause did not end the incident (autonomy key `retry_budget`).
    When a self-healing controller owns the object, the same step is also offered as a Git pull
    request: the direct change would be reverted, so the gates refuse it.
    """
    cause = attribution.cause
    assert cause is not None
    caller = attribution.victim_service or "the caller"
    callee = attribution.constrained_service or cause.object_name
    who = removal.get("by") or "unknown"
    when = f" at {removal['at']}" if removal.get("at") else ""
    considered.append(_considered(
        LadderLevel.ROLL_BACK,
        f"{cause.change_event} was already undone by {removal['change']} ({who}){when} and the symptom persists: "
        "a second revert changes nothing and starts a loop",
    ))
    considered.append(_considered(LadderLevel.RETRY_WITH_BACKOFF, f"retries are what keeps {callee} saturated now"))
    considered.append(_considered(LadderLevel.REFRESH, "nothing stale to refresh: the configuration is already back"))
    fields = cause.fields or [CauseField(cause.field, cause.previous_value, cause.current_value, None)]
    restored = next((_number(f.previous_value) for f in fields if _number(f.previous_value)), None)
    if restored is None:
        considered.append(_considered(
            LadderLevel.CIRCUIT_BREAK, "no restored limit to size a retry budget from: a human sizes the load shedding"))
        considered.append(_considered(LadderLevel.ESCALATE, "escalate to a human with the full evidence bundle"))
        return
    budget = max(1, round(restored * RETRY_BUDGET_SHARE))
    target = f"{cause.object_kind}/{cause.object_name}"
    blast = (f"retries from {caller} to {callee} only, at most {budget} in flight "
             f"({RETRY_BUDGET_SHARE:.0%} of the restored limit {restored:g}). First attempts still go through")
    params = ActionParams(set=[FieldSet(RETRY_FIELD, str(budget))])
    field = RETRY_FIELD.split(".")[-1]
    build.add(LadderLevel.CIRCUIT_BREAK, "apply_simulated_action", target, params,
              reversibility=Reversibility(True, f"remove {field} again"), blast=blast)
    if controller:
        build.add(LadderLevel.CIRCUIT_BREAK, "open_revert_pr", target, params,
                  reversibility=Reversibility(True, f"revert the pull request that sets {field}"), blast=blast)


def _number(value: str | None) -> float | None:
    try:
        number = float(value) if value is not None else None
    except ValueError:
        return None
    return number if number and number > 0 else None


def plan_decision(plan: Plan) -> ActionDecision:
    """The plan as a whole: ready when any action is ready, held when any is held, otherwise refused."""
    decisions = {a.decision for a in plan.actions}
    if ActionDecision.READY in decisions:
        return ActionDecision.READY
    if ActionDecision.HELD in decisions:
        return ActionDecision.HELD
    return ActionDecision.REFUSED
