"""The fixed sets of values the records use: states, levels, verdicts, roles and kinds."""

from __future__ import annotations

from enum import StrEnum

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
