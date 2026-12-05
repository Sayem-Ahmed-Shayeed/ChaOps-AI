"""One approved Git fix, carried out: the Brain's edit and saga on our local repository (R11). Owner: Tomal."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, replace
from dataclasses import field as dfield
from pathlib import Path, PurePosixPath
from typing import Any

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.adapters.git_remediation import Change, GitError, LocalGitRepo
from cha_bagan.adapters.git_remediation.github import GitHubMirror
from cha_bagan.adapters.git_remediation.gitops import load as load_gitops
from cha_bagan.adapters.git_remediation.gitops import moves as gitops_moves
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.attribution72h import git_commits
from cha_bagan.core.config import ConfigError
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
    gitops: str = ""  # the GitOps controller's name when the fix goes to the company repository, else ""
    kept: list[str] = dfield(default_factory=list)  # later commits left as they are
    log: list[tuple[str, str, str]] = dfield(default_factory=list)  # (kind, step, detail)
    failed_step: str | None = None
    error: str | None = None
    path: str | None = None  # the file the fix changed
    diff: str = ""  # what the merge changed, as a unified diff

    @property
    def left_behind(self) -> str:
        """What a failed fix left in the repository, in words for the incident's history."""
        kinds = {kind for kind, _, _ in self.log}
        if "compensation_failed" in kinds:
            return "not everything could be undone, so check the repository"
        return "what was done is undone" if kinds & {"executed", "resumed"} else "nothing was changed"


