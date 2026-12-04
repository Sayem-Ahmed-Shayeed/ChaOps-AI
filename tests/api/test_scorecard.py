"""GET /scorecard: the same checks as `make scorecard`, kept until a refresh."""

from __future__ import annotations

from fastapi.testclient import TestClient

from cha_bagan.api.main import create_app
from cha_bagan.api.routes import scorecard as route
from cha_bagan.scorecard.checks import Check


def test_the_scorecard_lists_every_check_with_totals(tmp_path, monkeypatch):
    calls = []

    def fake_checks():
        calls.append(1)
        return [Check("A", "corrected", "rate", "pass", "0.0142"), Check("A", "both", "verify", "todo")]

    monkeypatch.setattr(route, "run_checks", fake_checks)
    monkeypatch.setattr(route, "_last", None)
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))

    body = client.get("/api/scorecard").json()

    assert body["totals"] == {"pass": 1, "fail": 0, "todo": 1}
    assert body["checks"][0] == {"scenario": "A", "reading": "corrected", "name": "rate", "status": "pass", "detail": "0.0142"}
    assert body["ran_at"]
    client.get("/api/scorecard")
    assert len(calls) == 1
    client.get("/api/scorecard", params={"refresh": "true"})
    assert len(calls) == 2


def test_the_real_scorecard_has_no_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(route, "_last", None)
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))

    body = client.get("/api/scorecard").json()

    assert body["totals"]["fail"] == 0
    assert body["totals"]["pass"] > 0
