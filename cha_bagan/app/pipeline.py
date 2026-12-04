"""The eight stages, as Pipes and Filters (PLAN.md sections 1 and 10.3). Owner: Tomal.

Collect -> Observe -> Correlate -> Attribute -> Decide -> Remediate -> Verify -> Learn

Each stage takes a typed input and returns a typed output. Any stage can end the chain with a
recorded reason: "users are fine, the canary is broken" ends it after Observe and Attribute.
No fix ever runs inside an API request. The worker runs this pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass

from cha_bagan.adapters.fixtures.part1 import LoadedRun
from cha_bagan.core.config import SloConfig
from cha_bagan.core.models import SliResult, Window
from cha_bagan.core.sli import compute_sli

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


def run_pipeline(run_id: str) -> list[str]:
    """Run every stage for one run and return the ids of the incidents it opened.

    TODO(Tomal). Write `incident_detected` and `indicator_computed` after Observe, and one event
    per decision after that. Recompute from stored data when the settings change.
    """
    raise NotImplementedError("run_pipeline: see PLAN.md section 10.3")
