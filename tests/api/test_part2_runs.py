"""Part II runs through the platform: detect, attribute, severity. No plan yet."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    return TestClient(create_app(db_path=db))


def _analyse(client, db, scenario) -> dict:
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    response = client.post("/api/runs", json={"scenario": scenario}, headers=SRE)
    assert response.status_code == 201, response.text
    store = Store(db)
    process_next_job(store)
    run = client.get(f"/api/runs/{response.json()['run_id']}").json()
    assert run["analysis"] == "done", run["reason"]
    return run


def _incident(client, db, scenario) -> dict:
    [incident_id] = _analyse(client, db, scenario)["incident_ids"]
    return client.get(f"/api/incidents/{incident_id}").json()


def test_a_72_hour_run_opens_an_attributed_incident(client, db):
    incident = _incident(client, db, "I")

    assert incident["attribution"]["failure_mode"] == "pool_overflow"
    assert incident["attribution"]["cause"]["change_event"]
    assert incident["status"] in ("ATTRIBUTED", "NEEDS_REVIEW")
    assert incident["severity"]["level"].startswith("SEV-")
    assert incident["indicator"]["user_visible"]["errors"] > 0
    assert incident["indicator"]["path"] == "metrics"
    assert all(tier["evaluable"] for tier in incident["burn"]["tiers"])
    assert incident["plan"] is None


def test_the_counters_behind_a_72_hour_run_can_be_listed(client, db):
    run = _analyse(client, db, "I")

    page = client.get("/api/observations", params={"run_id": run["run_id"], "kind": "counters", "limit": 5}).json()

    assert page["total"] > 0
    assert len(page["items"]) <= 5
    assert {"name", "labels", "type", "values"} <= set(page["items"][0])


def test_a_quiet_run_opens_no_incident_and_says_why(client, db):
    run = _analyse(client, db, "J")

    assert run["incident_ids"] == []
    assert run["reason"]


def test_insufficient_evidence_goes_to_review_with_what_is_missing(client, db):
    incident = _incident(client, db, "P")

    assert incident["status"] == "NEEDS_REVIEW"
    assert incident["attribution"]["missing_evidence"]
    assert incident["plan"] is None


def test_confirming_a_72_hour_cause_proposes_no_plan_yet(client, db):
    incident = _incident(client, db, "I")
    if incident["status"] != "NEEDS_REVIEW":
        pytest.skip("already attributed")
    client.post(f"/api/incidents/{incident['id']}/attribution", json={"decision": "confirm"}, headers=SRE)

    assert client.get(f"/api/incidents/{incident['id']}").json()["plan"] is None


def test_a_settings_change_keeps_the_72_hour_measurement(client, db):
    before = _incident(client, db, "I")
    slo = client.get("/api/slo").json()

    assert client.put("/api/slo", json=slo, headers=ENGINEER).status_code == 200

    after = client.get(f"/api/incidents/{before['id']}").json()
    assert after["indicator"] == before["indicator"]
    assert after["severity"] == before["severity"]


def test_every_part2_file_and_variant_loads_and_analyses(client, db):
    ids = [s["id"] for s in client.get("/api/scenarios").json() if s["id"] != "R" and s["reading"] is None]

    for scenario in ids:
        _analyse(client, db, scenario)

    assert len(ids) > 12


def test_the_blast_radius_of_a_72_hour_run_agrees_with_what_users_saw(client, db):
    incident = _incident(client, db, "I")

    visible = incident["indicator"]["user_visible"]
    blast = incident["blast_radius"]
    assert (blast["user_visible"]["requests"], blast["user_visible"]["errors"]) == (visible["total"], visible["errors"])
    roles = {s["service"]: s["role"] for s in blast["services"]}
    assert roles["gateway-edge"] == "affected"
    assert any(edge["state"] == "failing" for edge in blast["topology"]["edges"])
