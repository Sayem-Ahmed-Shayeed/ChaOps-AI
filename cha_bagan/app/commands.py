"""What a person or the agent may ask for on an incident (PLAN.md sections 6.7, 7). Owner: Tomal.

Each command changes the incident and appends its events in one transaction. A refusal is
recorded and raised as `Refused`; nothing else changes.
"""

from __future__ import annotations

import subprocess
from typing import Any

from cha_bagan.adapters import kubernetes as kube
from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.config_files import load_app
from cha_bagan.adapters.git_remediation import GitError
from cha_bagan.adapters.kubernetes import KubectlError
from cha_bagan.adapters.simulator import near_limit, simulate
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.budget import burn_rate
from cha_bagan.core.config import ConfigError
from cha_bagan.core.events import EventType
from cha_bagan.core.lifecycle import Trigger
from cha_bagan.core.models import (
    ActionState,
    Attribution,
    GateVerdict,
    IncidentState,
    PlanAction,
    SimResult,
    SimVerdict,
    to_jsonable,
)

from .autonomy import recheck_waiting as recheck_waiting
from .autonomy import run_by_agent as run_by_agent
from .change import WORKER, Change, Refused, find_action
from .decode import from_json
from .gating import approved_hashes, body_hash, gate_action, queue_action
from .git_fix import (
    GitFix,
    approver,
    change_summary,
    fix_through_git,
    pull_request_change,
    record_direct_fix,
)
from .planning import controllers, deny_window_active, repository
from .review import decide_attribution as decide_attribution
from .review import reopen as reopen
from .review import resume as resume
from .review import take_over as take_over
from .settings import current_settings, slo_config
from .settings_values import agent_config

# ------------------------------------------------------------------- approval


def decide_approval(
    store: Store, incident_id: str, plan_id: str, action_id: str, decision: str, action_hash: str,
    rationale: str, actor: str, role: str,
) -> dict[str, Any]:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        action = find_action(change.incident, plan_id, action_id)
        if change.status is not IncidentState.AWAITING_APPROVAL:
            raise Refused("INVALID_TRANSITION", change.status.value)
        record = {"action_id": action_id, "plan_id": plan_id, "decision": decision, "action_hash": action_hash,
                  "actor": actor, "role": role, "rationale": rationale}
        if decision == "approve":
            if agent_config(store).autonomy.kill_switch:
                raise Refused("KILL_SWITCH_ON", "the kill switch is on")
            candidate = from_json(PlanAction, action)
            result = gate_action(store, change.incident, candidate, approved_hashes(store, change.incident) | {action_hash})
            if result.decision.value != "ready":
                reason = next(g.reason for g in result.gates if g.verdict is not GateVerdict.PASS)
                raise Refused("ACTION_REFUSED", reason)
            candidate.state = ActionState.APPROVED
            action.update(to_jsonable(candidate))
            change.incident["plan"]["state"] = "approved"
            change.move(Trigger.APPROVED, rationale)
            # `advance` writes approval_granted: the hash it covers goes with it
            for item in change.events:
                if item.event_type is EventType.APPROVAL_GRANTED:
                    item.data |= record
        else:
            action["state"] = ActionState.REJECTED.value
            change.incident["plan"]["state"] = "rejected"
            change.move(Trigger.REJECTED, rationale)
            if decision == "escalate":
                change.event(EventType.INCIDENT_ESCALATED, rationale)
        change.save()
    return record


# ------------------------------------------------------------------- execution


def replay_of(store: Store, incident_id: str, plan_id: str, action_id: str, key: str, actor: str, role: str):
    """The original outcome when this key was already used for this request, otherwise None."""
    used = store.idempotency(key)
    if used is None:
        return None
    if used["body_hash"] != body_hash(incident_id, plan_id, action_id):
        raise Refused("IDEMPOTENCY_KEY_REUSED", used["action_id"])
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        change.event(EventType.ACTION_REPLAYED, "duplicate submission suppressed", action_id=action_id, key=key)
        store.append(change.events[0], tx=tx)
    action = find_action(store.incident(incident_id), plan_id, action_id)
    return {"action_id": action_id, "state": action["state"], "replayed": True}


