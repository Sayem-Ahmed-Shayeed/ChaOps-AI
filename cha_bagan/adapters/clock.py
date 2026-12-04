"""The two clocks (PLAN.md section 9.4). Owner: Tomal.

Scenario clock: one per run. It starts at the moment the scenario describes and moves only when
the simulator advances time or a judge presses "advance clock". The age of a change always uses
this clock, so "22 minutes ago" stays true during the demo.

Wall clock: approval timeouts, heartbeats, platform metrics, event times.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from cha_bagan.core.models import Run

from .fixtures.normalise import parse_time


class WallClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class ScenarioClock:
    def __init__(self, base: datetime, offset_seconds: int = 0) -> None:
        if base.tzinfo is None:
            raise ValueError("the scenario clock needs a time with an offset")
        self._base = base.astimezone(timezone.utc)
        self._offset = offset_seconds

    @classmethod
    def for_run(cls, run: Run) -> ScenarioClock:
        """Start at the run's own decision time when it gives one, otherwise at the window end."""
        decision_time = run.context.get("decision_time")
        base = parse_time(decision_time) if decision_time else run.window_end
        return cls(base, run.clock_offset_seconds)

    @property
    def offset_seconds(self) -> int:
        return self._offset

    def now(self) -> datetime:
        return self._base + timedelta(seconds=self._offset)

    def advance(self, seconds: int) -> datetime:
        if seconds < 0:
            raise ValueError("the scenario clock only moves forward")
        self._offset += seconds
        return self.now()
