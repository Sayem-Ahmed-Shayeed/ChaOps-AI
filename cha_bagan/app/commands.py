"""What a person or the agent may ask for on an incident (PLAN.md sections 6.7, 7). Owner: Tomal.

Each command changes the incident and appends its events in one transaction. A refusal is
recorded and raised as `Refused`; nothing else changes.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
from datetime import timedelta
from typing import Any

from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.config_files import load_app
from cha_bagan.adapters.git_remediation import GitError
from cha_bagan.adapters.git_remediation.github import GitHubError, configured
from cha_bagan.adapters.simulator import near_limit, simulate
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.budget import burn_rate
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.gates import autonomy_key
from cha_bagan.core.lifecycle import Trigger, advance
from cha_bagan.core.models import (
    ActionDecision,
    ActionState,
    Attribution,
    BlastRadius,
    ConsideredLevel,
    GateResult,
    GateVerdict,
    IncidentState,
    LadderLevel,
    Plan,
    PlanAction,
    Severity,
    SimResult,
    SimVerdict,
    to_jsonable,
)

from .corrections import remember as remember_correction
from .decode import from_json
from .git_fix import (
    GitFix,
    approver,
    change_summary,
    fix_through_git,
    publish,
    pull_request_change,
    record_direct_fix,
)
from .investigate import approval_note
from .part2 import is_72_hour, observe_72h
from .planning import controllers, deny_window_active, gate, repository
from .settings import current_settings, slo_config
from .settings_values import agent_config

WORKER = ("cha-bagan-ops", "auto_agent")
_STEPPED_IN = (EventType.TAKEOVER, EventType.INCIDENT_REOPENED)  # from then on only a person starts a fix


class Refused(Exception):
    def __init__(self, code: str, detail: str, **data: Any) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.data = data


class Change:
    """One incident being changed: the new JSON and the events, saved together."""

    def __init__(
        self, store: Store, incident_id: str, actor: str, role: str, tx: sqlite3.Connection,
        incident: dict[str, Any] | None = None,
    ) -> None:
        self.store, self.actor, self.role, self.tx = store, actor, role, tx
        self.incident = incident if incident is not None else store.incident(incident_id)
        self.events: list[HistoryEvent] = []

    @property
    def status(self) -> IncidentState:
        return IncidentState(self.incident["status"])

    def event(self, event_type: EventType, note: str, **data: Any) -> None:
        self.events.append(
            HistoryEvent(
                event_type=event_type, entity_type="incident", entity_id=self.incident["id"],
                incident_id=self.incident["id"], actor=self.actor, role=self.role, at=WallClock().now(),
                note=note, data=data,
            )
        )

    def move(self, trigger: Trigger, note: str = "") -> None:
        status, events = advance(
            self.status, trigger, incident_id=self.incident["id"], actor=self.actor, role=self.role,
            at=WallClock().now(), note=note,
        )
        self.incident["status"] = status.value
        self.events.extend(events)

    def save(self) -> None:
        self.incident["version"] += 1
        self.store.update_incident(self.incident, self.tx)
        for item in self.events:
            self.store.append(item, tx=self.tx)


def find_action(incident: dict[str, Any], plan_id: str, action_id: str) -> dict[str, Any] | None:
    plan = incident.get("plan")
    if not plan or plan["id"] != plan_id:
        return None
    return next((a for a in plan["actions"] if a["id"] == action_id), None)


def approved_hashes(store: Store, incident: dict[str, Any]) -> set[str]:
    """What a person approved in the current plan. An approval of an earlier plan does not carry over."""
    plan_id = (incident.get("plan") or {}).get("id")
    return {
        e.data["action_hash"]
        for e in store.incident_events(incident["id"])
        if e.event_type is EventType.APPROVAL_GRANTED and e.data.get("plan_id") == plan_id and "action_hash" in e.data
    }


def _gate(store: Store, incident: dict[str, Any], action: PlanAction, hashes: set[str]):
    run = store.get_run(incident["run_id"])
    attribution = from_json(Attribution, incident["attribution"])
    return gate(
        action, run, slo_config(store), agent_config(store), attribution.cause,
        from_json(BlastRadius, incident["blast_radius"]), store.evidence_bundle(run.run_id), hashes,
    )


# ------------------------------------------------------------------- attribution


def _plan_again(store: Store, incident: dict[str, Any]) -> tuple[Plan | None, Trigger | None]:
    """A gated plan for the cause on record, or nothing when the chain ends here (PLAN.md 6.7)."""
    from .investigate import propose

    run = store.get_run(incident["run_id"])
    config = slo_config(store)
    # Without the 72-hour analysis the planner cannot see that a cause was already undone, and would undo it twice
    observed = observe_72h(store, run, config) if is_72_hour(run) else None
    plan, trigger = propose(
        store, run, config, from_json(Attribution, incident["attribution"]),
        from_json(BlastRadius, incident["blast_radius"]), from_json(Severity, incident["severity"]), incident["id"],
        analysis=getattr(observed, "analysis", None),
    )
    if plan is None:
        return None, None
    history = store.incident_events(incident["id"])
    ran = sum(e.event_type is EventType.ACTION_EXECUTED for e in history)
    if ran and ran >= config.safety.max_remediation_attempts:
        why = (f"A fix already ran on this incident and did not hold (limit {config.safety.max_remediation_attempts}). "
               "A failed fix is never retried automatically: a person takes it from here")
        plan.actions, plan.state, trigger = [], "escalated", Trigger.PLAN_REFUSED
        plan.considered.append(ConsideredLevel(LadderLevel.ESCALATE, "not_applicable", why))
    earlier = sum(e.event_type is EventType.PLAN_PROPOSED for e in history)
    if earlier:
        # A later plan has its own ID and keys, so no approval and no run of an earlier one counts for it
        plan.id = f"{plan.id}-{earlier + 1}"
        for action in plan.actions:
            action.idempotency_key = f"{action.idempotency_key}:{earlier + 1}"
    return plan, trigger


def _take_plan(change: Change, plan: Plan, trigger: Trigger) -> None:
    """Put a newly gated plan on an incident that is in PLANNING, and move on as the plan says."""
    change.incident["plan"] = to_jsonable(plan)
    change.incident["labels"]["remediation"] = "simulated"
    change.event(EventType.PLAN_PROPOSED, f"{len(plan.actions)} action(s), {plan.state}", plan=to_jsonable(plan))
    refusals = []
    for action in plan.actions:
        if action.decision is ActionDecision.REFUSED:
            reason = next((g.reason for g in action.gates if g.verdict is GateVerdict.REFUSE), "refused")
            refusals.append(reason)
            change.event(EventType.ACTION_REFUSED, reason, action_id=action.id, gate=action.stopped_at)
    if trigger is Trigger.PLAN_HELD:
        change.move(trigger, approval_note(plan))
    elif trigger is Trigger.PLAN_REFUSED:
        change.move(trigger, "; ".join(refusals or [c.reason for c in plan.considered[-2:]]))
    else:
        change.event(EventType.STATUS_CHANGED, "The plan is ready to run")


def decide_attribution(store: Store, incident_id: str, decision: str, note: str, actor: str, role: str) -> None:
    attribution = _decide_attribution(store, incident_id, decision, note, actor, role)
    # Kept for later runs (R14), once the decision itself is committed. A refused decision raised above.
    remember_correction(store, incident_id, decision, attribution, note=note, actor=actor, role=role)


def _decide_attribution(
    store: Store, incident_id: str, decision: str, note: str, actor: str, role: str
) -> Attribution | None:
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        incident = change.incident
        attribution = from_json(Attribution, incident["attribution"]) if incident.get("attribution") else None
        if decision == "decline":
            if change.status not in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED):
                raise Refused("INVALID_TRANSITION", change.status.value)
            change.event(EventType.CAUSE_DECLINED, note or "declined by the reviewer")
            change.save()
            return attribution
        if not incident["attribution"] or not incident["attribution"]["cause"]:
            raise Refused("NO_CAUSE", "there is no proposed cause to confirm")
        if change.status not in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED):
            raise Refused("INVALID_TRANSITION", change.status.value)
        change.event(EventType.ATTRIBUTION_CONFIRMED, note or "confirmed by the reviewer")
        if change.status is IncidentState.NEEDS_REVIEW:
            change.move(Trigger.REVIEW_INPUT, "a reviewer confirmed the cause")
            change.move(Trigger.CAUSE_ATTRIBUTED, note)
            plan, trigger = _plan_again(store, incident)
            if plan is not None:
                change.move(Trigger.START_PLANNING)
                _take_plan(change, plan, trigger)
                change.events += run_by_agent(store, incident, tx)
        change.save()
        return attribution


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
            result = _gate(store, change.incident, candidate, approved_hashes(store, change.incident) | {action_hash})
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


# ------------------------------------------------------------------- take over, resume, reopen

# The status table's way from each of these to a person
_TAKEOVER = {
    IncidentState.PLANNING: Trigger.PLAN_REFUSED,
    IncidentState.AWAITING_APPROVAL: Trigger.REJECTED,
    IncidentState.EXECUTING: Trigger.ACTION_FAILED,
}
_STILL_OPEN = (ActionState.PROPOSED.value, ActionState.HELD.value, ActionState.APPROVED.value, ActionState.QUEUED.value)


def take_over(store: Store, incident_id: str, note: str, actor: str, role: str) -> None:
    """A person takes the incident from the agent. What has not run will not run."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        status = change.status
        if status not in _TAKEOVER:
            raise Refused("INVALID_TRANSITION", status.value)
        cancelled = store.cancel_outbox(incident_id, tx)
        change.event(EventType.TAKEOVER, note, status=status.value, cancelled=cancelled)
        plan = change.incident.get("plan")
        if plan:
            for action in plan["actions"]:
                if action["state"] in _STILL_OPEN:
                    action["state"] = ActionState.REJECTED.value
            plan["state"] = "rejected"
        change.move(_TAKEOVER[status], note)
        change.save()


