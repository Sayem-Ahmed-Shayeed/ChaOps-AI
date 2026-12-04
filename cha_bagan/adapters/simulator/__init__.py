"""The simulated cluster behind the Remediation port (PLAN.md section 9.1). Owner: Tomal.

The fixture files only cover the incident. To prove a recovery we need data from after the fix,
and the simulator provides it. Everything it produces is labelled "simulated". It is built from
the attributed cause and the run's own context, never from a scenario letter.

Done: invalid value, healthy value restored, self-heal revert with the controller's backoff
list, a Git change the controller does not fight, undoing a deliberate mitigation ("worse").

TODO(Tomal): interval controllers (Flux), deny windows.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from cha_bagan.core.ladder import is_known_invalid, owned_by_self_heal
from cha_bagan.core.models import (
    Cause,
    Intent,
    IntentReading,
    PlanAction,
    SimPoint,
    SimResult,
    SimVerdict,
)

_BACKOFF = (2, 6, 18, 54, 162, 300)


def simulate(
    action: PlanAction,
    cause: Cause | None,
    *,
    broken_rate: float,
    healthy_rate: float,
    controllers: Sequence[Mapping[str, Any]] | None,
    repository: str | None,
    intent: Intent | None = None,
) -> SimResult:
    """What this action would do. It changes nothing."""
    start = SimPoint(0, broken_rate, "before the action")
    invalid = [s for s in action.params.set if is_known_invalid(s.field, s.to_value)]
    if invalid:
        return SimResult(
            [start, SimPoint(10, 1.0, "no healthy upstream")], 1.0, None, SimVerdict.WORSE,
            f"{invalid[0].to_value} is not a valid value for {invalid[0].field}",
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

    if intent is not None and intent.reading is IntentReading.DELIBERATE_MITIGATION:
        # Modelled assumption: whatever the limit was holding back returns and the failures double
        worse = min(1.0, broken_rate * 2)
        return SimResult(
            [start, SimPoint(10, worse, "the load the limit was holding back returns")], worse, None, SimVerdict.WORSE,
            "this undoes a deliberate mitigation: " + "; ".join(intent.reasons),
        )

    controller = owned_by_self_heal(list(controllers or []), repository)
    if controller and action.action != "open_revert_pr":
        after = int(controller.get("revert_within_seconds") or 30)
        timeline = [start]
        at = 0
        for wait in controller.get("self_heal_backoff_seconds") or _BACKOFF:
            timeline.append(SimPoint(at + 1, healthy_rate, "fix applied"))
            at += max(int(wait), 1) + after
            timeline.append(SimPoint(at, broken_rate, "reverted by the controller"))
        return SimResult(
            timeline, broken_rate, str(controller.get("name")), SimVerdict.FLAPS,
            f"{controller.get('name')} sets the value back to what Git declares",
        )

    return SimResult(
        [start, SimPoint(10, healthy_rate, "healthy values restored")], healthy_rate, None, SimVerdict.RECOVERS,
        "the values from before the change are back",
    )
