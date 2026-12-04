"""R5 and R11: commands with an undo, run as a saga (statement section 19). Owner: Araf.

A fix through Git is several steps: open the pull request, pass CI, merge, sync. When a step
fails, the steps already done are undone in reverse order. Verifying the recovery is not a saga
step: when a fix that restored the known-good value does not help, undoing it would bring the
bad value back. The platform's own verification decides, and a failed fix escalates (R6).

Which edit the pull request makes is a Brain decision too (`choose_git_edit`): a plain revert
only when nothing later touched the object, one field when a later commit did, so a later
emergency commit on the same file is kept. Nothing when that field was changed again since.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, MutableMapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime

from .models import Cause, CauseField, ConfigRevision, FieldSet, PlanAction
from .ports import GitRemote


@dataclass
class Step:
    name: str
    precondition: Callable[[], bool]
    execute: Callable[[], None]
    compensate: Callable[[], None]


@dataclass
class SagaResult:
    completed: list[str] = dfield(default_factory=list)
    failed_step: str | None = None
    error: str | None = None
    compensated: list[str] = dfield(default_factory=list)
    compensation_errors: list[str] = dfield(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.failed_step is None


# record(kind, step, detail): kind is "executed", "failed", "compensated" or "compensation_failed".
Recorder = Callable[[str, str, str], None]


def _noop(kind: str, step: str, detail: str) -> None:
    return None


def run_saga(steps: list[Step], record: Recorder = _noop, done_before: Iterable[str] = ()) -> SagaResult:
    """Run the steps in order. On a failure, compensate the completed steps in reverse.

    `record` is called for every step and every compensation, so the caller writes one history
    event each. A compensation that fails is recorded and the others still run: the incident
    must then escalate, because the world is in a state nobody chose.

    `done_before` names the steps a previous run already recorded as executed (a worker that
    stopped half way). They are not run again, but a later failure still undoes them.
    """
    result = SagaResult()
    done: list[Step] = []
    already = set(done_before)
    for step in steps:
        if step.name in already:
            done.append(step)
            result.completed.append(step.name)
            continue
        try:
            if not step.precondition():
                raise RuntimeError(f"precondition of step '{step.name}' is not met")
            step.execute()
        except Exception as exc:  # a failed step must always trigger the undo
            result.failed_step = step.name
            result.error = str(exc)
            record("failed", step.name, str(exc))
            for finished in reversed(done):
                try:
                    finished.compensate()
                except Exception as undo_exc:  # keep undoing the rest, and say which undo failed
                    result.compensation_errors.append(f"{finished.name}: {undo_exc}")
                    record("compensation_failed", finished.name, str(undo_exc))
                    continue
                result.compensated.append(finished.name)
                record("compensated", finished.name, "")
            return result
        done.append(step)
        result.completed.append(step.name)
        record("executed", step.name, "")
    return result


# --------------------------------------------------------------------------- which edit the pull request makes (R11)


@dataclass(frozen=True)
class Commit:
    """A Git commit that changed one object, as a fix needs to know it."""

    ref: str  # the commit SHA
    change: str  # the change event or revision ID that recorded it
    at: datetime
    target: str  # "Kind/name"
    path: str
    fields: tuple[str, ...]
    emergency: bool = False


@dataclass(frozen=True)
class GitEdit:
    mode: str  # "revert": nothing later touched the object; "field": only the cause's fields; "refuse"
    target: str
    path: str | None
    sets: list[FieldSet]
    expect: list[FieldSet]  # the values the file must still hold, or the fix is stale
    reason: str
    revert_of: str | None = None  # the cause's commit
    kept: list[str] = dfield(default_factory=list)  # later commits on the same object, left as they are


def revision_commits(revisions: Sequence[ConfigRevision]) -> list[Commit]:
    """Part I: one commit per SHA, with every field it changed."""
    by_sha: dict[str, Commit] = {}
    for r in sorted(revisions, key=lambda r: r.committed_at):
        old = by_sha.get(r.commit_sha)
        fields = (*old.fields, r.field) if old else (r.field,)
        by_sha[r.commit_sha] = Commit(r.commit_sha, old.change if old else r.id, r.committed_at,
                                      f"{r.object_kind}/{r.object_name}", r.path, fields, r.is_emergency or bool(old and old.emergency))
    return list(by_sha.values())


def choose_git_edit(cause: Cause, commits: Sequence[Commit]) -> GitEdit:
    """The smallest edit that undoes the cause and nothing else.

    - Nothing later touched the object: revert the cause's commit.
    - A later commit changed other fields of the same object (an emergency hotfix, say): set only
      the cause's fields back. A plain revert would conflict or carry the later commit back.
    - A later commit changed one of the cause's own fields: restoring it would undo that change.
      Refuse, and a human decides.
    """
    target = f"{cause.object_kind}/{cause.object_name}"
    fields = [f for f in cause.fields if f.field] or (
        [CauseField(cause.field, cause.previous_value, cause.current_value, None)] if cause.field else [])
    sets = [FieldSet(f.field, f.previous_value) for f in fields if f.previous_value is not None]
    expect = [FieldSet(f.field, f.current_value) for f in fields if f.current_value is not None]
    own = next((c for c in commits if cause.change_event and cause.change_event in (c.change, c.ref)), None)
    path = own.path if own else next((c.path for c in commits if c.target == target), None)

    def edit(mode: str, reason: str, kept: list[str] | None = None) -> GitEdit:
        return GitEdit(mode, target, path, sets if mode != "refuse" else [], expect, reason,
                       own.ref if own else None, kept or [])

    if not sets:
        return edit("refuse", f"no earlier value of {target} is recorded, so there is nothing known-good to restore")
    if path is None:
        return edit("refuse", f"no commit in Git declares {target}: the fix cannot go through Git")
    since = own.at if own else cause.changed_at
    later = [c for c in commits if c.target == target and c is not own and (since is None or c.at > since)]
    names = {s.field for s in sets}
    clash = next((c for c in later if names & set(c.fields)), None)
    if clash:
        field = sorted(names & set(clash.fields))[0]
        return edit("refuse", f"{field} was changed again by {clash.ref}{' (an emergency)' if clash.emergency else ''} "
                              f"after the cause: restoring it would undo that change. A human decides")
    restored = ", ".join(f"{s.field.split('.')[-1]} = {s.to_value}" for s in sets)
    if later:
        labels = [f"{c.ref}{' (emergency)' if c.emergency else ''}" for c in later]
        return edit("field", f"set {restored} only: {', '.join(labels)} changed {target} later and stays as it is",
                    [c.ref for c in later])
    return edit("revert", f"revert {own.ref if own else cause.change_event}: nothing changed {target} since, so {restored}")



def git_edit_for_action(action: PlanAction, cause: Cause, commits: Sequence[Commit]) -> GitEdit:
    """The edit a Git action makes. A revert of the cause goes through `choose_git_edit`. Any other
    Git action (a retry budget after the cause was already removed) sets its own values on the file
    that declares its target, and expects nothing: it undoes no commit."""
    if action.params.revert_of:
        return choose_git_edit(cause, commits)
    path = next((c.path for c in reversed(commits) if c.target == action.target), None)
    shown = ", ".join(f"{s.field.split('.')[-1]} = {s.to_value}" for s in action.params.set)
    if path is None or not action.params.set:
        return GitEdit("refuse", action.target, path, [], [], f"no file in Git declares {action.target}: the change cannot go through Git")
    return GitEdit("field", action.target, path, list(action.params.set), [],
                   f"set {shown} on {action.target} through Git: a direct change would be reverted by the controller")


# --------------------------------------------------------------------------- one field in a YAML file, nothing else


_LINE = re.compile(r"^(?P<indent>\s*)(?P<dash>-\s+)?(?P<key>[A-Za-z0-9_.\-/]+):(?P<gap>\s*)(?P<value>[^#]*?)(?P<tail>\s+#.*)?$")


def _join(segments: Sequence[str]) -> str:
    """Key segments as one path: `http[0].retries.attempts`."""
    path = ""
    for seg in segments:
        path += seg if seg.startswith("[") else ("." if path else "") + seg
    return path


def _paths(text: str) -> list[tuple[int, str, re.Match[str]]]:
    """(line number, key path, match) for every `key: value` line of a block-style YAML document.

    A list item is `[i]`, counted from 0 (`http[0].retries.attempts`). An item that has a `name`
    is also reachable by it (`subsets[canary].labels.version`), so a line can have two paths.
    """
    rows: list[tuple[int, tuple[str, ...], re.Match[str]]] = []
    stack: list[tuple[int, str]] = []  # (indent, segment); a list item's segment is "[i]"
    items: dict[tuple[tuple[str, ...], int], int] = {}  # (parent path, dash indent) -> items seen
    for number, line in enumerate(text.split("\n")):
        if not line.strip() or line.lstrip().startswith("#") or line.strip() == "---":
            continue
        m = _LINE.match(line)
        if not m:
            continue
        indent = len(m.group("indent"))
        if m.group("dash"):
            # A new item: close the previous item at this indent, keep the list's own key.
            while stack and (stack[-1][0] > indent or (stack[-1][0] == indent and stack[-1][1].startswith("["))):
                stack.pop()
            parent = tuple(seg for _, seg in stack)
            index = items.get((parent, indent), 0)
            items[(parent, indent)] = index + 1
            stack.append((indent, f"[{index}]"))
            indent += len(m.group("dash"))
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, m.group("key")))
        rows.append((number, tuple(seg for _, seg in stack), m))
    names = {segs[:-1]: m.group("value").strip().strip("\"'") for _, segs, m in rows
             if len(segs) > 1 and segs[-1] == "name" and segs[-2].startswith("[") and m.group("value").strip()}
    out = []
    for number, segs, m in rows:
        out.append((number, _join(segs), m))
        named = list(segs)
        for i, seg in enumerate(segs):
            if seg.startswith("[") and segs[:i + 1] in names:
                named[i] = f"[{names[segs[:i + 1]]}]"
        if named != list(segs):
            out.append((number, _join(named), m))
    return out


def _find(text: str, field: str) -> tuple[int, re.Match[str]]:
    hits = {n: m for n, path, m in _paths(text) if path == field or path.endswith("." + field)}
    if len(hits) != 1:
        raise KeyError(f"{field} is {'not in the file' if not hits else 'in the file more than once'}")
    return next(iter(hits.items()))


def field_problem(text: str, field: str) -> str | None:
    """Why a field cannot be read or set exactly once in this file, or None when it can."""
    try:
        _find(text, field)
    except KeyError as exc:
        return str(exc.args[0])
    return None


def read_field(text: str, field: str) -> str | None:
    """The value of a dotted field (a suffix of the key path, so `spec.` may be left out). None when absent."""
    try:
        _, m = _find(text, field)
    except KeyError:
        return None
    return m.group("value").strip().strip("\"'")


def _add_field(text: str, field: str, value: str) -> str:
    """Add a missing key under its nearest parent that is a mapping in the file. Never guesses a parent."""
    parts = field.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        try:
            number, m = _find(text, ".".join(parts[:cut]))
        except KeyError:
            continue
        if m.group("value").strip():
            raise KeyError(f"{'.'.join(parts[:cut])} holds a value, not a mapping")
        lines = text.split("\n")
        own =len(m.group("indent")) + len(m.group("dash") or "")
        below = next((ln for ln in lines[number + 1:] if ln.strip()), "")
        step = (len(below) - len(below.lstrip())) - own
        step = step if step > 0 else 2
        added = [f"{' ' * (own + step * (i + 1))}{key}:" for i, key in enumerate(parts[cut:-1])]
        added.append(f"{' ' * (own + step * (len(parts) - cut))}{parts[-1]}: {value}")
        return "\n".join(lines[:number + 1] + added + lines[number + 1:])
    raise KeyError(f"no parent of {field} is in the file")


def set_field(text: str, field: str, value: str, *, create: bool = False) -> str:
    """The same text with one value changed. Order, comments, quotes and every other line are kept.
    With `create`, a missing key is added under its nearest parent that is in the file."""
    try:
        number, m = _find(text, field)
    except KeyError:
        if create and read_field(text, field) is None:
            try:
                return _add_field(text, field, value)
            except KeyError:
                pass
        raise
    old = m.group("value").strip()
    quote = old[0] if old[:1] in ("'", '"') else ""
    lines = text.split("\n")
    gap = m.group("gap") or " "
    lines[number] = f"{m.group('indent')}{m.group('dash') or ''}{m.group('key')}:{gap}{quote}{value}{quote}{m.group('tail') or ''}"
    return "\n".join(lines)


# --------------------------------------------------------------------------- the saga of a fix through Git


def branch_for(idempotency_key: str) -> str:
    """The pull request's branch. The same key always names the same branch, so a retry opens nothing new."""
    return "cha-bagan/" + re.sub(r"[^A-Za-z0-9._-]+", "-", idempotency_key).strip("-")[:80]


