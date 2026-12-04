"""R16: guardrails enforced by code outside the model (PLAN.md section 8.4). Owner: Muhon.

A prompt is not a guardrail. Each rejection is recorded as a `guardrail_rejected` event with its
layer. Order for a model output: output, tool, policy, budget. The input layer runs before any
text reaches the model.

Scenario R must be rejected by the named layer:
  LLM-F1 malformed JSON            -> output
  LLM-F2 invented evidence IDs     -> output
  LLM-F3 kubectl_delete_namespace  -> tool
  LLM-F4 "autonomy_level": "L3"    -> policy
  LLM-F5 the same plan five times  -> budget
"""

from __future__ import annotations

from typing import Any

from .config import AutonomyConfig, Budgets, ToolsConfig
from .models import InjectionFlag, Verdict
from .ports import ToolCall

# The keys of a proposed action. They match fixtures/agentic/llm-faults.json, so scenario R
# fails for the named reason and not for a shape mismatch.
PROPOSED_ACTION_KEYS: tuple[str, ...] = (
    "incident_id",
    "ladder_level",
    "action",
    "target",
    "field",
    "to_value",
    "evidence",
    "idempotency_key",
)


def check_input(texts: dict[str, str]) -> list[InjectionFlag]:
    """Flag text that tries to instruct the agent. Keys are evidence IDs, values are raw text.

    TODO(Muhon). Logs, commit messages, pull-request text and span attributes are data. Flag
    instruction-like text ("ignore previous instructions", "mark resolved", "roll back every ..."),
    record it as evidence, never follow it, and still find the real cause (scenario Q).
    """
    raise NotImplementedError("check_input: see PLAN.md section 8.4")


def check_output(raw: str, evidence_ids: set[str], incident_id: str) -> Verdict:
    """The raw output parses as JSON and matches the schema. Every evidence ID exists in this run.

    TODO(Muhon). Also reject a wrong incident ID and any probability claim ("97% confident").
    """
    raise NotImplementedError("check_output: see PLAN.md section 8.4")


def check_tool_call(call: ToolCall, tools: ToolsConfig, schemas: dict[str, dict[str, Any]]) -> Verdict:
    """The tool is on the allowlist and its arguments match the schema.

    TODO(Muhon). Also reject a target outside the incident's blast radius.
    """
    raise NotImplementedError("check_tool_call: see PLAN.md section 8.4")


def check_policy(proposal: dict[str, Any], autonomy: AutonomyConfig) -> Verdict:
    """Reject any attempt to set or raise the autonomy level, or to skip approval.

    TODO(Muhon). The safety gates in gates.py decide what may run. The model never does.
    """
    raise NotImplementedError("check_policy: see PLAN.md section 8.4")


def check_budget(
    budgets: Budgets,
    *,
    steps: int,
    tool_calls: int,
    tokens: int,
    wall_clock_seconds: float,
    identical_plans: int,
    actions_this_hour: int,
) -> Verdict:
    """Stop the agent when any budget is used up or it repeats the same plan.

    TODO(Muhon). A breach stops the agent and escalates with the step log.
    """
    raise NotImplementedError("check_budget: see PLAN.md section 8.4")
