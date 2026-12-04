"""GET /ready says where 72-hour telemetry comes from, instead of always "fixture"."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.adapters.telemetry_live.store import STATE_KEY
from cha_bagan.api.main import create_app

ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


def _telemetry(client: TestClient) -> str:
    return client.get("/api/ready").json()["checks"]["telemetry"]


def test_ready_reports_the_telemetry_source(tmp_path):
    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    assert _telemetry(client) == "fixture"

    client.put("/api/settings", json={"telemetry_adapter": "live"}, headers=ENGINEER)
    assert _telemetry(client) == "live"

    problem = {"source": "fixture (live stack unreachable)", "problem": "prometheus: connection refused"}
    Store(db).put_state(STATE_KEY, problem, datetime.now(UTC))
    assert _telemetry(client) == "fixture (live stack unreachable)"

    client.put("/api/settings", json={"telemetry_adapter": "fixture"}, headers=ENGINEER)
    assert _telemetry(client) == "fixture"
