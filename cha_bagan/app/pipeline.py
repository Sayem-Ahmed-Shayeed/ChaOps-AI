"""The eight stages, as Pipes and Filters (PLAN.md sections 1 and 10.3). Owner: Tomal.

Collect -> Observe -> Correlate -> Attribute -> Decide -> Remediate -> Verify -> Learn

Each stage takes a typed input and returns a typed output. Any stage can end the chain with a
recorded reason: "users are fine, the canary is broken" ends it after Observe and Attribute.
No fix ever runs inside an API request. The worker runs this pipeline.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from cha_bagan.adapters.clock import ScenarioClock, WallClock
from cha_bagan.adapters.fixtures.part1 import LoadedRun
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.budget import burn_rate, compute_burn
from cha_bagan.core.config import SloConfig
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import (
    IncidentDetail,
    IncidentState,
    Outcome,
    Severity,
    SeverityLevel,
    SliResult,
    Window,
    to_jsonable,
)
from cha_bagan.core.sli import compare_paths, compute_sli, compute_sli_from_metrics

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


T = TypeVar("T")


def _when_built(call: Callable[[], T]) -> T | None:
    """None while a Brain function is still a stub (NotImplementedError). It is used once it lands."""
    try:
        return call()
    except NotImplementedError:
        return None


@dataclass(frozen=True)
class AnalysisResult:
    incident_ids: list[str]
    reason: str = ""  # why no incident was opened


def analyse_run(store: Store, run_id: str, config: SloConfig) -> AnalysisResult:
    """Run the stages built so far (Collect and Observe) and open an incident when needed.

    Running it again for the same run opens nothing new, so a retried job is safe.
    TODO(Tomal): Correlate, Attribute and the later stages.
    """
    run = store.get_run(run_id)
    if run is None:
        raise ValueError(f"unknown run {run_id!r}")
    requests = store.requests(run_id)
    errors = Counter(r.service for r in requests if r.outcome is Outcome.ERROR)
    if not errors:
        return AnalysisResult([], "no failed requests")
    # Where the symptom shows. This is not a claim about the cause.
    service = errors.most_common(1)[0][0]
    slo = config.services.get(service)
    if slo is None:
        return AnalysisResult([], f"no objective is configured for {service!r}, so it needs manual review")

    sli = compute_sli(
        requests, config.exclusions, measured_at=slo.measured_at, window=Window(run.window_start, run.window_end)
    )
    raw_burn = burn_rate(sli.raw.error_rate, slo)
    if raw_burn is None or raw_burn <= 1:
        return AnalysisResult([], f"{service}: raw error rate {sli.raw.error_rate:.2%} is within the objective")

    by_metrics = _when_built(lambda: compute_sli_from_metrics(store.series(run_id), config.exclusions))
    paths = _when_built(lambda: compare_paths(sli, by_metrics, config.paths_tolerance))
    burn = _when_built(
        lambda: compute_burn(
            sli,
            slo,
            config,
            data_seconds=int((run.window_end - run.window_start).total_seconds()),
            requests_per_second=run.requests_per_second,
        )
    )

    visible = sli.user_visible.error_rate
    if visible is None:
        summary = f"{service}: {sli.raw.error_rate:.1%} raw errors, no user requests left to measure"
    elif visible == sli.raw.error_rate:
        summary = f"{service}: {visible:.1%} of user requests failing"
    else:
        summary = f"{service}: {sli.raw.error_rate:.1%} raw errors, {visible:.2%} of user requests failing"

    now = WallClock().now()
    with store.transaction() as tx:
        existing = store.incident_ids(run_id, tx=tx)
        if existing:
            return AnalysisResult(existing)
        incident = IncidentDetail(
            id=store.next_id("INC", tx),
            run_id=run_id,
            version=1,
            summary=summary,
            service=service,
            status=IncidentState.DETECTED,
            # assign_severity needs the burn and the blast radius, which are not computed yet
            severity=Severity(SeverityLevel.UNATTRIBUTED, "Severity not assessed yet: no cause has been analysed"),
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
                    actor="cha-bagan-ops",
                    role="auto_agent",
                    at=now,
                    note=note,
                    data=dict(data),
                ),
                tx=tx,
            )

        record(EventType.INCIDENT_DETECTED, summary, run_id=run_id)
        record(
            EventType.INDICATOR_COMPUTED,
            "; ".join(result.explanation for result in sli.exclusions),
            indicator=to_jsonable(sli),
            burn=to_jsonable(burn),
            paths=to_jsonable(paths),
        )
    return AnalysisResult([incident.id])
