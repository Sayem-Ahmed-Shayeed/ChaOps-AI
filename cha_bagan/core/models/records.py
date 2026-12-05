"""The input records of one run (PLAN.md section 6.1): requests, metrics, logs, spans and changes."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from typing import Any

from .enums import (
    ChangeSource,
    Outcome,
    Reading,
)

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
