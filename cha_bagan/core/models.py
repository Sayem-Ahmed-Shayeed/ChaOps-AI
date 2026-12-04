"""Shared records and result types (PLAN.md sections 6.1, 6.3, 6.5, 7.3). Owner: Araf.

Standard library only. Field names match the JSON the API returns, so `to_jsonable(x)`
gives the shape in PLAN.md section 7.3. Tell the team before changing a shape.

Every record belongs to a run. Record IDs repeat across files, so the key is (run_id, id).
All datetimes are timezone-aware and stored in UTC.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime, timezone
from enum import Enum, StrEnum
from typing import Any

# --------------------------------------------------------------------------- enums


class Reading(StrEnum):
    CORRECTED = "corrected"  # statement section 17
    PART1 = "part1"  # the statement as first written


class Outcome(StrEnum):
    SUCCESS = "success"
    ERROR = "error"


class IncidentState(StrEnum):
    DETECTED = "DETECTED"
    ATTRIBUTING = "ATTRIBUTING"
    ATTRIBUTED = "ATTRIBUTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    PLANNING = "PLANNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class SeverityLevel(StrEnum):
    SEV1 = "SEV-1"
    SEV2 = "SEV-2"
    SEV3 = "SEV-3"
    UNATTRIBUTED = "UNATTRIBUTED"


class FailureMode(StrEnum):
    POOL_OVERFLOW = "pool_overflow"
    NO_HEALTHY_UPSTREAM = "no_healthy_upstream"
    RETRY_EXHAUSTED = "retry_exhausted"
    CONNECTION_TERMINATION = "connection_termination"
    UPSTREAM_ERROR = "upstream_error"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    CANARY_FAILURE = "canary_failure"
    POD_CRASH = "pod_crash"
    UNKNOWN = "unknown"


class LadderLevel(StrEnum):
    """Recovery ladder, least invasive first."""

    RETRY_WITH_BACKOFF = "retry_with_backoff"
    REFRESH = "refresh"
    CIRCUIT_BREAK = "circuit_break"
    FALL_BACK = "fall_back"
    ROLL_BACK = "roll_back"
    QUARANTINE = "quarantine"
    ESCALATE = "escalate"


class IdempotencyClass(StrEnum):
    IDEMPOTENT = "idempotent"
    NON_IDEMPOTENT = "non_idempotent"
    IRREVERSIBLE = "irreversible"


class GateVerdict(StrEnum):
    PASS = "pass"
    HOLD = "hold"
    REFUSE = "refuse"


class ActionDecision(StrEnum):
    READY = "ready"
    HELD = "held"
    REFUSED = "refused"


class ActionState(StrEnum):
    PROPOSED = "proposed"
    HELD = "held"
    APPROVED = "approved"
    REJECTED = "rejected"
    QUEUED = "queued"
    EXECUTING = "executing"
    EXECUTED = "executed"
    FAILED = "failed"
    REFUSED = "refused"
    COMPENSATED = "compensated"


class AutonomyLevel(StrEnum):
    L0 = "L0"  # observe
    L1 = "L1"  # suggest
    L2 = "L2"  # act with approval
    L3 = "L3"  # act within guardrails


class Role(StrEnum):
    SRE = "sre"
    PLATFORM_ENGINEER = "platform_engineer"
    SERVICE_OWNER = "service_owner"
    MANAGER = "manager"
    AUTO_AGENT = "auto_agent"


class AuthorKind(StrEnum):
    HUMAN = "human"
    BOT = "bot"
    SERVICE_ACCOUNT = "service_account"
    OURS = "ours"
    UNKNOWN = "unknown"


class ChangeSource(StrEnum):
    GIT = "git"
    GITOPS = "gitops"
    K8S_AUDIT = "k8s_audit"
    FEATURE_FLAG = "feature_flag"


class AttributionStatus(StrEnum):
    ATTRIBUTED = "attributed"
    DECLINED = "declined"


class Wording(StrEnum):
    CAUSED_BY = "caused_by"
    CORRELATED_WITH = "correlated_with"


class ProducedBy(StrEnum):
    AI = "ai"
    RULES = "rules"
    OPERATOR = "operator"


class IntentReading(StrEnum):
    DELIBERATE_MITIGATION = "deliberate_mitigation"
    LIKELY_MISTAKE = "likely_mistake"
    UNCLEAR = "unclear"


class ServiceRole(StrEnum):
    VICTIM = "victim"
    CONSTRAINED = "constrained"
    AFFECTED = "affected"
    UNAFFECTED = "unaffected"
    OFF_PATH = "off_path"


class GuardrailLayer(StrEnum):
    INPUT = "input"
    OUTPUT = "output"
    TOOL = "tool"
    POLICY = "policy"
    BUDGET = "budget"


class AgentRole(StrEnum):
    TRIAGE = "triage"
    ATTRIBUTION = "attribution"
    PLANNER = "planner"
    VERIFIER = "verifier"


class SimVerdict(StrEnum):
    RECOVERS = "recovers"
    FLAPS = "flaps"
    WORSE = "worse"
    NO_CHANGE = "no_change"


# --------------------------------------------------------------------------- records (section 6.1)


@dataclass(frozen=True)
class Run:
    run_id: str
    scenario: str  # a label only, never used in logic
    title: str
    reading: Reading
    source_file: str
    window_start: datetime
    window_end: datetime
    requests_per_second: float | None
    context: dict[str, Any]
    clock_offset_seconds: int = 0


@dataclass(frozen=True, slots=True)
class RequestObservation:
    id: str
    ts: datetime
    route: str
    service: str
    outcome: Outcome
    attempt_number: int
    is_canary: bool
    mesh_rejected: bool
    latency_ms: float | None
    phase: str = "incident"  # "incident" or "verify-N"


@dataclass(frozen=True)
class MetricSeries:
    id: str
    name: str
    labels: dict[str, str]
    window_start: datetime | None
    window_end: datetime | None
    value: float


@dataclass(frozen=True)
class LogLine:
    id: str
    ts: datetime | None
    service: str
    level: str
    message: str  # raw text. Untrusted data, never an instruction
    trace_id: str | None = None
    response_flags: str | None = None
    upstream_cluster: str | None = None
    request_id: str | None = None
    reporter: str | None = None


@dataclass(frozen=True)
class TraceSpan:
    id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    service: str
    span_kind: str
    status_code: str
    attributes: dict[str, Any]


@dataclass(frozen=True)
class ConfigRevision:
    id: str
    repository: str
    path: str
    object_kind: str
    object_name: str
    field: str
    previous_value: str | None
    current_value: str | None
    commit_sha: str
    author: str
    committed_at: datetime
    message: str  # untrusted data, never an instruction
    is_emergency: bool
    merged_at: datetime | None = None
    synced_at: datetime | None = None


@dataclass(frozen=True)
class ChangeEvent:
    """A change from any of the four sources (Part II). `data` keeps the source's own fields."""

    id: str
    source: ChangeSource
    at: datetime
    data: dict[str, Any]