def resume(store: Store, incident_id: str, note: str, actor: str, role: str) -> None:
    """A person hands an escalated incident back: a new plan, and nothing starts by itself."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        change.move(Trigger.HUMAN_RESUMED, note)  # InvalidTransition from any other status
        plan, trigger = _plan_again(store, change.incident)
        if plan is None:
            change.event(EventType.STATUS_CHANGED, "No plan was made: a person decides")
        else:
            _take_plan(change, plan, trigger)
        change.save()


def reopen(store: Store, incident_id: str, reason: str, actor: str, role: str) -> None:
    """A recovery did not hold. Back to ATTRIBUTING with the closure kept, then to a person."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        record = {key: change.incident[key] for key in ("closure", "verification")}
        change.move(Trigger.REOPENED, reason)  # InvalidTransition unless it is resolved
        for item in change.events:
            if item.event_type is EventType.INCIDENT_REOPENED:
                item.data |= record
        change.move(Trigger.CAUSE_DECLINED, "Reopened: a person confirms the cause before another plan")
        # The cause is still named, so the history does not say it was declined (as in the pipeline)
        change.events = [e for e in change.events if e.event_type is not EventType.CAUSE_DECLINED]
        change.incident["verification"] = None  # "recovered" is what turned out to be wrong
        change.save()


