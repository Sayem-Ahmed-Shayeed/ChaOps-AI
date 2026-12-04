"""R1: the indicator on every Part I fixture, checked against the organisers' acceptance file."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from cha_bagan.adapters.config_files import load_slo
from cha_bagan.core.config import ExclusionRule
from cha_bagan.core.models import Outcome, RequestObservation
from cha_bagan.core.sli import compute_sli
from cha_bagan.paths import ACCEPTANCE_DIR, fixtures_dir
from cha_bagan.scorecard.checks import check_part1_case

SPEC = json.loads((ACCEPTANCE_DIR / "cases-part1.json").read_text(encoding="utf-8"))
CONFIG = load_slo()
T0 = datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)

CANARY = ExclusionRule("canary-route", True, {"is_canary": True})
RATE_LIMIT = ExclusionRule("mesh-local-rate-limit", True, {"mesh_rejected": True})
RETRY = ExclusionRule("retried-attempt", True, {"attempt_number_gt": 1})


def request(outcome: str = "success", attempt: int = 1, canary: bool = False, rejected: bool = False) -> RequestObservation:
    return RequestObservation(
        id="REQ-00001",
        ts=T0,
        route="/v1/payments/charge",
        service="payments-api",
        outcome=Outcome(outcome),
        attempt_number=attempt,
        is_canary=canary,
        mesh_rejected=rejected,
        latency_ms=10,
    )


@pytest.mark.parametrize("reading", ["part1", "corrected"])
@pytest.mark.parametrize("case", SPEC["cases"], ids=lambda case: case["id"])
def test_fixture_matches_the_acceptance_file(case: dict, reading: str) -> None:
    checks = check_part1_case(case, reading, fixtures_dir(), CONFIG, SPEC["objective"])
    failed = [f"{check.name}: {check.detail}" for check in checks if check.status == "fail"]
    assert checks, "no checks ran"
    assert not failed, failed


def test_a_request_matched_by_two_rules_is_counted_once_under_the_first() -> None:
    requests = [request("error", canary=True, attempt=2), request("success"), request("error")]
    sli = compute_sli(requests, [CANARY, RATE_LIMIT, RETRY])
    removed = {result.rule_id: result.removed_requests for result in sli.exclusions}
    assert removed == {"canary-route": 1, "mesh-local-rate-limit": 0, "retried-attempt": 0}
    assert (sli.user_visible.errors, sli.user_visible.total) == (1, 2)
    # Switching the canary rule off does not bring the request back: the retry rule still removes it.
    assert sli.exclusions[0].error_rate_without_rule == pytest.approx(0.5)


def test_error_rate_without_one_rule() -> None:
    requests = [request("error", canary=True), request("success"), request("success"), request("success")]
    sli = compute_sli(requests, [CANARY])
    assert sli.user_visible.error_rate == 0
    assert sli.exclusions[0].error_rate_without_rule == pytest.approx(0.25)
    assert sli.canary is not None and sli.canary.error_rate == 1


def test_a_disabled_rule_removes_nothing() -> None:
    off = ExclusionRule("canary-route", False, {"is_canary": True})
    sli = compute_sli([request("error", canary=True), request("success")], [off])
    assert sli.exclusions[0].enabled is False
    assert sli.exclusions[0].removed_requests == 0
    assert (sli.user_visible.errors, sli.user_visible.total) == (1, 2)


def test_nothing_left_after_the_exclusions_is_no_data() -> None:
    sli = compute_sli([request("error", canary=True)], [CANARY])
    assert sli.no_data is True
    assert sli.user_visible.error_rate is None  # not 0% and not 100%


def test_no_requests_at_all_is_no_data() -> None:
    sli = compute_sli([], [CANARY])
    assert sli.no_data is True
    assert sli.raw.error_rate is None
    assert sli.shed_rate is None


def test_shed_rate_counts_mesh_rejected_requests() -> None:
    requests = [request("error", rejected=True), request("success"), request("success"), request("success")]
    sli = compute_sli(requests, [RATE_LIMIT])
    assert sli.shed_rate == pytest.approx(0.25)
    assert sli.exclusions[0].explanation == "removed 1 requests: mesh_rejected = true"
