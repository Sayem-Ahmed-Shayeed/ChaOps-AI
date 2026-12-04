"""The Observe stage, the worker and the incident read endpoints (PLAN.md sections 7.1, 7.3, 9.3)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    return TestClient(create_app(db_path=db))


def _analyse(client, db, scenario="A") -> str:
    run_id = client.post("/api/runs", json={"scenario": scenario}, headers=SRE).json()["run_id"]
    assert process_next_job(Store(db)) is True
    return run_id


def test_the_worker_opens_an_incident_with_the_measured_indicator(client, db):
    run_id = _analyse(client, db)

    run = client.get(f"/api/runs/{run_id}").json()
    assert run["analysis"] == "done"
    assert run["incident_ids"] == ["INC-0001"]
    incident = client.get("/api/incidents/INC-0001").json()
    assert incident["run_id"] == run_id
    assert incident["status"] != "DETECTED"
    assert incident["service"] == "payments-api"
    assert incident["summary"] == "payments-api: 14.2% of user requests failing"
    assert incident["indicator"]["user_visible"]["errors"] == 4260
    assert incident["indicator"]["user_visible"]["total"] == 30000
    assert incident["indicator"]["window"]["start"] == "2026-12-02T20:00:00Z"
    assert incident["labels"]["indicator"] == "measured"
    assert incident["opened_at"].endswith("Z")
    assert incident["scenario_now"].endswith("Z")
    assert set(incident["severity"]) == {"level", "reason", "threshold_shown"}


def test_the_incident_list_has_the_fields_the_board_reads_and_filters(client, db):
    _analyse(client, db)

    [row] = client.get("/api/incidents").json()

    assert {"id", "run_id", "summary", "service", "status", "severity", "opened_at", "reading"} <= set(row)
    assert len(client.get(f"/api/incidents?status={row['status']}&service=payments-api").json()) == 1
    assert client.get("/api/incidents?status=RESOLVED").json() == []
    assert client.get("/api/incidents?service=ledger-service").json() == []


def test_detection_is_written_to_history(client, db):
    _analyse(client, db)

    events = client.get("/api/history/INC-0001").json()

    assert [e["event_type"] for e in events][:2] == ["incident_detected", "indicator_computed"]
    assert all(e["incident_id"] == "INC-0001" and e["role"] == "auto_agent" for e in events)


def test_analysing_a_run_again_opens_no_second_incident(client, db):
    run_id = _analyse(client, db)
    store = Store(db)
    store.enqueue_job("analysis", run_id, at=store.incident_events("INC-0001")[0].at)  # a retried job

    before = len(client.get("/api/history/INC-0001").json())

    process_next_job(store)

    assert len(client.get("/api/incidents").json()) == 1
    assert len(client.get("/api/history/INC-0001").json()) == before


def test_a_run_within_its_objective_says_why_there_is_no_incident(client, db):
    slo = client.get("/api/slo").json()
    slo["services"]["payments-api"]["objective"] = 0.5
    client.put("/api/slo", json=slo, headers={"X-Role": "platform_engineer"})
    run_id = _analyse(client, db, "A")

    run = client.get(f"/api/runs/{run_id}").json()

    assert run["incident_ids"] == []
    assert "within the objective" in run["reason"]


def test_a_failing_job_is_marked_failed_with_its_reason(client, db):
    store = Store(db)
    store.enqueue_job("analysis", "RUN-9999", at=__import__("datetime").datetime.now().astimezone())

    assert process_next_job(store) is True

    assert store.job_status("RUN-9999") == "failed"
    assert process_next_job(store) is False


def test_evidence_opens_one_record_of_one_run(client, db):
    run_id = _analyse(client, db)

    revision = client.get(f"/api/evidence/{run_id}/CFG-014").json()
    request = client.get(f"/api/evidence/{run_id}/REQ-00001").json()

    assert revision["id"] == "CFG-014"
    assert request["id"] == "REQ-00001"
    assert client.get(f"/api/evidence/{run_id}/NOPE-1").status_code == 404
    assert client.get("/api/evidence/RUN-9999/CFG-014").status_code == 404


@pytest.mark.parametrize("path", ["/api/incidents/INC-9999", "/api/history/INC-9999"])
def test_unknown_ids_are_not_found(client, path):
    response = client.get(path)

    assert response.status_code == 404
    assert response.json()["error"] == "NOT_FOUND"
