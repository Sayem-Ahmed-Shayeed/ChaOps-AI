"""Confirm, approve, execute once, verify and close (PLAN.md sections 6.6, 6.7, 7.2, 9)."""

from __future__ import annotations

import json
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app import commands
from cha_bagan.paths import fixtures_dir
from cha_bagan.worker import jobs
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    return TestClient(create_app(db_path=db))


def _incident(client, db, scenario="A", adapter="rules") -> dict:
    client.put("/api/settings", json={"reasoning_adapter": adapter}, headers=ENGINEER)
    client.post("/api/runs", json={"scenario": scenario}, headers=SRE)
    process_next_job(Store(db))
    return _get(client)


def _get(client) -> dict:
    [incident] = client.get("/api/incidents").json()
    return incident


def _action(incident, name="apply_simulated_action") -> dict:
    return next(a for a in incident["plan"]["actions"] if a["action"] == name)


def _approve(client, incident, action, decision="approve", headers=SRE, **changes):
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "decision": decision,
            "action_hash": action["action_hash"], "rationale": "checked with the author"} | changes
    return client.post(f"/api/incidents/{incident['id']}/approvals", json=body, headers=headers)


def _run(client, incident, action, headers=SRE, key=None):
    body = {"plan_id": incident["plan"]["id"], "action_id": action["id"],
            "idempotency_key": key or action["idempotency_key"]}
    return client.post(f"/api/incidents/{incident['id']}/actions", json=body, headers=headers)


def _close(client, incident, headers=SRE):
    return client.post(f"/api/incidents/{incident['id']}/closure", json={"recovery_note": "recovered"}, headers=headers)


def _types(client, incident) -> list[str]:
    return [e["event_type"] for e in client.get(f"/api/history/{incident['id']}").json()]


def test_a_runs_end_to_end_to_a_human_closure(client, db):
    incident = _incident(client, db)
    action = _action(incident)

    assert _approve(client, incident, action).status_code == 200
    assert _get(client)["status"] == "EXECUTING"
    assert _run(client, incident, action).status_code == 202
    assert process_next_action(Store(db)) is True

    verified = _get(client)
    assert verified["status"] == "VERIFYING"
    assert verified["verification"]["recovered"] is True
    assert verified["verification"]["simulated"] is True
    assert verified["verification"]["cause_removed"] is True
    assert verified["indicator"]["user_visible"]["errors"] == 4260  # the incident's own data is untouched
    assert _close(client, incident).status_code == 200
    closed = _get(client)
    assert closed["status"] == "RESOLVED"
    assert closed["closure"]["closed_by"] == "sumaiya"
    assert closed["closure"]["budget_consumed_fraction"] == pytest.approx(0.0164, abs=0.0005)
    assert {"approval_granted", "action_executed", "recovery_verified", "incident_resolved"} <= set(_types(client, closed))


def test_an_unapproved_action_does_not_run(client, db):
    incident = _incident(client, db)

    response = _run(client, incident, _action(incident))

    assert response.status_code == 409
    assert response.json()["error"] == "APPROVAL_REQUIRED"
    assert process_next_action(Store(db)) is False
    assert "action_refused" in _types(client, incident)


def test_the_agent_is_told_a_human_changed_the_target_recently(client, db):
    incident = _incident(client, db, "F")

    response = _run(client, incident, _action(incident), headers={"X-Role": "auto_agent"})

    assert response.json()["error"] == "RECENT_HUMAN_CHANGE"


def test_the_same_submission_twice_has_one_effect(client, db):
    incident = _incident(client, db)
    action = _action(incident)
    _approve(client, incident, action)
    _run(client, incident, action)
    process_next_action(Store(db))

    replay = _run(client, incident, action)

    assert replay.status_code == 200
    assert replay.json()["state"] == "executed"
    assert process_next_action(Store(db)) is False
    assert _types(client, incident).count("action_executed") == 1
    assert "action_replayed" in _types(client, incident)


def test_a_used_key_cannot_be_reused_for_another_action(client, db):
    incident = _incident(client, db, "G")
    pull_request = _action(incident, "open_revert_pr")
    _approve(client, incident, pull_request)
    _run(client, incident, pull_request, key="k1")

    response = _run(client, incident, _action(incident), key="k1")

    assert response.json()["error"] == "IDEMPOTENCY_KEY_REUSED"


def test_a_direct_fix_a_controller_would_revert_is_refused(client, db):
    incident = _incident(client, db, "G")

    response = _run(client, incident, _action(incident))

    assert response.json()["error"] == "CONTROLLER_CONFLICT"


def test_the_kill_switch_stops_a_queued_action(client, db):
    incident = _incident(client, db)
    action = _action(incident)
    _approve(client, incident, action)
    _run(client, incident, action)
    client.put("/api/settings", json={"kill_switch": True}, headers=SRE)

    process_next_action(Store(db))

    after = _get(client)
    assert after["status"] == "ESCALATED"
    assert "action_executed" not in _types(client, after)


def test_only_an_operator_approves_and_only_the_exact_action(client, db):
    incident = _incident(client, db)
    action = _action(incident)

    assert _approve(client, incident, action, headers={"X-Role": "auto_agent"}).status_code == 403
    assert _approve(client, incident, action, action_hash="sha256:other").status_code == 422
    assert _approve(client, incident, action, action_id="ACT-NOPE").status_code == 404
    assert _get(client)["status"] == "AWAITING_APPROVAL"


