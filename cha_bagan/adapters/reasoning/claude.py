"""Claude adapter for the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

- Model `claude-haiku-5-5` (config/agent.yaml), strict tools, no temperature, top_p or top_k.
- Every tool: "strict": True, and "additionalProperties": False in its input_schema.
- The whole response.content list goes back as the assistant turn, unchanged and with its
  thinking blocks (kept in ReasoningReply.raw). One tool_result per tool_use, all in the next user turn.
- usage.input_tokens and usage.output_tokens are recorded.
- Timeout, rate limit, API error, refusal or no credits: ReasoningUnavailable, so the caller falls
  back to the rules adapter and flags the incident "AI unavailable".
- The API key is never put in a log line, an error message or an event.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.ports import ReasoningReply, ReasoningRequest, ReasoningUnavailable, ToolCall, ToolSpec
from cha_bagan.paths import REPO_ROOT

MAX_TOKENS = 8000
EFFORT = "medium"  # Haiku 5.5's own default, set explicitly so a model change does not change it silently
_PLACEHOLDERS = {"", "CHANGE_ME", "your-api-key"}


class Breaker(Protocol):
    """A circuit breaker from adapters/resilience.py (Tomal). Duck-typed so either side can change."""

    def allow(self) -> bool: ...

    def record_success(self) -> None: ...

    def record_failure(self) -> None: ...


def _api_key() -> str | None:
    """ANTHROPIC_API_KEY from the environment, else from the repo's .env. Placeholders count as missing."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key not in _PLACEHOLDERS:
        return key
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ANTHROPIC_API_KEY":
                value = value.strip().strip('"').strip("'")
                return None if value in _PLACEHOLDERS else value
    return None


def to_anthropic_tools(specs: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {"name": s.name, "description": s.description, "input_schema": s.input_schema, "strict": True} for s in specs
    ]


def to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The agent's provider-neutral turns as Messages API turns.

    user:      {"role": "user", "content": str}
    assistant: {"role": "assistant", "content": str | None, "tool_calls": [...], "raw": provider blocks}
    tool:      {"role": "tool", "tool_call_id": str, "content": str, "is_error": bool}
    Tool results and any user text after them are sent together in one user turn.
    """
    out: list[dict[str, Any]] = []

    def user_blocks() -> list[dict[str, Any]]:
        if out and out[-1]["role"] == "user":
            last = out[-1]
            if isinstance(last["content"], str):
                last["content"] = [{"type": "text", "text": last["content"]}]
            return last["content"]
        out.append({"role": "user", "content": []})
        return out[-1]["content"]

    for message in messages:
        role = message["role"]
        if role == "assistant":
            if message.get("raw") is not None:
                content: Any = message["raw"]  # unchanged, thinking blocks included
            else:
                content = []
                if message.get("content"):
                    content.append({"type": "text", "text": message["content"]})
                for call in message.get("tool_calls") or []:
                    content.append(
                        {"type": "tool_use", "id": call["id"], "name": call["name"], "input": call["arguments"] or {}}
                    )
            out.append({"role": "assistant", "content": content})
        elif role == "tool":
            user_blocks().append(
                {
                    "type": "tool_result",
                    "tool_use_id": message["tool_call_id"],
                    "content": message["content"],
                    "is_error": bool(message.get("is_error")),
                }
            )
        else:
            if out and out[-1]["role"] == "user":
                user_blocks().append({"type": "text", "text": message["content"]})
            else:
                out.append({"role": "user", "content": message["content"]})
    return out


def from_anthropic_response(response: Any) -> ReasoningReply:
    texts: list[str] = []
    calls: list[ToolCall] = []
    for block in response.content:
        if block.type == "text":
            texts.append(block.text)
        elif block.type == "tool_use":
            arguments = block.input if isinstance(block.input, dict) else None
            calls.append(
                ToolCall(id=block.id, name=block.name, arguments=arguments, raw_arguments=json.dumps(block.input))
            )
    usage = getattr(response, "usage", None)
    return ReasoningReply(
        text="\n".join(texts) if texts else None,
        tool_calls=calls,
        stop_reason=response.stop_reason or "end_turn",
        tokens_in=getattr(usage, "input_tokens", 0) or 0,
        tokens_out=getattr(usage, "output_tokens", 0) or 0,
        raw=list(response.content),
    )


class ClaudeReasoning:
    name = "claude"

    def __init__(self, config: ReasoningConfig, client: Any = None, breaker: Breaker | None = None) -> None:
        self.config = config
        self._client = client
        self.breaker = breaker
        self.calls = 0
        self.failures = 0

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic

            key = _api_key()
            if not key and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
                # The SDK would build a client and fail only on the first request, over the network.
                raise ReasoningUnavailable("no Anthropic API key: set ANTHROPIC_API_KEY in .env")
            try:
                self._client = anthropic.Anthropic(
                    **({"api_key": key} if key else {}), timeout=float(self.config.timeout_seconds), max_retries=1
                )
            except anthropic.AnthropicError as exc:  # no credentials of any kind
                raise ReasoningUnavailable(f"no Anthropic credentials: {type(exc).__name__}") from None
        return self._client

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        import anthropic

        if self.breaker is not None and not self.breaker.allow():
            raise ReasoningUnavailable("the AI circuit breaker is open")
        self.calls += 1
        try:
            response = self._get_client().messages.create(
                model=self.config.model,
                max_tokens=MAX_TOKENS,
                system=request.system,
                tools=to_anthropic_tools(request.tools),
                messages=to_anthropic_messages(request.messages),
                output_config={"effort": EFFORT},
            )
        except anthropic.APITimeoutError:
            self._failed()
            raise ReasoningUnavailable(f"the model did not answer within {self.config.timeout_seconds} s") from None
        except anthropic.RateLimitError:
            self._failed()
            raise ReasoningUnavailable("rate limited by the provider") from None
        except anthropic.AuthenticationError:
            self._failed()
            raise ReasoningUnavailable("the API key was rejected (check .env)") from None
        except anthropic.APIStatusError as exc:
            self._failed()
            raise ReasoningUnavailable(f"provider error {exc.status_code} ({type(exc).__name__})") from None
        except anthropic.APIConnectionError:
            self._failed()
            raise ReasoningUnavailable("could not reach the provider") from None
        except ReasoningUnavailable:
            self._failed()
            raise
        if response.stop_reason == "refusal":
            self._failed()
            raise ReasoningUnavailable("the model declined to answer (refusal)")
        if self.breaker is not None:
            self.breaker.record_success()
        return from_anthropic_response(response)

    def _failed(self) -> None:
        self.failures += 1
        if self.breaker is not None:
            self.breaker.record_failure()
