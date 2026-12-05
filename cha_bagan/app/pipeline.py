"""The eight stages, as Pipes and Filters (PLAN.md sections 1 and 10.3). Owner: Tomal.

Collect -> Observe -> Correlate -> Attribute -> Decide -> Remediate -> Verify -> Learn

Each stage takes a typed input and returns a typed output. Any stage can end the chain with a
recorded reason: "users are fine, the canary is broken" ends it after Observe and Attribute.
No fix ever runs inside an API request. The worker runs this pipeline.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass

from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.fixtures.part1 import LoadedRun
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.blast import reassess
from cha_bagan.core.budget import burn_rate, compute_burn
from cha_bagan.core.config import ServiceSlo, SloConfig
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.lifecycle import severity_event
from cha_bagan.core.models import (
    Attribution,
    BlastRadius,
    BurnResult,
    IncidentDetail,
    IncidentState,
    Outcome,
    RequestObservation,
    Run,
    Severity,
    SeverityLevel,
    SliResult,
    Window,
    to_jsonable,
)
from cha_bagan.core.sli import compute_sli, compute_sli_from_metrics, with_metrics_path

from .decode import from_json
from .investigate import investigate
from .part2 import is_72_hour, observe_72h

STAGES: tuple[str, ...] = (
    "collect",
    "observe",
    "correlate",
    "attribute",
    "decide",
    "remediate",
    "verify",
    "learn",
)


@dataclass(frozen=True)
class StageOutcome:
    stage: str
    ended_chain: bool
    reason: str = ""


def observe(loaded: LoadedRun, config: SloConfig) -> SliResult:
    """Stage 2 on a Part I run: the user-visible indicator with its exclusions."""
    return compute_sli(
        loaded.requests,
        config.exclusions,
        window=Window(loaded.run.window_start, loaded.run.window_end),
    )


@dataclass(frozen=True)
class AnalysisResult:
    incident_ids: list[str]
    reason: str = ""  # why no incident was opened


def _measure(store: Store, run: Run, requests: list[RequestObservation], slo: ServiceSlo, config: SloConfig):
    """The indicator with its metric route, and the burn ladder."""
    sli = compute_sli(
        requests, config.exclusions, measured_at=slo.measured_at, window=Window(run.window_start, run.window_end)
    )
    by_metrics = compute_sli_from_metrics(store.series(run.run_id), config.exclusions)
    with_metrics_path(sli, by_metrics, config.paths_tolerance)
    burn = compute_burn(
        sli,
        slo,
        config,
        data_seconds=int((run.window_end - run.window_start).total_seconds()),
        requests_per_second=run.requests_per_second,
    )
    return sli, burn


def _unready_pods(store: Store, run: Run) -> dict[str, list[str]]:
    """Pods reported not ready, by the service the run's own pod list puts them in."""
    down = {s.labels.get("pod") for s in store.series(run.run_id, name="kube_pod_status_ready") if s.value == 0}
    pods = run.context.get("pods") or {}
    found = {service: [pod for pod in names if pod in down] for service, names in pods.items()}
    return {service: names for service, names in found.items() if names}


def _summary(service: str, sli: SliResult, unready: list[str], within_objective: bool) -> str:
    raw, visible = sli.raw.error_rate, sli.user_visible.error_rate
    if unready and within_objective:
        return f"{service}: pod {', '.join(unready)} is not ready, error rate {raw:.2%} is within the objective"
    if visible is None:
        return f"{service}: {raw:.1%} raw errors, no user requests left to measure"
    if visible == raw:
        return f"{service}: {visible:.1%} of user requests failing"
    return f"{service}: {raw:.1%} raw errors, {visible:.2%} of user requests failing"


def recompute_open_incidents(
    store: Store, config: SloConfig, actor: str, role: str, tx: sqlite3.Connection
) -> None:
    """Measure every unresolved incident again from its stored data. Nothing is loaded again.

    The stored attribution and blast radius are kept; only the arithmetic and severity change.
    """
    for incident in store.incidents():
        slo = config.services.get(incident["service"])
        if incident["status"] == IncidentState.RESOLVED.value or slo is None:
            continue
        run = store.get_run(incident["run_id"])
        if is_72_hour(run):
            _remeasure_72h(store, run, config, incident, actor, role, tx)
            continue
        sli, _ = _measure(store, run, store.requests(run.run_id), slo, config)
        burn, severity = reassess(
            sli,
            slo,
            config,
            from_json(BlastRadius, incident["blast_radius"]),
            from_json(Attribution, incident["attribution"]),
            data_seconds=int((run.window_end - run.window_start).total_seconds()),
            requests_per_second=run.requests_per_second,
        )
        raw_burn = burn_rate(sli.raw.error_rate, slo)
        unready = _unready_pods(store, run).get(incident["service"], [])
        summary = _summary(incident["service"], sli, unready, raw_burn is None or raw_burn <= 1)
        changed = severity_event(
            from_json(Severity, incident["severity"]),
            severity,
            incident_id=incident["id"],
            actor=actor,
            role=role,
            at=WallClock().now(),
            because="the settings changed",
        )
        incident.update(
            indicator=to_jsonable(sli),
            burn=to_jsonable(burn),
            severity=to_jsonable(severity),
            summary=summary,
            version=incident["version"] + 1,
        )
        store.update_incident(incident, tx)
        if changed:
            store.append(changed, tx=tx)
        store.append(
            HistoryEvent(
                event_type=EventType.INDICATOR_COMPUTED,
                entity_type="incident",
                entity_id=incident["id"],
                incident_id=incident["id"],
                actor=actor,
                role=role,
                at=WallClock().now(),
                note="recomputed after a settings change: " + "; ".join(r.explanation for r in sli.exclusions),
                data={"indicator": to_jsonable(sli), "burn": to_jsonable(burn)},
            ),
            tx=tx,
        )


