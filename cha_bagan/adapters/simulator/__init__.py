"""The simulated cluster behind the Remediation port (PLAN.md section 9.1). Owner: Tomal.

The fixture files only cover the incident. To prove a recovery we need data from after the fix,
and the simulator provides it. Everything it produces is labelled "simulated". It is built from
the attributed cause and the run's own context, never from a scenario letter.

Done: invalid value, healthy value restored, self-heal revert with the controller's backoff
list (an interval controller such as Flux reverts on its next turn), deny windows, a Git change
the controller does not fight, undoing a deliberate mitigation while a trace shows the protected
resource near its limit ("worse"), and a retry budget that sheds a retry storm after the cause
was already removed (scenario M's shape, "recovers", a modelled assumption).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from cha_bagan.core.ladder import RETRY_FIELD, is_known_invalid, owned_by_self_heal
from cha_bagan.core.models import (
    Cause,
    Intent,
    IntentReading,
    PlanAction,
    SimPoint,
    SimResult,
    SimVerdict,
    TraceSpan,
)

_BACKOFF = (2, 6, 18, 54, 162, 300)


def near_limit(spans: Sequence[TraceSpan]) -> str | None:
    """A resource the traces show at 90% of its limit or more, in words, or None."""
    for span in spans:
        used, cap = span.attributes.get("db.pool.in_use"), span.attributes.get("db.pool.max")
        if isinstance(used, (int, float)) and isinstance(cap, (int, float)) and cap and used / cap >= 0.9:
            return f"{span.service} database pool is at {used:g}/{cap:g} ({span.id})"
    return None


def simulate(
    action: PlanAction,
    cause: Cause | None,
    *,
    broken_rate: float,
    healthy_rate: float,
    controllers: Sequence[Mapping[str, Any]] | None,
    repository: str | None,
    intent: Intent | None = None,
    saturated: str | None = None,
    deny_window: bool = False,
) -> SimResult:
    """What this action would do. It changes nothing."""
    start = SimPoint(0, broken_rate, "before the action")
    invalid = [s for s in action.params.set if is_known_invalid(s.field, s.to_value)]
    if invalid:
        return SimResult(
            [start, SimPoint(10, 1.0, "no healthy upstream")], 1.0, None, SimVerdict.WORSE,
            f"{invalid[0].to_value} is not a valid value for {invalid[0].field}",
        )

    if cause is not None and [s.field for s in action.params.set] == [RETRY_FIELD]:
        # The ladder offers a lone retry budget only when the cause is already undone and retries keep the
        # callee saturated (core/ladder.py, _shed_retries). Modelled assumption: capping the retries ends
        # the overload they sustain, and first attempts succeed at the healthy rate again.
        budget = action.params.set[0].to_value
        return SimResult(
            [start, SimPoint(10, healthy_rate, f"retries capped at {budget} in flight")], healthy_rate, None,
            SimVerdict.RECOVERS,
            f"retries are capped at {budget} in flight, so the retry storm that kept {cause.object_name} saturated "
            "stops and first attempts go through (modelled)",
        )

    healthy = {}
    if cause is not None:
        healthy = {f.field: f.previous_value for f in cause.fields} or {cause.field: cause.previous_value}
    restored = {s.field: s.to_value for s in action.params.set}
    if not healthy or restored != healthy:
        return SimResult(
            [start, SimPoint(10, broken_rate, "no change")], broken_rate, None, SimVerdict.NO_CHANGE,
            "the action does not restore the values the cause changed",
        )

    if saturated and intent is not None and intent.reading is IntentReading.DELIBERATE_MITIGATION:
        # Modelled assumption: whatever the limit was holding back returns and the failures double
        worse = min(1.0, broken_rate * 2)
        return SimResult(
            [start, SimPoint(10, worse, "the load the limit was holding back returns")], worse, None, SimVerdict.WORSE,
            f"this undoes a deliberate mitigation while the {saturated}",
        )

    controller = owned_by_self_heal(list(controllers or []), repository)
    if controller and deny_window:
        if action.action == "open_revert_pr":
            return SimResult(
                [start, SimPoint(10, broken_rate, "waiting for the sync")], broken_rate, None, SimVerdict.NO_CHANGE,
                f"a deny window is active: {controller.get('name')} will not sync the change until it ends",
            )
        controller = None  # it cannot sync now, so it does not revert either
    if controller and action.action != "open_revert_pr":
        after = int(controller.get("revert_within_seconds") or 30)
        timeline = [start]
        at = 0
        for wait in controller.get("self_heal_backoff_seconds") or _BACKOFF:
            timeline.append(SimPoint(at + 1, healthy_rate, "fix applied"))
            at += max(int(wait), 1) + after
            timeline.append(SimPoint(at, broken_rate, "reverted by the controller"))
        every = controller.get("interval")
        return SimResult(
            timeline, broken_rate, str(controller.get("name")), SimVerdict.FLAPS,
            f"{controller.get('name')} sets the value back to what Git declares"
            + (f" on its next turn, within {every}, with no message to anyone" if every else ""),
        )

    return SimResult(
        [start, SimPoint(10, healthy_rate, "healthy values restored")], healthy_rate, None, SimVerdict.RECOVERS,
        "the values from before the change are back",
    )
