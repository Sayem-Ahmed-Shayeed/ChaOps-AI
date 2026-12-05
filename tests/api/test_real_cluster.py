"""The real-cluster options: the direct Kubernetes adapter and the GitOps target. Fakes only, no kubectl, no remote.

The gates run before any kubectl call, the simulator stays the default, and a failed change is a recorded failure.
"""

from __future__ import annotations

import subprocess

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters import kubernetes as kube
from cha_bagan.adapters.git_remediation.gitops import GitOpsTarget, Override
from cha_bagan.adapters.kubernetes import Allowed, KubeConfig, KubectlError
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app import git_fix
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}
AGENT = {"X-Role": "auto_agent"}
TIMEOUT = "trafficPolicy.connectionPool.tcp.maxConnections"
PATH = "destinationrules/ledger-service.yaml"


class FakeKubectl:
    """Keeps one object in memory. Records every call. Never touches a cluster."""

    def __init__(self, *, fail_dry_run: bool = False) -> None:
        self.spec: dict = {}
        self.calls: list[list[str]] = []
        self.fail_dry_run = fail_dry_run

    def __call__(self, args, timeout):
        import json

        self.calls.append(list(args))
        if args[0] == "get":
            return json.dumps({"spec": self.spec})
        dry = "--dry-run=server" in args
        if dry and self.fail_dry_run:
            raise KubectlError("admission webhook denied the request")
        if not dry:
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


KUBE = KubeConfig(context="sardar-test", namespace="payments", namespaces=("payments",),
                  allowed=(Allowed("DestinationRule", "destinationrules.networking.istio.io"),
                           Allowed("VirtualService", "virtualservices.networking.istio.io")))


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    assert client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER).status_code == 200
    client.db, client.gitops = tmp_path / "platform.db", tmp_path / "gitops"
    return client


@pytest.fixture
def cluster(monkeypatch):
    fake = FakeKubectl()
    monkeypatch.setattr(kube, "load", lambda path=None: KUBE)
    monkeypatch.setattr(kube, "make_runner", lambda config: fake)
    return fake


def _set_adapter(client, adapter: str) -> None:
    assert client.put("/api/settings", json={"remediation_adapter": adapter}, headers=ENGINEER).status_code == 200


def _load(client, scenario) -> dict:
    run = client.post("/api/runs", json={"scenario": scenario}, headers=SRE).json()["run_id"]
    process_next_job(Store(client.db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def _revert(incident, name: str = "open_revert_pr") -> dict:
    return next(a for a in incident["plan"]["actions"] if a["action"] == name)


def _run(client, incident, headers=SRE, name: str = "open_revert_pr"):
    action = _revert(incident, name)
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    return client.post(f"/api/incidents/{incident['id']}/actions", json=body, headers=headers)


def _approve(client, incident) -> None:
    action = _revert(incident)
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "decision": "approve",
            "action_hash": action["action_hash"], "rationale": "checked with the author"}
    assert client.post(f"/api/incidents/{incident['id']}/approvals", json=body, headers=SRE).status_code == 200


def _notes(client, incident) -> list[str]:
    return [event["note"] for event in client.get(f"/api/history/{incident['id']}").json()]


def test_an_approved_change_goes_through_a_dry_run_then_is_applied_and_read_back(client, cluster):
    _set_adapter(client, "kubernetes")
    incident = _load(client, "G")
    _approve(client, incident)

    assert _run(client, incident).status_code == 202
    assert process_next_action(Store(client.db)) is True

    verbs = [call[0] for call in cluster.calls]
    assert verbs == ["get", "patch", "patch", "get"]
    assert "--dry-run=server" in cluster.calls[1] and "--dry-run=server" not in cluster.calls[2]
    assert "--field-manager=chaops-sardar" in cluster.calls[2]
    assert cluster.spec["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 200
    assert any("applied through kubectl and read back on DestinationRule/ledger-service" in n for n in _notes(client, incident))


def test_a_failed_dry_run_is_a_recorded_failure_and_nothing_is_applied(client, monkeypatch):
    fake = FakeKubectl(fail_dry_run=True)
    monkeypatch.setattr(kube, "load", lambda path=None: KUBE)
    monkeypatch.setattr(kube, "make_runner", lambda config: fake)
    _set_adapter(client, "kubernetes")
    incident = _load(client, "G")
    _approve(client, incident)

    _run(client, incident)
    assert process_next_action(Store(client.db)) is True

    after = client.get(f"/api/incidents/{incident['id']}").json()
    assert after["status"] == "ESCALATED" and after["verification"] is None
    assert fake.spec == {}  # the real change was never sent
    assert not any(call[0] == "patch" and "--dry-run=server" not in call for call in fake.calls)
    assert any("admission webhook denied" in n for n in _notes(client, incident))


def test_an_unapproved_action_is_refused_before_any_kubectl_call(client, cluster):
    _set_adapter(client, "kubernetes")
    incident = _load(client, "G")

    response = _run(client, incident)

    assert response.status_code == 409 and response.json()["error"] == "APPROVAL_REQUIRED"
    assert process_next_action(Store(client.db)) is False
    assert cluster.calls == []


def test_a_recent_human_change_is_refused_for_the_agent_before_any_kubectl_call(client, cluster):
    _set_adapter(client, "kubernetes")
    incident = _load(client, "F")

    response = _run(client, incident, headers=AGENT, name="apply_simulated_action")

    assert response.json()["error"] == "RECENT_HUMAN_CHANGE"
    assert cluster.calls == []


def test_the_simulator_stays_the_default_and_never_calls_kubectl(client, monkeypatch):
    def never(config):
        raise AssertionError("kubectl must not be used by default")

    monkeypatch.setattr(kube, "make_runner", never)
    assert client.get("/api/settings").json()["remediation_adapter"] == "simulator"
    incident = _load(client, "G")
    _approve(client, incident)

    _run(client, incident)
    assert process_next_action(Store(client.db)) is True
    assert client.get(f"/api/incidents/{incident['id']}").json()["status"] == "VERIFYING"


def test_a_gitops_fix_lands_at_the_mapped_path_and_says_it_waits_for_the_sync(client, monkeypatch):
    target = GitOpsTarget(remote="company/config", controller="Argo CD", default_namespace="payments",
                          overrides=(Override("DestinationRule", "payments", "ledger-service",
                                              "mesh/destinationrules/ledger-service.yaml"),))
    monkeypatch.setattr(git_fix, "load_gitops", lambda path=None: target)
    _set_adapter(client, "git")
    incident = _load(client, "G")
    _approve(client, incident)

    _run(client, incident)
    assert process_next_action(Store(client.db)) is True

    [repo] = client.gitops.iterdir()
    files = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", "main"],
                           capture_output=True, text=True, check=True).stdout.split()
    assert "mesh/destinationrules/ledger-service.yaml" in files and PATH not in files
    notes = _notes(client, incident)
    assert any("waiting for Argo CD to sync it to the cluster" in n for n in notes)
    assert not any("simulated" in n and "synced" in n for n in notes)
