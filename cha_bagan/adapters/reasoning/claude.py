"""Claude adapter for the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

Read before coding:
  https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use
  https://platform.claude.com/docs/en/build-with-claude/effort

TODO(Muhon):
- client = anthropic.Anthropic()  (reads ANTHROPIC_API_KEY from the environment)
- client.messages.create(model=..., max_tokens=..., system=..., tools=[...], messages=...)
- Every tool: "strict": True, and "additionalProperties": False in its input_schema.
- Do not send temperature, top_p or top_k.
- While stop_reason == "tool_use": append the whole response.content list as the assistant turn,
  unchanged and with its thinking blocks, then send one tool_result per tool_use in the next
  user turn. Keep response.content in ReasoningReply.raw for that.
- Record usage.input_tokens and usage.output_tokens.
- Timeout, rate limit, API error or no credits: raise ReasoningUnavailable.
- Never put the API key in a log line, an error message or an event.
"""

from __future__ import annotations

from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.ports import ReasoningReply, ReasoningRequest


class ClaudeReasoning:
    name = "claude"

    def __init__(self, config: ReasoningConfig) -> None:
        self.config = config

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        raise NotImplementedError("ClaudeReasoning.complete: see PLAN.md section 8.2")
