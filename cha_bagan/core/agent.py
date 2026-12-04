"""R15: Sardar, the bounded agent loop (PLAN.md section 8). Owner: Muhon.

The loop observes, plans, acts through a tool and reflects. It never writes incident state
directly. State changes only through tool results and human decisions. Every model output
passes the guardrails in guardrails.py before anything acts on it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from dataclasses import field as dfield
from typing import Any

from .config import AutonomyConfig, Budgets, ToolsConfig
from .models import AgentOutcome, AgentStep, EvidenceBundle
from .ports import Clock, Reasoning, ToolSpec

# A tool takes validated arguments and returns a plain JSON-ready result.
ToolFunction = Callable[[dict[str, Any]], Any]


@dataclass
class Toolbox:
    """The only way the agent touches the world. No shell and no raw cluster write."""

    specs: list[ToolSpec] = dfield(default_factory=list)
    functions: Mapping[str, ToolFunction] = dfield(default_factory=dict)


@dataclass
class AgentContext:
    incident_id: str
    run_id: str
    summary: str  # the indicator and burn, as text and numbers. Never raw request rows
    evidence: EvidenceBundle
    corrections: list[str] = dfield(default_factory=list)  # earlier operator corrections to reuse and cite


def run_agent(
    ctx: AgentContext,
    reasoning: Reasoning,
    toolbox: Toolbox,
    budgets: Budgets,
    autonomy: AutonomyConfig,
    tools: ToolsConfig,
    clock: Clock,
    on_step: Callable[[AgentStep], None],
    should_stop: Callable[[], bool],
) -> AgentOutcome:
    """Run the loop for one incident until it finishes, asks the operator, or is stopped.

    TODO(Muhon). Rules from PLAN.md section 8:
    - Roles: triage, attribution, planner, verifier. One model with role prompts from prompts/.
    - Call `on_step` after every step, so the step log can be replayed.
    - Check `should_stop` before every step. The kill switch and a human takeover stop the loop
      within one step.
    - Guardrail order for every model output: output, tool, policy, budget. Input is checked
      before the text reaches the model.
    - A budget breach, or the same plan more than `max_identical_plans` times, stops the agent
      and escalates with the step log.
    - When `reasoning` raises ReasoningUnavailable, return status "needs_review" so the caller
      falls back to the rules adapter and flags the incident "AI unavailable".
    - When unsure, call `ask_operator` with one specific question.
    """
    raise NotImplementedError("run_agent: see PLAN.md section 8")
