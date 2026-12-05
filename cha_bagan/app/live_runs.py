"""A live run: an investigation of the live telemetry, opened by the watcher. Owner: Tomal. See docs/watcher.md.

A scenario run comes from a file. A live run comes from no file: it is one service and one time window,
from 30 minutes before the alert until now, and it is investigated like any 72-hour run (indicator, burn,
attribution, blast radius, a plan through the same gates). What it reads, and from where:

- counters, logs and traces: the live stack, through the live telemetry adapter (Prometheus, Loki, Tempo);
- change events, config revisions and the service directory: the recorded change log of the live estate,
  the file that ops/telemetry/stack.sh replayed into the stack (its catalogue id is in `.stack/estate`,
  or in CHA_BAGAN_LIVE_ESTATE). Scenario runs on the live stack take their change events from that same file.

A part that cannot be read is marked unknown, never filled in. The incident then goes to NEEDS_REVIEW with
the reason, and nothing is attributed or planned from a guess.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from cha_bagan.adapters.clock import WallClock
from cha_bagan.adapters.fixtures.catalog import find_scenario
from cha_bagan.adapters.fixtures.part1 import LoadedRun
from cha_bagan.adapters.fixtures.part2 import _directory, load_part2
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.adapters.telemetry_live import LiveTelemetryStore
from cha_bagan.core.budget import compute_burn
from cha_bagan.core.config import SloConfig
from cha_bagan.core.lifecycle import Trigger, advance
from cha_bagan.core.models import (
    BurnResult,
    Counts,
    EvidenceBundle,
    IncidentState,
    Reading,
    Run,
    Severity,
    SeverityLevel,
    SliResult,
    Window,
    to_jsonable,
)
from cha_bagan.paths import REPO_ROOT, fixtures_dir

from .investigate import investigate
from .part2 import edge_slo, observe_72h
from .pipeline import AnalysisResult, record_incident
from .settings import slo_config

LOOKBACK_S = 1800  # the window starts this long before the alert
MAX_WINDOW_S = 72 * 3600  # the analysis is built for 72 hours at most
STEP_S = 60  # the counters' 1-minute grid
ESTATE_ENV = "CHA_BAGAN_LIVE_ESTATE"
ESTATE_MARKER = REPO_ROOT / ".stack" / "estate"  # written by ops/telemetry/stack.sh load
ACTOR, ROLE = "cha-bagan-ops", "auto_agent"
DISPLAY_TZ = timezone(timedelta(hours=6))  # BST, the team's clock


@dataclass(frozen=True)
class LiveStart:
    """A live run ready to store, with what the watcher saw when it opened it."""

    loaded: LoadedRun
    service: str
    sli: SliResult
    burn: BurnResult
    headline: str  # "burning at 14x" or 'Alertmanager "PaymentsBurn" firing since ...'


def is_live(run: Run) -> bool:
    source = run.context.get("source")
    return isinstance(source, dict) and source.get("kind") == "live"


def live_enabled(store: Store) -> bool:
    """A live run can be read only when Settings has telemetry live."""
    return isinstance(store, LiveTelemetryStore) and store.telemetry_adapter() == "live"


def estate() -> tuple[LoadedRun | None, str]:
    """The recorded estate the live stack replays, and how its change log is described, or why it is unknown."""
    marker = os.environ.get(ESTATE_ENV, "").strip()
    if not marker:
        try:
            marker = ESTATE_MARKER.read_text(encoding="utf-8").strip()
        except OSError:
            marker = ""
    if not marker:
        return None, "the live stack names no recorded estate (load it with ops/telemetry/stack.sh load)"
    info = find_scenario(marker)  # only catalogue ids become a path
    if info is None or info.part not in ("part2", "variant"):
        return None, f"the live estate {marker[:40]!r} is not a 72-hour file of the fixture catalogue"
    try:
        recorded = load_part2(fixtures_dir() / info.path, run_id="")
    except (OSError, ValueError, KeyError, TypeError) as problem:
        return None, f"the live estate file {info.path} could not be read ({type(problem).__name__})"
    return recorded, f"the recorded change log of the live estate ({info.path})"


def live_window(alert_at: datetime, now: datetime) -> tuple[datetime, int]:
    """From LOOKBACK_S before the alert until now, on the 1-minute grid. Returns (start, points)."""
    end = now.replace(second=0, microsecond=0)
    start = min(alert_at, now) - timedelta(seconds=LOOKBACK_S)
    start = max(start, end - timedelta(seconds=MAX_WINDOW_S)).replace(second=0, microsecond=0)
    return start, max(1, int((end - start).total_seconds()) // STEP_S)


def prepare(store: Store, service: str, alert_at: datetime, now: datetime, trigger: dict[str, Any],
            headline: str, counts: tuple[int, int] | None = None, counts_window_s: int = 0) -> LiveStart:
    """The live run to store. It holds no telemetry: that is read from the stack when it is analysed.

    `counts` are the requests and 5xx answers the watcher saw (the sweep), or None (a webhook alert:
    the indicator is measured by the analysis, not taken from the alert).
    """
    recorded, changes_from = estate()
    start, points = live_window(alert_at, now)
    end = start + timedelta(seconds=STEP_S * points)
    base = recorded.run.context if recorded else _directory()
    context = {k: v for k, v in base.items() if k not in ("timeline", "decision_time")}
    context["timeline"] = {"step_seconds": STEP_S, "points": points}
    context["source"] = {
        "kind": "live",
        "service": service,
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "trigger": trigger,
        "telemetry": "the live stack: Prometheus, Loki and Tempo",
        "change_events": changes_from if recorded else "unknown",
        "unknown": {} if recorded else {"change events": changes_from},
    }
    when = f"{start.astimezone(DISPLAY_TZ):%H:%M} to {end.astimezone(DISPLAY_TZ):%H:%M} BST"
    run = Run(
        run_id="",
        scenario="live",  # a label only
        title=f"Live: {service}, {when}",
        reading=Reading.CORRECTED,
        source_file="live",
        window_start=start,
        window_end=end,
        requests_per_second=None,
        context=context,
    )
    evidence = EvidenceBundle(
        run_id="",
        revisions=list(recorded.evidence.revisions) if recorded else [],
        changes=list(recorded.evidence.changes) if recorded else [],
    )
    config = slo_config(store)
    slo = config.services.get(service) or edge_slo(config)
    total, errors = counts or (0, 0)
    raw = Counts.of(total, errors)
    sli = SliResult(
        measured_at=slo.measured_at,
        path="metrics",
        window=Window(now - timedelta(seconds=counts_window_s), now) if counts else None,
        raw=raw,
        exclusions=[],
        user_visible=raw,
        no_data=raw.total <= 0,
    )
    burn = compute_burn(sli, slo, config, data_seconds=counts_window_s or LOOKBACK_S, requests_per_second=None)
    return LiveStart(LoadedRun(run, [], evidence), service, sli, burn, headline)


def open_in(store: Store, db: sqlite3.Connection, start: LiveStart, now: datetime) -> tuple[str, str]:
    """In the watcher's transaction: store the run, open its incident (actor `watcher`), queue the investigation."""
    run_id = store.save_run(start.loaded, tx=db)
    run = replace(start.loaded.run, run_id=run_id)
    summary = f"{start.service}: {start.headline} (live run, opened by the watcher)"
    incident_id = record_incident(store, db, run, start.service, summary, start.sli, start.burn, actor="watcher",
                                  sources=run.context["source"])
    store.enqueue_job("analysis", run_id, at=now, tx=db)
    return run_id, incident_id


