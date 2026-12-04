"""Observe a 72-hour run with the Brain's analysis (PLAN.md sections 10.3 and 12). Owner: Tomal."""

from __future__ import annotations

from dataclasses import dataclass

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.attribution72h import Analysis72h, Timeline, analyse_72h, user_series
from cha_bagan.core.config import ServiceSlo, SloConfig
from cha_bagan.core.evaluator72h import window_counts
from cha_bagan.core.models import BurnResult, Counts, Run, ServiceInfo, SliResult, Window


@dataclass
class Observed:
    analysis: Analysis72h
    service: str
    sli: SliResult
    burn: BurnResult


def is_72_hour(run: Run) -> bool:
    return "timeline" in run.context


def timeline_of(run: Run) -> Timeline:
    shape = run.context["timeline"]
    return Timeline(run.window_start, shape["step_seconds"], shape["points"])


def edge_slo(config: SloConfig) -> ServiceSlo:
    """The objective users feel: the first service on the edge path."""
    return next((s for s in config.services.values() if s.edge_path), next(iter(config.services.values())))


def observe_72h(store: Store, run: Run, config: SloConfig) -> Observed | str:
    """The analysis with its indicator, or the reason there is no incident."""
    evidence = store.evidence_bundle(run.run_id)
    timeline = timeline_of(run)
    slo = edge_slo(config)
    directory = {
        s["id"]: ServiceInfo(id=s["id"], owner=s.get("owner"), edge_path=bool(s.get("edge_path", False)))
        for s in run.context.get("services") or []
    }
    analysis = analyse_72h(evidence, timeline, slo, config, context=run.context, directory=directory)
    burn = analysis.availability
    if analysis.latency_fires and not (burn and burn.page):
        burn = analysis.latency_burn or burn
    if analysis.attribution is None or burn is None:
        latent = "; ".join(c.reason for c in analysis.latent_risks)
        return "; ".join([*analysis.notes, latent]).strip("; ") or "nothing is failing in this window"

    series, _ = user_series(evidence.counters, evidence.spans, slo.service, timeline)
    minutes = 5
    counts = window_counts(series, timeline.last, minutes)
    measured = Counts.of(int(counts.total or 0), int(counts.errors or 0))
    sli = SliResult(
        measured_at=slo.measured_at,
        path="metrics",
        window=Window(timeline.at(timeline.last - minutes), timeline.at(timeline.last)),
        raw=measured,
        exclusions=[],  # TODO(Tomal): apply the exclusion rules to counter labels
        user_visible=measured,
        no_data=not counts.total,
        evidence_ids=[s.id for s in series],
    )
    return Observed(analysis, analysis.attribution.victim_service or slo.service, sli, burn)
