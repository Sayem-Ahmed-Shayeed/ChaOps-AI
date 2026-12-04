"""Who else owns the object on a 72-hour run: self-heal, Flux's interval and deny windows (R11, PLAN.md 6.6)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    client.db = tmp_path / "platform.db"
    return client


def _load(client, scenario) -> dict:
    run = client.post("/api/runs", json={"scenario": scenario}, headers=SRE).json()["run_id"]
    process_next_job(Store(client.db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def _actions(incident) -> dict:
    return {action["action"]: action for action in incident["plan"]["actions"]}


def _gate(action, name) -> dict:
    return next(gate for gate in action["gates"] if gate["gate"] == name)


def _dry_run(client, incident, action) -> dict:
    return client.post(f"/api/incidents/{incident['id']}/whatif", json={"action_id": action["id"]}, headers=SRE).json()


def test_a_direct_change_to_a_self_healed_object_is_refused_and_a_git_fix_offered(client):
    incident = _load(client, "variants/gitops-revert-conflict")

    direct, git = _actions(incident)["apply_simulated_action"], _actions(incident)["open_revert_pr"]
    assert direct["decision"] == "refused"
    assert "argocd owns infra/mesh" in _gate(direct, "self-heal-ownership")["reason"]
    assert "within 30s" in _gate(direct, "self-heal-ownership")["reason"]
    assert git["decision"] == "held"
    assert incident["status"] == "AWAITING_APPROVAL"
    assert incident["flags"]["controller_conflict"] is True
    assert _dry_run(client, incident, direct)["verdict"] == "flaps"
    assert _dry_run(client, incident, git)["verdict"] == "recovers"


def test_during_a_deny_window_the_direct_fix_holds_and_the_git_fix_waits(client):
    incident = _load(client, "variants/gitops-sync-window")

    direct, git = _actions(incident)["apply_simulated_action"], _actions(incident)["open_revert_pr"]
    assert "deny window" in _gate(direct, "self-heal-ownership")["reason"]
    assert "must also land in Git" in _gate(direct, "sync-window")["reason"]
    assert _gate(git, "sync-window")["verdict"] == "hold"
    assert _dry_run(client, incident, direct)["verdict"] == "recovers"
    waiting = _dry_run(client, incident, git)
    assert waiting["verdict"] == "no_change"
    assert "deny window" in waiting["explanation"]


def test_flux_reverting_on_its_interval_is_predicted_before_anyone_applies(client):
    incident = _load(client, "variants/gitops-flux-slow")

    action = incident["plan"]["actions"][0]
    assert action["action"] == "apply_simulated_action"
    assert action["decision"] == "refused"
    assert "flux owns infra/mesh" in _gate(action, "self-heal-ownership")["reason"]
    assert "within 600s" in _gate(action, "self-heal-ownership")["reason"]
    assert incident["status"] == "ESCALATED"


def test_a_controller_without_self_heal_leaves_the_direct_fix_to_approval(client):
    incident = _load(client, "I")

    [action] = incident["plan"]["actions"]
    assert action["decision"] == "held"
    assert _gate(action, "self-heal-ownership")["verdict"] == "pass"
    assert incident["flags"]["controller_conflict"] is False
