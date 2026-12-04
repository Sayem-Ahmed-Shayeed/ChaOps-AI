"""A person takes an incident over, hands it back, or reopens it (PLAN.md sections 6.7, 7.1 and 8.6)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.core.lifecycle import replay_status
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}
MANAGER = {"X-Actor": "mira", "X-Role": "manager"}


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
    return client.get(f"/api/incidents/{incident_id}").json()


def _now(client, incident) -> dict:
    return client.get(f"/api/incidents/{incident['id']}").json()


def _history(client, incident) -> list[dict]:
    return client.get(f"/api/history/{incident['id']}").json()


def _count(client, incident, event_type: str) -> int:
    return sum(event["event_type"] == event_type for event in _history(client, incident))


def _post(client, incident, path: str, body: dict, who: dict = SRE):
    return client.post(f"/api/incidents/{incident['id']}/{path}", json=body, headers=who)


def _decide(client, incident, decision: str) -> None:
    plan, action = incident["plan"]["id"], incident["plan"]["actions"][0]
    body = {"plan_id": plan, "action_id": action["id"], "decision": decision,
            "action_hash": action["action_hash"], "rationale": "checked"}
    assert _post(client, incident, "approvals", body).status_code == 200


def _approve_and_queue(client, incident) -> None:
    plan, action = incident["plan"]["id"], incident["plan"]["actions"][0]
    _decide(client, incident, "approve")
    run = {"plan_id": plan, "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    assert _post(client, incident, "actions", run).status_code == 202


def _resolved(client, db) -> dict:
    incident = _load(client, db)
    _approve_and_queue(client, incident)
    assert process_next_action(Store(db)) is True
    assert _post(client, incident, "closure", {"recovery_note": "errors gone"}).status_code == 200
    return _now(client, incident)


def _reopen_and_confirm(client, incident) -> dict:
    assert _post(client, incident, "reopen", {"reason": "the errors came back"}).status_code == 200
    assert _post(client, incident, "attribution", {"decision": "confirm"}).status_code == 200
    return _now(client, incident)


def _set(client, **settings) -> None:
    assert client.put("/api/settings", json=settings, headers=SRE).status_code == 200


def _rollback_level(client, level: str) -> None:
    _set(client, autonomy_per_action=client.get("/api/settings").json()["autonomy_per_action"] | {"roll_back": level})


def _raise_rollback_to_l3(client) -> None:
    _rollback_level(client, "L3")


def _ready_after_an_approval_of_an_earlier_plan(client, db) -> dict:
    """A plan a person approved and took back, then the very same fix planned again at a level that allows it."""
    incident = _load(client, db)
    _post(client, incident, "takeover", {"note": "first look"})
    _post(client, incident, "attribution", {"decision": "confirm"})
    planned = _now(client, incident)
    _decide(client, planned, "approve")
    _post(client, incident, "takeover", {"note": "wait"})
    _raise_rollback_to_l3(client)
    resumed = _post(client, incident, "resume", {"note": "carry on"}).json()
    action = resumed["plan"]["actions"][0]
    assert action["action_hash"] == planned["plan"]["actions"][0]["action_hash"]  # the very same fix
    assert (resumed["status"], action["decision"]) == ("PLANNING", "ready")  # allowed by the level alone
    return resumed


# ------------------------------------------------------------------- reopen


def test_reopening_sends_a_resolved_incident_to_review_and_keeps_its_closure(client, db):
    incident = _resolved(client, db)

    response = _post(client, incident, "reopen", {"reason": "the errors came back"})

    assert response.status_code == 200
    reopened = response.json()
    assert reopened["status"] == "NEEDS_REVIEW"
    assert reopened["closure"] == incident["closure"]
    assert reopened["verification"] is None  # "recovered" is what turned out to be wrong
    [event] = [e for e in _history(client, incident) if e["event_type"] == "incident_reopened"]
    assert (event["note"], event["data"]["closure"]) == ("the errors came back", incident["closure"])
    assert event["data"]["verification"] == incident["verification"]
    moves = [(e["before"]["status"], e["after"]["status"])
             for e in _history(client, incident) if e["event_type"] == "status_changed"]
    assert ("RESOLVED", "ATTRIBUTING") in moves


def test_after_a_reopen_the_fix_that_did_not_hold_is_not_proposed_again(client, db):
    incident = _resolved(client, db)
    _raise_rollback_to_l3(client)  # even a level that lets the agent act on its own

    again = _reopen_and_confirm(client, incident)

    assert again["status"] == "ESCALATED"
    assert again["plan"]["actions"] == []
    assert any("never retried" in item["reason"] for item in again["plan"]["considered"])
    assert process_next_action(Store(db)) is False
    assert _count(client, incident, "action_executed") == 1


def test_a_fix_that_ran_and_did_not_recover_is_not_proposed_again_after_a_resume(client, db):
    incident = _load(client, db, "F")  # undoing F's emergency fix makes things worse, so it does not recover
    _approve_and_queue(client, incident)
    process_next_action(Store(db))
    assert _now(client, incident)["status"] == "ESCALATED"

    resumed = _post(client, incident, "resume", {"note": "try again"}).json()

    assert (resumed["status"], resumed["plan"]["actions"]) == ("ESCALATED", [])
    assert process_next_action(Store(db)) is False


# ------------------------------------------------------------------- take over


def test_taking_over_a_waiting_incident_ends_the_wait_for_approval(client, db):
    incident = _load(client, db)

    response = _post(client, incident, "takeover", {"note": "I will handle this"})

    assert response.status_code == 200
    assert response.json()["status"] == "NEEDS_REVIEW"
    assert response.json()["plan"]["actions"][0]["state"] == "rejected"
    [event] = [e for e in _history(client, incident) if e["event_type"] == "takeover"]
    assert (event["actor"], event["role"], event["note"]) == ("sumaiya", "sre", "I will handle this")


def test_taking_over_cancels_a_fix_that_has_not_run(client, db):
    incident = _load(client, db)
    _approve_and_queue(client, incident)

    response = _post(client, incident, "takeover", {"note": "stop"})

    assert response.json()["status"] == "ESCALATED"
    assert response.json()["plan"]["actions"][0]["state"] == "rejected"
    assert process_next_action(Store(db)) is False
    assert _count(client, incident, "action_executed") == 0


def test_taking_over_a_fix_that_is_ready_to_run_escalates(client, db):
    incident = _load(client, db)
    _approve_and_queue(client, incident)
    _post(client, incident, "takeover", {"note": "stop"})
    _raise_rollback_to_l3(client)
    assert _post(client, incident, "resume", {"note": "carry on"}).json()["status"] == "PLANNING"

    assert _post(client, incident, "takeover", {"note": "not now"}).json()["status"] == "ESCALATED"


def test_after_a_takeover_the_agent_leaves_the_fix_to_a_person(client, db):
    incident = _load(client, db)
    _post(client, incident, "takeover", {"note": "checking first"})
    _raise_rollback_to_l3(client)

    assert _post(client, incident, "attribution", {"decision": "confirm"}).status_code == 200

    assert _now(client, incident)["status"] == "PLANNING"
    assert process_next_action(Store(db)) is False


# ------------------------------------------------------------------- resume


def test_resuming_makes_a_new_plan_that_a_person_approves_and_runs(client, db):
    incident = _load(client, db)
    _approve_and_queue(client, incident)
    _post(client, incident, "takeover", {"note": "stop"})

    resumed = _post(client, incident, "resume", {"note": "carry on"}).json()

    first, second = incident["plan"], resumed["plan"]
    assert resumed["status"] == "AWAITING_APPROVAL"
    assert second["id"] != first["id"]
    assert second["actions"][0]["idempotency_key"] != first["actions"][0]["idempotency_key"]
    _approve_and_queue(client, resumed)
    assert process_next_action(Store(db)) is True
    assert (_count(client, incident, "action_executed"), _count(client, incident, "action_replayed")) == (1, 0)


def test_an_approval_of_an_earlier_plan_does_not_count_for_the_next_one(client, db):
    incident = _ready_after_an_approval_of_an_earlier_plan(client, db)

    _rollback_level(client, "L2")  # a settings change runs the gates again

    now = _now(client, incident)
    assert (now["status"], now["plan"]["actions"][0]["decision"]) == ("AWAITING_APPROVAL", "held")


def test_a_queued_fix_is_not_covered_by_the_approval_of_an_earlier_plan(client, db):
    incident = _ready_after_an_approval_of_an_earlier_plan(client, db)
    plan, action = incident["plan"]["id"], incident["plan"]["actions"][0]
    run = {"plan_id": plan, "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    assert _post(client, incident, "actions", run).status_code == 202

    _rollback_level(client, "L2")
    process_next_action(Store(db))

    assert _now(client, incident)["status"] == "ESCALATED"
    assert _count(client, incident, "action_executed") == 0


def test_a_ready_fix_that_a_lower_level_holds_can_still_be_approved(client, db):
    incident = _load(client, db)
    _post(client, incident, "takeover", {"note": "first look"})
    _raise_rollback_to_l3(client)
    _post(client, incident, "attribution", {"decision": "confirm"})
    assert _now(client, incident)["status"] == "PLANNING"

    _rollback_level(client, "L2")

    _approve_and_queue(client, _now(client, incident))
    assert process_next_action(Store(db)) is True


def test_resuming_starts_nothing_by_itself_even_at_l3(client, db):
    incident = _load(client, db)
    _approve_and_queue(client, incident)
    _post(client, incident, "takeover", {"note": "stop"})
    _raise_rollback_to_l3(client)

    resumed = _post(client, incident, "resume", {"note": "carry on"}).json()

    assert resumed["status"] == "PLANNING"
    assert process_next_action(Store(db)) is False


def test_resuming_h_escalates_again_with_the_reason(client, db):
    incident = _load(client, db, "H")
    assert incident["status"] == "ESCALATED"

    resumed = _post(client, incident, "resume", {"note": "try again"}).json()

    assert resumed["status"] == "ESCALATED"
    assert process_next_action(Store(db)) is False
    reasons = [e["note"] for e in _history(client, incident) if e["event_type"] == "incident_escalated"]
    assert len(reasons) == 2 and all(reasons)


@pytest.mark.parametrize("back_to_review", ["reject", "takeover"])
def test_a_second_plan_for_72_hours_still_never_reverts_twice(client, db, back_to_review):
    incident = _load(client, db, "M")
    if back_to_review == "reject":
        _decide(client, incident, "reject")
    else:
        assert _post(client, incident, "takeover", {"note": "checking first"}).status_code == 200

    assert _post(client, incident, "attribution", {"decision": "confirm"}).status_code == 200

    plan = _now(client, incident)["plan"]
    assert plan["id"] != incident["plan"]["id"]
    assert plan["actions"][0]["params"]["set"][0]["field"].endswith("maxRetries")


# ------------------------------------------------------------------- refusals


@pytest.mark.parametrize("path, body", [("reopen", {"reason": "x"}), ("resume", {"note": "x"})])
def test_a_waiting_incident_can_neither_be_reopened_nor_resumed(client, db, path, body):
    incident = _load(client, db)

    response = _post(client, incident, path, body)

    assert (response.status_code, response.json()["error"]) == (409, "INVALID_TRANSITION")
    assert _now(client, incident) == incident


def test_a_resolved_incident_cannot_be_taken_over(client, db):
    incident = _resolved(client, db)

    response = _post(client, incident, "takeover", {"note": "x"})

    assert (response.status_code, response.json()["error"]) == (409, "INVALID_TRANSITION")
    assert _count(client, incident, "takeover") == 0


@pytest.mark.parametrize("path, field", [("reopen", "reason"), ("takeover", "note"), ("resume", "note")])
def test_only_an_operator_may_do_these_and_must_say_why(client, db, path, field):
    incident = _load(client, db)

    assert _post(client, incident, path, {field: "x"}, MANAGER).status_code == 403
    assert _post(client, incident, path, {field: ""}).status_code == 422
    assert _post(client, incident, path, {}).status_code == 422


def test_the_history_alone_still_rebuilds_the_status(client, db):
    incident = _load(client, db)
    _approve_and_queue(client, incident)
    _post(client, incident, "takeover", {"note": "stop"})
    resumed = _post(client, incident, "resume", {"note": "carry on"}).json()
    _approve_and_queue(client, resumed)
    process_next_action(Store(db))
    assert _post(client, incident, "closure", {"recovery_note": "errors gone"}).status_code == 200
    _reopen_and_confirm(client, incident)
    assert _post(client, incident, "resume", {"note": "one more look"}).status_code == 200

    assert replay_status(Store(db).incident_events(incident["id"])) == _now(client, incident)["status"]
