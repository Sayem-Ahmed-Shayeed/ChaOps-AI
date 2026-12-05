"""Signature move 8: the notifier subscribes to the event history and writes what needs a person."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}
MANAGER = {"X-Actor": "nadia", "X-Role": "manager"}
OWNER = {"X-Actor": "dev", "X-Role": "service_owner"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    return client


def _load(client, db, scenario: str) -> dict:
    run = client.post("/api/runs", json={"scenario": scenario, "reading": "corrected"}, headers=SRE).json()["run_id"]
    process_next_job(Store(db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def test_a_fix_waiting_for_approval_and_an_escalation_each_notify_once(client, db):
    a = _load(client, db, "A")
    h = _load(client, db, "H")

    items = client.get("/api/notifications").json()

    assert [(n["incident_id"], n["kind"]) for n in items] == [(a["id"], "approval"), (h["id"], "escalated")]
    approval = items[0]
    assert approval["id"] == "NTF-0001" and approval["title"] == f"{a['id']}: a fix waits for your approval"
    assert approval["body"].startswith(f"{a['service']}, {a['severity']['level']}.")
    assert approval["reply"] is None
    assert [n["id"] for n in client.get("/api/notifications?since=1").json()] == ["NTF-0002"]


def test_a_message_is_settled_once_its_incident_moves_on(client, db):
    a = _load(client, db, "A")
    [waiting] = client.get("/api/notifications").json()
    assert waiting["settled"] is None

    action = next(x for x in a["plan"]["actions"] if x["decision"] != "refused")
    approve = {"plan_id": a["plan"]["id"], "action_id": action["id"], "decision": "approve",
               "action_hash": action["action_hash"], "rationale": "restore the pool"}
    assert client.post(f"/api/incidents/{a['id']}/approvals", json=approve, headers=SRE).status_code == 200

    [settled] = client.get("/api/notifications").json()
    assert settled["settled"] == f"No longer waiting: {a['id']} is now executing."
    assert settled["reply"] is None  # nobody replied: the incident itself moved on


def test_a_rolled_back_event_leaves_no_notification(db):
    store = Store(db)
    with pytest.raises(RuntimeError):
        with store.transaction() as tx:
            store.append(
                HistoryEvent(
                    event_type=EventType.STATUS_CHANGED, entity_type="incident", entity_id="INC-0009",
                    incident_id="INC-0009", actor="x", role="sre", at=datetime.now(UTC),
                    before={"status": "EXECUTING"}, after={"status": "ESCALATED"},
                ),
                tx=tx,
            )
            assert store.notification("NTF-0001", tx) is not None  # written with the event
            raise RuntimeError("the state change failed")
    assert store.notifications() == []


def _escalate(store: Store, incident_id: str) -> None:
    store.append(
        HistoryEvent(
            event_type=EventType.STATUS_CHANGED, entity_type="incident", entity_id=incident_id,
            incident_id=incident_id, actor="x", role="sre", at=datetime.now(UTC),
            before={"status": "EXECUTING"}, after={"status": "ESCALATED"},
        )
    )


def test_without_since_the_list_holds_the_newest_messages_and_since_still_polls_after_it(client, db):
    store = Store(db)
    for n in range(1, 6):
        _escalate(store, f"INC-{n:04d}")

    def ids(query: str) -> list[str]:
        return [n["id"] for n in client.get(f"/api/notifications?{query}").json()]

    assert ids("limit=3") == ["NTF-0003", "NTF-0004", "NTF-0005"]  # the newest, still oldest first
    assert ids("since=0&limit=3") == ["NTF-0003", "NTF-0004", "NTF-0005"]
    assert ids("since=1&limit=3") == ["NTF-0002", "NTF-0003", "NTF-0004"]  # a poller sees every row in turn
    assert ids("since=4&limit=3") == ["NTF-0005"]


def test_asking_the_author_notifies_them_and_their_answer_notifies_the_on_call(client, db):
    a = _load(client, db, "A")

    asked = client.post(f"/api/incidents/{a['id']}/ask-author", json={"message": "Was 20 intended?"}, headers=SRE)

    assert asked.status_code == 200, asked.text
    question = asked.json()
    assert question["kind"] == "ask_author"
    assert question["data"]["to"] == a["attribution"]["cause"]["author"]
    assert question["body"].endswith("Was 20 intended?")

    answer = client.post(f"/api/notifications/{question['id']}/reply", json={"text": "No, it was a typo"},
                         headers=OWNER)
    assert answer.status_code == 200
    assert answer.json()["reply"]["text"] == "No, it was a typo"
    latest = client.get("/api/notifications").json()[-1]
    assert (latest["kind"], latest["body"]) == ("author_replied", "No, it was a typo")
    events = [e["event_type"] for e in client.get(f"/api/history/{a['id']}").json()]
    assert "author_asked" in events and "author_replied" in events

    again = client.post(f"/api/notifications/{question['id']}/reply", json={"text": "again"}, headers=SRE)
    assert (again.status_code, again.json()["error"]) == (409, "ALREADY_REPLIED")


def test_there_is_nobody_to_ask_when_the_cause_is_our_own_fix(client, db):
    h = _load(client, db, "H")
    response = client.post(f"/api/incidents/{h['id']}/ask-author", json={}, headers=SRE)
    assert (response.status_code, response.json()["error"]) == (409, "NO_AUTHOR")


def test_only_an_operator_may_ask_the_author(client, db):
    a = _load(client, db, "A")
    assert client.post(f"/api/incidents/{a['id']}/ask-author", json={}, headers=MANAGER).status_code == 403


def _approve(client, incident: dict) -> None:
    action = next(x for x in incident["plan"]["actions"] if x["decision"] != "refused")
    approve = {"plan_id": incident["plan"]["id"], "action_id": action["id"], "decision": "approve",
               "action_hash": action["action_hash"], "rationale": "restore the pool"}
    assert client.post(f"/api/incidents/{incident['id']}/approvals", json=approve, headers=SRE).status_code == 200


def test_only_an_operator_acknowledges_and_a_service_owner_only_answers_the_author(client, db):
    a = _load(client, db, "A")
    [approval] = client.get("/api/notifications").json()
    question = client.post(f"/api/incidents/{a['id']}/ask-author", json={}, headers=SRE).json()

    for who in (MANAGER, OWNER):
        refused = client.post(f"/api/notifications/{approval['id']}/reply", json={"text": "seen"}, headers=who)
        assert (refused.status_code, refused.json()["error"]) == (403, "FORBIDDEN"), who
    refused = client.post(f"/api/notifications/{question['id']}/reply", json={"text": "seen"}, headers=MANAGER)
    assert (refused.status_code, refused.json()["error"]) == (403, "FORBIDDEN")
    assert all(n["reply"] is None for n in client.get("/api/notifications").json())  # a refusal changes nothing

    answer = client.post(f"/api/notifications/{question['id']}/reply", json={"text": "a typo"}, headers=OWNER)
    assert answer.status_code == 200, answer.text
    acknowledged = client.post(f"/api/notifications/{approval['id']}/reply", json={"text": "on it"}, headers=ENGINEER)
    assert acknowledged.status_code == 200, acknowledged.text


def test_an_acknowledgement_does_not_end_the_wait_for_approval(client, db):
    a = _load(client, db, "A")
    [approval] = client.get("/api/notifications").json()
    assert approval["waiting"] is True

    ack = client.post(f"/api/notifications/{approval['id']}/reply", json={"text": "looking"}, headers=SRE)
    assert ack.status_code == 200, ack.text
    assert client.get(f"/api/incidents/{a['id']}").json()["status"] == "AWAITING_APPROVAL"
    [acknowledged] = client.get("/api/notifications").json()
    assert acknowledged["reply"]["text"] == "looking"
    assert (acknowledged["settled"], acknowledged["waiting"]) == (None, True)

    _approve(client, a)
    [approved] = client.get("/api/notifications").json()
    assert approved["waiting"] is False
    assert approved["settled"] == f"No longer waiting: {a['id']} is now executing."


def test_a_question_to_the_author_waits_for_the_answer_and_the_answer_never_waits(client, db):
    a = _load(client, db, "A")
    question = client.post(f"/api/incidents/{a['id']}/ask-author", json={}, headers=SRE).json()
    waiting = {n["kind"]: n["waiting"] for n in client.get("/api/notifications").json()}
    assert waiting == {"approval": True, "ask_author": True}

    client.post(f"/api/notifications/{question['id']}/reply", json={"text": "a typo"}, headers=OWNER)

    waiting = {n["kind"]: n["waiting"] for n in client.get("/api/notifications").json()}
    assert waiting == {"approval": True, "ask_author": False, "author_replied": False}


def test_an_unknown_notification_is_not_found(client):
    response = client.post("/api/notifications/NTF-0404/reply", json={"text": "hi"}, headers=SRE)
    assert response.status_code == 404
