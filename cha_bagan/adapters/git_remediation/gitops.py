"""Where a Git fix lands in the company's own config repository (GitOps, recommended path). Owner: Tomal.

config/gitops.yaml names the repository, its base branch and how each object maps to a file. An empty
`remote` means the setting is off: the fix keeps today's local repository and file layout exactly.

When it is on, the fix still opens a pull request and a person merges it. The company's GitOps
controller (Argo CD or Flux) applies the merge to the cluster later, so the incident waits for the
merge and the sync. Nothing here changes the cluster.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from cha_bagan.adapters.config_files import read_yaml
from cha_bagan.core.config import ConfigError
from cha_bagan.paths import CONFIG_DIR

_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
REMOTE_ENV = "CHA_BAGAN_GITOPS_REMOTE"  # set in the environment, it replaces `remote` (a private repo stays out of Git)
_PATTERN_KEYS = {"namespace", "kind", "kind_lower", "name"}


@dataclass(frozen=True)
class Override:
    kind: str
    namespace: str
    name: str
    path: str


@dataclass(frozen=True)
class GitOpsTarget:
    remote: str = ""  # owner/repo or a local path. Empty: off
    base_branch: str = "main"
    pattern: str = "{namespace}/{kind_lower}/{name}.yaml"
    default_namespace: str = "default"
    controller: str = "the GitOps controller"  # "Argo CD" or "Flux", for the incident's history
    overrides: tuple[Override, ...] = field(default_factory=tuple)

    @property
    def enabled(self) -> bool:
        return bool(self.remote)

    def path_for(self, kind: str, name: str, namespace: str | None = None) -> str:
        """The file in the company repository that declares this object. Raises ConfigError when it cannot."""
        ns = namespace or self.default_namespace
        if not (_NAME.fullmatch(kind) and _NAME.fullmatch(name) and _NAME.fullmatch(ns)):
            raise ConfigError(f"gitops: {kind}/{name} in {ns} is not a plain object name")
        for item in self.overrides:
            if (item.kind.lower(), item.namespace, item.name) == (kind.lower(), ns, name):
                return item.path
        path = self.pattern.format(namespace=ns, kind=kind, kind_lower=kind.lower(), name=name)
        _checked_path(path)
        return path


def _checked_path(path: str) -> str:
    relative = PurePosixPath(path)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts or ".git" in relative.parts:
        raise ConfigError(f"gitops: {path!r} is not a file inside the repository")
    return path


def from_dict(data: dict[str, Any]) -> GitOpsTarget:
    """Parse config/gitops.yaml. Every mistake is a ConfigError with a plain message."""
    remote = str(data.get("remote") or "").strip()
    if remote and not re.fullmatch(r"[A-Za-z0-9._/:@~-]+", remote):
        raise ConfigError("gitops.remote: use owner/repo or a local path with plain characters")
    pattern = str(data.get("pattern") or "{namespace}/{kind_lower}/{name}.yaml")
    try:
        _checked_path(pattern.format(namespace="ns", kind="Kind", kind_lower="kind", name="name"))
    except (KeyError, IndexError, ValueError) as exc:
        raise ConfigError(f"gitops.pattern: only {', '.join(sorted(_PATTERN_KEYS))} may be used ({exc})") from exc
    default_namespace = str(data.get("default_namespace") or "default")
    overrides = []
    for entry in data.get("overrides") or []:
        if not isinstance(entry, dict) or not {"kind", "name", "path"} <= entry.keys():
            raise ConfigError("gitops.overrides: each entry needs kind, name and path")
        kind, name = str(entry["kind"]), str(entry["name"])
        ns = str(entry.get("namespace") or default_namespace)
        if not (_NAME.fullmatch(kind) and _NAME.fullmatch(name) and _NAME.fullmatch(ns)):
            raise ConfigError(f"gitops.overrides: {kind}/{name} is not a plain object name")
        overrides.append(Override(kind, ns, name, _checked_path(str(entry["path"]))))
    controller = str(data.get("controller") or "the GitOps controller")
    return GitOpsTarget(
        remote=remote, base_branch=str(data.get("base_branch") or "main"), pattern=pattern,
        default_namespace=default_namespace, controller=controller, overrides=tuple(overrides),
    )


def load(path=None) -> GitOpsTarget:
    """config/gitops.yaml, with `remote` from CHA_BAGAN_GITOPS_REMOTE when that is set. Empty remote: off."""
    data = read_yaml(path or CONFIG_DIR / "gitops.yaml")
    remote = os.environ.get(REMOTE_ENV, "").strip()
    return from_dict({**data, "remote": remote} if remote else data)


def moves(target: GitOpsTarget, revisions: Iterable[Any]) -> dict[str, str]:
    """{today's path: the path in the company repository} for every recorded revision's object.

    Only revisions carry the object's kind and name, so only they are moved. Off gives no moves.
    """
    if not target.enabled:
        return {}
    found: dict[str, str] = {}
    for revision in revisions:
        found.setdefault(revision.path, target.path_for(revision.object_kind, revision.object_name))
    return found
