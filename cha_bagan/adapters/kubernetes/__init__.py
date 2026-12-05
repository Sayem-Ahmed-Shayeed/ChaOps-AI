"""A direct Kubernetes change behind the Remediation port. OFF by default (remediation_adapter: kubernetes). Owner: Tomal.

Four steps, each through kubectl: read the current values (`get -o json`), check the change
(`patch --dry-run=server`), apply it (`patch` with --field-manager=chaops-sardar), then read it back.
The values before the change are kept, so the change can be undone with `undo_patch`.

Only kinds and namespaces on the allowlist in config/kubernetes.yaml are touched, and only through
the kubeconfig context named there. kubectl runs with a list of arguments, never a shell, and every
call has a timeout. Anything that goes wrong becomes a recorded refusal or failure, never a crash.
The gates (approval, recency, run-once, idempotency) run in cha_bagan/app/commands.py before this.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from cha_bagan.adapters.config_files import read_yaml
from cha_bagan.core.config import ConfigError
from cha_bagan.paths import CONFIG_DIR

_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
_FIELD = re.compile(r"^[A-Za-z][A-Za-z0-9]*(\.[A-Za-z][A-Za-z0-9]*)*$")  # camelCase paths, no list indexes
FIELD_MANAGER = "chaops-sardar"

Runner = Callable[[Sequence[str], float], str]  # (kubectl arguments, timeout in seconds) -> stdout; raises KubectlError


class KubectlError(RuntimeError):
    """kubectl failed, timed out or could not start. The message is short and safe to show."""


@dataclass(frozen=True)
class Allowed:
    kind: str
    resource: str  # the kubectl resource, e.g. destinationrules.networking.istio.io


@dataclass(frozen=True)
class KubeConfig:
    context: str = ""  # the kubeconfig context to use. Empty refuses every change
    namespace: str = ""  # the one namespace the adapter changes objects in
    allowed: tuple[Allowed, ...] = ()
    namespaces: tuple[str, ...] = ()  # allowlist of namespaces
    timeout_seconds: float = 15.0
    kubectl: str = "kubectl"  # the kubectl program: a name on PATH, or a path (relative to the repo root)
    kubeconfig: str = ""  # a kubeconfig file (relative to the repo root). Empty: kubectl's own default


@dataclass
class DirectChange:
    ok: bool
    stage: str  # refused | get | dry_run | patch | read_back | done
    reason: str
    kind: str
    name: str
    namespace: str
    field_manager: str = FIELD_MANAGER
    idempotency_key: str = ""
    before: dict[str, str | None] = field(default_factory=dict)  # undo data: the values before the change
    after: dict[str, str | None] = field(default_factory=dict)  # what read-back saw
    patch: dict[str, Any] = field(default_factory=dict)
    undo_patch: dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "stage": self.stage, "reason": self.reason, "kind": self.kind, "name": self.name,
            "namespace": self.namespace, "field_manager": self.field_manager, "before": self.before,
            "after": self.after, "patch": self.patch, "undo_patch": self.undo_patch,
            "idempotency_key": self.idempotency_key,
        }


def from_dict(data: dict[str, Any]) -> KubeConfig:
    context = str(data.get("context") or "").strip()
    if context and not _NAME.fullmatch(context):
        raise ConfigError("kubernetes.context: use the plain name of a context in your kubeconfig")
    namespace = str(data.get("namespace") or "").strip()
    namespaces = tuple(str(n) for n in data.get("allowed_namespaces") or [])
    for name in (namespace, *namespaces):
        if name and not _NAME.fullmatch(name):
            raise ConfigError(f"kubernetes: {name!r} is not a plain namespace name")
    allowed = []
    for entry in data.get("allowed_kinds") or []:
        if not isinstance(entry, dict) or not {"kind", "resource"} <= entry.keys():
            raise ConfigError("kubernetes.allowed_kinds: each entry needs kind and resource")
        allowed.append(Allowed(str(entry["kind"]), str(entry["resource"])))
    try:
        timeout = float(data.get("timeout_seconds", 15))
    except (TypeError, ValueError) as exc:
        raise ConfigError("kubernetes.timeout_seconds: must be a number") from exc
    if not 0 < timeout <= 120:
        raise ConfigError("kubernetes.timeout_seconds: must be more than 0 and at most 120")
    kubectl = str(data.get("kubectl") or "kubectl").strip()
    kubeconfig = str(data.get("kubeconfig") or "").strip()
    return KubeConfig(context, namespace, tuple(allowed), namespaces, timeout, kubectl=kubectl, kubeconfig=kubeconfig)


def _local(path: str) -> str:
    """A configured path, relative to the repo root unless it is absolute. A plain program name stays as it is."""
    if not path or os.sep not in path:
        return path
    return path if os.path.isabs(path) else str(CONFIG_DIR.parent / path)


def load(path=None) -> KubeConfig:
    return from_dict(read_yaml(path or CONFIG_DIR / "kubernetes.yaml"))


def make_runner(config: KubeConfig) -> Runner:
    """The real kubectl, pinned to the configured context. Tests replace this function with a fake."""
    if not config.context:
        raise KubectlError("no kubeconfig context is named in config/kubernetes.yaml")

    def run(args: Sequence[str], timeout: float) -> str:
        where = [f"--kubeconfig={_local(config.kubeconfig)}"] if config.kubeconfig else []
        argv = [_local(config.kubectl) or "kubectl", *where, f"--context={config.context}",
                f"--request-timeout={int(timeout)}s", *args]
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": os.environ.get("HOME", "")}
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            raise KubectlError(f"kubectl {args[0]} did not finish within {timeout:g} s") from None
        except OSError:
            raise KubectlError("kubectl is not installed or cannot start") from None
        if done.returncode:
            raise KubectlError(f"kubectl {args[0]} failed: {' '.join((done.stderr or done.stdout).split())[:200]}")
        return done.stdout

    return run


# ------------------------------------------------------------------- the change


def _typed(value: str) -> Any:
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if value in ("true", "false"):
        return value == "true"
    return value


def _nest(sets: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    spec: dict[str, Any] = {}
    for name, value in sets:
        node = spec
        *parents, last = name.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = value
    return {"spec": spec}


def _read(obj: dict[str, Any], name: str) -> str | None:
    node: Any = obj.get("spec", {})
    for part in name.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return None if node is None else str(node)


def change_fields(
    config: KubeConfig, runner: Runner, kind: str, name: str, namespace: str,
    sets: Sequence[tuple[str, str]], idempotency_key: str = "",
) -> DirectChange:
    """Set these spec fields on one object, check it, apply it and read it back. Never raises."""
    result = DirectChange(ok=False, stage="refused", reason="", kind=kind, name=name, namespace=namespace,
                          idempotency_key=idempotency_key)
    resource = next((a.resource for a in config.allowed if a.kind == kind), None)
    if not config.context:
        result.reason = "no kubeconfig context is named in config/kubernetes.yaml, so nothing is changed"
    elif resource is None:
        result.reason = f"{kind} is not an allowed kind (config/kubernetes.yaml)"
    elif namespace not in config.namespaces:
        result.reason = f"namespace {namespace!r} is not on the allowlist (config/kubernetes.yaml)"
    elif not _NAME.fullmatch(name) or not sets:
        result.reason = "the object name or the fields to set are missing or not plain"
    elif any(not _FIELD.fullmatch(f.removeprefix("spec.")) for f, _ in sets) or any(
            not _NAME.fullmatch(v) for _, v in sets):
        result.reason = "a field or value is not one this adapter can set"
    if result.reason:
        return result

    fields = [(f.removeprefix("spec."), v) for f, v in sets]
    target = ["-n", namespace]
    try:
        result.stage = "get"
        before = json.loads(runner(["get", resource, name, *target, "-o", "json"], config.timeout_seconds))
        result.before = {f: _read(before, f) for f, _ in fields}
        result.patch = _nest([(f, _typed(v)) for f, v in fields])
        result.undo_patch = _nest([(f, None if result.before[f] is None else _typed(result.before[f] or ""))
                                   for f, _ in fields])
        body = json.dumps(result.patch, separators=(",", ":"))
        patch = ["patch", resource, name, *target, "--type=merge", "-p", body, f"--field-manager={FIELD_MANAGER}"]

        result.stage = "dry_run"
        runner([*patch, "--dry-run=server"], config.timeout_seconds)

        result.stage = "patch"
        runner(patch, config.timeout_seconds)

        result.stage = "read_back"
        after = json.loads(runner(["get", resource, name, *target, "-o", "json"], config.timeout_seconds))
        result.after = {f: _read(after, f) for f, _ in fields}
        wrong = [f for f, v in fields if result.after[f] != v]
        if wrong:
            result.reason = (f"read back does not match for {', '.join(wrong)}: the change was sent, "
                             "but the object does not hold the new values. The before-values are kept for undo")
            return result
    except (KubectlError, json.JSONDecodeError, OSError, TypeError, AttributeError) as exc:
        result.reason = f"stopped at {result.stage.replace('_', ' ')}: {exc}"
        return result
    result.ok, result.stage = True, "done"
    result.reason = f"{kind}/{name} in {namespace} holds the new values (read back)"
    return result