# ------------------------------------------------------------------- execution


def _body_hash(incident_id: str, plan_id: str, action_id: str) -> str:
    return hashlib.sha256(json.dumps([incident_id, plan_id, action_id]).encode()).hexdigest()


def replay_of(store: Store, incident_id: str, plan_id: str, action_id: str, key: str, actor: str, role: str):
    """The original outcome when this key was already used for this request, otherwise None."""
    used = store.idempotency(key)
    if used is None:
        return None
    if used["body_hash"] != _body_hash(incident_id, plan_id, action_id):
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


def _queue(change: Change, plan_id: str, action: dict[str, Any], key: str) -> None:
    """Write the action to the outbox under its key, in the transaction that changes the incident."""
    incident_id = change.incident["id"]
    action["state"] = ActionState.QUEUED.value
    change.store.add_to_outbox(key, _body_hash(incident_id, plan_id, action["id"]), incident_id, plan_id, action["id"],
                               change.actor, change.role, change.tx)


def request_action(store: Store, incident_id: str, plan_id: str, action_id: str, key: str, actor: str, role: str):
    """Write the action to the outbox. The worker runs it: no fix runs inside a request."""
    with store.transaction() as tx:
        change = Change(store, incident_id, actor, role, tx)
        action = find_action(change.incident, plan_id, action_id)
        # Looked up again under the write lock: another copy may have queued it just now
        used = store.idempotency(key)
        if used and used["body_hash"] == _body_hash(incident_id, plan_id, action_id):
            change.event(EventType.ACTION_REPLAYED, "duplicate submission suppressed", action_id=action_id, key=key)
            store.append(change.events[0], tx=tx)
            return {"action_id": action_id, "state": action["state"], "replayed": True}
        if change.status is IncidentState.PLANNING and action["decision"] == "ready":
            change.move(Trigger.PLAN_READY, "every gate passed")
        if change.status is not IncidentState.EXECUTING or action["state"] == ActionState.QUEUED.value:
            raise Refused("INVALID_TRANSITION", change.status.value)
        _queue(change, plan_id, action, key)
        change.save()
    return {"action_id": action_id, "state": ActionState.QUEUED.value, "replayed": False}


