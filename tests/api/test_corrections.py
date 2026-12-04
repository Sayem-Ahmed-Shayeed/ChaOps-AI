"""R14: a reviewer's decision on a cause is kept and reused by the next run that meets the same change."""

from __future__ import annotations

from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app.corrections import stored
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


def _load(client: TestClient, db, scenario: str) -> dict:
    run = client.post("/api/runs", json={"scenario": scenario, "reading": "corrected"}, headers=SRE).json()["run_id"]
    process_next_job(Store(db))
    [incident_id] = client.get(f"/api/runs/{run}").json()["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def _reasons(incident: dict) -> str:
    return " ".join((incident["attribution"].get("intent") or {}).get("reasons") or [])


def test_a_declined_cause_is_cited_by_the_next_run_of_the_same_change(tmp_path):
    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    first = _load(client, db, "B")
    assert "COR-" not in _reasons(first)

    response = client.post(
        f"/api/incidents/{first['id']}/attribution",
        json={"decision": "decline", "note": "the canary owner already rolled it back"},
        headers=SRE,
    )
    assert response.status_code == 200, response.text
    [correction] = stored(Store(db))
    assert (correction.id, correction.decision, correction.incident_id) == ("COR-0001", "decline", first["id"])
    assert correction.change_ref == first["attribution"]["cause"]["change_event"]

    second = _load(client, db, "B")
    assert "earlier operator correction COR-0001" in _reasons(second)
    assert "the canary owner already rolled it back" in _reasons(second)


def test_a_refused_decision_is_not_kept(tmp_path):
    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    held = _load(client, db, "A")  # awaiting approval: a cause can no longer be declined

    response = client.post(f"/api/incidents/{held['id']}/attribution", json={"decision": "decline"}, headers=SRE)

    assert response.status_code >= 400
    assert stored(Store(db)) == []

