"""POST and GET /api/runs (PLAN.md sections 7.1 and 7.2)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.api.main import create_app

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    return TestClient(create_app(db_path=db))


def _load(client, scenario="A", reading="corrected", headers=SRE):
    return client.post("/api/runs", json={"scenario": scenario, "reading": reading}, headers=headers)


def test_loading_a_scenario_stores_a_run_and_queues_its_analysis(client):
    response = _load(client)

    assert response.status_code == 201
    assert response.json() == {"run_id": "RUN-0001", "status": "queued"}
    run = client.get("/api/runs/RUN-0001").json()
    assert run["scenario"] == "A"
    assert run["reading"] == "corrected"
    assert run["source_file"] == "corrected/scenario-A.compact.json"
    assert run["window_start"].endswith("Z")
    assert run["counts"]["requests"] == 30000
    assert run["analysis"] == "queued"
    assert run["incident_ids"] == []


def test_without_a_reading_the_configured_one_is_used(client):
    run_id = client.post("/api/runs", json={"scenario": "A"}, headers=SRE).json()["run_id"]

    assert client.get(f"/api/runs/{run_id}").json()["reading"] == "corrected"


def test_runs_are_listed_and_survive_a_restart(client, db):
    _load(client, "A")
    _load(client, "B", "part1")

    after_restart = TestClient(create_app(db_path=db)).get("/api/runs").json()

    assert [(run["run_id"], run["scenario"], run["reading"]) for run in after_restart] == [
        ("RUN-0001", "A", "corrected"),
        ("RUN-0002", "B", "part1"),
    ]


def test_an_unknown_scenario_is_not_found_and_nothing_is_stored(client):
    response = _load(client, "Z")

    assert response.status_code == 404
    assert response.json()["error"] == "NOT_FOUND"
    assert client.get("/api/runs").json() == []


def test_a_scenario_without_a_loader_yet_is_refused_plainly(client):
    response = _load(client, "I")

    assert response.status_code == 422
    assert "scenario" in response.json()["detail"]


def test_a_missing_field_names_itself(client):
    response = client.post("/api/runs", json={}, headers=SRE)

    assert response.status_code == 422
    assert "scenario" in response.json()["detail"]


def test_a_read_only_role_may_not_load_a_run(client):
    response = _load(client, headers={"X-Role": "manager"})

    assert response.status_code == 403
    assert "sre or platform_engineer" in response.json()["detail"]


def test_an_unknown_run_is_not_found(client):
    response = client.get("/api/runs/RUN-9999")

    assert response.status_code == 404
    assert "RUN-9999" in response.json()["detail"]