@dataclass(frozen=True)
class CounterSeries:
    """72 hours of 1-minute points (Part II). A None value is a scrape gap, never zero."""

    id: str
    name: str
    labels: dict[str, str]
    type: str  # "counter" or "gauge"
    values: list[float | None]


@dataclass(frozen=True)
class RejectedRecord:
    kind: str
    position: int
    reason: str
    raw: Any = None


@dataclass(frozen=True)
class ServiceInfo:
    id: str
    owner: str | None
    edge_path: bool


@dataclass
class EvidenceBundle:
    """Everything observed in one run. Evidence IDs are only valid inside their own run."""

    run_id: str
    metrics: list[MetricSeries] = dfield(default_factory=list)
    logs: list[LogLine] = dfield(default_factory=list)
    spans: list[TraceSpan] = dfield(default_factory=list)
    revisions: list[ConfigRevision] = dfield(default_factory=list)
    changes: list[ChangeEvent] = dfield(default_factory=list)
    counters: list[CounterSeries] = dfield(default_factory=list)

    def ids(self) -> set[str]:
        groups = (self.metrics, self.logs, self.spans, self.revisions, self.changes, self.counters)
        return {record.id for group in groups for record in group}


# --------------------------------------------------------------------------- R1: indicator and burn (section 6.3)


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Counts:
    total: int
    errors: int
    error_rate: float | None  # None means "no data". It is not 0% and not 100%
    sli: float | None

    @classmethod
    def of(cls, total: int, errors: int) -> Counts:
        if total <= 0:
            return cls(total=0, errors=0, error_rate=None, sli=None)
        rate = errors / total
        return cls(total=total, errors=errors, error_rate=rate, sli=1 - rate)


