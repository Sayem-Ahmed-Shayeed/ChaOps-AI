"""R1: the metric route, the burn ladder and the budget (PLAN.md section 6.3)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from cha_bagan.core.budget import compute_burn
from cha_bagan.core.models import Counts, SliResult
from cha_bagan.core.sli import compare_paths
from cha_bagan.paths import ACCEPTANCE_DIR

from .brain import SLO, run

SPEC = {case["id"]: case for case in json.loads((ACCEPTANCE_DIR / "cases-part1.json").read_text(encoding="utf-8"))["cases"]}
PAYMENTS = SLO.services["payments-api"]


def sli_of(errors: int, total: int) -> SliResult:
    return SliResult("gateway-edge", "requests", None, Counts.of(total, errors), [], Counts.of(total, errors), total == 0)


@pytest.mark.parametrize("reading", ["part1", "corrected"])
@pytest.mark.parametrize("scenario", list("ABCDEFGH"))
def test_the_metric_route_agrees_with_the_request_route(scenario: str, reading: str) -> None:
    sli = run(scenario, reading).sli
    assert sli.metrics_path is not None, "every Part I file carries the edge counters"
    assert sli.metrics_path.agrees, sli.metrics_path.note
    assert (sli.metrics_path.errors, sli.metrics_path.total) == (sli.user_visible.errors, sli.user_visible.total)


def test_b_never_adds_a_total_to_its_own_parts() -> None:
    path = run("B").sli.metrics_path
    assert (path.errors, path.total) == (18, 25758)


def test_c_takes_the_429s_from_the_error_breakdown() -> None:
    path = run("C").sli.metrics_path
    assert (path.errors, path.total) == (105, 21000)


def test_a_missing_metric_route_is_reported_not_guessed() -> None:
    agreement = compare_paths(sli_of(1, 100), None, 0.001)
    assert not agreement.agrees and "unavailable" in agreement.note


@pytest.mark.parametrize(
    ("scenario", "burn", "fires"),
    [("A", 142, True), ("B", 0.7, False), ("C", 5, False), ("D", 40, True), ("E", 0.4, False),
     ("F", 142, True), ("G", 142, True), ("H", 656.8, True)],
)
def test_burn_and_tier_1_match_section_6_3(scenario: str, burn: float, fires: bool) -> None:
    result = run(scenario).burn
    assert result.single_window.burn == pytest.approx(burn, abs=0.05)
    assert result.tiers[0].fired is fires
    assert result.page is fires


def test_a_tiers_budget_and_the_other_assumption() -> None:
    result = run("A").burn
    tier1, *others = result.tiers
    assert tier1.evaluable and tier1.long_source == "assumed:rate_held"
    assert tier1.long_burn_other_assumption == pytest.approx(11.83, abs=0.01)
    assert all(not t.evaluable and not t.fired and "short window not covered" in t.note for t in others)
    assert result.budget.allowed_errors == pytest.approx(259200)
    assert result.budget.consumed_errors == 4260
    assert result.budget.consumed_fraction == pytest.approx(0.0164, abs=0.0001)


def test_part1_b_is_a_7x_burn_not_inside_the_objective() -> None:
    assert run("B", "part1").burn.single_window.burn == pytest.approx(SPEC["B"]["user_visible"]["burn_rate"], abs=0.05)


def test_clean_before_stops_tier_1_on_a() -> None:
    config = dataclasses.replace(SLO, long_window_assumption="clean_before")
    tier1 = compute_burn(run("A").sli, PAYMENTS, config, data_seconds=300, requests_per_second=100).tiers[0]
    assert tier1.long_source == "assumed:clean_before"
    assert not tier1.fired
    assert tier1.long_burn_other_assumption == pytest.approx(142)


def test_exactly_14_4x_fires() -> None:
    # 144 errors in 10,000 at 99.9% is exactly 14.4x. Float division would give 14.399999...
    tier1 = compute_burn(sli_of(144, 10000), PAYMENTS, SLO, data_seconds=300, requests_per_second=None).tiers[0]
    assert tier1.fired


def test_no_data_never_pages_and_consumes_nothing() -> None:
    result = compute_burn(sli_of(0, 0), PAYMENTS, SLO, data_seconds=300, requests_per_second=100)
    assert not result.page and result.budget is None and result.single_window.burn is None
    assert "no data" in result.tiers[0].note


def test_the_low_traffic_guard_stops_a_page() -> None:
    result = compute_burn(sli_of(5, 20), PAYMENTS, SLO, data_seconds=300, requests_per_second=None)
    assert not result.page
    assert "low-traffic guard" in result.tiers[0].note


def test_an_overspent_budget_goes_negative() -> None:
    result = compute_burn(sli_of(5000, 10000), PAYMENTS, SLO, data_seconds=7 * 86400, requests_per_second=None)
    assert result.budget.remaining_fraction < 0
