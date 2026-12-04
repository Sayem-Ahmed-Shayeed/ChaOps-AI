"""POST /judge/seed: a new seed from the organisers' generator, and every check run on it."""

from __future__ import annotations

from fastapi.testclient import TestClient

from cha_bagan.api.main import create_app
from cha_bagan.api.routes import judge


def test_a_new_seed_changes_the_data_and_every_check_still_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "JUDGE_DIR", tmp_path / "judge")
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))

    response = client.post("/api/judge/seed", json={"seed": 7})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["seed"] == 7
    assert body["data"]["changed"] > 0
    assert body["totals"]["fail"] == 0, body["failed"]
    assert body["totals"]["pass"] > 0
    assert (tmp_path / "judge" / "seed-7" / "index.json").is_file()


def test_a_bad_seed_uses_the_error_shape(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))

    response = client.post("/api/judge/seed", json={"seed": -1})

    assert response.status_code == 422
    assert {"error", "message", "detail"} <= set(response.json())


def test_only_one_seed_runs_at_a_time(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "platform.db"))
    judge._lock.acquire()
    try:
        response = client.post("/api/judge/seed", json={"seed": 8})
    finally:
        judge._lock.release()

    assert response.status_code == 409
    assert response.json()["error"] == "JUDGE_BUSY"