def test_a_rejection_goes_back_to_review(client, db):
    incident = _incident(client, db)

    _approve(client, incident, _action(incident), decision="reject")

    assert _get(client)["status"] == "NEEDS_REVIEW"
    assert "approval_rejected" in _types(client, incident)


def test_closure_without_a_verification_is_refused_and_recorded(client, db):
    incident = _incident(client, db)

    response = _close(client, incident)

    assert response.json()["error"] == "VERIFICATION_REQUIRED"
    assert "closure_refused" in _types(client, incident)


def test_confirming_a_cause_under_review_proposes_the_gated_plan(client, db):
    incident = _incident(client, db, adapter="llm")  # the model is unreachable in tests
    assert incident["status"] == "NEEDS_REVIEW" and incident["plan"] is None

    response = client.post(f"/api/incidents/{incident['id']}/attribution",
                           json={"decision": "confirm", "note": "matches the diff"}, headers=SRE)

    assert response.status_code == 200
    after = _get(client)
    assert after["status"] == "AWAITING_APPROVAL"
    assert after["plan"]["actions"]
    assert "attribution_confirmed" in _types(client, after)


def test_what_if_shows_the_flap_and_changes_nothing(client, db):
    incident = _incident(client, db, "G")
    before = _types(client, incident)

    result = client.post(f"/api/incidents/{incident['id']}/whatif",
                         json={"action_id": _action(incident)["id"]}, headers=SRE).json()

    assert result["verdict"] == "flaps"
    assert result["reverted_by"] == "argocd"
    assert _types(client, incident) == before


def test_a_second_copy_arriving_at_the_same_moment_gets_the_same_answer(client, db):
    incident = _incident(client, db)
    action = _action(incident)
    _approve(client, incident, action)
    args = (Store(db), incident["id"], incident["plan"]["id"], action["id"], "k1", "sumaiya", "sre")
    commands.request_action(*args)  # the other API copy got there first

    second = commands.request_action(*args)

    assert second["replayed"] is True
    process_next_action(Store(db))
    assert process_next_action(Store(db)) is False


def test_undoing_a_deliberate_mitigation_makes_it_worse_and_escalates(client, db):
    incident = _incident(client, db, "F")
    action = _action(incident)
    broken = incident["indicator"]["user_visible"]["error_rate"]

    preview = client.post(f"/api/incidents/{incident['id']}/whatif", json={"action_id": action["id"]}, headers=SRE).json()
    assert preview["verdict"] == "worse"
    assert preview["final_error_rate"] > broken

    _approve(client, incident, action)
    _run(client, incident, action)
    process_next_action(Store(db))

    after = _get(client)
    assert after["status"] == "ESCALATED"
    assert after["verification"]["recovered"] is False
    assert after["verification"]["cause_removed"] is False
    assert "recovery_verified" not in _types(client, after)
    assert _close(client, after).json()["error"] == "VERIFICATION_REQUIRED"


def test_an_action_that_cannot_run_escalates_and_the_worker_carries_on(client, db):
    incident = _incident(client, db)
    action = _action(incident)
    _approve(client, incident, action)
    _run(client, incident, action)
    slo = client.get("/api/slo").json()
    slo["services"]["renamed"] = slo["services"].pop("payments-api")
    client.put("/api/slo", json=slo, headers=ENGINEER)

    assert process_next_action(Store(db)) is True

    after = _get(client)
    assert after["status"] == "ESCALATED"
    assert after["plan"]["actions"][0]["state"] == "failed"
    assert "action_executed" not in _types(client, after)
    assert process_next_action(Store(db)) is False


def test_a_busy_database_leaves_the_action_queued_for_the_next_pass(client, db, monkeypatch):
    incident = _incident(client, db)
    action = _action(incident)
    _approve(client, incident, action)
    _run(client, incident, action)

    def locked(*_args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(jobs, "execute", locked)
    assert process_next_action(Store(db)) is False
    monkeypatch.undo()

    assert process_next_action(Store(db)) is True
    assert _get(client)["status"] == "VERIFYING"


def test_a_failing_pass_does_not_stop_the_worker(client, db, monkeypatch):
    def broken(_store):
        raise RuntimeError("boom")

    monkeypatch.setattr(jobs, "process_next_job", broken)

    assert jobs.run_once(Store(db)) is False


def test_a_reason_in_the_message_alone_does_not_make_a_rollback_worse(client, db, tmp_path, monkeypatch):
    """The judges rewrite commit messages. "Worse" needs evidence that something is near its limit."""
    fixtures = tmp_path / "fixtures"
    shutil.copytree(fixtures_dir(), fixtures)
    path = fixtures / "corrected" / "scenario-A.compact.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for revision in data["config_revisions"]:
        if str(revision.get("current_value")) in ("20", "10"):
            revision["message"] = "lower the pool because the ledger database is overloaded"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("CHA_BAGAN_FIXTURES", str(fixtures))
    incident = _incident(client, db)
    assert incident["attribution"]["intent"]["reading"] == "deliberate_mitigation"

    preview = client.post(f"/api/incidents/{incident['id']}/whatif",
                          json={"action_id": _action(incident)["id"]}, headers=SRE).json()

    assert preview["verdict"] == "recovers"