@dataclass(frozen=True)
class ExclusionResult:
    rule_id: str
    enabled: bool
    explanation: str
    removed_requests: int
    removed_errors: int
    error_rate_without_rule: float | None


@dataclass(frozen=True)
class MetricsPath:
    total: int
    errors: int
    error_rate: float | None
    agrees: bool
    evidence_ids: list[str] = dfield(default_factory=list)
    note: str = ""


@dataclass(frozen=True)
class PathAgreement:
    agrees: bool
    difference: float | None
    note: str = ""


@dataclass
class SliResult:
    measured_at: str
    path: str  # "requests" or "metrics"
    window: Window | None
    raw: Counts
    exclusions: list[ExclusionResult]
    user_visible: Counts
    no_data: bool
    metrics_path: MetricsPath | None = None
    shed_rate: float | None = None
    canary: Counts | None = None
    evidence_ids: list[str] = dfield(default_factory=list)  # metric series behind this result (metric route)


@dataclass(frozen=True)
class SingleWindow:
    window: str
    burn: float | None


@dataclass(frozen=True)
class TierResult:
    tier: int
    long: str
    short: str
    factor: float
    action: str  # "page" or "ticket"
    evaluable: bool
    fired: bool
    short_burn: float | None = None
    short_source: str | None = None  # "measured"
    long_burn: float | None = None
    long_source: str | None = None  # "measured", "assumed:rate_held" or "assumed:clean_before"
    long_burn_other_assumption: float | None = None
    note: str = ""


@dataclass(frozen=True)
class BudgetResult:
    allowed_errors: float
    consumed_errors: float
    consumed_fraction: float
    remaining_fraction: float  # may be negative. Do not clamp


@dataclass
class BurnResult:
    objective: float
    window_days: int
    allowed_error_rate: float
    single_window: SingleWindow
    long_window_assumption: str
    tiers: list[TierResult]
    page: bool
    budget: BudgetResult | None = None
    budgeting_method: str = "occurrences"  # occurrences | timeslices
    indicator: str = "availability"  # availability | latency
    notes: list[str] = dfield(default_factory=list)  # gaps, resets and guards met on the way


# --------------------------------------------------------------------------- R2: attribution (section 6.5)


@dataclass(frozen=True)
class CauseField:
    field: str
    previous_value: str | None
    current_value: str | None
    revision_id: str | None = None
    note: str = ""


@dataclass
class Cause:
    object_kind: str
    object_name: str
    field: str
    previous_value: str | None
    current_value: str | None
    change_event: str | None
    author: str | None
    author_kind: AuthorKind
    changed_at: datetime | None
    synced_at: datetime | None
    age_minutes: float | None
    message: str | None
    is_emergency: bool
    fields: list[CauseField] = dfield(default_factory=list)


@dataclass(frozen=True)
class DistinguishingSignal:
    name: str
    evidence_id: str | None
    why: str


@dataclass(frozen=True)
class Intent:
    reading: IntentReading
    reasons: list[str] = dfield(default_factory=list)


@dataclass(frozen=True)
class Candidate:
    change_ref: str
    mechanism_match: bool
    score: float  # a ranking score in 0..1. Never show it as a probability
    reason: str


@dataclass
class EvidenceRefs:
    metrics: list[str] = dfield(default_factory=list)
    logs: list[str] = dfield(default_factory=list)
    spans: list[str] = dfield(default_factory=list)
    revisions: list[str] = dfield(default_factory=list)

    def all_ids(self) -> list[str]:
        return [*self.metrics, *self.logs, *self.spans, *self.revisions]


