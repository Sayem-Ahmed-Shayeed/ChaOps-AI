"""R1: the user-visible error rate and the burn against the error budget (PLAN.md section 6.3)."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime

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
