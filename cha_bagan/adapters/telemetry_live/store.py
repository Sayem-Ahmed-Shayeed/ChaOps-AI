"""The Store, with the telemetry read from the live stack when Settings says `telemetry: live`. Owner: Muhon.

It is the same Store in every other way (history, jobs, incidents). Only the telemetry query ports
change source, and only for a 72-hour run, the kind the organisers feed into a Collector:

    counters  -> Prometheus (PromQL), on the run's 1-minute grid, scrape gaps kept as None
    logs      -> Loki (LogQL), with their trace ids
    spans     -> Tempo (search by the run's window, then each trace by id)

Revisions and change events are not telemetry: they always come from the loaded files.
A Part I run has no live feed (the organisers ship no OTLP for it), so it keeps its recorded files.

If a backend does not answer, the recorded files are used for that read and the problem is saved as
platform state `telemetry_live`, so the platform page can say "degraded" instead of showing nothing.
Metric types (counter or gauge) are metadata Prometheus does not keep for backfilled blocks, so they
come from the run's recorded metric catalogue, then from the Prometheus naming rule.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TypeVar

from cha_bagan.adapters.config_files import load_app
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.models import CounterSeries, EvidenceBundle, LogLine, Run, TraceSpan

from .backends import Loki, Prometheus, TelemetryUnavailable, Tempo

log = logging.getLogger(__name__)
STATE_KEY = "telemetry_live"
CACHE_SECONDS = 5.0  # one analysis reads the bundle several times; the stack is asked once
T = TypeVar("T")


def _url(name: str, default: str) -> str:
    return os.environ.get(f"CHA_BAGAN_{name}_URL", default)


class LiveTelemetryStore(Store):
    def __init__(self, path: Path | str, *, prometheus: str | None = None, loki: str | None = None,
                 tempo: str | None = None) -> None:
        super().__init__(path)
        self.prometheus = Prometheus(prometheus or _url("PROMETHEUS", "http://127.0.0.1:9090"))
        self.loki = Loki(loki or _url("LOKI", "http://127.0.0.1:3100"))
        self.tempo = Tempo(tempo or _url("TEMPO", "http://127.0.0.1:3200"))
        self._cache: dict[str, tuple[float, list[CounterSeries], list[LogLine], list[TraceSpan]]] = {}
        self._last_problem: str | None | bool = False  # False: nothing saved yet by this process

    # ------------------------------------------------------------------ which source

    def telemetry_adapter(self) -> str:
        stored = self.get_setting("settings") or {}
        return str(stored.get("telemetry_adapter") or load_app().adapters.get("telemetry", "fixture"))

    def _live_run(self, run_id: str) -> Run | None:
        if self.telemetry_adapter() != "live":
            return None
        run = self.get_run(run_id)
        timeline = (run.context or {}).get("timeline") if run else None
        return run if isinstance(timeline, Mapping) else None

    def _read(self, run_id: str, live: Callable[[Run], T], recorded: Callable[[], T]) -> T:
        run = self._live_run(run_id)
        if run is None:
            return recorded()
        try:
            value = live(run)
        except TelemetryUnavailable as problem:
            log.warning("live telemetry unavailable, recorded files used: %s", problem)
            self._note(str(problem))
            return recorded()
        self._note(None)
        return value

    def _note(self, problem: str | None) -> None:
        if problem == self._last_problem:
            return
        self._last_problem = problem
        state = {"source": "fixture (live stack unreachable)" if problem else "live", "problem": problem}
        try:
            self.put_state(STATE_KEY, state, datetime.now(UTC))
        except Exception:  # a busy database must not stop a read
            log.warning("telemetry state not saved", exc_info=True)

    def _live(self, run: Run) -> tuple[list[CounterSeries], list[LogLine], list[TraceSpan]]:
        hit = self._cache.get(run.run_id)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1], hit[2], hit[3]
        timeline = run.context["timeline"]
        step, points = int(timeline["step_seconds"]), int(timeline["points"])
        end = run.window_end or run.window_start + timedelta(seconds=step * points)
        catalogue = {s.name: s.type for s in super().counters(run.run_id)}
        counters = self.prometheus.counters(run.window_start, step, points, catalogue)
        lines = self.loki.lines(run.window_start, end)
        spans = self.tempo.spans(run.window_start, end)
        self._cache[run.run_id] = (time.monotonic(), counters, lines, spans)
        return counters, lines, spans

    def read_window(self, run: Run) -> dict[str, str]:
        """Read a live run's telemetry from the stack now, each backend on its own (app/live_runs.py).

        A live run has no recorded files to fall back on, so this returns why each part could not be read,
        by part, and the caller marks those parts unknown. No counter series at all is no data, not zero.
        When all three answer, the reads are kept for the analysis that follows (the usual 5 s cache).
        """
        timeline = run.context["timeline"]
        step, points = int(timeline["step_seconds"]), int(timeline["points"])
        problems: dict[str, str] = {}

        def part(name: str, read: Callable[[], list]) -> list:
            try:
                return read()
            except TelemetryUnavailable as problem:
                problems[name] = str(problem)[:300]
                return []

        counters = part("counters", lambda: self.prometheus.counters(run.window_start, step, points))
        if not counters and "counters" not in problems:
            problems["counters"] = "prometheus: no series in the window"
        lines = part("logs", lambda: self.loki.lines(run.window_start, run.window_end))
        spans = part("traces", lambda: self.tempo.spans(run.window_start, run.window_end))
        if not problems:
            self._cache[run.run_id] = (time.monotonic(), counters, lines, spans)
        return problems

    # ------------------------------------------------------------------ the query ports

    def counters(self, run_id: str, name: str | None = None,
                 labels: Mapping[str, str] | None = None) -> list[CounterSeries]:
        wanted = (labels or {}).items()
        return self._read(
            run_id,
            lambda run: [s for s in self._live(run)[0] if (name is None or s.name == name) and wanted <= s.labels.items()],
            lambda: super(LiveTelemetryStore, self).counters(run_id, name, labels),
        )

    def logs(self, run_id: str, service: str | None = None, contains: str | None = None,
             trace_id: str | None = None, limit: int | None = 20) -> list[LogLine]:
        def live(run: Run) -> list[LogLine]:
            found = [
                line for line in self._live(run)[1]
                if (service is None or line.service == service)
                and (contains is None or contains in line.message)
                and (trace_id is None or line.trace_id == trace_id)
            ]
            return found[:limit]

        return self._read(run_id, live, lambda: super(LiveTelemetryStore, self).logs(run_id, service, contains, trace_id, limit))

    def spans(self, run_id: str) -> list[TraceSpan]:
        return self._read(run_id, lambda run: self._live(run)[2], lambda: super(LiveTelemetryStore, self).spans(run_id))

    def trace(self, run_id: str, trace_id: str) -> list[TraceSpan]:
        return [span for span in self.spans(run_id) if span.trace_id == trace_id]

    def evidence_bundle(self, run_id: str) -> EvidenceBundle:
        recorded = super().evidence_bundle(run_id)

        def live(run: Run) -> EvidenceBundle:
            counters, lines, spans = self._live(run)
            return replace(recorded, counters=counters, logs=lines, spans=spans)

        return self._read(run_id, live, lambda: recorded)

    # ------------------------------------------------------------------ for /ready and the platform page

    def telemetry_status(self) -> dict[str, object]:
        adapter = self.telemetry_adapter()
        status: dict[str, object] = {"adapter": adapter}
        if adapter == "live":
            status |= {"prometheus": self.prometheus.ready(), "loki": self.loki.ready(), "tempo": self.tempo.ready()}
        saved = self.get_state(STATE_KEY)
        if saved:
            status["last_read"] = saved[0]
        return status
