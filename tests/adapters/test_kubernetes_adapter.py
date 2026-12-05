"""The direct Kubernetes adapter with a fake kubectl runner. No cluster and no real kubectl are ever called."""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

from cha_bagan.adapters import kubernetes as kube
from cha_bagan.adapters.kubernetes import Allowed, KubeConfig, KubectlError
from cha_bagan.core.config import ConfigError

RESOURCE = "destinationrules.networking.istio.io"
NS = "payments"
CONFIG = KubeConfig(
    context="sardar-test", namespace=NS, allowed=(Allowed("DestinationRule", RESOURCE),), namespaces=(NS,),
)
SETS = [("spec.trafficPolicy.connectionPool.tcp.maxConnections", "200")]
FIELD = "trafficPolicy.connectionPool.tcp.maxConnections"


class FakeCluster:
    """Stands in for kubectl: keeps one object in memory and records every call."""

    def __init__(self, spec: dict[str, Any], *, fail_on: str | None = None, ignore_patch: bool = False,
                 timeout: bool = False) -> None:
        self.spec = spec
        self.calls: list[list[str]] = []
        self.fail_on = fail_on  # "dry_run" or "patch"
        self.ignore_patch = ignore_patch
        self.timeout = timeout

    def __call__(self, args, timeout: float) -> str:
        self.calls.append(list(args))
        if self.timeout:
            raise KubectlError(f"kubectl {args[0]} did not finish within {timeout:g} s")
        if args[0] == "get":
            return json.dumps({"metadata": {"name": args[2]}, "spec": self.spec})
        assert args[0] == "patch"
        dry = "--dry-run=server" in args
        if self.fail_on == ("dry_run" if dry else "patch"):
            raise KubectlError("admission webhook denied the request")
        if not dry and not self.ignore_patch:
            _merge(self.spec, json.loads(args[args.index("-p") + 1]).get("spec", {}))
        return ""


def _merge(target: dict, patch: dict) -> None:
    for key, value in patch.items():
        if value is None:
            target.pop(key, None)
        elif isinstance(value, dict):
            _merge(target.setdefault(key, {}), value)
        else:
            target[key] = value


def _spec() -> dict[str, Any]:
    return {"trafficPolicy": {"connectionPool": {"tcp": {"maxConnections": 20}}}}


def _change(config=CONFIG, kind="DestinationRule", name="ledger-service", namespace=NS, sets=SETS, cluster=None):
    cluster = cluster or FakeCluster(_spec())
    return kube.change_fields(config, cluster, kind, name, namespace, sets, idempotency_key="PLAN-1:ACT-1"), cluster


def test_an_allowed_change_is_checked_applied_read_back_and_its_undo_recorded():
    result, cluster = _change()

    assert result.ok and result.stage == "done"
    assert result.before == {FIELD: "20"}
    assert result.after == {FIELD: "200"}
    assert result.undo_patch == {"spec": {"trafficPolicy": {"connectionPool": {"tcp": {"maxConnections": 20}}}}}
    assert cluster.spec["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 200
    verbs = [call[0] for call in cluster.calls]
    assert verbs == ["get", "patch", "patch", "get"]  # read, dry run, apply, read back
    dry_run, apply = cluster.calls[1], cluster.calls[2]
    assert "--dry-run=server" in dry_run and "--dry-run=server" not in apply
    assert "--field-manager=chaops-sardar" in apply and "--field-manager=chaops-sardar" in dry_run
    assert result.as_record()["idempotency_key"] == "PLAN-1:ACT-1"


def test_a_kind_that_is_not_allowed_is_refused_before_any_kubectl_call():
    result, cluster = _change(kind="Deployment")

    assert not result.ok and result.stage == "refused"
    assert "not an allowed kind" in result.reason
    assert cluster.calls == []


def test_a_namespace_off_the_allowlist_is_refused_before_any_kubectl_call():
    result, cluster = _change(namespace="kube-system")

    assert not result.ok and result.stage == "refused"
    assert "not on the allowlist" in result.reason
    assert cluster.calls == []


def test_no_named_context_means_every_change_is_refused():
    config = KubeConfig(context="", namespace=NS, allowed=CONFIG.allowed, namespaces=(NS,))
    result, cluster = _change(config=config)

    assert not result.ok and "no kubeconfig context is named" in result.reason
    assert cluster.calls == []


def test_a_failed_dry_run_stops_before_the_patch_is_applied():
    result, cluster = _change(cluster=FakeCluster(_spec(), fail_on="dry_run"))

    assert not result.ok and result.stage == "dry_run"
    assert "admission webhook denied" in result.reason
    assert cluster.spec == _spec()  # nothing applied
    assert [c[0] for c in cluster.calls] == ["get", "patch"]


def test_a_read_back_that_does_not_match_is_a_failure_and_the_undo_data_is_kept():
    result, _ = _change(cluster=FakeCluster(_spec(), ignore_patch=True))

    assert not result.ok and result.stage == "read_back"
    assert "read back does not match" in result.reason
    assert result.before == {FIELD: "20"}  # the undo data survives the mismatch
    assert result.undo_patch["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 20


def test_a_timeout_becomes_a_recorded_failure_and_never_a_crash():
    result, _ = _change(cluster=FakeCluster(_spec(), timeout=True))

    assert not result.ok and result.stage == "get"
    assert "did not finish within" in result.reason


def test_a_field_that_is_not_a_plain_path_is_refused_before_any_kubectl_call():
    result, cluster = _change(sets=[("spec.http[0].timeout", "5s")])

    assert not result.ok and result.stage == "refused"
    assert cluster.calls == []


def test_the_real_runner_is_not_built_without_a_context():
    with pytest.raises(KubectlError, match="no kubeconfig context"):
        kube.make_runner(KubeConfig(context=""))


def test_the_config_file_parses_and_refuses_bad_values():
    loaded = kube.load()  # the shipped file: the local API server from ops/k8s-local, through its own kubeconfig only
    assert loaded.context == "chaops-local" and loaded.kubeconfig == ".stack/k8s/kubeconfig"
    assert loaded.namespace == "payments" and loaded.namespaces == ("payments",) and {a.kind for a in loaded.allowed} == {
        "DestinationRule", "VirtualService"}
    with pytest.raises(ConfigError):
        kube.from_dict({"timeout_seconds": 500})
    with pytest.raises(ConfigError):
        kube.from_dict({"context": "bad context;rm"})
    with pytest.raises(ConfigError):
        kube.from_dict({"allowed_kinds": [{"kind": "DestinationRule"}]})


def test_kubectl_and_kubeconfig_come_from_the_config_relative_to_the_repo_root(monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        return subprocess.CompletedProcess(argv, 0, stdout="{}", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    config = kube.from_dict({"context": "c1", "kubectl": ".stack/k8s/bin/kubectl", "kubeconfig": ".stack/k8s/kubeconfig"})
    kube.make_runner(config)(["get", "x"], 5)
    root = kube.CONFIG_DIR.parent
    assert seen["argv"][:3] == [str(root / ".stack/k8s/bin/kubectl"), f"--kubeconfig={root / '.stack/k8s/kubeconfig'}", "--context=c1"]
    plain = kube.from_dict({"context": "c1"})
    kube.make_runner(plain)(["get", "x"], 5)
    assert seen["argv"][:2] == ["kubectl", "--context=c1"]
