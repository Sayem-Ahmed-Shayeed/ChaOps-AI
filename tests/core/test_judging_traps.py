"""Judging traps in the brain (PLAN.md sections 12.2, 12.8 and 12.12).

- A live SLO change from 99.9% to 99% recomputes burn and severity from the stored data.
- Every severity change is recorded with its reason.
- All exclusions off gives the raw number.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import pytest

from cha_bagan.core.attribution72h import analyse_72h
from cha_bagan.core.blast import reassess
from cha_bagan.core.events import EventType
from cha_bagan.core.lifecycle import severity_event
from cha_bagan.core.models import SeverityLevel
from cha_bagan.core.sli import compute_sli
from cha_bagan.scorecard.part2_reader import read_scenario

from .brain import SLO, run

AT = datetime(2026, 12, 3, 2, 10, tzinfo=timezone.utc)


def with_objective(objective: float):
    services = {name: dataclasses.replace(svc, objective=objective) for name, svc in SLO.services.items()}
    return dataclasses.replace(SLO, services=services)


def reassessed(scenario: str, objective: float):
    brain = run(scenario)
    config = with_objective(objective)
    r = brain.loaded.run
    return brain, *reassess(
        brain.sli, config.services[_edge_service()], config, brain.blast, brain.attribution,
        data_seconds=int((r.window_end - r.window_start).total_seconds()), requests_per_second=r.requests_per_second,
    )


def _edge_service() -> str:
    return next(name for name, svc in SLO.services.items() if svc.edge_path)


# --------------------------------------------------------------------------- 99.9% -> 99% live


def test_the_same_data_at_99_percent_burns_ten_times_slower() -> None:
    brain, burn, _ = reassessed("A", 0.99)
    assert burn.allowed_error_rate == pytest.approx(0.01)
    assert burn.single_window.burn == pytest.approx(brain.burn.single_window.burn / 10, rel=1e-9)
    assert burn.objective == 0.99 and brain.burn.objective == 0.999


def test_a_drops_from_sev1_to_sev2_because_14_2x_is_below_14_4x() -> None:
    brain, burn, severity = reassessed("A", 0.99)
    assert brain.severity.level is SeverityLevel.SEV1
    assert not burn.page and severity.level is SeverityLevel.SEV2
    assert "14.2x" in severity.reason and "14.4x" in severity.reason


def test_h_stays_sev1_at_99_percent() -> None:
    _, burn, severity = reassessed("H", 0.99)
    assert burn.page and severity.level is SeverityLevel.SEV1


@pytest.mark.parametrize("scenario", list("ABCDEFGH"))
def test_going_back_to_99_9_gives_the_original_result(scenario: str) -> None:
    brain = run(scenario)
    _, burn, severity = reassessed(scenario, SLO.services[_edge_service()].objective)
    assert severity == brain.severity and burn.single_window == brain.burn.single_window


def test_part2_i_drops_from_page_to_no_page_at_99_percent() -> None:
    r = read_scenario("scenario-I")
    directory = run("A").loaded.directory
    edge = SLO.services[_edge_service()]
    strict = analyse_72h(r.evidence, r.timeline, edge, SLO, context=r.context, directory=directory)
    config = with_objective(0.99)
    loose = analyse_72h(r.evidence, r.timeline, config.services[_edge_service()], config, context=r.context,
                        directory=directory)
    assert strict.availability.page and strict.severity.level is SeverityLevel.SEV1
    assert not loose.availability.page and loose.severity.level is SeverityLevel.SEV2
    assert loose.attribution.cause == strict.attribution.cause  # the cause does not depend on the objective


# --------------------------------------------------------------------------- severity changes are recorded


def test_a_severity_change_is_recorded_with_before_after_and_reason() -> None:
    brain, _, severity = reassessed("A", 0.99)
    event = severity_event(brain.severity, severity, incident_id="INC-1", actor="ops", role="operator", at=AT,
                           because="objective changed from 99.9% to 99%")
    assert event.event_type is EventType.SEVERITY_CHANGED
    assert event.before["level"] == "SEV-1" and event.after["level"] == "SEV-2"
    assert event.before["reason"] == brain.severity.reason and event.after["reason"] == severity.reason
    assert "SEV-1 -> SEV-2" in event.note and "objective changed" in event.note


def test_the_first_severity_is_recorded_too() -> None:
    brain = run("A")
    event = severity_event(None, brain.severity, incident_id="INC-1", actor="cha-bagan-ops", role="auto_agent", at=AT,
                           because="cause attributed")
    assert event.before is None and event.after["level"] == "SEV-1" and "set" in event.note


def test_no_change_records_nothing() -> None:
    brain = run("A")
    assert severity_event(brain.severity, brain.severity, incident_id="INC-1", actor="ops", role="operator", at=AT,
                          because="recomputed") is None


def test_a_new_reason_at_the_same_level_is_still_recorded() -> None:
    brain = run("C")
    other = dataclasses.replace(brain.severity, reason=brain.severity.reason + " (recomputed)")
    event = severity_event(brain.severity, other, incident_id="INC-1", actor="ops", role="operator", at=AT,
                           because="exclusion rule changed")
    assert event is not None and "unchanged level" in event.note


# --------------------------------------------------------------------------- all exclusions off


@pytest.mark.parametrize("reading", ["part1", "corrected"])
@pytest.mark.parametrize("scenario", list("ABCDEFGH"))
def test_all_exclusions_off_gives_the_raw_number(scenario: str, reading: str) -> None:
    brain = run(scenario, reading)
    off = tuple(dataclasses.replace(rule, enabled=False) for rule in SLO.exclusions)
    sli = compute_sli(brain.loaded.requests, off)
    assert sli.user_visible.total == sli.raw.total and sli.user_visible.errors == sli.raw.errors
    assert sli.user_visible.error_rate == sli.raw.error_rate
    assert all(r.removed_requests == 0 and not r.enabled for r in sli.exclusions)