# ------------------------------------------------------------------- autonomy


def run_by_agent(store: Store, incident: dict[str, Any], tx: sqlite3.Connection) -> list[HistoryEvent]:
    """L3: queue the first just-planned action that passes every gate on its own (PLAN.md 6.7, 7, 8.6).

    Changes `incident` and returns the events, for the caller to save in `tx`. Nothing runs here.
    Whenever the agent does not start an action, a person still can.
    """
    change = Change(store, incident["id"], *WORKER, tx, incident=incident)
    plan = incident.get("plan") or {}
    action = next(
        (a for a in plan.get("actions", []) if a["decision"] == "ready" and a["state"] == ActionState.PROPOSED.value),
        None,
    )
    if action is None or change.status is not IncidentState.PLANNING:
        return []
    if any(e.event_type in _STEPPED_IN for e in store.incident_events(incident["id"])):
        change.event(EventType.STATUS_CHANGED, "A person stepped in on this incident, so a person runs the fix")
        return change.events
    limit = agent_config(store).budgets.max_actions_per_hour
    started = store.agent_runs_since(WallClock().now() - timedelta(hours=1))
    if started >= limit:
        change.event(EventType.STATUS_CHANGED,
                     f"The agent has started {started} fixes in the last hour, its limit. A person can run this one")
        return change.events
    change.move(Trigger.PLAN_READY, "every gate passed: the agent runs it")
    _queue(change, plan["id"], action, action["idempotency_key"])
    return change.events


_WAITING = (IncidentState.PLANNING, IncidentState.AWAITING_APPROVAL)
_NOT_RUN_YET = (ActionState.PROPOSED.value, ActionState.HELD.value, ActionState.REFUSED.value)


def recheck_waiting(store: Store, actor: str, role: str) -> None:
    """The settings or the SLO changed: run the gates again on what has not run yet (PLAN.md 7.1).

    This starts nothing. A person may be about to decide, so the agent acts only on what it plans next.
    """
    for summary in store.incidents():
        if IncidentState(summary["status"]) not in _WAITING or not summary.get("plan"):
            continue
        with store.transaction() as tx:
            change = Change(store, summary["id"], actor, role, tx)
            if change.status in _WAITING and _recheck(store, change):
                _ask_for_approval_if_held(change)
                change.save()


def _ask_for_approval_if_held(change: Change) -> None:
    """A fix that was ready and is now held moves to the approval step, or nobody could approve it."""
    plan = change.incident["plan"]
    decisions = {a["decision"] for a in plan["actions"] if a["state"] in _NOT_RUN_YET}
    held_only = ActionDecision.HELD.value in decisions and ActionDecision.READY.value not in decisions
    if change.status is IncidentState.PLANNING and held_only:
        plan["state"] = "awaiting_approval"
        change.move(Trigger.PLAN_HELD, "approval needed: the settings changed")


def _recheck(store: Store, change: Change) -> bool:
    hashes = approved_hashes(store, change.incident)
    changed = False
    for action in change.incident["plan"]["actions"]:
        if action["state"] not in _NOT_RUN_YET:
            continue
        candidate = from_json(PlanAction, action)
        _gate(store, change.incident, candidate, hashes)
        note = ""
        if candidate.decision is ActionDecision.READY and change.status is IncidentState.AWAITING_APPROVAL:
            # The statement's status table leaves this state for EXECUTING only on an approval, so ask for one
            note = (f"{autonomy_key(candidate)} is allowed now, but a fix that is already waiting cannot start by itself: "
                    "approve it to run it")
            candidate.decision, candidate.state = ActionDecision.HELD, ActionState.HELD
            candidate.requires_approval, candidate.stopped_at = True, "approval"
            candidate.gates = [
                GateResult(g.gate, GateVerdict.HOLD, note) if g.gate == "approval" else g for g in candidate.gates
            ]
        fresh = to_jsonable(candidate)
        if fresh == action:
            continue
        reason = next((g.reason for g in candidate.gates if g.verdict is not GateVerdict.PASS), "every gate passes")
        event_type = EventType.ACTION_REFUSED if candidate.decision is ActionDecision.REFUSED else EventType.CONFIG_CHANGED
        summary = f"gates checked again, {autonomy_key(candidate)} is now {candidate.decision.value}: {reason}"
        change.event(event_type, note or summary, action_id=action["id"])
        action.update(fresh)
        changed = True
    return changed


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
        decision = _gate(store, incident, candidate, approved_hashes(store, incident))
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
            sync = "sync waiting for the deny window" if fix.waiting else "sync simulated"
            how = f"merged from {fix.branch} in the local Git repository, {sync}"
        elif candidate.action == "apply_simulated_action":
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