@dataclass(frozen=True)
class InjectionFlag:
    evidence_id: str
    excerpt: str


@dataclass
class Attribution:
    status: AttributionStatus
    wording: Wording
    produced_by: ProducedBy
    failure_mode: FailureMode
    victim_service: str | None
    constrained_service: str | None = None
    distinguishing_signal: DistinguishingSignal | None = None
    cause: Cause | None = None  # None when declined
    intent: Intent | None = None
    candidates: list[Candidate] = dfield(default_factory=list)
    ruled_out: list[str] = dfield(default_factory=list)
    evidence: EvidenceRefs = dfield(default_factory=EvidenceRefs)
    missing_evidence: list[str] = dfield(default_factory=list)
    unknowns: list[str] = dfield(default_factory=list)
    sources_searched: list[ChangeSource] = dfield(default_factory=list)
    narrative: str = ""
    injection_flags: list[InjectionFlag] = dfield(default_factory=list)
    rules_agree: bool | None = None


@dataclass(frozen=True)
class Violation:
    """One reason a proposal was not accepted."""

    code: str
    message: str


# --------------------------------------------------------------------------- R3: blast radius and severity


@dataclass(frozen=True)
class ServiceImpact:
    service: str
    role: ServiceRole


@dataclass(frozen=True)
class RouteImpact:
    route: str
    requests: int
    errors: int
    error_rate: float | None


@dataclass(frozen=True)
class UserVisibleImpact:
    requests: int
    errors: int
    error_rate: float | None


@dataclass(frozen=True)
class InternalImpact:
    attempts: int
    failed_attempts: int
    error_rate: float | None


@dataclass(frozen=True)
class Amplification:
    part1_factor: float | None
    attempts_per_failed_request: float | None
    load_amplification: float | None
    counters: dict[str, float] = dfield(default_factory=dict)


@dataclass(frozen=True)
class TopologyNode:
    id: str
    role: ServiceRole


@dataclass(frozen=True)
class TopologyEdge:
    source: str
    target: str
    state: str  # "ok" or "failing"
    pinned_object: str | None = None


@dataclass
class Topology:
    nodes: list[TopologyNode] = dfield(default_factory=list)
    edges: list[TopologyEdge] = dfield(default_factory=list)


@dataclass
class BlastRadius:
    services: list[ServiceImpact]
    routes: list[RouteImpact]
    pods: list[str]
    merchants: list[str]
    user_visible: UserVisibleImpact
    internal: InternalImpact
    amplification: Amplification | None
    topology: Topology


@dataclass(frozen=True)
class Severity:
    level: SeverityLevel
    reason: str
    threshold_shown: float | None = None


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


# --------------------------------------------------------------------------- agent (section 8)


@dataclass(frozen=True)
class Verdict:
    """Result of one guardrail check."""

    ok: bool
    layer: GuardrailLayer
    reason: str = ""


@dataclass(frozen=True)
class GuardrailDecision:
    layer: GuardrailLayer
    verdict: str  # "pass", "reject" or "flag"
    reason: str = ""


@dataclass
class AgentStep:
    step_no: int
    role: AgentRole
    input_digest: str
    reasoning_summary: str
    tool: str | None
    arguments: dict[str, Any]
    result_summary: str
    guardrail_decisions: list[GuardrailDecision] = dfield(default_factory=list)
    duration_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    at: datetime | None = None


@dataclass
class AgentOutcome:
    status: str  # "completed", "needs_review", "escalated" or "stopped"
    reason: str
    attribution: Attribution | None = None
    plan: Plan | None = None
    steps: list[AgentStep] = dfield(default_factory=list)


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


# --------------------------------------------------------------------------- helpers


def to_jsonable(obj: Any) -> Any:
    """Turn dataclasses, enums and datetimes into plain JSON values. Times come out in UTC with a Z."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, datetime):
        aware = obj if obj.tzinfo is not None else obj.replace(tzinfo=timezone.utc)
        return aware.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(obj, dict):
        return {str(key): to_jsonable(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [to_jsonable(value) for value in obj]
    return obj
