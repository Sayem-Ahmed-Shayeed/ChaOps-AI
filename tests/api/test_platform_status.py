"""GET /platform: this API copy, the database and the job queue."""

from __future__ import annotations

import os

from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}


def test_a_fresh_platform_reports_itself_and_an_empty_queue(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))

    body = client.get("/api/platform").json()

    assert body["api"]["pid"] == os.getpid()
    assert body["api"]["uptime_s"] >= 0
    assert body["db"]["ok"] is True
    assert body["db"]["size_bytes"] > 0
    assert body["queue"] == {"queued": 0, "running": 0, "done": 0, "failed": 0, "oldest_queued_age_s": None}


def test_a_waiting_job_shows_in_the_queue_until_the_worker_takes_it(tmp_path):
    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    client.post("/api/runs", json={"scenario": "B"}, headers=SRE)

    waiting = client.get("/api/platform").json()["queue"]
    assert waiting["queued"] == 1
    assert waiting["oldest_queued_age_s"] is not None and waiting["oldest_queued_age_s"] >= 0

    process_next_job(Store(db))

    after = client.get("/api/platform").json()["queue"]
    assert after["queued"] == 0
    assert after["done"] + after["failed"] == 1
    assert after["oldest_queued_age_s"] is None


def _alerts(client) -> dict[str, dict]:
    return {a["name"]: a for a in client.get("/api/alerts").json()["alerts"]}


def test_three_alerts_and_none_fires_on_a_quiet_platform(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))

    alerts = _alerts(client)

    assert set(alerts) == {"page_threshold_crossed", "worker_stalled", "our_action_reverted"}
    assert not any(a["firing"] for a in alerts.values())


def test_the_dead_mans_switch_fires_on_an_old_heartbeat_and_clears_on_a_new_one(tmp_path):
    from datetime import UTC, datetime, timedelta

    from cha_bagan.app.live_state import HEARTBEAT_KEY
    from cha_bagan.worker.__main__ import beat

    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    store = Store(db)
    store.put_state(HEARTBEAT_KEY, {"pid": 1}, datetime.now(UTC) - timedelta(seconds=90))

    assert _alerts(client)["worker_stalled"]["firing"] is True
    beat(store)
    assert _alerts(client)["worker_stalled"]["firing"] is False

    history = client.get("/api/alerts").json()["history"]
    assert [h["state"] for h in history if h["alert"] == "worker_stalled"] == ["cleared", "firing"]


def test_a_paging_incident_fires_the_page_alert(tmp_path):
    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers={"X-Actor": "r", "X-Role": "platform_engineer"})
    client.post("/api/runs", json={"scenario": "A"}, headers=SRE)
    process_next_job(Store(db))

    page = _alerts(client)["page_threshold_crossed"]

    assert page["firing"] is True
    assert "INC-" in page["detail"]


def test_metrics_are_in_the_prometheus_text_format(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    client.get("/api/health")

    response = client.get("/api/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    text = response.text
    assert "# TYPE chabagan_up gauge" in text and "\nchabagan_up 1\n" in text
    assert 'chabagan_http_requests_total{method="GET",route="/health",code="200"}' in text
    assert 'chabagan_alert_firing{alert="worker_stalled"} 0' in text
    assert 'chabagan_llm_breaker_state{state="closed"} 1' in text
    assert 'chabagan_jobs{status="queued"} 0' in text


def test_percentiles_use_the_nearest_rank():
    from cha_bagan.api.telemetry import percentile

    values = [float(v) for v in range(1, 101)]  # 1 to 100 ms
    assert percentile(values, 50) == 50
    assert percentile(values, 80) == 80
    assert percentile(values, 95) == 95
    assert percentile([7.0], 95) == 7.0
    assert percentile([1.0, 2.0, 3.0, 40.0], 80) == 40.0  # 80% of 4 is 3.2, so the 4th value


def test_the_platform_reports_api_latency_percentiles(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    for _ in range(5):
        client.get("/api/health")

    latency = client.get("/api/platform").json()["http"]["latency"]

    assert latency["window"] >= 5
    assert 0 <= latency["p50_ms"] <= latency["p80_ms"] <= latency["p95_ms"] <= latency["p99_ms"] <= latency["max_ms"]
    metrics = client.get("/api/metrics").text
    assert 'chabagan_http_latency_seconds{quantile="0.95"}' in metrics
    assert 'chabagan_http_latency_seconds{quantile="0.8"}' in metrics
