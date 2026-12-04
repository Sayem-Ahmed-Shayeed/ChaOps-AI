"""An approved Git fix makes a real commit on a branch of a local repository (R11)."""

from __future__ import annotations

import sqlite3
import subprocess
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.git_remediation import LocalGitRepo
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app import commands
from cha_bagan.core.saga import read_field
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}
PATH = "destinationrules/ledger-service.yaml"
TIMEOUT = "trafficPolicy.connectionPool.tcp.maxConnections"
QUEUE = "trafficPolicy.connectionPool.http.http1MaxPendingRequests"


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    assert client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER).status_code == 200
    client.db, client.gitops = tmp_path / "platform.db", tmp_path / "gitops"
    return client


def _through_git(client) -> None:
    assert client.put("/api/settings", json={"remediation_adapter": "git"}, headers=ENGINEER).status_code == 200


def _load(client, scenario) -> dict:
    run = client.post("/api/runs", json={"scenario": scenario}, headers=SRE).json()["run_id"]
    process_next_job(Store(client.db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def _approve_and_run(client, incident, ran=True) -> dict:
    """Approve the Git fix, send it to the worker and let the worker run it."""
    action = next(a for a in incident["plan"]["actions"] if a["action"] == "open_revert_pr")
    url = f"/api/incidents/{incident['id']}"
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"]}
    approval = body | {"decision": "approve", "action_hash": action["action_hash"], "rationale": "through Git"}
    assert client.post(f"{url}/approvals", json=approval, headers=SRE).status_code == 200
    queued = client.post(f"{url}/actions", json=body | {"idempotency_key": action["idempotency_key"]}, headers=SRE)
    assert queued.status_code == 202, queued.text
    assert process_next_action(Store(client.db)) is ran
    return client.get(url).json()


def _history(client, incident) -> list[str]:
    return [event["note"] for event in client.get(f"/api/history/{incident['id']}").json()]


def _git(client, *args) -> str:
    [repo] = client.gitops.iterdir()
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _field(client, name) -> str:
    return read_field(_git(client, "show", f"main:{PATH}"), name)


def test_an_approved_git_fix_makes_a_real_commit_on_a_branch_and_merges_it(client):
    _through_git(client)
    incident = _approve_and_run(client, _load(client, "G"))

    assert incident["status"] == "VERIFYING" and incident["verification"]["recovered"]
    assert _field(client, TIMEOUT) == "200"
    [branch] = [b for b in _git(client, "branch", "--format=%(refname:short)").split() if b != "main"]
    assert branch.startswith("cha-bagan/")
    assert "sumaiya" in _git(client, "log", "-1", "--format=%B", "main")
    assert len(_git(client, "log", "-1", "--format=%P", "main").split()) == 2  # a merge of the branch
    notes = _history(client, incident)
    assert any(branch in note for note in notes)
    assert any("synced" in note and "simulated" in note for note in notes)


def test_a_later_emergency_commit_stays_in_the_repository(client):
    _through_git(client)
    incident = _approve_and_run(client, _load(client, "variants/gitops-revert-conflict"))

    assert incident["verification"]["recovered"]
    assert (_field(client, TIMEOUT), _field(client, QUEUE)) == ("200", "10")


def test_a_failed_step_is_undone_and_a_person_takes_over(client, monkeypatch):
    def timed_out(self, revision):
        raise RuntimeError("controller: sync timed out")

    monkeypatch.setattr(LocalGitRepo, "sync", timed_out)
    _through_git(client)
    incident = _approve_and_run(client, _load(client, "G"))

    assert incident["status"] == "ESCALATED"
    assert incident["verification"] is None
    [action] = [a for a in incident["plan"]["actions"] if a["action"] == "open_revert_pr"]
    assert action["state"] == "failed"
    assert _field(client, TIMEOUT) == "20"  # main is back where it was
    assert _git(client, "branch", "--format=%(refname:short)") == "main"
    notes = " | ".join(_history(client, incident))
    assert "sync timed out" in notes and "undone" in notes


def test_the_simulated_cluster_stays_the_default_and_records_the_fix_on_main(client):
    """Without the Git remediation there is no branch and no pull request, but the rollback that changed the
    (simulated) cluster is still a real commit on main, so Git and the cluster agree."""
    assert client.get("/api/settings").json()["remediation_adapter"] == "simulator"

    incident = _approve_and_run(client, _load(client, "G"))

    assert incident["status"] == "VERIFYING"
    assert _git(client, "branch", "--format=%(refname:short)") == "main"
    assert "committed to Git as" in " | ".join(_history(client, incident))
    assert "pull request" not in _git(client, "log", "-1", "--format=%B").lower()


def test_a_retry_after_the_merge_does_not_merge_twice(client, monkeypatch):
    real, calls = commands.what_if, []

    def database_drops_once(store, incident, action):
        calls.append(action["id"])
        if len(calls) == 1:  # after the merge, before anything is recorded
            raise sqlite3.OperationalError("database is locked")
        return real(store, incident, action)

    monkeypatch.setattr(commands, "what_if", database_drops_once)
    _through_git(client)
    waiting = _approve_and_run(client, _load(client, "G"), ran=False)
    merged = _git(client, "rev-parse", "main")

    assert process_next_action(Store(client.db))

    incident = client.get(f"/api/incidents/{waiting['id']}").json()
    assert incident["status"] == "VERIFYING" and incident["verification"]["recovered"]
    assert _git(client, "rev-parse", "main") == merged
    assert _git(client, "log", "--merges", "--format=%h", "main").count("\n") == 0  # one merge
    assert sum("Git merge: done" in note for note in _history(client, incident)) == 0
    assert any("already merged" in note for note in _history(client, incident))


def test_a_fix_that_would_undo_a_later_change_is_not_made(client, monkeypatch):
    """The same field was changed again after the cause: the Brain refuses the edit."""
    real = commands.fix_through_git

    def changed_since(store, incident, action, plan_id, approved_by):
        evidence = store.evidence_bundle(incident["run_id"])
        later = replace(evidence.revisions[0], id="CFG-999", commit_sha="9c0d1e2", previous_value="20", current_value="80",
                        committed_at=evidence.revisions[0].committed_at + timedelta(minutes=5))
        monkeypatch.setattr(Store, "evidence_bundle", lambda self, run_id: replace(evidence, revisions=[*evidence.revisions, later]))
        return real(store, incident, action, plan_id, approved_by)

    monkeypatch.setattr(commands, "fix_through_git", changed_since)
    _through_git(client)
    incident = _approve_and_run(client, _load(client, "G"))

    assert incident["status"] == "ESCALATED"
    assert _field(client, TIMEOUT) == "80"
    notes = " | ".join(_history(client, incident))
    assert "nothing was changed" in notes and "A human decides" in notes


def test_in_a_deny_window_the_fix_is_merged_and_the_history_says_it_waits(client):
    _through_git(client)
    incident = _approve_and_run(client, _load(client, "variants/gitops-sync-window"))

    assert _field(client, TIMEOUT) == "200"  # merged, as approved
    assert incident["status"] == "ESCALATED" and not incident["verification"]["recovered"]
    notes = _history(client, incident)
    assert any(note.startswith("Git sync: waiting") and "deny window" in note for note in notes)
    assert not any(note.startswith("Git sync: done") for note in notes)
    assert any("sync waiting for the deny window" in note for note in notes)