def _remeasure_72h(
    store: Store, run: Run, config: SloConfig, incident: dict, actor: str, role: str, tx: sqlite3.Connection
) -> None:
    observed = observe_72h(store, run, config)
    if isinstance(observed, str):
        return
    changed = severity_event(
        from_json(Severity, incident["severity"]),
        observed.analysis.severity,
        incident_id=incident["id"],
        actor=actor,
        role=role,
        at=WallClock().now(),
        because="the settings changed",
    )
    incident.update(
        indicator=to_jsonable(observed.sli),
        burn=to_jsonable(observed.burn),
        severity=to_jsonable(observed.analysis.severity),
        version=incident["version"] + 1,
    )
    store.update_incident(incident, tx)
    if changed:
        store.append(changed, tx=tx)


def analyse_run(store: Store, run_id: str, config: SloConfig) -> AnalysisResult:
    """Observe, open an incident when needed, then investigate it.

    Running it again for the same run opens nothing new, so a retried job is safe. Remediate and Verify
    run later, from an approved action (app/commands.py and the worker's outbox).
    """
    run = store.get_run(run_id)
    if run is None:
        raise ValueError(f"unknown run {run_id!r}")
    from .live_runs import analyse_live_run, is_live  # live_runs imports this module, so it is imported here

    if is_live(run):
        return analyse_live_run(store, run, config)
    if is_72_hour(run):
        return _analyse_72h_run(store, run, config)
    requests = store.requests(run_id)
    unready = _unready_pods(store, run)
    errors = Counter(r.service for r in requests if r.outcome is Outcome.ERROR)
    if not errors and not unready:
        return AnalysisResult([], "no failed requests and no unready pod")
    # Where the symptom shows. This is not a claim about the cause.
    service = next(iter(unready)) if unready else errors.most_common(1)[0][0]
    slo = config.services.get(service)
    if slo is None:
        return AnalysisResult([], f"no objective is configured for {service!r}, so it needs manual review")

    sli, burn = _measure(store, run, requests, slo, config)
    raw_burn = burn_rate(sli.raw.error_rate, slo)
    within = raw_burn is None or raw_burn <= 1
    if within and service not in unready:
        return AnalysisResult([], f"{service}: raw error rate {sli.raw.error_rate:.2%} is within the objective")

    summary = _summary(service, sli, unready.get(service, []), within)
    incident_id = _open_incident(store, run, service, summary, sli, burn)
    if store.incident(incident_id)["status"] == IncidentState.DETECTED.value:
        investigate(store, incident_id, config, sli, burn)
    return AnalysisResult([incident_id])


def _analyse_72h_run(store: Store, run: Run, config: SloConfig) -> AnalysisResult:
    observed = observe_72h(store, run, config)
    if isinstance(observed, str):
        return AnalysisResult([], observed)
    rate = observed.sli.user_visible.error_rate or 0.0
    summary = f"{observed.service}: {rate:.2%} of user requests failing now"
    if observed.burn.indicator == "latency":
        summary = f"{observed.service}: requests are slow, latency objective breached"
    incident_id = _open_incident(store, run, observed.service, summary, observed.sli, observed.burn)
    if store.incident(incident_id)["status"] == IncidentState.DETECTED.value:
        investigate(store, incident_id, config, observed.sli, observed.burn, analysis=observed.analysis)
    return AnalysisResult([incident_id])


def _open_incident(store: Store, run: Run, service: str, summary: str, sli: SliResult, burn: BurnResult) -> str:
    """Record the detection, once per run."""
    with store.transaction() as tx:
        existing = store.incident_ids(run.run_id, tx=tx)
        if existing:
            return existing[0]
        return record_incident(store, tx, run, service, summary, sli, burn)


def record_incident(
    store: Store,
    tx: sqlite3.Connection,
    run: Run,
    service: str,
    summary: str,
    sli: SliResult,
    burn: BurnResult,
    actor: str = "cha-bagan-ops",
    sources: dict | None = None,
) -> str:
    """Write a DETECTED incident and its two events in the caller's transaction. The watcher opens with `watcher`,
    and says in the detection event where a live run's data comes from (`sources`)."""
    now = WallClock().now()
    incident = IncidentDetail(
        id=store.next_id("INC", tx),
        run_id=run.run_id,
        version=1,
        summary=summary,
        service=service,
        status=IncidentState.DETECTED,
        # set by the investigation that follows
        severity=Severity(SeverityLevel.UNATTRIBUTED, "Severity not assessed yet: the investigation is running"),
        opened_at=now,
        scenario_now=ScenarioClock.for_run(run).now(),
        reading=run.reading,
        indicator=sli,
        burn=burn,
        labels={"indicator": "measured"},
    )
    store.insert_incident(incident, tx)

    def record(event_type: EventType, note: str, **data: object) -> None:
        store.append(
            HistoryEvent(
                event_type=event_type,
                entity_type="incident",
                entity_id=incident.id,
                incident_id=incident.id,
                actor=actor,
                role="auto_agent",
                at=now,
                note=note,
                data=dict(data),
            ),
            tx=tx,
        )

    if sources:
        note = f"{summary}. Telemetry: {sources['telemetry']}. Change events: {sources['change_events']}"
        record(EventType.INCIDENT_DETECTED, note, run_id=run.run_id, source=sources)
    else:
        record(EventType.INCIDENT_DETECTED, summary, run_id=run.run_id)
    record(
        EventType.INDICATOR_COMPUTED,
        "; ".join(result.explanation for result in sli.exclusions),
        indicator=to_jsonable(sli),
        burn=to_jsonable(burn),
    )
    return incident.id
