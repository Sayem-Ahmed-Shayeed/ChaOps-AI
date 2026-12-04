"""Any API copy can serve any request: they share the store (R17, PLAN.md section 12.5)."""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app import commands
from cha_bagan.worker.jobs import process_next_action, process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


def test_the_same_action_sent_to_two_copies_at_once_runs_once(tmp_path, monkeypatch):
    db = tmp_path / "platform.db"
    copies = [TestClient(create_app(db_path=db)) for _ in range(2)]
    first = copies[0]
    first.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    run_id = first.post("/api/runs", json={"scenario": "A"}, headers=SRE).json()["run_id"]
    process_next_job(Store(db))
    [incident_id] = first.get(f"/api/runs/{run_id}").json()["incident_ids"]
    plan = first.get(f"/api/incidents/{incident_id}").json()["plan"]
    action = plan["actions"][0]
    approval = {"plan_id": plan["id"], "action_id": action["id"], "decision": "approve",
                "action_hash": action["action_hash"], "rationale": "checked"}
    assert first.post(f"/api/incidents/{incident_id}/approvals", json=approval, headers=SRE).status_code == 200

    # Hold both requests after their checks, so neither has seen the other when they come to write
    both_checked = threading.Barrier(2, timeout=10)
    check = commands.check_runnable

    def check_then_wait(*args):
        check(*args)
        both_checked.wait()

    monkeypatch.setattr(commands, "check_runnable", check_then_wait)
    body = {"plan_id": plan["id"], "action_id": action["id"], "idempotency_key": action["idempotency_key"]}
    answers = []

    def send(copy):
        answers.append(copy.post(f"/api/incidents/{incident_id}/actions", json=body, headers=SRE))

    threads = [threading.Thread(target=send, args=(copy,)) for copy in copies]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert [answer.status_code for answer in answers] == [202, 202]
    assert sorted(answer.json()["replayed"] for answer in answers) == [False, True]
    store = Store(db)
    assert process_next_action(store) is True
    assert process_next_action(store) is False
    types = [event["event_type"] for event in first.get(f"/api/history/{incident_id}").json()]
    assert (types.count("action_executed"), types.count("action_replayed")) == (1, 1)