def history(evidence: EvidenceBundle, repository_name: str | None, moves: dict[str, str] | None = None) -> list[Change]:
    """What the evidence recorded about this repository: config revisions, or else Git change events.

    `moves` renames a file to its place in the company's config repository (GitOps, config/gitops.yaml).
    """
    moves = moves or {}
    if evidence.revisions:
        return [
            Change(r.commit_sha, moves.get(r.path, r.path), r.field, r.previous_value, r.current_value, r.author,
                   r.committed_at, r.message)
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
    try:
        gitops = load_gitops()
        moves = gitops_moves(gitops, evidence.revisions)
    except ConfigError as exc:
        return GitFix(ok=False, branch=branch_for(key), failed_step="prepare", error=str(exc))
    if edit.path in moves:
        edit = replace(edit, path=moves[edit.path])

    def sync(revision: str) -> str:
        if gitops.enabled:  # the company's controller applies the merge; nothing here reaches the cluster
            return f"{gitops.controller} syncs {revision[:7]} to the cluster after the merge (not confirmed yet)"
        if waiting:
            return f"A deny window is active: {name} syncs {revision[:7]} only when it ends (simulated)"
        return f"{name} synced {revision[:7]} (simulated)"

    fix = GitFix(ok=False, branch=branch_for(key), mode=edit.mode, kept=edit.kept, waiting=waiting,
                 gitops=gitops.controller if gitops.enabled else "")
    state: dict[str, str] = {}
    try:
        repo = LocalGitRepo(repository_folder(store, incident["id"]), sync=sync, approved_by=approved_by)
        repo.seed(history(evidence, where, moves))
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
    if fix.ok and fix.merge:
        fix.path = edit.path
        try:
            fix.diff = repo.patch(fix.merge)
        except GitError:
            fix.diff = ""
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


# ------------------------------------------------------------------- the real change, for the SRE


_PLAIN = re.compile(r"^[A-Za-z0-9._-]+$")
_FIELD_PART = re.compile(r"^([A-Za-z0-9_-]+)(?:\[(\d+)\])?$")  # "attempts" or "http[0]", never "subsets[canary]"


def kubectl_patch(target: str, sets: list[tuple[str, str]]) -> str | None:
    """The same change as one kubectl command, for a cluster this demo does not have. None when it cannot be one.

    A JSON patch with "add", which sets a field whether or not it is there yet. Only plain names and
    values, so nothing in the command needs quoting. A list entry picked by name cannot be patched this way.
    """
    kind, _, name = target.partition("/")
    if not _PLAIN.fullmatch(kind) or not _PLAIN.fullmatch(name) or not sets:
        return None
    ops = []
    for field, value in sets:
        parts: list[str] = []
        for part in field.removeprefix("spec.").split("."):
            found = _FIELD_PART.fullmatch(part)
            if not found:
                return None
            parts += [p for p in found.groups() if p is not None]
        if not _PLAIN.fullmatch(value):
            return None
        literal = value if re.fullmatch(r"-?\d+", value) or value in ("true", "false") else f'"{value}"'
        ops.append(f'{{"op":"add","path":"/spec/{"/".join(parts)}","value":{literal}}}')
    return f"kubectl patch {kind.lower()} {name} --type=json -p '[{','.join(ops)}]'"


def _sets(action: PlanAction) -> list[tuple[str, str]]:
    return [(s.field, str(s.to_value)) for s in action.params.set]


def _what(sets: list[tuple[str, str]]) -> str:
    return ", ".join(f"{field.split('.')[-1]} = {value}" for field, value in sets)


def change_summary(kind: str, action: PlanAction, approved_by: str) -> dict[str, Any]:
    """What every fix's Git change says, recorded or not: the fields set, and the same change for kubectl."""
    sets = _sets(action)
    return {"kind": kind, "target": action.target, "what": _what(sets), "kubectl": kubectl_patch(action.target, sets),
            "approved_by": approved_by}


def _path_for(target: str, cause: Any, evidence: EvidenceBundle, changes: list[Change]) -> str | None:
    """The file that declares `target` in the recorded history."""
    kind, _, name = target.partition("/")
    for r in evidence.revisions:
        if r.object_kind == kind and r.object_name == name:
            return r.path
    if cause is not None and target == f"{cause.object_kind}/{cause.object_name}":
        own = next((c for c in evidence.changes if c.id == cause.change_event or c.data.get("sha") == cause.change_event), None)
        if own is not None and own.data.get("path"):
            return str(own.data["path"])
    named = sorted({c.path for c in changes if PurePosixPath(c.path).stem == name})
    plural = [p for p in named if kind.lower() in p.lower()]
    found = plural or named
    return found[0] if len(found) == 1 else None


def record_direct_fix(
    store: Store, incident: dict[str, Any], action: PlanAction, plan_id: str, approved_by: str
) -> dict[str, Any]:
    """A direct fix changed the (simulated) cluster. The same change goes into the config repository as a real
    commit on main, so Git and the cluster agree and the SRE has the exact diff. Once per action."""
    cause = from_json(Attribution, incident["attribution"]).cause if incident.get("attribution") else None
    evidence = store.evidence_bundle(incident["run_id"])
    changes = history(evidence, repository(evidence, cause))
    sets = _sets(action)
    path = _path_for(action.target, cause, evidence, changes)
    base = change_summary("direct", action, approved_by)
    if not sets:
        return base | {"error": "this step changes no config field"}
    if not changes or path is None:
        return base | {"error": f"the recorded history has no config file for {action.target}"}
    key = f"{plan_id}:{action.id}"
    folder = repository_folder(store, incident["id"])
    repo = LocalGitRepo(folder, sync=lambda revision: "", approved_by=approved_by)
    repo.seed(changes)
    message = (f"{incident['id']}: {action.ladder_level.value} {action.target}: {_what(sets)}\n\n"
               f"Applied directly to the cluster (simulated) after approval by {approved_by}.\n"
               "Recorded here so that Git and the cluster agree.")
    commit = repo.commit_on_main(path, repo.edited(path, sets), message, key)
    return base | {"repository": folder.name, "path": path, "commit": commit, "diff": repo.patch(commit)}


def pull_request_change(
    store: Store, incident_id: str, action: PlanAction, fix: GitFix, approved_by: str
) -> dict[str, Any]:
    """What a merged Git fix changed, in the same shape as a direct fix."""
    return change_summary("pull_request", action, approved_by) | {
        "repository": repository_folder(store, incident_id).name, "path": fix.path, "commit": fix.merge,
        "branch": fix.branch, "diff": fix.diff,
    }


def publish(slug: str, store: Store, incident_id: str, change: dict[str, Any], title: str, body: str) -> dict[str, Any]:
    """Push the change to GitHub repository `slug`, and open the pull request for a Git fix. Raises GitHubError."""
    folder = repository_folder(store, incident_id)
    mirror = GitHubMirror(slug, folder, folder.name)
    commit = str(change["commit"])
    out: dict[str, Any] = {"repo": slug, "prefix": folder.name}
    if change["kind"] == "pull_request":
        mirror.push(f"{commit}^1", "main")  # the config as it was before the fix
        mirror.push(f"refs/heads/{change['branch']}", str(change["branch"]))
        out["pull_request"] = mirror.open_pr("main", str(change["branch"]), title, body)
    mirror.push(commit, "main")  # after a pull request, this marks it merged on GitHub
    out["commit_url"] = f"{mirror.web}/commit/{commit}"
    out["branch_url"] = f"{mirror.web}/tree/{mirror.branch('main')}"
    return out
