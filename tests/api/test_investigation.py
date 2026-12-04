"""Attribute, severity and the gated plan, from loading a scenario (PLAN.md sections 6.6, 6.7, 8.7)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.app import investigate
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def client(db):
    return TestClient(create_app(db_path=db))


def _incident(client, db, scenario="A", adapter="rules") -> dict:
    client.put("/api/settings", json={"reasoning_adapter": adapter}, headers=ENGINEER)
    client.post("/api/runs", json={"scenario": scenario}, headers=SRE)
    process_next_job(Store(db))
    [incident] = client.get("/api/incidents").json()
    return incident


def _types(client, incident) -> list[str]:
    return [e["event_type"] for e in client.get(f"/api/history/{incident['id']}").json()]


def test_a_is_attributed_to_the_setting_and_waits_for_approval(client, db):
    incident = _incident(client, db, "A")

    cause = incident["attribution"]["cause"]
    assert (cause["object_kind"], cause["object_name"]) == ("DestinationRule", "ledger-service")
    assert cause["field"].endswith("maxConnections")
    assert (cause["previous_value"], cause["current_value"]) == ("200", "20")
    assert incident["severity"]["level"] == "SEV-1"
    assert incident["burn"]["page"] is True
    assert incident["indicator"]["metrics_path"]["agrees"] is True
    assert incident["blast_radius"]["services"]
    assert incident["status"] == "AWAITING_APPROVAL"
    [action] = incident["plan"]["actions"]
    assert action["decision"] == "held"
    assert {g["gate"] for g in action["gates"]} >= {"human-recency", "autonomy-level", "approval"}
    types = _types(client, incident)
    assert {"cause_attributed", "severity_changed", "plan_proposed", "approval_requested", "agent_step"} <= set(types)


def test_the_agent_steps_can_be_replayed(client, db):
    incident = _incident(client, db, "A")

    steps = client.get(f"/api/incidents/{incident['id']}/trajectory").json()

    assert [s["step_no"] for s in steps] == sorted(s["step_no"] for s in steps)
    assert steps and all({"role", "tool", "guardrail_decisions", "at"} <= set(s) for s in steps)
    assert client.get("/api/incidents/INC-9999/trajectory").status_code == 404


def test_b_stays_attributed_with_no_plan_because_users_are_below_the_page(client, db):
    incident = _incident(client, db, "B")

    assert incident["severity"]["level"] == "SEV-2"
    assert incident["plan"] is None
    assert incident["status"] in ("ATTRIBUTED", "NEEDS_REVIEW")


def test_g_reports_the_controller_conflict(client, db):
    incident = _incident(client, db, "G")

    assert incident["flags"]["controller_conflict"] is True
    assert "action_refused" in _types(client, incident)


def test_h_escalates_instead_of_trying_again(client, db):
    incident = _incident(client, db, "H")

    assert incident["status"] == "ESCALATED"
    assert "incident_escalated" in _types(client, incident)


def test_h_names_our_own_failed_rollback_as_the_cause(client, db):
    incident = _incident(client, db, "H")

    assert incident["attribution"]["cause"]["object_name"] == "ledger-service"
    assert "platform's own earlier action" in incident["attribution"]["narrative"]
    assert incident["flags"]["unattributed"] is False


def test_h_runs_nothing_while_it_waits_for_review(client, db):
    incident = _incident(client, db, "H")

    assert incident["status"] in ("NEEDS_REVIEW", "ESCALATED")
    assert incident["plan"] is None or incident["plan"]["state"] == "escalated"


def test_when_the_model_is_unreachable_the_rules_answer_goes_to_review(client, db):
    incident = _incident(client, db, "A", adapter="llm")

    assert incident["flags"]["ai_unavailable"] is True
    assert incident["status"] == "NEEDS_REVIEW"
    assert incident["attribution"]["cause"]["object_name"] == "ledger-service"
    assert incident["attribution"]["produced_by"] == "rules"
    assert incident["plan"] is None
    assert "ai_unavailable" in _types(client, incident)


def test_a_looser_objective_changes_the_severity_of_an_open_incident(client, db):
    incident = _incident(client, db, "A")
    slo = client.get("/api/slo").json()
    slo["services"]["payments-api"]["objective"] = 0.9

    client.put("/api/slo", json=slo, headers=ENGINEER)

    after = client.get(f"/api/incidents/{incident['id']}").json()
    assert after["burn"]["page"] is False
    assert after["severity"]["level"] != "SEV-1"


@pytest.mark.parametrize("scenario", list("ABCDEFGH"))
def test_every_baseline_scenario_finishes_its_analysis(client, db, scenario):
    incident = _incident(client, db, scenario)

    assert client.get(f"/api/runs/{incident['run_id']}").json()["analysis"] == "done"
    assert incident["status"] != "DETECTED"


class _NoCredentials:
    name = "llm"

    def complete(self, request):
        raise TypeError("Could not resolve authentication method")


def test_any_failure_of_the_model_adapter_falls_back_to_the_rules(client, db, monkeypatch):
    monkeypatch.setattr(investigate, "make_reasoning", lambda config, **kwargs: _NoCredentials())

    incident = _incident(client, db, "A", adapter="llm")

    assert client.get(f"/api/runs/{incident['run_id']}").json()["analysis"] == "done"
    assert incident["status"] == "NEEDS_REVIEW"
    assert incident["flags"]["ai_unavailable"] is True
    assert incident["attribution"]["cause"]["object_name"] == "ledger-service"


def test_a_severity_change_records_both_levels_and_why(client, db):
    incident = _incident(client, db, "A")
    slo = client.get("/api/slo").json()
    slo["services"]["payments-api"]["objective"] = 0.99

    client.put("/api/slo", json=slo, headers=ENGINEER)

    last = [e for e in client.get(f"/api/history/{incident['id']}").json() if e["event_type"] == "severity_changed"][-1]
    assert (last["before"]["level"], last["after"]["level"]) == ("SEV-1", "SEV-2")
    assert last["actor"] == "rafi"
    assert "settings" in last["data"]["because"]


def test_a_cause_sent_to_review_is_not_recorded_as_declined(client, db):
    incident = _incident(client, db, "A", adapter="llm")  # the model is unreachable, the rules name a cause

    types = _types(client, incident)

    assert incident["attribution"]["status"] == "attributed"
    assert incident["status"] == "NEEDS_REVIEW"
    assert "cause_declined" not in types
    assert "status_changed" in types


def test_the_agent_steps_are_numbered_once_each_in_order(client, db):
    incident = _incident(client, db, "A", adapter="llm")

    steps = client.get(f"/api/incidents/{incident['id']}/trajectory").json()

    assert [s["step_no"] for s in steps] == list(range(1, len(steps) + 1))


def test_r_a_budget_breach_stops_the_agent_and_escalates_with_its_steps(client, db):
    incident = _incident(client, db, "A", adapter="fault")

    assert incident["status"] == "ESCALATED"
    types = _types(client, incident)
    assert "incident_escalated" in types
    assert "cause_attributed" in types
    trajectory = client.get(f"/api/incidents/{incident['id']}/trajectory").json()
    rejected = [g["layer"] for step in trajectory for g in step["guardrail_decisions"] if g["verdict"] == "reject"]
    assert {"output", "tool", "policy", "budget"} <= set(rejected)
    assert incident["plan"] is None
