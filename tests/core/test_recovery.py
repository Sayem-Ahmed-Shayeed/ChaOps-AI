"""R6 and R12: recovered, holding, flapping, worse, improved, no change (PLAN.md sections 9.2 and 12.6)."""

from __future__ import annotations

from datetime import datetime

import pytest

from cha_bagan.core.lifecycle import Trigger, transition
from cha_bagan.core.models import IncidentState, SimPoint, SimResult, SimVerdict
from cha_bagan.core.recovery import (
    assess_recovery,
    assess_simulation,
    points_from_requests,
    to_verification,
)

from .brain import SLO, run

EDGE = SLO.services["payments-api"]
VERIFY = SLO.verify
BROKEN, HEALTHY = 0.142, 0.0007


def sim(*points: tuple[int, float, str], reverted_by: str | None = None, verdict=SimVerdict.RECOVERS) -> SimResult:
    timeline = [SimPoint(t, rate, note) for t, rate, note in points]
    return SimResult(timeline, timeline[-1].error_rate, reverted_by, verdict, "")


# --------------------------------------------------------------------------- the starred traps


def test_h_is_worse_after_our_action_and_escalates() -> None:
    brain = run("H")
    at = datetime.fromisoformat(brain.loaded.run.context["remediation_attempt"]["at"])
    before, after = points_from_requests(brain.loaded.requests, at)
    assert before == pytest.approx((825 + 879) / 12000)
    result = assess_recovery(after, before, EDGE, VERIFY, extrapolate=False, cause_removed=False)
    assert result.worse and result.trigger is Trigger.RECOVERY_FAILED
    assert result.peak_rate == 1.0 and "worse after our action" in result.reason
    assert transition(IncidentState.VERIFYING, result.trigger) is IncidentState.ESCALATED


def test_a_successful_action_is_not_a_recovery_until_the_data_says_so() -> None:
    # the action "succeeded" (verdict label RECOVERS) but the errors never moved
    result = assess_simulation(sim((0, BROKEN, "before"), (10, BROKEN, "applied")), EDGE, VERIFY)
    assert not result.recovered and result.outcome == "no_change"


def test_a_controller_revert_inside_the_hold_is_flapping_not_recovered() -> None:
    result = assess_simulation(
        sim((0, BROKEN, "before"), (1, HEALTHY, "fix applied"), (30, BROKEN, "reverted by the controller"),
            reverted_by="argocd"), EDGE, VERIFY)
    assert result.outcome == "flapping" and not result.recovered
    assert result.cause_removed is False and "broke again at +30 s" in result.reason


def test_a_ten_minute_controller_is_caught_by_the_eleven_minute_hold() -> None:
    result = assess_simulation(
        sim((0, BROKEN, "before"), (1, HEALTHY, "fix applied"), (600, BROKEN, "flux reconciled the old value"),
            reverted_by="flux"), EDGE, VERIFY)
    assert VERIFY.hold_seconds > 600 and result.outcome == "flapping"


# --------------------------------------------------------------------------- the other outcomes


def test_healthy_values_restored_is_recovered_and_waits_for_a_human() -> None:
    result = assess_simulation(sim((0, BROKEN, "before"), (10, HEALTHY, "healthy values restored")), EDGE, VERIFY)
    assert result.recovered and result.outcome == "recovered"
    assert result.trigger is None  # stays VERIFYING: only a human closes
    assert result.cause_removed is True and result.symptom_resolved is True
    assert result.burn_after == pytest.approx(0.7, rel=0.05)


def test_cause_removed_and_symptom_resolved_are_separate_facts() -> None:
    persists = assess_recovery([SimPoint(10, BROKEN * 0.95, "retries keep it overloaded")], BROKEN, EDGE, VERIFY,
                               cause_removed=True)
    assert persists.cause_removed is True and persists.symptom_resolved is False and not persists.recovered
    assert "Cause removed, symptom persists" in persists.reason
    quiet = assess_recovery([SimPoint(10, HEALTHY, "traffic dropped")], BROKEN, EDGE, VERIFY, cause_removed=False)
    assert quiet.symptom_resolved is True and not quiet.recovered and quiet.outcome == "holding"
    assert "cause is still in place" in quiet.reason


def test_not_recovered_goes_back_to_planning_while_attempts_remain() -> None:
    first = assess_recovery([SimPoint(10, BROKEN, "")], BROKEN, EDGE, VERIFY, attempts_used=1, max_attempts=2)
    last = assess_recovery([SimPoint(10, BROKEN, "")], BROKEN, EDGE, VERIFY, attempts_used=2, max_attempts=2)
    assert first.trigger is Trigger.NOT_RECOVERED
    assert transition(IncidentState.VERIFYING, first.trigger) is IncidentState.PLANNING
    assert last.trigger is Trigger.RECOVERY_FAILED  # never a loop


def test_improved_but_not_recovered() -> None:
    result = assess_recovery([SimPoint(10, 0.02, "")], BROKEN, EDGE, VERIFY, cause_removed=True)
    assert result.outcome == "improved" and not result.recovered


def test_noise_around_a_tiny_rate_is_never_worse() -> None:
    result = assess_recovery([SimPoint(10, 0.0008, "")], 0.0005, EDGE, VERIFY, cause_removed=True)
    assert not result.worse and result.recovered


def test_real_data_shorter_than_the_hold_gives_no_verdict_yet() -> None:
    result = assess_recovery([SimPoint(0, HEALTHY, ""), SimPoint(60, HEALTHY, "")], BROKEN, EDGE, VERIFY,
                             extrapolate=False, cause_removed=True)
    assert result.outcome == "holding" and result.trigger is None and result.symptom_resolved is None


def test_the_verify_window_is_time_weighted() -> None:
    # broken for the first 600 s of the hold, healthy for the last 60: the last 300 s window is mostly broken
    result = assess_recovery([SimPoint(600, HEALTHY, "late fix")], BROKEN, EDGE, VERIFY, cause_removed=True)
    assert result.after_rate == pytest.approx((BROKEN * 240 + HEALTHY * 60) / 300)
    assert not result.recovered


@pytest.mark.parametrize("outcome_points", [
    [SimPoint(10, HEALTHY, "")], [SimPoint(10, BROKEN, "")], [SimPoint(10, 1.0, "")],
    [SimPoint(1, HEALTHY, ""), SimPoint(30, BROKEN, "")], [SimPoint(10, 0.02, "")],
])
def test_every_trigger_is_a_valid_move_from_verifying(outcome_points) -> None:
    result = assess_recovery(outcome_points, BROKEN, EDGE, VERIFY, cause_removed=True)
    if result.trigger is not None:
        assert transition(IncidentState.VERIFYING, result.trigger) in (IncidentState.PLANNING, IncidentState.ESCALATED)


def test_the_stored_verification_keeps_both_facts() -> None:
    result = assess_simulation(sim((0, BROKEN, "before"), (10, HEALTHY, "restored")), EDGE, VERIFY)
    record = to_verification(result, verification_id="VER-1", incident_id="INC-1", window=None, at=None, simulated=True)
    assert record.recovered and record.cause_removed and record.symptom_resolved and record.simulated
    assert record.note.startswith("recovered:")