def analyse_live_run(store: Store, run: Run, config: SloConfig) -> AnalysisResult:
    """The worker's analysis of a live run: read the window live, then investigate, or send it to review."""
    ids = store.incident_ids(run.run_id)
    if not ids:  # the watcher opens the incident with the run, so this is a run stored some other way
        return AnalysisResult([], "a live run without its incident: nothing to investigate")
    incident_id = ids[0]
    if store.incident(incident_id)["status"] != IncidentState.DETECTED.value:
        return AnalysisResult([incident_id])  # a retried job changes nothing

    unknown = dict(run.context["source"].get("unknown") or {})
    if live_enabled(store):
        unknown |= store.read_window(run)
    else:
        unknown["telemetry"] = "Settings has telemetry fixture, so the live stack was not read"
    if unknown:
        reason = "live data missing, marked unknown: " + "; ".join(f"{part}: {why}" for part, why in unknown.items())
        _to_review(store, incident_id, reason, unknown)
        return AnalysisResult([incident_id], reason)

    observed = observe_72h(store, run, config)
    if isinstance(observed, str):
        notes = "; ".join(note[:200] for note in observed.split("; "))  # a scrape gap note lists every minute
        reason = f"the watcher paged, but the indicator over the live window finds no incident: {notes}"
        _to_review(store, incident_id, reason, {})
        return AnalysisResult([incident_id], reason)

    with store.transaction() as tx:
        current = store.incident(incident_id)
        current.update(indicator=to_jsonable(observed.sli), burn=to_jsonable(observed.burn),
                       version=current["version"] + 1)
        store.update_incident(current, tx)
    investigate(store, incident_id, config, observed.sli, observed.burn, analysis=observed.analysis)
    return AnalysisResult([incident_id])


def _to_review(store: Store, incident_id: str, reason: str, unknown: dict[str, str]) -> None:
    """DETECTED -> ATTRIBUTING -> NEEDS_REVIEW with the reason. Nothing is attributed or planned."""
    now = WallClock().now()
    with store.transaction() as tx:
        current = store.incident(incident_id)
        if current["status"] != IncidentState.DETECTED.value:
            return
        status, history = IncidentState.DETECTED, []
        for trigger, note in ((Trigger.START_ATTRIBUTION, ""), (Trigger.CAUSE_DECLINED, reason)):
            status, events = advance(status, trigger, incident_id=incident_id, actor=ACTOR, role=ROLE, at=now,
                                     note=note)
            for item in events:
                item.data |= {"unknown": unknown} if unknown else {}
            history += events
        current.update(
            status=status.value,
            severity=to_jsonable(Severity(SeverityLevel.UNATTRIBUTED, f"Not assessed: {reason}"[:500])),
            version=current["version"] + 1,
        )
        current["flags"] |= {"unattributed": True}
        store.update_incident(current, tx)
        for item in history:
            store.append(item, tx=tx)
