"""Ports: the interfaces the core owns (PLAN.md section 6.9, statement section 19). Owner: Araf.

Adapters in cha_bagan/adapters/ implement these. The core never imports an adapter.
Which adapter is active is chosen in config/app.yaml and config/agent.yaml, so one can be
swapped while the same incident runs.

These are first versions. Refine a signature when you implement it, and tell the team.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from typing import Any, Protocol

from .events import HistoryEvent
from .models import (
    ChangeEvent,
    ChangeSource,
    ConfigRevision,
    CounterSeries,
    LogLine,
    MetricSeries,
    PlanAction,
    Reading,
    SimResult,
    TraceSpan,
)

# --------------------------------------------------------------------------- driven ports: telemetry


class MetricsQuery(Protocol):
    def series(
        self, run_id: str, name: str | None = None, labels: Mapping[str, str] | None = None
    ) -> Sequence[MetricSeries]:
        """Window totals that match. An empty result means "not collected", never zero."""
        ...

    def counters(
        self, run_id: str, name: str | None = None, labels: Mapping[str, str] | None = None
    ) -> Sequence[CounterSeries]:
        """72-hour series that match (Part II)."""
        ...


class LogQuery(Protocol):
    def logs(
        self,
        run_id: str,
        service: str | None = None,
        contains: str | None = None,
        trace_id: str | None = None,
        limit: int = 20,
    ) -> Sequence[LogLine]: ...


class TraceQuery(Protocol):
    def trace(self, run_id: str, trace_id: str) -> Sequence[TraceSpan]:
        """The spans of one trace. A missing parent span is reported, not invented."""
        ...


class ChangeEventSource(Protocol):
    """The statement calls this port ChangeEvent. The record type already has that name."""

    def revisions(self, run_id: str, path: str | None = None) -> Sequence[ConfigRevision]: ...

    def changes(
        self, run_id: str, since: datetime | None = None, sources: Sequence[ChangeSource] | None = None
    ) -> Sequence[ChangeEvent]: ...

    def sources_searched(self, run_id: str) -> Sequence[ChangeSource]:
        """Every source that was actually searched, including the ones that returned nothing."""
        ...


# --------------------------------------------------------------------------- driven ports: acting


class Remediation(Protocol):
    def apply(self, run_id: str, action: PlanAction, *, dry_run: bool, idempotency_key: str) -> SimResult:
        """Carry out one action. With dry_run nothing is changed. The same key applies at most once."""
        ...


class GitRemote(Protocol):
    """The repository a fix goes through (R11). A branch is the pull request. Used by `core/saga.py`."""

    def head(self) -> str:
        """The commit main points at."""
        ...

    def read(self, path: str) -> str:
        """The file's text on main."""
        ...

    def open_pr(self, branch: str, path: str, content: str, message: str) -> str:
        """Commit `content` to `path` on `branch`, from main. The same branch twice opens nothing new."""
        ...

    def close_pr(self, branch: str) -> None: ...

    def ci(self, branch: str) -> str | None:
        """None when the checks pass, otherwise why they failed."""
        ...

    def merge(self, branch: str) -> str:
        """Merge the branch into main. Returns the merge commit."""
        ...

    def revert(self, commit: str, message: str) -> str:
        """A new commit on main that undoes `commit`. History is never rewritten."""
        ...

    def sync(self, revision: str) -> None:
        """The GitOps controller applies this revision to the cluster."""
        ...


class Notification(Protocol):
    def notify(
        self, incident_id: str, kind: str, title: str, body: str, data: Mapping[str, Any] | None = None
    ) -> str:
        """Queue a message for a human. Returns the notification id."""
        ...


# --------------------------------------------------------------------------- driven ports: reasoning


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None when the model's arguments could not be parsed
    raw_arguments: str = ""


@dataclass
class ReasoningRequest:
    system: str
    messages: list[dict[str, Any]]  # the conversation so far. Tool results are wrapped as data
    tools: list[ToolSpec] = dfield(default_factory=list)
    incident_id: str | None = None


@dataclass
class ReasoningReply:
    """Raw model output. Nothing in it is trusted until the guardrails have checked it."""

    text: str | None
    tool_calls: list[ToolCall] = dfield(default_factory=list)
    stop_reason: str = "end_turn"
    tokens_in: int = 0
    tokens_out: int = 0
    cache_write_tokens: int = 0  # input tokens written to the prompt cache (the adapter fills it, 0 otherwise)
    cache_read_tokens: int = 0  # input tokens read from the prompt cache
    raw: Any = None  # the provider's own content blocks, passed back unchanged on the next turn


class ReasoningUnavailable(Exception):
    """Timeout, rate limit, API error or no credits. The caller falls back to rules and flags the incident."""


class Reasoning(Protocol):
    name: str

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        """One model turn. Raises ReasoningUnavailable when the provider cannot answer."""
        ...


# --------------------------------------------------------------------------- driven ports: state and time


class AuditStore(Protocol):
    def append(self, event: HistoryEvent) -> HistoryEvent:
        """Append one event and return it with its seq. Events are never updated or deleted."""
        ...

    def history(self, entity_id: str) -> Sequence[HistoryEvent]: ...

    def incident_events(self, incident_id: str) -> Sequence[HistoryEvent]: ...


class Clock(Protocol):
    def now(self) -> datetime:
        """A timezone-aware time in UTC."""
        ...


# --------------------------------------------------------------------------- driving port


class IncidentCommand(Protocol):
    """What the API and the worker may ask the application to do."""

    def start_run(self, scenario: str, reading: Reading) -> str:
        """Load one scenario file as a new run and queue its analysis. Returns the run id."""
        ...

    def analyse_run(self, run_id: str) -> list[str]:
        """Run the pipeline for one run. Returns the ids of the incidents it opened."""
        ...

    def decide_attribution(self, incident_id: str, decision: str, actor: str, role: str, note: str = "") -> None: ...

    def decide_approval(
        self, incident_id: str, action_id: str, decision: str, action_hash: str, actor: str, role: str, rationale: str
    ) -> None: ...

    def request_action(self, incident_id: str, action_id: str, idempotency_key: str, actor: str, role: str) -> str:
        """Validate and queue one action. The worker runs it. Returns the action state."""
        ...

    def verify(self, incident_id: str, actor: str, role: str, note: str = "") -> None: ...

    def close(self, incident_id: str, actor: str, role: str, recovery_note: str) -> None: ...


# --------------------------------------------------------------------------- driven ports: service catalog


class CatalogUnavailable(Exception):
    """The catalog could not be read (no answer, a refused token, a timeout). Shown as "catalog unavailable"."""


@dataclass(frozen=True)
class CatalogService:
    """One service as a company's catalog describes it. Every text is data, never an instruction."""

    name: str
    owner_team: str | None
    oncall: str | None
    pagerduty_service_id: str | None
    tier: str | None
    lifecycle: str | None
    system: str | None
    depends_on: tuple[str, ...]
    slo_ref: str | None
    source: str
    description: str | None = None


@dataclass(frozen=True)
class CatalogRead:
    adapter: str
    source: str
    read_at: datetime
    services: tuple[CatalogService, ...]
    problems: tuple[str, ...] = ()  # malformed files or documents, reported and skipped


class ServiceCatalog(Protocol):
    name: str

    def read(self, now: datetime) -> CatalogRead:
        """Every Component the catalog holds, stamped with `now`. Raises CatalogUnavailable when it cannot be read."""
        ...
