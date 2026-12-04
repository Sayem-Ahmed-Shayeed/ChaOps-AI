"""The API skeleton: health, readiness, the scenario catalogue and the error shape (PLAN.md section 7)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.api import errors
from cha_bagan.api.identity import Identity, check_role
from cha_bagan.api.main import app
from cha_bagan.core.models import Role

client = TestClient(app)


def test_health() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_reports_its_checks() -> None:
    response = client.get("/api/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["checks"]["fixtures"] == "ok"


def test_ready_shows_the_database_the_worker_heartbeat_and_the_ai_breaker(tmp_path) -> None:
    from datetime import UTC, datetime, timedelta

    from cha_bagan.adapters.store.sqlite import Store
    from cha_bagan.api.main import create_app
    from cha_bagan.app.live_state import LLM_BREAKER_KEY
    from cha_bagan.worker.__main__ import beat

    db = tmp_path / "platform.db"
    fresh = TestClient(create_app(db_path=db))

    checks = fresh.get("/api/ready").json()["checks"]
    assert checks["db"] == "ok"
    assert checks["worker_heartbeat_age_s"] is None  # no worker has started
    assert checks["llm_breaker"] == "closed"

    store = Store(db)
    beat(store)
    store.put_state(LLM_BREAKER_KEY, {"state": "open"}, datetime.now(UTC) - timedelta(seconds=5))
    checks = fresh.get("/api/ready").json()["checks"]
    assert 0 <= checks["worker_heartbeat_age_s"] < 5
    assert checks["llm_breaker"] == "open"


def test_the_catalogue_lists_both_readings_and_the_advanced_scenarios() -> None:
    items = client.get("/api/scenarios").json()
    keys = {(item["id"], item["reading"]) for item in items}
    for letter in "ABCDEFGH":
        assert (letter, "part1") in keys
        assert (letter, "corrected") in keys
    assert ("I", None) in keys
    assert ("R", None) in keys
    assert any(item["part"] == "variant" for item in items)


def test_an_unknown_route_uses_the_error_shape() -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert set(response.json()) == {"error", "message", "detail"}
    assert response.json()["error"] == "NOT_FOUND"


def test_whoami_reads_the_identity_headers() -> None:
    response = client.get("/api/whoami", headers={"X-Actor": "sumaiya", "X-Role": "sre"})
    assert response.json() == {"actor": "sumaiya", "role": "sre"}
    assert client.get("/api/whoami").json() == {"actor": "anonymous", "role": "manager"}


def test_an_unknown_role_is_a_validation_error_that_names_the_field() -> None:
    response = client.get("/api/whoami", headers={"X-Role": "boss"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "VALIDATION_ERROR"
    assert "X-Role" in body["detail"]


def test_a_forbidden_role_is_told_which_role_is_required() -> None:
    with pytest.raises(errors.ApiError) as info:
        check_role(Identity("someone", Role.MANAGER), (Role.SRE, Role.PLATFORM_ENGINEER))
    assert info.value.status == 403
    assert "sre or platform_engineer" in info.value.detail


def test_the_409_errors_stay_distinguishable() -> None:
    conflicts = [
        errors.approval_required((Role.SRE,)),
        errors.invalid_transition("ATTRIBUTED", "approved"),
        errors.recent_human_change("farhana.akter", "01:55", "held"),
        errors.controller_conflict("argocd", "infra/mesh"),
        errors.verification_required(),
        errors.idempotency_key_reused("ACT-0001"),
        errors.kill_switch_on(),
    ]
    assert all(error.status == 409 for error in conflicts)
    assert len({error.code for error in conflicts}) == len(conflicts)
