"""The direct Kubernetes adapter against a real API server: the local one from ops/k8s-local.

Skipped unless that server is running (make k8s-get, make k8s-start, make k8s-setup). Each test puts
ledger-service back to its broken values first, and again at the end.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from cha_bagan.adapters import kubernetes as kube
from cha_bagan.paths import CONFIG_DIR

ROOT = CONFIG_DIR.parent
KUBECTL, KUBECONFIG = ROOT / ".stack/k8s/bin/kubectl", ROOT / ".stack/k8s/kubeconfig"
OBJECT = ROOT / "ops/k8s-local/ledger-service.yaml"
TCP, HTTP = "trafficPolicy.connectionPool.tcp.maxConnections", "trafficPolicy.connectionPool.http.http1MaxPendingRequests"


def _admin(*args: str) -> str:
    argv = [str(KUBECTL), f"--kubeconfig={KUBECONFIG}", "--context=chaops-local-admin", "--request-timeout=5s", *args]
    return subprocess.run(argv, capture_output=True, text=True, timeout=10, check=True).stdout


def _server_up() -> bool:
    if not (KUBECTL.exists() and KUBECONFIG.exists()):
        return False
    try:
        _admin("get", "destinationrule", "ledger-service", "-n", "payments", "-o", "name")
    except (subprocess.SubprocessError, OSError):
        return False
    return True


pytestmark = pytest.mark.skipif(not _server_up(), reason="the local Kubernetes API server is not running (make k8s-start)")


@pytest.fixture
def config() -> kube.KubeConfig:
    _admin("apply", "-f", str(OBJECT))
    _admin("patch", "destinationrule", "ledger-service", "-n", "payments", "--type=merge",
           "-p", '{"spec":{"trafficPolicy":{"connectionPool":{"tcp":{"maxConnections":20},"http":{"http1MaxPendingRequests":10}}}}}')
    yield kube.load()
    _admin("apply", "-f", str(OBJECT))
    _admin("patch", "destinationrule", "ledger-service", "-n", "payments", "--type=merge",
           "-p", '{"spec":{"trafficPolicy":{"connectionPool":{"tcp":{"maxConnections":20},"http":{"http1MaxPendingRequests":10}}}}}')


def _spec() -> dict:
    return json.loads(_admin("get", "destinationrule", "ledger-service", "-n", "payments", "-o", "json", "--show-managed-fields"))


def test_the_shipped_config_points_at_the_local_server_with_its_own_kubeconfig(config):
    assert config.context == "chaops-local" and Path(kube._local(config.kubeconfig)) == KUBECONFIG


def test_a_real_change_is_dry_run_patched_read_back_and_owned_by_sardar(config):
    result = kube.change_fields(config, kube.make_runner(config), "DestinationRule", "ledger-service", "payments",
                                [(TCP, "200"), (HTTP, "1024")], idempotency_key="PLAN-1:ACT-1")
    assert result.ok and result.stage == "done", result.reason
    assert result.before == {TCP: "20", HTTP: "10"} and result.after == {TCP: "200", HTTP: "1024"}
    obj = _spec()
    assert obj["spec"]["trafficPolicy"]["connectionPool"] == {"tcp": {"maxConnections": 200}, "http": {"http1MaxPendingRequests": 1024}}
    assert kube.FIELD_MANAGER in {m["manager"] for m in obj["metadata"]["managedFields"]}


def test_the_undo_patch_puts_the_old_values_back_on_the_server(config):
    runner = kube.make_runner(config)
    done = kube.change_fields(config, runner, "DestinationRule", "ledger-service", "payments", [(TCP, "200")])
    runner(["patch", "destinationrules.networking.istio.io", "ledger-service", "-n", "payments", "--type=merge",
            "-p", json.dumps(done.undo_patch), f"--field-manager={kube.FIELD_MANAGER}"], 15)
    assert _spec()["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 20


def test_kubernetes_itself_refuses_what_sardars_role_does_not_allow(config):
    wider = kube.KubeConfig(context=config.context, namespace="default", allowed=config.allowed,
                            namespaces=("payments", "default"), kubectl=config.kubectl, kubeconfig=config.kubeconfig)
    result = kube.change_fields(wider, kube.make_runner(wider), "DestinationRule", "ledger-service", "default", [(TCP, "200")])
    assert not result.ok and result.stage == "get" and "Forbidden" in result.reason
    assert _spec()["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 20


def test_a_dry_run_the_server_refuses_stops_before_the_patch_and_nothing_changes(config):
    runner = kube.make_runner(config)

    def object_gone(args, timeout):  # the object disappears between the read and the dry run: the server says NotFound
        if args[0] == "patch":
            args = [*args[:2], "no-such-object", *args[3:]]
        return runner(args, timeout)

    result = kube.change_fields(config, object_gone, "DestinationRule", "ledger-service", "payments", [(TCP, "200")])
    assert not result.ok and result.stage == "dry_run"
    assert _spec()["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 20


def test_the_whole_app_path_changes_the_object_on_the_real_server(config, tmp_path):
    """Settings, a run, the approval, the queued action and the worker, then kubectl against the server."""
    from fastapi.testclient import TestClient

    from cha_bagan.adapters.store.sqlite import Store
    from cha_bagan.api.main import create_app
    from cha_bagan.worker.jobs import process_next_action, process_next_job

    sre, engineer = {"X-Actor": "sumaiya", "X-Role": "sre"}, {"X-Actor": "rafi", "X-Role": "platform_engineer"}
    client, db = TestClient(create_app(db_path=tmp_path / "platform.db")), tmp_path / "platform.db"
    settings = {"reasoning_adapter": "rules", "remediation_adapter": "kubernetes"}
    assert client.put("/api/settings", json=settings, headers=engineer).status_code == 200
    run = client.post("/api/runs", json={"scenario": "G"}, headers=sre).json()["run_id"]
    process_next_job(Store(db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    incident = client.get(f"/api/incidents/{incident_id}").json()
    action = next(a for a in incident["plan"]["actions"] if a["action"] == "open_revert_pr")
    approval = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "decision": "approve",
                "action_hash": action["action_hash"], "rationale": "checked with the author"}
    assert client.post(f"/api/incidents/{incident_id}/approvals", json=approval, headers=sre).status_code == 200
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    assert client.post(f"/api/incidents/{incident_id}/actions", json=body, headers=sre).status_code == 202
    assert process_next_action(Store(db)) is True

    assert _spec()["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 200
    executed = [e for e in client.get(f"/api/history/{incident_id}").json() if e["event_type"] == "action_executed"]
    assert executed and executed[-1]["data"]["kubernetes"]["ok"] is True
    assert executed[-1]["data"]["kubernetes"]["before"][TCP] == "20"
