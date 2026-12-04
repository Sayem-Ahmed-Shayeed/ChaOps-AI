"""R3: blast radius, amplification and severity (PLAN.md sections 6.3, 6.5, 12.8)."""

from __future__ import annotations

import json

import pytest

from cha_bagan.core.models import ServiceRole, SeverityLevel
from cha_bagan.paths import ACCEPTANCE_DIR

from .brain import run

SPEC = {case["id"]: case for case in json.loads((ACCEPTANCE_DIR / "cases-part1.json").read_text(encoding="utf-8"))["cases"]}
SEVERITY = {"A": "SEV-1", "B": "SEV-2", "C": "SEV-2", "D": "SEV-1", "E": "SEV-2", "F": "SEV-1", "G": "SEV-1", "H": "SEV-1"}


@pytest.mark.parametrize("scenario", list("ABCDEFGH"))
def test_severity_matches_section_6_3(scenario: str) -> None:
    severity = run(scenario).severity
    assert severity.level.value == SEVERITY[scenario], severity.reason
    assert severity.reason


def test_a_roles_routes_and_map() -> None:
    blast = run("A").blast
    roles = {s.service: s.role for s in blast.services}
    assert roles["payments-api"] is ServiceRole.VICTIM
    assert roles["ledger-service"] is ServiceRole.CONSTRAINED
    assert roles["gateway-edge"] is ServiceRole.AFFECTED
    assert roles["kyc-service"] is ServiceRole.UNAFFECTED
    assert roles["fx-rates-cache"] is ServiceRole.OFF_PATH
    assert {(r.route, r.requests, r.errors) for r in blast.routes} == {
        ("/v1/payments/charge", 20988, 2993), ("/v1/payments/status", 6040, 862), ("/v1/payments/refund", 2972, 405)}
    pinned = [e for e in blast.topology.edges if e.pinned_object]
    assert [(e.source, e.target, e.state, e.pinned_object) for e in pinned] == [
        ("payments-api", "ledger-service", "failing", "DestinationRule/ledger-service")]


def test_off_path_services_never_join_the_radius() -> None:
    for scenario in "ABCDEFGH":
        roles = {s.service: s.role for s in run(scenario).blast.services}
        for service in ("fx-rates-cache", "settlement-service", "notification-service"):
            assert roles[service] is ServiceRole.OFF_PATH


def test_d_shows_both_amplification_readings_and_the_counters() -> None:
    blast = run("D").blast
    expected = SPEC["D"]
    amp = blast.amplification
    assert amp.part1_factor == expected["part1"]["amplification_factor"]
    assert amp.attempts_per_failed_request == expected["corrected"]["attempts_per_failed_request"]
    assert amp.load_amplification == pytest.approx(expected["corrected"]["load_amplification"])
    assert blast.internal.error_rate == pytest.approx(expected["corrected"]["failed_attempt_rate"], abs=0.001)
    assert set(amp.counters.values()) == set(expected["metrics"].values())
    assert blast.user_visible.error_rate == pytest.approx(0.04)  # the budget is charged on this, not the internal rate


def test_e_is_one_pod() -> None:
    brain = run("E")
    assert brain.blast.pods == ["payments-api-7d9f8c6b5-x4k2p"]
    assert "one pod" in brain.severity.reason


def test_b_reports_the_canary_health_too() -> None:
    assert "4,242" in run("B").severity.reason


def test_c_reports_the_shed_rate() -> None:
    assert "30%" in run("C").severity.reason


def test_error_count_alone_never_sets_severity() -> None:
    # B has 4,260 raw errors, like A, and is still SEV-2: the users are fine.
    assert run("B").sli.raw.errors == run("A").sli.raw.errors
    assert run("B").severity.level is SeverityLevel.SEV2
