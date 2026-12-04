"""Runs one Part I file through the whole brain with the rules only. Owner: Araf.

Used by the scorecard and the core tests. It calls the core functions in pipeline order, so it
also shows Tomal's pipeline the calls and the inputs each one needs. It never looks at a
scenario letter: everything comes from the file and the settings.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from cha_bagan.adapters.clock import ScenarioClock
from cha_bagan.adapters.config_files import load_agent, load_slo
from cha_bagan.adapters.fixtures.part1 import LoadedRun, load_part1
from cha_bagan.core.attribution import attribute
from cha_bagan.core.blast import assign_severity, compute_blast_radius
from cha_bagan.core.budget import compute_burn
from cha_bagan.core.config import AgentConfig, SloConfig
from cha_bagan.core.gates import GateContext, apply_decision, evaluate_gates, known_values
from cha_bagan.core.ladder import propose_plan
from cha_bagan.core.mechanisms import FailureModeResult, classify_failure
from cha_bagan.core.models import Attribution, BlastRadius, BurnResult, Plan, Severity, SliResult
from cha_bagan.core.sli import compute_sli, compute_sli_from_metrics, with_metrics_path
from cha_bagan.paths import fixtures_dir

SLO: SloConfig = load_slo()
AGENT: AgentConfig = load_agent()


@dataclass
class Brain:
    loaded: LoadedRun
    now: datetime
    sli: SliResult
    burn: BurnResult
    failure: FailureModeResult
    attribution: Attribution
    blast: BlastRadius
    severity: Severity
    plan: Plan


def gate_context(loaded: LoadedRun, at: datetime, attribution: Attribution, blast: BlastRadius, **overrides) -> GateContext:
    context = loaded.run.context
    good, bad = known_values(attribution.cause)
    canary = {str(r["route"]) for r in context.get("active_canary_routes") or [] if isinstance(r, dict) and r.get("route")}
    values = dict(
        now=at,
        safety=SLO.safety,
        autonomy=AGENT.autonomy,
        cause=attribution.cause,
        controllers=list(context.get("controllers") or []),
        blast_radius=blast,
        known_good_values=good,
        known_bad_values=bad,
        human_principals=context.get("human_principals"),
        declared_emergency_pattern=context.get("declared_emergency_pattern"),
        repository=loaded.evidence.revisions[0].repository if loaded.evidence.revisions else None,
        in_scope_objects=canary,
    )
    values.update(overrides)
    return GateContext(**values)


def run(scenario: str, reading: str = "corrected") -> Brain:
    """The file for one scenario id and reading from the fixture set in use."""
    folder = fixtures_dir() / "corrected" if reading == "corrected" else fixtures_dir()
    return run_file(str(folder / f"scenario-{scenario}.compact.json"), f"brain-{scenario}-{reading}")


@lru_cache(maxsize=None)
def run_file(path: str, run_id: str) -> Brain:
    loaded = load_part1(Path(path), run_id=run_id)
    context = loaded.run.context
    now = ScenarioClock.for_run(loaded.run).now()
    seconds = int((loaded.run.window_end - loaded.run.window_start).total_seconds())
    slo = SLO.services["payments-api"]

    sli = compute_sli(loaded.requests, SLO.exclusions)
    with_metrics_path(sli, compute_sli_from_metrics(loaded.evidence.metrics, SLO.exclusions), SLO.paths_tolerance)
    burn = compute_burn(sli, slo, SLO, data_seconds=seconds, requests_per_second=loaded.run.requests_per_second)
    failure = classify_failure(loaded.evidence, loaded.run.reading)
    attribution = attribute(loaded.evidence, loaded.directory, now, loaded.run.reading, SLO.safety,
                            context=context, failure=failure)
    blast = compute_blast_radius(loaded.requests, loaded.evidence.metrics, loaded.directory, context.get("edge_path"),
                                 attribution, exclusions=SLO.exclusions)
    severity = assign_severity(burn, blast, attribution, sli=sli)
    world = {
        "controllers": context.get("controllers"),
        "metrics": loaded.evidence.metrics,
        "repository": loaded.evidence.revisions[0].repository if loaded.evidence.revisions else None,
        "remediation_attempts": 1 if context.get("remediation_attempt") else 0,
        "max_remediation_attempts": SLO.safety.max_remediation_attempts,
        "canary_routes": context.get("active_canary_routes"),
    }
    plan = propose_plan(f"INC-{run_id}", attribution, blast, world)
    for action in plan.actions:
        apply_decision(action, evaluate_gates(action, gate_context(loaded, now, attribution, blast)))
    return Brain(loaded, now, sli, burn, failure, attribution, blast, severity, plan)
