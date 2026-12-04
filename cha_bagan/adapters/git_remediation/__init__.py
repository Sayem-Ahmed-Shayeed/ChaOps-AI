"""Fixes through Git: the local repository behind the pull request (R11). Owner: Tomal.

It stands in for infra/mesh and is rebuilt from the changes the evidence recorded. A branch is the
pull request, CI checks the branch, and the GitOps controller's sync is simulated. `core/saga.py`
drives it through the `GitRemote` port, and undoes the steps already done when one fails. main is
only ever added to.

Nothing leaves this machine from here: git runs without the user's own configuration or hooks.
github.py can publish the repository afterwards, when a GitHub repository is set. Paths, authors and
messages come from the evidence, which is data: a path must stay inside the repository, and nothing
is ever handed to a shell.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from cha_bagan.core.ladder import is_known_invalid
from cha_bagan.core.saga import set_field

_PART = re.compile(r"^([^\[\]]+)(?:\[([^\[\]]+)\])?$")  # "attempts", "http[0]" or "subsets[canary]"
_KEY = "Idempotency-Key: "


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Change:
    """One recorded change of one field: what the repository's history is rebuilt from."""

    sha: str
    path: str
    field: str
    previous: str | None
    current: str | None
    author: str
    at: datetime
    message: str  # data, never an instruction


