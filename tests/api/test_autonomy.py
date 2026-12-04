"""What the autonomy level and the kill switch do to a plan (PLAN.md sections 6.6, 6.7, 7.1, 8.6).

Scenario D's rollback is held by its autonomy level alone, so it shows the difference.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    return client


def _load(client, db, scenario="D") -> dict:
    run = client.post("/api/runs", json={"scenario": scenario}, headers=SRE).json()["run_id"]
    process_next_job(Store(db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return _incident(client, incident_id)


def _incident(client, incident_id: str) -> dict:
    return client.get(f"/api/incidents/{incident_id}").json()


def _history(client, incident) -> list[dict]:
    return client.get(f"/api/history/{incident['id']}").json()


def _types(client, incident) -> list[str]:
    return [event["event_type"] for event in _history(client, incident)]


def _fix(incident) -> dict:
    return incident["plan"]["actions"][0]


def _set_rollback_level(client, level: str) -> None:
    levels = client.get("/api/settings").json()["autonomy_per_action"] | {"roll_back": level}
    assert client.put("/api/settings", json={"autonomy_per_action": levels}, headers=SRE).status_code == 200


def _kill_switch(client, on: bool) -> None:
    assert client.put("/api/settings", json={"kill_switch": on}, headers=SRE).status_code == 200


def _approve_and_run(client, incident) -> None:
    action, plan = _fix(incident), incident["plan"]["id"]
    approval = {"plan_id": plan, "action_id": action["id"], "decision": "approve",
                "action_hash": action["action_hash"], "rationale": "checked"}
    assert client.post(f"/api/incidents/{incident['id']}/approvals", json=approval, headers=SRE).status_code == 200
    run = {"plan_id": plan, "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    assert client.post(f"/api/incidents/{incident['id']}/actions", json=run, headers=SRE).status_code == 202


def test_the_same_fix_waits_at_l2_and_runs_by_itself_at_l3(client, db):
    assert _load(client, db)["status"] == "AWAITING_APPROVAL"
    assert process_next_action(Store(db)) is False

    _set_rollback_level(client, "L3")
    incident = _load(client, db)

    assert (incident["status"], _fix(incident)["state"]) == ("EXECUTING", "queued")
    assert process_next_action(Store(db)) is True
    after = _incident(client, incident["id"])
    assert after["status"] == "VERIFYING"
    assert after["verification"]["recovered"] is True
    [executed] = [e for e in _history(client, after) if e["event_type"] == "action_executed"]
    assert executed["data"]["requested_by"] == "cha-bagan-ops"
    assert "approval_granted" not in _types(client, after)


def test_after_a_person_confirms_the_cause_the_agent_runs_an_allowed_fix(client, db):
    client.put("/api/settings", json={"reasoning_adapter": "llm"}, headers=ENGINEER)  # unreachable in tests
    _set_rollback_level(client, "L3")
    incident = _load(client, db)
    assert incident["status"] == "NEEDS_REVIEW"

    client.post(f"/api/incidents/{incident['id']}/attribution", json={"decision": "confirm"}, headers=SRE)

    assert _incident(client, incident["id"])["status"] == "EXECUTING"
    assert process_next_action(Store(db)) is True


def test_past_its_hourly_limit_the_agent_leaves_the_fix_to_a_person(client, db):
    _set_rollback_level(client, "L3")
    for _ in range(3):  # budgets.max_actions_per_hour
        assert _load(client, db)["status"] == "EXECUTING"
        assert process_next_action(Store(db)) is True

    fourth = _load(client, db)

    assert fourth["status"] == "PLANNING"
    assert process_next_action(Store(db)) is False
    assert any("its limit" in event["note"] for event in _history(client, fourth))
    run = {"plan_id": fourth["plan"]["id"], "action_id": _fix(fourth)["id"],
           "idempotency_key": _fix(fourth)["idempotency_key"]}
    assert client.post(f"/api/incidents/{fourth['id']}/actions", json=run, headers=SRE).status_code == 202


def test_the_kill_switch_stops_what_the_agent_has_queued(client, db):
    _set_rollback_level(client, "L3")
    incident = _load(client, db)
    assert incident["status"] == "EXECUTING"

    _kill_switch(client, True)
    process_next_action(Store(db))

    after = _incident(client, incident["id"])
    assert (after["status"], _fix(after)["state"]) == ("ESCALATED", "refused")
    assert "action_executed" not in _types(client, after)


def test_the_kill_switch_refuses_a_waiting_fix_and_releasing_it_restores_the_hold(client, db):
    incident = _load(client, db)

    _kill_switch(client, True)
    stopped = _incident(client, incident["id"])

    assert (stopped["status"], _fix(stopped)["decision"]) == ("AWAITING_APPROVAL", "refused")
    assert "action_refused" in _types(client, stopped)
    _kill_switch(client, False)
    assert _fix(_incident(client, incident["id"]))["decision"] == "held"


def test_an_slo_change_reaches_the_gates_of_a_waiting_fix(client, db):
    incident = _load(client, db, "A")
    slo = client.get("/api/slo").json()
    slo["safety"]["human_change_hold_minutes"] = 5

    client.put("/api/slo", json=slo, headers=ENGINEER)

    gates = {g["gate"]: g["verdict"] for g in _fix(_incident(client, incident["id"]))["gates"]}
    assert gates["human-recency"] == "pass"


def test_a_waiting_fix_stays_approvable_when_the_level_is_raised(client, db):
    """The statement's status table leaves Awaiting approval for Executing only on an approval."""
    incident = _load(client, db)

    _set_rollback_level(client, "L3")

    after = _incident(client, incident["id"])
    assert (after["status"], _fix(after)["decision"]) == ("AWAITING_APPROVAL", "held")
    assert process_next_action(Store(db)) is False
    assert any("approve it to run" in event["note"] for event in _history(client, after))
    _approve_and_run(client, after)
    assert process_next_action(Store(db)) is True


def test_a_settings_change_that_moves_no_gate_leaves_the_history_alone(client, db):
    incident = _load(client, db)
    _set_rollback_level(client, "L3")  # the waiting fix gets its one note
    seen = _history(client, incident)

    levels = client.get("/api/settings").json()["autonomy_per_action"] | {"quarantine": "L1"}
    client.put("/api/settings", json={"autonomy_per_action": levels}, headers=SRE)

    assert _history(client, incident) == seen