def _record_refusal(store: Store, incident_id: str, action_id: str, reason: str, actor: str, role: str) -> None:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        change.event(EventType.ACTION_REFUSED, reason, action_id=action_id)
        store.append(change.events[0], tx=tx)


def check_runnable(store: Store, incident_id: str, action: dict[str, Any], actor: str, role: str) -> None:
    """Raise Refused, and record why, unless this action may be queued now."""

    def refuse(code: str, detail: str) -> None:
        _record_refusal(store, incident_id, action["id"], detail, actor, role)
        raise Refused(code, detail)

    if agent_config(store).autonomy.kill_switch:
        refuse("KILL_SWITCH_ON", "the kill switch is on")
    for item in action["gates"]:
        if item["verdict"] == "refuse":
            code = "CONTROLLER_CONFLICT" if item["gate"] == "self-heal-ownership" else "ACTION_REFUSED"
            refuse(code, item["reason"])
    approved = action["state"] == ActionState.APPROVED.value
    ready = action["decision"] == "ready" and action["state"] == ActionState.PROPOSED.value
    if not approved and not ready:
        recent = next((g for g in action["gates"] if g["gate"] == "human-recency" and g["verdict"] == "hold"), None)
        if recent and role == "auto_agent":
            refuse("RECENT_HUMAN_CHANGE", recent["reason"])
        refuse("APPROVAL_REQUIRED", "no recorded approval for this action")
    if role == "auto_agent" and not ready:
        refuse("APPROVAL_REQUIRED", "the agent runs only actions that pass every gate on their own")


