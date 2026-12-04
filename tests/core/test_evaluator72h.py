"""R8: the 72-hour evaluator against the traps in the Part II fixtures (PLAN.md section 12.2)."""

from __future__ import annotations

import dataclasses
import json
from functools import lru_cache

import pytest

from cha_bagan.core import evaluator72h as ev
from cha_bagan.core.models import CounterSeries
from cha_bagan.paths import fixtures_dir

from .brain import SLO

PAYMENTS = SLO.services["payments-api"]
LAST = 4319


@lru_cache(maxsize=None)
def counters(scenario: str) -> tuple[CounterSeries, ...]:
    data = json.loads((fixtures_dir() / "advanced" / f"scenario-{scenario}.json").read_text(encoding="utf-8"))
    return tuple(
        CounterSeries(f"CTR-{i:03d}", c["name"], c["labels"], c.get("type", "counter"), c["values"])
        for i, c in enumerate(data["counters"], start=1)
    )


def test_a_drop_is_a_reset_never_a_negative_increase() -> None:
    assert ev.increase([100, 200, 300, 5, 25], 0, 4) == 100 + 100 + 5 + 20
    pod = next(s for s in counters("I") if s.labels.get("pod"))
    assert 3420 in ev.resets(pod.values)
    assert ev.increase(pod.values, 3410, 3430) > 0


def test_a_gap_is_no_data_never_zero() -> None:
    assert ev.increase([None, None, None], 0, 2) is None
    assert ev.increase([10, None, None, 40], 0, 3) == 30  # bridged, not zero
    total = next(s for s in counters("I") if s.name == "istio_requests_total" and s.labels.get("response_code") == "200")
    assert ev.gaps(total.values, 3915, 3925) == [3920, 3921]
    assert ev.increase(total.values, 3920, 3921) is None


def test_baseline_500s_at_payments_api_never_page() -> None:
    result = ev.evaluate_72h(counters("I"), PAYMENTS, SLO)
    assert all(t.evaluable for t in result.tiers), "72 hours cover every tier"
    assert all(t.long_source == "measured" for t in result.tiers)
    assert not result.page
    assert 0.1 < result.tiers[-1].long_burn < 1  # about one 500 a minute is a 0.3x baseline


def test_one_merchant_fails_inside_healthy_totals() -> None:
    merchants = {m.value: m for m in ev.subset_indicators(counters("I"), "merchant", PAYMENTS, LAST, 120)}
    assert merchants["M-1007"].error_rate == pytest.approx(1.0)
    assert merchants["M-1007"].pages


def test_the_low_traffic_route_never_pages_on_one_failure() -> None:
    routes = {r.value: r for r in ev.subset_indicators(counters("I"), "route", PAYMENTS, LAST, 180)}
    payout = routes["/v1/payments/payout"]
    assert payout.errors == 1 and not payout.pages and "low-traffic guard" in payout.note


def test_n_latency_share_drops_while_errors_stay_normal() -> None:
    before = ev.latency_share(counters("N"), "payments-api", 300, 3000, 60)
    now = ev.latency_share(counters("N"), "payments-api", 300, LAST, 60)
    assert before.good_share == pytest.approx(0.989, abs=0.005)
    assert now.good_share == pytest.approx(0.89, abs=0.01)
    assert not ev.evaluate_72h(counters("N"), PAYMENTS, SLO).page


def test_the_latency_share_is_clamped_and_uses_the_inf_bucket() -> None:
    bucket = CounterSeries("1", "x_bucket", {"destination_service": "s", "le": "300"}, "counter", [0, 120])
    inf = CounterSeries("2", "x_bucket", {"destination_service": "s", "le": "+Inf"}, "counter", [0, 100])
    result = ev.latency_share([bucket, inf], "s", 300, 1, 1)
    assert result.good_share == 1.0 and result.total == 100


def test_occurrences_and_timeslices_differ_and_say_which() -> None:
    occurrences = ev.evaluate_72h(counters("I"), PAYMENTS, SLO)
    timeslices = ev.evaluate_72h(counters("I"), dataclasses.replace(PAYMENTS, budgeting_method="timeslices"), SLO)
    assert occurrences.budgeting_method == "occurrences" and timeslices.budgeting_method == "timeslices"
    assert occurrences.budget.consumed_fraction != timeslices.budget.consumed_fraction


def test_openslo_export() -> None:
    doc = ev.openslo(PAYMENTS)
    assert doc["apiVersion"] == "openslo/v1" and doc["spec"]["objectives"][0]["target"] == 0.999
