"""The incident as the API returns it (PLAN.md section 7.3)."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime

from .attribution import (
    Attribution,
)
from .blast import (
    BlastRadius,
    Severity,
)
from .enums import (
    IncidentState,
    Reading,
)
from .indicator import (
    BurnResult,
    SliResult,
)
from .plan import (
    Closure,
    Plan,
    Verification,
)

# --------------------------------------------------------------------------- the incident as the API returns it (section 7.3)


@dataclass
class IncidentFlags:
    ai_unavailable: bool = False
    injection_detected: bool = False
    controller_conflict: bool = False
    degraded_mode: bool = False
    unattributed: bool = False


@dataclass
class IncidentDetail:
    id: str
    run_id: str
    version: int
    summary: str
    service: str
    status: IncidentState
    severity: Severity | None
    opened_at: datetime  # wall clock
    scenario_now: datetime  # scenario clock
    reading: Reading
    indicator: SliResult | None = None
    burn: BurnResult | None = None
    attribution: Attribution | None = None
    blast_radius: BlastRadius | None = None
    plan: Plan | None = None
    verification: Verification | None = None
    closure: Closure | None = None
    flags: IncidentFlags = dfield(default_factory=IncidentFlags)
    labels: dict[str, str] = dfield(default_factory=dict)  # honesty labels: implemented, simulated, measured, proposed
