"""One approved Git fix, carried out: the Brain's edit and saga on our local repository (R11). Owner: Tomal."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from dataclasses import field as dfield
from pathlib import Path
from typing import Any

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.adapters.git_remediation import Change, GitError, LocalGitRepo
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.attribution72h import git_commits
from cha_bagan.core.events import EventType
from cha_bagan.core.ladder import owned_by_self_heal
from cha_bagan.core.models import Attribution, ChangeSource, EvidenceBundle, PlanAction
from cha_bagan.core.saga import branch_for, choose_git_edit, git_fix_saga, revision_commits, run_saga

from .decode import from_json
from .planning import controllers, deny_window_active, repository


@dataclass
class GitFix:
    ok: bool
    branch: str
    merge: str | None = None
    mode: str = ""  # revert | field | refuse
    waiting: bool = False  # a deny window is open: merged, but the controller syncs it only later
    kept: list[str] = dfield(default_factory=list)  # later commits left as they are
    log: list[tuple[str, str, str]] = dfield(default_factory=list)  # (kind, step, detail)
    failed_step: str | None = None
    error: str | None = None

    @property
    def left_behind(self) -> str:
        """What a failed fix left in the repository, in words for the incident's history."""
        kinds = {kind for kind, _, _ in self.log}
        if "compensation_failed" in kinds:
            return "not everything could be undone, so check the repository"
        return "what was done is undone" if kinds & {"executed", "resumed"} else "nothing was changed"


def history(evidence: EvidenceBundle, repository_name: str | None) -> list[Change]:
    """What the evidence recorded about this repository: config revisions, or else Git change events."""
    if evidence.revisions:
        return [
            Change(r.commit_sha, r.path, r.field, r.previous_value, r.current_value, r.author, r.committed_at, r.message)
            for r in evidence.revisions if r.repository == repository_name
        ]
    text = lambda value: None if value is None else str(value)  # noqa: E731
    return [
        Change(str(c.data.get("sha") or c.id), str(c.data["path"]), str(c.data["field"]), text(c.data.get("previous")),
               text(c.data.get("current")), str(c.data.get("author") or "unknown"), c.at, str(c.data.get("message") or ""))
        for c in evidence.changes
        if c.source is ChangeSource.GIT and c.data.get("path") and c.data.get("field")
        and c.data.get("repo") == repository_name
    ]


def repository_folder(store: Store, incident_id: str) -> Path:
    """One local repository per incident, beside the database. A reset starts new ones."""
    first = store.incident_events(incident_id)[0].at
    return store.path.parent / "gitops" / f"{store.path.stem}-{incident_id}-{first:%Y%m%d%H%M%S%f}"


def fix_through_git(store: Store, incident: dict[str, Any], action: PlanAction, plan_id: str, approved_by: str) -> GitFix:
    run = store.get_run(incident["run_id"])
    cause = from_json(Attribution, incident["attribution"]).cause
    evidence = store.evidence_bundle(run.run_id)
    where = repository(evidence, cause)
    edit = choose_git_edit(cause, revision_commits(evidence.revisions) or git_commits(evidence.changes))
    key = f"{plan_id}:{action.id}"  # the platform's own IDs: nothing a client or a model wrote
    owner = owned_by_self_heal(controllers(run.context), where)
    name = owner.get("name") if owner else "the GitOps controller"
    waiting = deny_window_active(run.context, ScenarioClock.for_run(run).now())

    def sync(revision: str) -> str:
        if waiting:
            return f"A deny window is active: {name} syncs {revision[:7]} only when it ends (simulated)"
        return f"{name} synced {revision[:7]} (simulated)"

    fix = GitFix(ok=False, branch=branch_for(key), mode=edit.mode, kept=edit.kept, waiting=waiting)
    state: dict[str, str] = {}
    try:
        repo = LocalGitRepo(repository_folder(store, incident["id"]), sync=sync, approved_by=approved_by)
        repo.seed(history(evidence, where))
        done: tuple[str, ...] = ()
        found = repo.merged(key)
        if found:  # an earlier try merged it and stopped before the database heard
            state |= {"merge": found[0], "base": found[1]}
            done = ("open_pr", "ci", "merge")
            fix.log.append(("resumed", "merge", f"An earlier try merged {found[0][:7]} and was interrupted"))

        def record(kind: str, step: str, detail: str) -> None:
            if kind == "executed":
                detail = {
                    "open_pr": f"{fix.branch}: {edit.reason}",
                    "ci": "the changed file parses and holds no value that cannot work",
                    "merge": f"merged to main as {state.get('merge', '')[:7]}",
                    "sync": repo.sync_note,
                }.get(step, detail)
            fix.log.append((kind, step, detail))

        saga = run_saga(git_fix_saga(repo, edit, key, state), record, done)
    except (GitError, OSError, subprocess.SubprocessError, ValueError) as exc:
        fix.failed_step, fix.error = "prepare", str(exc)
        return fix
    fix.ok, fix.failed_step, fix.error, fix.merge = saga.ok, saga.failed_step, saga.error, state.get("merge")
    if saga.compensation_errors:
        fix.error = f"{saga.error}. Undo also failed: {'; '.join(saga.compensation_errors)}"
    return fix


def approver(store: Store, incident_id: str, plan_id: str, action_id: str, fallback: str) -> str:
    """Who approved this action of this plan. An action that needed no approval names who started it."""
    return next(
        (e.data.get("actor", fallback) for e in reversed(store.incident_events(incident_id))
         if e.event_type is EventType.APPROVAL_GRANTED and e.data.get("plan_id") == plan_id
         and e.data.get("action_id") == action_id),
        f"{fallback} (no approval needed)",
    )
