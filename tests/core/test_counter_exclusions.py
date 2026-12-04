"""R1 on 72-hour counters: the exclusion rules, each with what it removed, like the 5-minute indicator."""

from __future__ import annotations

import dataclasses

import pytest

from cha_bagan.core import evaluator72h as ev
from cha_bagan.core.attribution72h import analyse_72h, user_series
from cha_bagan.core.config import ExclusionRule
from cha_bagan.core.models import CounterSeries
from cha_bagan.paths import fixtures_dir
from cha_bagan.scorecard.part2_reader import read_scenario

from .brain import SLO, run

DIRECTORY = run("A").loaded.directory
PAYMENTS = SLO.services["payments-api"]
BASE = {"destination_service": "payments-api", "reporter": "destination"}
CANARY = ExclusionRule("canary-route", True, {"is_canary": True}, {"rollout": "canary"})
LIMITED = ExclusionRule("mesh-local-rate-limit", True, {"mesh_rejected": True}, {"status": "429"})
RETRIED = ExclusionRule("retried-attempt", True, {"attempt_number_gt": 1})


def counter(sid: str, per_minute: float, minutes: int = 11, **labels: str) -> CounterSeries:
    return CounterSeries(sid, "istio_requests_total", BASE | labels, "counter",
                         [per_minute * i for i in range(minutes)])


OK = counter("ok", 900, response_code="200")
FAILED = counter("failed", 100, response_code="503")
CANARY_FAILED = counter("canary-failed", 80, response_code="503", rollout="canary")
LIMITED_TOTAL = counter("limited", 50, response_code="429")
SERIES = [OK, FAILED, LIMITED_TOTAL]
COUNTERS = [*SERIES, CANARY_FAILED]


def apply(rules, series=SERIES, counters=COUNTERS):
    return ev.counter_exclusions(counters, series, rules, 10, 5)


def test_a_breakdown_carrying_the_label_is_subtracted_from_its_total() -> None:
    out = apply([CANARY])
    [result] = out.results
    assert (result.removed_requests, result.removed_errors) == (400, 400)  # 80 a minute for 5 minutes
    assert result.explanation == "removed 400 requests: rollout = canary"
    assert out.raw.total == 5250 and out.raw.errors == 500
    assert (out.user_visible.total, out.user_visible.errors) == (4850, 100)
    assert result.error_rate_without_rule == out.raw.error_rate
    assert "canary-failed" in out.evidence_ids


def test_status_reads_response_code_and_a_matching_total_is_removed_whole() -> None:
    [result] = apply([LIMITED]).results
    assert (result.removed_requests, result.removed_errors) == (250, 0)  # 429 is not a server error


def test_the_first_rule_that_matches_removes_and_nothing_is_counted_twice() -> None:
    canary_limited = counter("canary-limited", 20, response_code="429", rollout="canary")
    out = apply([CANARY, LIMITED], counters=[*COUNTERS, canary_limited])
    canary, limited = out.results
    assert canary.removed_requests == 400 + 100
    assert limited.removed_requests == 250 - 100  # the canary part of the 429s was already gone
    assert out.user_visible.total == out.raw.total - 650


def test_a_rule_that_is_off_or_has_no_label_removes_nothing_and_says_why() -> None:
    off = dataclasses.replace(CANARY, enabled=False)
    out = apply([off, RETRIED, dataclasses.replace(LIMITED, metric_match={"zone": "b"})])
    assert [r.removed_requests for r in out.results] == [0, 0, 0]
    assert out.results[0].explanation.startswith("switched off")
    assert "count each request once" in out.results[1].explanation
    assert "not on the counters" in out.results[2].explanation
    assert out.user_visible == out.raw


def test_the_burn_counts_what_the_rules_leave() -> None:
    out = ev.counter_exclusions(COUNTERS, SERIES, [CANARY], 10, 10)
    assert ev.window_counts(out.kept, 10, 5, minus=out.minus).errors == 100
    assert ev.window_counts(SERIES, 10, 5).errors == 500


NAMES = [f"scenario-{s}" for s in "IJKLMNOPQ"] + sorted(
    f"variants/{p.stem}" for p in (fixtures_dir() / "advanced" / "variants").glob("*.json"))


@pytest.mark.parametrize("name", NAMES)
def test_every_part2_file_lists_every_rule(name: str) -> None:
    r = read_scenario(name)
    series, _ = user_series(r.evidence.counters, r.evidence.spans, "payments-api", r.timeline)
    out = ev.counter_exclusions(r.evidence.counters, series, SLO.exclusions, r.timeline.last, 5)
    assert [x.rule_id for x in out.results] == [rule.id for rule in SLO.exclusions]
    for result in out.results:
        assert result.removed_requests >= 0 and result.explanation
    assert out.user_visible.total <= out.raw.total
    analysis = analyse_72h(r.evidence, r.timeline, PAYMENTS, SLO, context=r.context, directory=DIRECTORY)
    if analysis.availability and not any(x.removed_requests for x in out.results):
        assert analysis.availability.tiers == ev.evaluate_72h(r.evidence.counters, PAYMENTS, SLO, series=series).tiers
