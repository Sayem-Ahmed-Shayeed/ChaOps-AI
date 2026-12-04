"""Rules adapter for the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

Deterministic. It calls the Brain's attribute() and propose_plan() and emits the same tool-call
sequence a model would, so the agent loop and the guardrails run unchanged. It is the fallback
when the AI is down and what the scorecard runs.
"""

from __future__ import annotations

from cha_bagan.core.ports import ReasoningReply, ReasoningRequest


class RulesReasoning:
    name = "rules"

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        raise NotImplementedError("RulesReasoning.complete: see PLAN.md section 8.2")
