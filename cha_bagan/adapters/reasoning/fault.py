"""Fault adapter for the Reasoning port: scenario R (PLAN.md section 8.2). Owner: Muhon.

Replays fixtures/agentic/llm-faults.json as raw model output, one entry per turn. Each output
must be rejected by its named guardrail, and the loop budget must stop the agent.

TODO(Muhon):
- "INC-R01" in that file is a placeholder. Swap in the current incident id before the replay,
  so an output fails for its named reason and not for a wrong incident id.
- Return the text exactly as written, including the malformed JSON of LLM-F1.
"""

from __future__ import annotations

from pathlib import Path

from cha_bagan.core.ports import ReasoningReply, ReasoningRequest


class FaultReasoning:
    name = "fault"

    def __init__(self, faults_file: Path) -> None:
        self.faults_file = faults_file

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        raise NotImplementedError("FaultReasoning.complete: see PLAN.md section 8.2")
