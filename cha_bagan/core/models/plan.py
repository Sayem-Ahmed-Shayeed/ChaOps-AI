"""R4 to R6: the plan, its gates and actions, the verification, the closure and the simulated outcome."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime

from .enums import (
    ActionDecision,
    ActionState,
    GateVerdict,
    IdempotencyClass,
    LadderLevel,
    ProducedBy,
    Role,
    SimVerdict,
)
from .indicator import (
    Window,
)

# --------------------------------------------------------------------------- R4, R5: plan, gates, actions


@dataclass(frozen=True)
class FieldSet:
    field: str
    to_value: str


@dataclass
class ActionParams:
    set: list[FieldSet] = dfield(default_factory=list)
    revert_of: str | None = None


@dataclass(frozen=True)
class Reversibility:
    reversible: bool
    how: str


@dataclass(frozen=True)
class GateResult:
    gate: str
    verdict: GateVerdict
    reason: str
    evidence: list[str] = dfield(default_factory=list)


@dataclass
class GateDecision:
    gates: list[GateResult]
    decision: ActionDecision
    stopped_at: str | None
    requires_approval: bool


@dataclass
class PlanAction:
    id: str
    ladder_level: LadderLevel
    action: str  # the write tool that carries it out, e.g. "apply_simulated_action" or "open_revert_pr"
    target: str  # "Kind/name"
    params: ActionParams
    idempotency_class: IdempotencyClass
    reversibility: Reversibility
    blast_radius: str
    action_hash: str
    idempotency_key: str
    gates: list[GateResult] = dfield(default_factory=list)
    decision: ActionDecision = ActionDecision.HELD
    stopped_at: str | None = None
    requires_approval: bool = True
    state: ActionState = ActionState.PROPOSED


@dataclass(frozen=True)
class ConsideredLevel:
    ladder_level: LadderLevel
    verdict: str  # "not_applicable"
    reason: str


@dataclass
class Plan:
    id: str
    incident_id: str
    created_by: ProducedBy
    state: str
    considered: list[ConsideredLevel] = dfield(default_factory=list)
    actions: list[PlanAction] = dfield(default_factory=list)
    edited_from: str | None = None


# --------------------------------------------------------------------------- R6: verification and closure


@dataclass
class Verification:
    id: str
    incident_id: str
    recovered: bool
    cause_removed: bool | None
    symptom_resolved: bool | None
    burn_after: float | None
    error_rate_after: float | None
    window: Window | None
    simulated: bool
    note: str = ""
    at: datetime | None = None


@dataclass
class Closure:
    closed_by: str
    role: Role
    at: datetime
    recovery_note: str
    verification_id: str
    budget_consumed_fraction: float | None = None


# --------------------------------------------------------------------------- simulator (section 9.1)


@dataclass(frozen=True)
class SimPoint:
    t_offset_s: int
    error_rate: float
    note: str = ""


@dataclass
class SimResult:
    timeline: list[SimPoint]
    final_error_rate: float
    reverted_by: str | None
    verdict: SimVerdict
    explanation: str
