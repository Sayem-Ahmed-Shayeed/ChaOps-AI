"""R6 and R12: did the fix work? Judged from the data after the action, never from a label. Owner: Araf.

PLAN.md section 9.2:
- Recovered means the burn is at or below `recovered_max_burn` over the verify window, and still
  true after `hold_seconds` (longer than the slowest controller, so a controller that puts the bad
  value back is caught). A fix that recovers and then breaks again is flapping, not recovered.
- "Cause removed" (the setting is back) and "symptom resolved" (the indicator recovered) are two
  separate facts. Either can be true without the other.
- Worse after our action, or the attempts used up: escalate with the evidence. Otherwise back to
  planning. Never a loop.

The input is a step timeline of error rates: each point holds until the next one. It can come from
the simulator (simulated after-fix data) or from the run's own requests (`points_from_requests`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from .config import ServiceSlo, VerifyConfig
from .lifecycle import Trigger
from .models import Outcome, RequestObservation, SimPoint, SimResult, Verification, Window

WORSE_FACTOR = 1.25  # the error rate must rise by a quarter ...
# ... and by more than the whole allowed error rate, so noise around a tiny rate is never "worse"


@dataclass(frozen=True)
class RecoveryAssessment:
    outcome: str  # recovered | holding | flapping | worse | improved | no_change
    recovered: bool
    cause_removed: bool | None
    symptom_resolved: bool | None  # None while the hold period is not covered by data
    before_rate: float | None
    after_rate: float | None  # time-weighted over the verify window, or the latest value
    peak_rate: float | None
    burn_before: float | None
    burn_after: float | None
    hold_until_s: int
    trigger: Trigger | None  # None: stay in VERIFYING (recovered, waiting for a human to close; or still holding)
    reason: str

    @property
    def worse(self) -> bool:
        return self.outcome == "worse"


def _burn(rate: float | None, slo: ServiceSlo) -> float | None:
    allowed = 1 - slo.objective
    return None if rate is None or allowed <= 0 else rate / allowed


def _rate_at(points: Sequence[SimPoint], before: float | None, t: float) -> float | None:
    value = before
    for p in points:
        if p.t_offset_s > t:
            break
        value = p.error_rate
    return value


def _window_mean(points: Sequence[SimPoint], before: float | None, start: float, end: float) -> float | None:
    """Time-weighted error rate over [start, end) of the step timeline."""
    if end <= start:
        return _rate_at(points, before, end)
    edges = sorted({start, end, *(p.t_offset_s for p in points if start < p.t_offset_s < end)})
    total = 0.0
    for a, b in zip(edges, edges[1:], strict=False):
        rate = _rate_at(points, before, a)
        if rate is None:
            return None
        total += rate * (b - a)
    return total / (end - start)


def assess_recovery(
    after: Sequence[SimPoint],
    before_rate: float | None,
    slo: ServiceSlo,
    verify: VerifyConfig,
    *,
    action_at_s: int = 0,
    cause_removed: bool | None = None,
    attempts_used: int = 1,
    max_attempts: int = 1,
    extrapolate: bool = True,
) -> RecoveryAssessment:
    """Judge the data after an action. `extrapolate`: the last point holds (simulated steady state).

    With real data (`extrapolate=False`) the verdict waits until the data covers the hold period,
    except for "worse", which never waits.
    """
    points = sorted((p for p in after if p.t_offset_s >= action_at_s), key=lambda p: p.t_offset_s)
    limit = verify.recovered_max_burn * (1 - slo.objective)
    horizon = action_at_s + verify.hold_seconds
    covered = extrapolate or (points and points[-1].t_offset_s >= horizon)
    peak = max((p.error_rate for p in points if p.t_offset_s <= horizon), default=None)
    last = points[-1].error_rate if points else None
    burn_before = _burn(before_rate, slo)
    rising = before_rate is not None and peak is not None and peak >= before_rate * WORSE_FACTOR \
        and peak - before_rate > (1 - slo.objective)

    if covered and points:
        after_rate = _window_mean(points, before_rate, max(action_at_s, horizon - verify.window_seconds), horizon)
    else:
        after_rate = last
    burn_after = _burn(after_rate, slo)
    resolved = None if not covered else (after_rate is not None and after_rate <= limit)
    first_good = next((p for p in points if p.error_rate <= limit), None)
    broke_again = first_good is not None and any(
        p.error_rate > limit for p in points if first_good.t_offset_s < p.t_offset_s <= horizon)

    def fmt(rate: float | None) -> str:
        return "no data" if rate is None else f"{rate:.2%}"

    out_of_attempts = attempts_used >= max_attempts
    not_recovered = Trigger.RECOVERY_FAILED if out_of_attempts else Trigger.NOT_RECOVERED
    tail = (f"; {attempts_used} of {max_attempts} attempts used, escalate with the evidence" if out_of_attempts
            else "; back to planning")

    if rising:
        bad = next(p for p in points if p.error_rate == peak)
        outcome, trigger = "worse", Trigger.RECOVERY_FAILED
        reason = (f"worse after our action: errors went from {fmt(before_rate)} to {fmt(peak)} "
                  f"in the data from +{bad.t_offset_s - action_at_s} s after it ({bad.note or 'no note'}). Escalate, never retry")
    elif broke_again:
        bad = next(p for p in points if p.t_offset_s > first_good.t_offset_s and p.error_rate > limit)
        outcome, trigger = "flapping", not_recovered
        reason = (f"recovered at +{first_good.t_offset_s - action_at_s} s, broke again at +{bad.t_offset_s - action_at_s} s "
                  f"({bad.note or 'no note'}), inside the {verify.hold_seconds} s hold: not a recovery{tail}")
    elif not covered:
        outcome, trigger = "holding", None
        reason = (f"latest error rate {fmt(last)}; the data does not yet cover the {verify.hold_seconds} s hold, "
                  f"so no verdict yet")
    elif resolved:
        outcome, trigger = "recovered", None
        reason = (f"burn {burn_after:.2f}x at or below {verify.recovered_max_burn:g}x over the last "
                  f"{verify.window_seconds} s of a {verify.hold_seconds} s hold (errors {fmt(before_rate)} -> {fmt(after_rate)})")
    elif after_rate is not None and before_rate is not None and after_rate < before_rate * 0.8:
        outcome, trigger = "improved", not_recovered
        reason = f"improved from {fmt(before_rate)} to {fmt(after_rate)} but burn {burn_after:.1f}x is above " \
                 f"{verify.recovered_max_burn:g}x{tail}"
    else:
        outcome, trigger = "no_change", not_recovered
        reason = f"no recovery: errors {fmt(before_rate)} -> {fmt(after_rate)}{tail}"

    if cause_removed and resolved is False:
        reason += ". Cause removed, symptom persists"
    elif cause_removed is False and resolved:
        reason += ". Symptom resolved but the cause is still in place: keep watching, do not close"
    recovered = outcome == "recovered" and cause_removed is not False
    if outcome == "recovered" and cause_removed is False:
        outcome, trigger = "holding", None
    return RecoveryAssessment(outcome, recovered, cause_removed, resolved, before_rate, after_rate, peak,
                              burn_before, burn_after, horizon, trigger, reason)


def assess_simulation(
    result: SimResult, slo: ServiceSlo, verify: VerifyConfig, *, attempts_used: int = 1, max_attempts: int = 1,
) -> RecoveryAssessment:
    """The simulator's timeline judged like any other data. Its own verdict label is not used.

    The first point is the state before the action. The setting counts as back (cause removed)
    unless a controller reverted it.
    """
    if not result.timeline:
        return assess_recovery([], None, slo, verify, cause_removed=None, attempts_used=attempts_used,
                               max_attempts=max_attempts)
    first, *rest = result.timeline
    return assess_recovery(rest, first.error_rate, slo, verify, action_at_s=first.t_offset_s,
                           cause_removed=result.reverted_by is None, attempts_used=attempts_used,
                           max_attempts=max_attempts)


def points_from_requests(
    requests: Sequence[RequestObservation], action_at: datetime, bucket_seconds: int = 60,
) -> tuple[float | None, list[SimPoint]]:
    """The run's own requests as an error-rate timeline around an action: (rate before, points after).

    Buckets start at the action, so a bucket never mixes requests from before and after it.
    """
    before = [r for r in requests if r.ts < action_at]
    after = [r for r in requests if r.ts >= action_at]

    def rate(items: Sequence[RequestObservation]) -> float | None:
        return sum(r.outcome is Outcome.ERROR for r in items) / len(items) if items else None

    buckets: dict[int, list[RequestObservation]] = {}
    for r in after:
        buckets.setdefault(int((r.ts - action_at).total_seconds() // bucket_seconds), []).append(r)
    points = [SimPoint(i * bucket_seconds, rate(items) or 0.0, f"{len(items)} requests") for i, items in sorted(buckets.items())]
    return rate(before), points


def to_verification(
    assessment: RecoveryAssessment, *, verification_id: str, incident_id: str, window: Window | None,
    at: datetime | None, simulated: bool,
) -> Verification:
    """The stored record (shared shape). `symptom_resolved` and `cause_removed` stay separate."""
    return Verification(
        id=verification_id, incident_id=incident_id, recovered=assessment.recovered,
        cause_removed=assessment.cause_removed, symptom_resolved=assessment.symptom_resolved,
        burn_after=assessment.burn_after, error_rate_after=assessment.after_rate, window=window,
        simulated=simulated, note=f"{assessment.outcome}: {assessment.reason}", at=at,
    )