def publish_fix(store: Store, item: dict[str, Any]) -> None:
    """After a fix is committed: push its Git change to GitHub (and open the pull request), then record it.

    Runs outside the fix's transaction. Does nothing when no GitHub repository is set, and never raises.
    """
    slug = configured()
    if slug is None:
        return
    incident_id, action_id = item["incident_id"], item["action_id"]
    key = f"{item['plan_id']}:{action_id}"
    events = store.incident_events(incident_id)
    executed = next((e for e in reversed(events) if e.event_type is EventType.ACTION_EXECUTED
                     and e.data.get("action_id") == action_id), None)
    change = executed.data.get("git_change") if executed else None
    if not change or not change.get("commit") or any(e.data.get("github_for") == key for e in events):
        return  # nothing in Git, or published already
    title = f"{incident_id}: {change['what'] or 'fix'} on {change['target']}"
    body = _pull_request_body(store.incident(incident_id) or {}, change, executed)
    try:
        out = publish(slug, store, incident_id, change, title, body)
        note = f"Published to GitHub: {out.get('pull_request') or out['commit_url']}"
    except GitHubError as exc:
        out = {"error": str(exc)}
        note = f"Not published to GitHub: {exc}. The change is in the local repository"
    store.append(HistoryEvent(
        event_type=EventType.STATUS_CHANGED, entity_type="incident", entity_id=incident_id, incident_id=incident_id,
        actor=WORKER[0], role=WORKER[1], at=WallClock().now(), note=note,
        data={"action_id": action_id, "github": out, "github_for": key},
    ))


def _pull_request_body(incident: dict[str, Any], change: dict[str, Any], executed: HistoryEvent) -> str:
    who = change.get("approved_by") or executed.data.get("requested_by")
    cause = (incident.get("attribution") or {}).get("cause") or {}
    rate = ((incident.get("indicator") or {}).get("user_visible") or {}).get("error_rate")
    lines = [
        f"**{incident.get('id')}**, {incident.get('service')}, {(incident.get('severity') or {}).get('level')}: "
        + (f"{rate:.1%} of user requests failing." if isinstance(rate, (int, float)) else "users affected."),
        "",
        f"**Cause:** `{cause.get('object_kind')}/{cause.get('object_name')}` `{cause.get('field')}` changed from "
        f"`{cause.get('previous_value')}` to `{cause.get('current_value')}` in `{cause.get('change_event')}`.",
        f"**Fix:** {executed.note}.",
        f"**Approved in Sardar by:** {who}. **Run by:** {executed.data.get('requested_by') or who}.",
        "**CI:** the changed file parses and holds no value that cannot work (checked by Sardar).",
        "",
        "The same change on a live cluster:",
        "",
        f"```\n{change.get('kubectl') or 'not expressible as one kubectl patch'}\n```",
        "",
        "Opened by Sardar, the ChaOps-AI incident commander. The cluster in this demo is simulated.",
    ]
    return "\n".join(lines)


def _through_git(store: Store, change: Change, action: PlanAction, item: dict[str, Any], who: str) -> GitFix:
    """The saga of a Git fix, one history line for each step and each undo (R11)."""
    fix = fix_through_git(store, change.incident, action, item["plan_id"], who)
    for kind, step, detail in fix.log:
        name = {"open_pr": "pull request", "ci": "CI checks"}.get(step, step)
        said = {"executed": "done", "compensated": "undone", "compensation_failed": "could NOT be undone",
                "resumed": "already merged"}.get(kind, kind)
        if step == "sync" and kind == "executed" and fix.waiting:
            said = "waiting"
        change.event(EventType.STATUS_CHANGED, f"Git {name}: {said}" + (f". {detail}" if detail else ""),
                     action_id=item["action_id"], saga_step=step, saga_kind=kind)
    return fix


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

