"""The agent's step log (PLAN.md section 8): each step, its guardrail decisions and the outcome."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from typing import Any

from .attribution import (
    Attribution,
)
from .enums import (
    AgentRole,
    GuardrailLayer,
)
from .plan import (
    Plan,
)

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
    cache_write_tokens: int = 0  # prompt-cache writes of the reply, like tokens_in
    cache_read_tokens: int = 0  # prompt-cache reads of the reply, like tokens_in
    at: datetime | None = None


@dataclass
class AgentOutcome:
    status: str  # "completed", "needs_review", "escalated" or "stopped"
    reason: str
    attribution: Attribution | None = None
    plan: Plan | None = None
    steps: list[AgentStep] = dfield(default_factory=list)
