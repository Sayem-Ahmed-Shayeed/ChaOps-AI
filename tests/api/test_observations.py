"""GET /api/services, /api/observations, /api/revisions, and detection of an unready pod (PLAN.md 7.1, 13 E)."""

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


def _analyse(client, db, scenario="A") -> str:
    run_id = client.post("/api/runs", json={"scenario": scenario}, headers=SRE).json()["run_id"]
    process_next_job(Store(db))
    return run_id


def test_services_show_the_owner_and_the_edge_path(client, db):
    run_id = _analyse(client, db)

    services = {s["id"]: s for s in client.get(f"/api/services?run_id={run_id}").json()}

    assert services["payments-api"] == {"id": "payments-api", "owner": "TEAM-PAYMENTS", "edge_path": True}
    assert services["fx-rates-cache"]["edge_path"] is False


def test_requests_are_paged_and_filtered_by_outcome(client, db):
    run_id = _analyse(client, db)

    page = client.get(f"/api/observations?run_id={run_id}&kind=requests&outcome=error&limit=5&offset=5").json()

    assert (page["total"], page["limit"], page["offset"], len(page["items"])) == (4260, 5, 5, 5)
    assert all(item["outcome"] == "error" for item in page["items"])


def test_the_requests_a_rule_removed_can_be_listed(client, db):
    run_id = _analyse(client, db, "D")

    page = client.get(f"/api/observations?run_id={run_id}&kind=requests&rule=retried-attempt&limit=3").json()

    assert page["total"] == 2400
    assert all(item["attempt_number"] > 1 for item in page["items"])
    assert client.get(f"/api/observations?run_id={run_id}&rule=no-such-rule").status_code == 404


@pytest.mark.parametrize(("kind", "total"), [("metrics", 8), ("logs", 3), ("spans", 5), ("revisions", 3), ("changes", 0)])
def test_every_kind_of_record_can_be_read(client, db, kind, total):
    run_id = _analyse(client, db)

    page = client.get(f"/api/observations?run_id={run_id}&kind={kind}").json()

    assert (page["total"], len(page["items"])) == (total, total)


def test_bad_observation_queries_use_the_error_shape(client, db):
    run_id = _analyse(client, db)

    assert client.get(f"/api/observations?run_id={run_id}&kind=secrets").status_code == 422
    assert client.get(f"/api/observations?run_id={run_id}&limit=100000").status_code == 422
    assert client.get("/api/observations?run_id=RUN-9999").status_code == 404
    assert client.get("/api/services?run_id=RUN-9999").status_code == 404


def test_revisions_can_be_read_by_path(client, db):
    run_id = _analyse(client, db)

    every = client.get(f"/api/revisions?run_id={run_id}").json()
    one = client.get(f"/api/revisions?run_id={run_id}&path={every[0]['path']}").json()

    assert one and all(r["path"] == every[0]["path"] and r["author"] and r["message"] for r in one)


def test_an_unready_pod_opens_an_incident_even_within_the_objective(client, db):
    _analyse(client, db, "E")

    [incident] = client.get("/api/incidents").json()

    assert incident["service"] == "payments-api"
    assert "payments-api-7d9f8c6b5-x4k2p is not ready" in incident["summary"]
    assert incident["indicator"]["user_visible"]["errors"] == 12


def test_recomputing_keeps_the_pod_in_the_summary(client, db):
    _analyse(client, db, "E")

    client.put("/api/slo", json=client.get("/api/slo").json(), headers=ENGINEER)

    [incident] = client.get("/api/incidents").json()
    assert "is not ready" in incident["summary"]


def test_the_requests_behind_the_user_visible_rate_can_be_listed(client, db):
    run_id = _analyse(client, db, "B")

    every = client.get(f"/api/observations?run_id={run_id}&rule=counted&limit=1").json()
    failed = client.get(f"/api/observations?run_id={run_id}&rule=counted&outcome=error&limit=100").json()

    assert (every["total"], failed["total"]) == (25758, 18)
    assert all(not item["is_canary"] for item in failed["items"])
