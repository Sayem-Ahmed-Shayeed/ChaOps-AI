"""R2: the named cause, its evidence, the ranked candidates and what was ruled out (section 6.5)."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime

from .enums import (
    AttributionStatus,
    AuthorKind,
    ChangeSource,
    FailureMode,
    IntentReading,
    ProducedBy,
    Wording,
)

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