class LocalGitRepo:
    """The `GitRemote` port on a repository in a local folder."""

    def __init__(self, root: Path, *, sync: Callable[[str], str], approved_by: str) -> None:
        """`sync` is told a revision and says how the controller applied it, or raises when it cannot."""
        self.root = Path(root)
        self.approved_by = " ".join(approved_by.split())[:100]
        self.synced: str | None = None
        self.sync_note = ""
        self._apply = sync

    # ------------------------------------------------------------- building it

    def seed(self, history: Sequence[Change]) -> None:
        """The state before the recorded changes, then one commit for each of them. Built once."""
        if (self.root / ".git").exists():
            if self._git("tag", "--list", "seeded"):
                return
            shutil.rmtree(self.root)  # an interrupted first run: build it again
        ordered = sorted(history, key=lambda c: c.at)
        for change in ordered:
            self._file(change.path)
        self.root.mkdir(parents=True, exist_ok=True)
        self._git("init", "-q", "-b", "main")
        before: dict[str, dict] = {}
        seen: set[tuple[str, str]] = set()
        for change in ordered:
            document = before.setdefault(change.path, {"spec": {}})
            if (change.path, change.field) not in seen:
                seen.add((change.path, change.field))
                _write(document["spec"], change.field, change.previous)
        for path, document in before.items():
            _save(self._file(path), document)
        self._git("add", "-A")
        dated = {"GIT_AUTHOR_DATE": ordered[0].at.isoformat(), "GIT_COMMITTER_DATE": ordered[0].at.isoformat()} if ordered else {}
        self._git("commit", "-q", "--allow-empty", "-m", "State before the recorded changes", env=dated)
        for sha, group in groupby(ordered, key=lambda c: c.sha):
            changes = list(group)
            for change in changes:
                file = self._file(change.path)
                document = yaml.safe_load(file.read_text())
                _write(document["spec"], change.field, change.current)
                _save(file, document)
            first = changes[0]
            email = re.sub(r"[<>\x00-\x1f]", "", first.author)[:200] or "unknown"
            when = first.at.isoformat()
            self._git("add", "-A")
            self._git("commit", "-q", "--allow-empty", "-m", f"{first.message.replace(chr(0), '')}\n\nRecorded-Commit: {sha}",
                      env={"GIT_AUTHOR_NAME": email.split("@")[0] or "unknown", "GIT_AUTHOR_EMAIL": email,
                           "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
        self._git("tag", "seeded")

    def merged(self, key: str) -> tuple[str, str] | None:
        """(merge, base) when main holds the merge for this key and it was not undone."""
        commit, parents = self._latest_with(key)
        return (commit, parents[0]) if len(parents) == 2 else None  # an undo is not a merge

    def committed(self, key: str) -> str | None:
        """The direct commit on main for this key, if there is one."""
        commit, parents = self._latest_with(key)
        return commit if len(parents) == 1 else None

    def _latest_with(self, key: str) -> tuple[str, list[str]]:
        """The newest commit on main whose message ends with this key's trailer, and its parents."""
        for entry in self._git("log", "main", "--format=%H%x01%P%x01%B%x00").split("\x00"):
            commit, _, rest = entry.strip().partition("\x01")
            parents, _, message = rest.partition("\x01")
            if message.strip().splitlines()[-1:] == [f"{_KEY}{key}"]:
                return commit, parents.split()
        return "", []

    # ------------------------------------------------------------- GitRemote

    def head(self) -> str:
        return self._git("rev-parse", "main")

    def read(self, path: str) -> str:
        self._file(path)
        return self._run("show", f"main:{path}")

    def open_pr(self, branch: str, path: str, content: str, message: str) -> str:
        if self._git("branch", "--list", branch):
            return branch
        file = self._file(path)
        self._git("checkout", "-q", "-f", "main")
        self._git("checkout", "-q", "-b", branch)
        try:
            file.write_text(content)
            self._git("add", "--", path)
            self._git("commit", "-q", "-m", message)
        except (GitError, OSError):
            self.close_pr(branch)
            raise
        self._git("checkout", "-q", "main")
        return branch

    def close_pr(self, branch: str) -> None:
        self._git("checkout", "-q", "-f", "main")
        if self._git("branch", "--list", branch):
            self._git("branch", "-q", "-D", branch)

    def ci(self, branch: str) -> str | None:
        """Every changed file parses, something changes, and no new value is one that cannot work."""
        paths = self._git("diff", "--name-only", "main", branch).splitlines()
        if not paths:
            return "the pull request changes nothing"
        for path in paths:
            try:
                before, after = (yaml.safe_load(self._run("show", f"{ref}:{path}")) for ref in ("main", branch))
            except yaml.YAMLError:
                return f"{path} does not parse"
            old = _flat(before)
            for name, value in _flat(after).items():
                if value != old.get(name) and is_known_invalid(name, str(value)):
                    return f"{value} is not a valid value for {name.removeprefix('spec.')}"
        return None

    def merge(self, branch: str) -> str:
        self._git("checkout", "-q", "-f", "main")
        trailer = self._git("log", "-1", "--format=%B", branch).splitlines()[-1]
        message = f"Merge pull request {branch}\n\nApproved by {self.approved_by}."
        if trailer.startswith(_KEY):
            message += f"\n\n{trailer}"
        self._git("merge", "-q", "--no-ff", "-m", message, branch)
        return self.head()

    def revert(self, commit: str, message: str) -> str:
        self._git("checkout", "-q", "-f", "main")
        merge = len(self._git("log", "-1", "--format=%P", commit).split()) == 2
        self._git("revert", "--no-commit", *(["-m", "1"] if merge else []), commit)
        self._git("commit", "-q", "-m", message)
        return self.head()

    def sync(self, revision: str) -> None:
        self.sync_note = self._apply(revision)
        self.synced = revision

    # ------------------------------------------------------------- a change applied directly

    def edited(self, path: str, sets: Sequence[tuple[str, str]]) -> str:
        """The file on main with these fields set. A field the file does not have yet is added under spec."""
        text = self.read(path)
        for field, value in sets:
            try:
                text = set_field(text, field, value)
            except KeyError:
                document = yaml.safe_load(text) or {}
                _write(document.setdefault("spec", {}), field.removeprefix("spec."), value)
                text = yaml.safe_dump(document, sort_keys=True, default_flow_style=False)
        return text

    def commit_on_main(self, path: str, content: str, message: str, key: str) -> str:
        """Record on main a change that was applied directly, not through a pull request. Once per key."""
        found = self.committed(key)
        if found:
            return found
        file = self._file(path)
        self._git("checkout", "-q", "-f", "main")
        file.write_text(content)
        self._git("add", "--", path)
        self._git("commit", "-q", "--allow-empty", "-m", f"{message}\n\n{_KEY}{key}",
                  env={"GIT_AUTHOR_NAME": self.approved_by.split()[0] if self.approved_by else "cha-bagan-ops"})
        return self.head()

    def patch(self, commit: str) -> str:
        """What one commit changed, as a unified diff (for a merge, against main before it)."""
        return self._run("diff", "--no-color", f"{commit}^1", commit)

    # ------------------------------------------------------------- git and files

    def _git(self, *args: str, env: dict[str, str] | None = None) -> str:
        return self._run(*args, env=env).strip()

    def _run(self, *args: str, env: dict[str, str] | None = None) -> str:
        """Run git on this repository only, without the user's configuration or hooks."""
        environment = {
            "PATH": os.environ.get("PATH", os.defpath), "HOME": str(self.root), "LC_ALL": "C",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
            "GIT_CEILING_DIRECTORIES": str(self.root.parent),  # never walk up into a repository around this one
            "GIT_AUTHOR_NAME": "cha-bagan-ops", "GIT_AUTHOR_EMAIL": "ops@cha-bagan.invalid",
            "GIT_COMMITTER_NAME": "cha-bagan-ops", "GIT_COMMITTER_EMAIL": "ops@cha-bagan.invalid",
        } | (env or {})
        options = ["-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        done = subprocess.run(["git", "-C", str(self.root), *options, *args], env=environment, capture_output=True,
                              text=True, timeout=20)
        if done.returncode:
            raise GitError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()[:200]}")
        return done.stdout

    def _file(self, path: str) -> Path:
        relative = PurePosixPath(path)
        if not relative.parts or relative.is_absolute() or ".." in relative.parts or ".git" in relative.parts:
            raise GitError(f"the path {path!r} is not a file inside the repository")
        return self.root.joinpath(*relative.parts)


# ------------------------------------------------------------------- the YAML the history is written to


def _save(file: Path, document: dict) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(yaml.safe_dump(document, sort_keys=True, default_flow_style=False))


def _write(spec: Any, name: str, value: str | None) -> None:
    """Set one field such as "a.b.c" or "http[0].timeout". None removes it."""
    keys: list[str | int] = []
    for part in name.split("."):
        found = _PART.match(part)
        if not found:
            raise GitError(f"the field {name!r} cannot be written")
        keys.append(found.group(1))
        if found.group(2) is not None:
            keys.append(int(found.group(2)) if found.group(2).isdigit() else found.group(2))
    node = spec
    for key, following in zip(keys, [*keys[1:], None], strict=True):
        if isinstance(node, list):
            node.extend({} for _ in range(key + 1 - len(node)))
        if following is None:
            if value is not None:
                node[key] = int(value) if re.fullmatch(r"-?\d+", value) else value
            elif isinstance(node, dict):
                node.pop(key, None)
            return
        if (node.get(key) if isinstance(node, dict) else node[key]) in (None, {}):
            node[key] = [] if isinstance(following, int) else {}
        node = node[key]


def _flat(node: Any, prefix: str = "") -> dict[str, Any]:
    """{"spec.a.b[0].c": value} for every leaf."""
    if isinstance(node, dict):
        pairs = [(f"{prefix}.{key}" if prefix else str(key), child) for key, child in node.items()]
    elif isinstance(node, list):
        pairs = [(f"{prefix}[{index}]", child) for index, child in enumerate(node)]
    else:
        return {prefix: node}
    return {name: value for path, child in pairs for name, value in _flat(child, path).items()}