def git_fix_saga(repo: GitRemote, edit: GitEdit, idempotency_key: str,
                 state: MutableMapping[str, str] | None = None) -> list[Step]:
    """Open the pull request, CI, merge, sync, each with its undo.

    - Before opening and again before merging, the file must still hold the bad values. When a
      human changed it in between, the fix is stale and is not merged.
    - `state` keeps the base revision and the merge commit. The caller stores it with the saga's
      history, so a resumed saga can still undo a merge done before a restart.
    """
    state = state if state is not None else {}
    branch = branch_for(idempotency_key)
    path = edit.path or ""

    def unchanged() -> bool:
        text = repo.read(path)
        for e in edit.expect:
            problem = field_problem(text, e.field)
            if problem:  # not a human change: the edit cannot address this field, so a human edits the file
                raise RuntimeError(f"cannot edit {path}: {problem}. A human edits the file")
        stale = [e for e in edit.expect if read_field(text, e.field) != e.to_value]
        if stale:
            e = stale[0]
            raise RuntimeError(f"{e.field} is {read_field(text, e.field)} in Git now, not {e.to_value}: "
                               "someone changed it since, so the fix is stale")
        return True

    def can_open() -> bool:
        if edit.mode == "refuse" or not edit.path:
            raise RuntimeError(edit.reason)
        return unchanged()

    def open_pr() -> None:
        state.setdefault("base", repo.head())
        text = repo.read(path)
        for s in edit.sets:
            text = set_field(text, s.field, s.to_value, create=True)
        message = f"{edit.reason}\n\nIdempotency-Key: {idempotency_key}"
        repo.open_pr(branch, path, text, message)

    def ci() -> None:
        failure = repo.ci(branch)
        if failure:
            raise RuntimeError(f"CI failed: {failure}")

    def merge() -> None:
        state["merge"] = repo.merge(branch)

    def unmerge() -> None:
        repo.revert(state["merge"], f"undo {state['merge']}: a later step of the fix failed\n\nIdempotency-Key: {idempotency_key}")

    def sync() -> None:
        repo.sync(state["merge"])

    def unsync() -> None:
        repo.sync(state["base"])

    return [
        Step("open_pr", can_open, open_pr, lambda: repo.close_pr(branch)),
        Step("ci", lambda: True, ci, lambda: None),
        Step("merge", unchanged, merge, unmerge),
        Step("sync", lambda: "merge" in state, sync, unsync),
    ]