def request_action(store: Store, incident_id: str, plan_id: str, action_id: str, key: str, actor: str, role: str):
    """Write the action to the outbox. The worker runs it: no fix runs inside a request."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        action = find_action(change.incident, plan_id, action_id)
        # Looked up again under the write lock: another copy may have queued it just now
        used = store.idempotency(key)
        if used and used["body_hash"] == body_hash(incident_id, plan_id, action_id):
            change.event(EventType.ACTION_REPLAYED, "duplicate submission suppressed", action_id=action_id, key=key)
            store.append(change.events[0], tx=tx)
            return {"action_id": action_id, "state": action["state"], "replayed": True}
        if change.status is IncidentState.PLANNING and action["decision"] == "ready":
            change.move(Trigger.PLAN_READY, "every gate passed")
        if change.status is not IncidentState.EXECUTING or action["state"] == ActionState.QUEUED.value:
            raise Refused("INVALID_TRANSITION", change.status.value)
        queue_action(change, plan_id, action, key)
        change.save()
    return {"action_id": action_id, "state": ActionState.QUEUED.value, "replayed": False}


def what_if(store: Store, incident: dict[str, Any], action: dict[str, Any]) -> SimResult:
    run = store.get_run(incident["run_id"])
    healthy = float(load_app().simulator.get("healthy_error_rate", 0.0007))
    attribution = from_json(Attribution, incident["attribution"])
    evidence = store.evidence_bundle(run.run_id)
    return simulate(
        from_json(PlanAction, action),
        attribution.cause,
        broken_rate=incident["indicator"]["user_visible"]["error_rate"] or 0.0,
        healthy_rate=healthy,
        controllers=controllers(run.context),
        repository=repository(evidence, attribution.cause),
        deny_window=deny_window_active(run.context, ScenarioClock.for_run(run).now()),
        intent=attribution.intent,
        saturated=near_limit(evidence.spans),
    )


def execute(store: Store, item: dict[str, Any]) -> None:
    """Run one queued action once: gates again, the simulated change, then the verification."""
    incident_id = item["incident_id"]
    with store.transaction() as tx:
        if not store.outbox_pending(item["id"], tx):
            return
        change = Change(store, incident_id, *WORKER, tx)
        incident = change.incident
        action = find_action(incident, item["plan_id"], item["action_id"])
        candidate = from_json(PlanAction, action)
        decision = gate_action(store, incident, candidate, approved_hashes(store, incident))
        if decision.decision.value != "ready":
            reason = next(g.reason for g in decision.gates if g.verdict is not GateVerdict.PASS)
            action.update(to_jsonable(candidate) | {"state": ActionState.REFUSED.value})
            change.event(EventType.ACTION_REFUSED, reason, action_id=action["id"])
            change.move(Trigger.ACTION_FAILED, f"refused at execution time: {reason}")
            change.save()
            store.finish_outbox(item["id"], tx)
            return

        done, how = {}, "simulated"
        who = approver(store, incident_id, item["plan_id"], item["action_id"], item["actor"])
        if candidate.action == "open_revert_pr" and current_settings(store)["remediation_adapter"] == "git":
            fix = _through_git(store, change, candidate, item, who)
            if not fix.ok:
                action["state"] = ActionState.FAILED.value
                why = f"the Git fix failed at {fix.failed_step}, {fix.left_behind}: {fix.error}"
                change.move(Trigger.ACTION_FAILED, why)
                change.save()
                store.finish_outbox(item["id"], tx, status="failed")
                return
            done["pull_request"] = {"branch": fix.branch, "merge": fix.merge, "mode": fix.mode, "kept": fix.kept}
            done["git_change"] = pull_request_change(store, incident_id, candidate, fix, who)
            if fix.gitops:  # the company's controller applies the merge later: the cluster has not changed yet
                sync = f"waiting for {fix.gitops} to sync it to the cluster"
            else:
                sync = "sync waiting for the deny window" if fix.waiting else "sync simulated"
            how = f"merged from {fix.branch} in the local Git repository, {sync}"
        elif current_settings(store)["remediation_adapter"] == "kubernetes" and candidate.params.set:
            direct = _through_kubernetes(candidate, item)
            done["kubernetes"] = direct.as_record()
            if not direct.ok:
                action["state"] = ActionState.FAILED.value
                change.move(Trigger.ACTION_FAILED, f"the Kubernetes change was not confirmed, nothing is recorded as done: {direct.reason}")
                change.save()
                store.finish_outbox(item["id"], tx, status="failed")
                return
            how = f"applied through kubectl and read back on {direct.kind}/{direct.name}"
        elif candidate.params.set:  # any step that changes config fields on the cluster goes into Git too
            done["git_change"] = _record_direct(store, incident, candidate, item["plan_id"], who)
            if done["git_change"].get("commit"):
                how = f"simulated on the cluster, committed to Git as {done['git_change']['commit'][:7]}"

        result = what_if(store, incident, action)
        action["state"] = ActionState.EXECUTED.value
        incident["plan"]["state"] = "executed"
        change.event(
            EventType.ACTION_EXECUTED, f"{action['action']} on {action['target']} ({how})", action_id=action["id"],
            requested_by=item["actor"], before={"error_rate": incident["indicator"]["user_visible"]["error_rate"]},
            after={"error_rate": result.final_error_rate}, simulated=to_jsonable(result), **done,
        )
        change.move(Trigger.ACTION_COMPLETED)
        _verify(store, change, result)
        change.save()
        store.finish_outbox(item["id"], tx)


def _record_direct(store: Store, incident: dict[str, Any], action: PlanAction, plan_id: str, who: str) -> dict[str, Any]:
    """The direct fix as a real commit in the config repository. A Git problem never stops the fix itself."""
    try:
        return record_direct_fix(store, incident, action, plan_id, who)
    except (GitError, OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        return change_summary("direct", action, who) | {"error": f"not recorded in Git: {exc}"}


def _through_git(store: Store, change: Change, action: PlanAction, item: dict[str, Any], who: str) -> GitFix:
    """The saga of a Git fix, one history line for each step and each undo (R11)."""
    fix = fix_through_git(store, change.incident, action, item["plan_id"], who)
    for kind, step, detail in fix.log:
        name = {"open_pr": "pull request", "ci": "CI checks"}.get(step, step)
        said = {"executed": "done", "compensated": "undone", "compensation_failed": "could NOT be undone",
                "resumed": "already merged"}.get(kind, kind)
        if step == "sync" and kind == "executed" and (fix.waiting or fix.gitops):
            said = "waiting"
        change.event(EventType.STATUS_CHANGED, f"Git {name}: {said}" + (f". {detail}" if detail else ""),
                     action_id=item["action_id"], saga_step=step, saga_kind=kind)
    return fix


def _through_kubernetes(action: PlanAction, item: dict[str, Any]) -> kube.DirectChange:
    """The direct Kubernetes change (remediation_adapter: kubernetes). Never raises: a problem is a refusal."""
    kind, _, name = action.target.partition("/")
    sets = [(s.field, str(s.to_value)) for s in action.params.set]
    key = f"{item['plan_id']}:{item['action_id']}"
    try:
        config = kube.load()
        runner = kube.make_runner(config)
    except (ConfigError, KubectlError, OSError) as exc:
        return kube.DirectChange(ok=False, stage="refused", reason=str(exc), kind=kind, name=name, namespace="",
                                 idempotency_key=key)
    return kube.change_fields(config, runner, kind, name, config.namespace, sets, idempotency_key=key)


def fail_action(store: Store, item: dict[str, Any], reason: str) -> None:
    """An action the worker could not run. Its transaction rolled back, so nothing was applied."""
    with store.transaction() as tx:
        change = Change(store, item["incident_id"], *WORKER, tx)
        action = find_action(change.incident, item["plan_id"], item["action_id"])
        if action is not None:
            action["state"] = ActionState.FAILED.value
        if change.status is IncidentState.EXECUTING:
            change.move(Trigger.ACTION_FAILED, f"the action could not run and nothing was applied: {reason}")
        change.save()
        store.finish_outbox(item["id"], tx, status="failed")


# ------------------------------------------------------------------- verification and closure


def _verify(store: Store, change: Change, result: SimResult) -> None:
    """Measure the simulated data after the fix over the verify window, past the hold period."""
    incident = change.incident
    run = store.get_run(incident["run_id"])
    config = slo_config(store)
    slo = config.services[incident["service"]]
    total = int(config.verify.window_seconds * (run.requests_per_second or 100))
    errors = round(total * result.final_error_rate)
    rate = errors / total
    burn = burn_rate(rate, slo)
    recovered = result.verdict is SimVerdict.RECOVERS and burn <= config.verify.recovered_max_burn
    start = ScenarioClock.for_run(run).now()
    end = ScenarioClock(start, config.verify.hold_seconds).now()
    note = result.explanation + f". Held for {config.verify.hold_seconds} simulated seconds"
    incident["verification"] = {
        "id": f"VER-{incident['id']}", "incident_id": incident["id"], "recovered": recovered,
        "cause_removed": result.verdict is SimVerdict.RECOVERS, "symptom_resolved": burn <= config.verify.recovered_max_burn,
        "burn_after": burn, "error_rate_after": rate, "window": to_jsonable({"start": start, "end": end}),
        "simulated": True, "note": note, "at": to_jsonable(WallClock().now()),
    }
    if recovered:
        change.event(EventType.RECOVERY_VERIFIED, note, burn=burn)
    else:
        change.move(Trigger.RECOVERY_FAILED, f"not recovered: {note}")


def close(store: Store, incident_id: str, recovery_note: str, actor: str, role: str) -> None:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        verification = change.incident["verification"]
        if not verification or not verification["recovered"]:
            change.event(EventType.CLOSURE_REFUSED, "no recorded verification of a recovery")
            store.append(change.events[0], tx=tx)
            refused = True
        else:
            refused = False
            change.move(Trigger.CLOSED_BY_HUMAN, recovery_note)
            budget = (change.incident["burn"] or {}).get("budget") or {}
            change.incident["closure"] = {
                "closed_by": actor, "role": role, "at": to_jsonable(WallClock().now()),
                "recovery_note": recovery_note, "verification_id": verification["id"],
                "budget_consumed_fraction": budget.get("consumed_fraction"),
            }
            change.save()
    if refused:
        raise Refused("VERIFICATION_REQUIRED", "record a verification of the recovery first")

