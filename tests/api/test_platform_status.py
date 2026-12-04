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
