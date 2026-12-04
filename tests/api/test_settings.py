"""GET and PUT /api/slo and /api/settings (PLAN.md sections 6.2, 7.1 and 12.10)."""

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


def _analyse(client, db, scenario="A") -> None:
    client.post("/api/runs", json={"scenario": scenario}, headers=SRE)
    process_next_job(Store(db))


def test_the_slo_starts_as_the_file(client):
    slo = client.get("/api/slo").json()

    assert slo["services"]["payments-api"]["objective"] == 0.999
    assert [rule["id"] for rule in slo["exclusions"]] == ["canary-route", "mesh-local-rate-limit", "retried-attempt"]
    assert all("metric_match" in rule for rule in slo["exclusions"])


def test_a_new_slo_is_kept_across_a_restart_and_written_to_history(client, db):
    slo = client.get("/api/slo").json()
    slo["services"]["payments-api"]["objective"] = 0.99

    response = client.put("/api/slo", json=slo, headers=ENGINEER)

    assert response.status_code == 200
    restarted = TestClient(create_app(db_path=db))
    assert restarted.get("/api/slo").json()["services"]["payments-api"]["objective"] == 0.99
    [event] = restarted.get("/api/history/slo").json()
    assert (event["event_type"], event["actor"], event["role"]) == ("config_changed", "rafi", "platform_engineer")


def test_changing_the_exclusions_recomputes_open_incidents_from_stored_data(client, db):
    _analyse(client, db, "B")
    before = client.get("/api/incidents/INC-0001").json()
    slo = client.get("/api/slo").json()
    for rule in slo["exclusions"]:
        rule["enabled"] = False

    client.put("/api/slo", json=slo, headers=ENGINEER)

    after = client.get("/api/incidents/INC-0001").json()
    assert after["indicator"]["user_visible"] == after["indicator"]["raw"]
    assert after["indicator"]["user_visible"] != before["indicator"]["user_visible"]
    assert after["version"] == before["version"] + 1
    assert after["summary"] == "payments-api: 14.2% of user requests failing"
    assert client.get("/api/history/INC-0001").json()[-1]["event_type"] == "indicator_computed"


@pytest.mark.parametrize(
    "break_it",
    [
        lambda slo: slo["services"]["payments-api"].update(objective=1.0),
        lambda slo: slo["services"]["payments-api"].update(objective="high"),
        lambda slo: slo["exclusions"][0].update(match={"not_a_field": True}),
        lambda slo: slo.update(services=[]),
    ],
)
def test_a_broken_slo_is_refused_and_the_last_good_one_stays(client, break_it):
    good = client.get("/api/slo").json()
    broken = client.get("/api/slo").json()
    break_it(broken)

    response = client.put("/api/slo", json=broken, headers=ENGINEER)

    assert response.status_code == 422
    assert client.get("/api/slo").json() == good


def test_only_a_platform_engineer_may_change_the_slo(client):
    response = client.put("/api/slo", json=client.get("/api/slo").json(), headers=SRE)

    assert response.status_code == 403
    assert "platform_engineer" in response.json()["detail"]


def test_settings_start_from_the_config_files(client):
    settings = client.get("/api/settings").json()

    assert settings["reading"] == "corrected"
    assert settings["kill_switch"] is False
    assert settings["autonomy_per_action"]["roll_back"] == "L2"
    assert settings["telemetry_adapter"] == "fixture"
    assert settings["language"] == "en"


def test_an_sre_may_press_the_kill_switch(client):
    settings = client.get("/api/settings").json() | {"kill_switch": True}

    response = client.put("/api/settings", json=settings, headers=SRE)

    assert response.status_code == 200
    assert response.json()["kill_switch"] is True
    assert client.get("/api/settings").json()["kill_switch"] is True
    types = [event["event_type"] for event in client.get("/api/history/settings").json()]
    assert types == ["config_changed", "kill_switch_changed"]


def test_an_sre_may_not_change_other_settings(client):
    response = client.put("/api/settings", json={"language": "bn"}, headers=SRE)

    assert response.status_code == 403
    assert client.get("/api/settings").json()["language"] == "en"


def test_the_reading_and_assumption_are_part_of_the_slo(client):
    client.put("/api/settings", json={"long_window_assumption": "clean_before"}, headers=ENGINEER)

    assert client.get("/api/slo").json()["long_window_assumption"] == "clean_before"


@pytest.mark.parametrize(
    ("patch", "named"),
    [
        ({"autonomy_default": "L9"}, "autonomy_default"),
        ({"autonomy_per_action": {"roll_back": "high"}}, "autonomy_per_action"),
        ({"kill_switch": "yes"}, "kill_switch"),
        ({"telemetry_adapter": "live"}, "telemetry_adapter"),
        ({"colour": "green"}, "colour"),
    ],
)
def test_a_bad_setting_is_refused_by_name(client, patch, named):
    before = client.get("/api/settings").json()

    response = client.put("/api/settings", json=patch, headers=ENGINEER)

    assert response.status_code == 422
    assert named in response.json()["detail"]
    assert client.get("/api/settings").json() == before
