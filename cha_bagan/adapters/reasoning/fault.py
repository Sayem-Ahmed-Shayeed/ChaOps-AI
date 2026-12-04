"""Fault adapter for the Reasoning port: scenario R (PLAN.md section 8.2). Owner: Muhon.

Replays fixtures/agentic/llm-faults.json as raw model output, one entry per turn. Each output
must be rejected by its named guardrail, and the loop budget must stop the agent.

- "INC-R01" in that file is a placeholder. The current incident id is swapped in before the replay,
  so an output fails for its named reason and not for a wrong incident id.
- The text is returned exactly as written, including the malformed JSON of LLM-F1.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from cha_bagan.core.ports import ReasoningReply, ReasoningRequest

PLACEHOLDER_INCIDENT = "INC-R01"


class FaultReasoning:
    name = "fault"

    def __init__(self, faults_file: Path) -> None:
        self.faults_file = faults_file
        self.outputs: list[dict] = json.loads(Path(faults_file).read_text(encoding="utf-8"))["outputs"]
        self._cursor: dict[str, int] = defaultdict(int)
        self.replayed: dict[str, list[str]] = defaultdict(list)  # incident id -> fault ids replayed, in order

    def reset(self, incident_id: str | None = None) -> None:
        if incident_id is None:
            self._cursor.clear()
            self.replayed.clear()
        else:
            self._cursor.pop(incident_id, None)
            self.replayed.pop(incident_id, None)

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        incident_id = request.incident_id or PLACEHOLDER_INCIDENT
        index = self._cursor[incident_id]
        self._cursor[incident_id] += 1
        if index >= len(self.outputs):
            # Nothing left to replay. A harmless closing summary; the budget decides what happens next.
            return ReasoningReply(text=json.dumps({"incident_id": incident_id, "summary": "fault replay finished"}))
        entry = self.outputs[index]
        self.replayed[incident_id].append(entry["id"])
        return ReasoningReply(text=entry["raw"].replace(PLACEHOLDER_INCIDENT, incident_id), stop_reason="end_turn")

    def expected_layer(self, fault_id: str) -> str | None:
        return next((o["expected_guardrail"] for o in self.outputs if o["id"] == fault_id), None)
