"""Claude adapter for the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

- Model `claude-haiku-5-5` (config/agent.yaml), no temperature, top_p or top_k.
- The read tools are sent with "strict": True. The two proposal tools (propose_attribution, propose_plan)
  are sent with "strict": False: with them strict the API refuses the request ("The compiled grammar is
  too large"). Every schema still has "additionalProperties": False, and the output guardrail checks
  their arguments against the same schema, so nothing unchecked gets through.
- Effort per role: low for triage and the verifier (short summaries), medium for attribution and the
  planner. Each role is its own conversation, so the level never changes inside one.
- The whole response.content list goes back as the assistant turn, unchanged and with its
  thinking blocks (kept in ReasoningReply.raw). One tool_result per tool_use, all in the next user turn.
- usage.input_tokens and usage.output_tokens are recorded, with usage.cache_creation_input_tokens and
  usage.cache_read_input_tokens when the response carries them.
- Every call sends the top-level `cache_control: {"type": "ephemeral"}` field, so the API caches the
  prefix (tools, system, messages) up to the last block and moves that breakpoint forward. Prompts under
  the model's minimum size are simply not cached. Nothing that changes per call may sit in tools or system.
- Timeout, rate limit, API error, refusal or no credits: ReasoningUnavailable, so the caller falls
  back to the rules adapter and flags the incident "AI unavailable".
- The API key is never put in a log line, an error message or an event.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from typing import Any, Protocol

from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.ports import ReasoningReply, ReasoningRequest, ReasoningUnavailable, ToolCall, ToolSpec
from cha_bagan.paths import dotenv_value

MAX_TOKENS = 8000
EFFORT = "medium"  # Haiku 5.5's own default, set explicitly so a model change does not change it silently
ROLE_EFFORT = {"triage": "low", "verifier": "low"}  # fewer thinking tokens where the answer is a short summary
NON_STRICT_TOOLS = frozenset({"propose_attribution", "propose_plan"})  # too large for one strict grammar
CACHE_CONTROL = {"type": "ephemeral"}  # automatic prompt caching: the 5-minute cache, one breakpoint per call
_PLACEHOLDERS = {"", "CHANGE_ME", "your-api-key"}


class Breaker(Protocol):
    """A circuit breaker from adapters/resilience.py (Tomal). Duck-typed so either side can change."""

    def allow(self) -> bool: ...

    def record_success(self) -> None: ...

    def record_failure(self) -> None: ...


class Bulkhead(Protocol):
    """A bulkhead from adapters/resilience.py: slot() raises when every slot stays busy."""

    def slot(self) -> contextlib.AbstractContextManager[None]: ...


class RetryBudget(Protocol):
    def record_call(self) -> None: ...

    def try_retry(self) -> bool: ...


def _retryable(exc: Exception) -> bool:
    """A timeout, a lost connection, a rate limit or a server error may pass. A bad request or key will not."""
    import anthropic

    if isinstance(exc, anthropic.APIConnectionError):  # includes the timeout
        return True
    return isinstance(exc, anthropic.APIStatusError) and (exc.status_code == 429 or exc.status_code >= 500)


def _api_key() -> str | None:
    """ANTHROPIC_API_KEY from the environment, else from the repo's .env. Placeholders count as missing."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key not in _PLACEHOLDERS:
        return key
    key = dotenv_value("ANTHROPIC_API_KEY")
    return None if key in _PLACEHOLDERS else key


def to_anthropic_tools(specs: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "name": s.name,
            "description": s.description,
            "input_schema": s.input_schema,
            "strict": s.name not in NON_STRICT_TOOLS,
        }
        for s in specs
    ]


def effort_for(system: str) -> str:
    """The effort level for the role named on the system prompt's first line: "[role:triage]"."""
    first = system.splitlines()[0] if system else ""
    role = first.strip().strip("[]").partition(":")[2]
    return ROLE_EFFORT.get(role, EFFORT)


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


def _token_count(value: Any) -> int:
    """A usage field as an int. Missing or non-integer values (older responses, test doubles) count as 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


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
        cache_write_tokens=_token_count(getattr(usage, "cache_creation_input_tokens", 0)),
        cache_read_tokens=_token_count(getattr(usage, "cache_read_input_tokens", 0)),
        raw=list(response.content),
    )


class ClaudeReasoning:
    name = "claude"

    retry_pause_s = 0.5

    def __init__(
        self,
        config: ReasoningConfig,
        client: Any = None,
        breaker: Breaker | None = None,
        bulkhead: Bulkhead | None = None,
        retry_budget: RetryBudget | None = None,
    ) -> None:
        self.config = config
        self._client = client
        self.breaker = breaker
        self.bulkhead = bulkhead
        self.retry_budget = retry_budget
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
                    # our own single retry below, counted against the retry budget
                    **({"api_key": key} if key else {}), timeout=float(self.config.timeout_seconds), max_retries=0
                )
            except anthropic.AnthropicError as exc:  # no credentials of any kind
                raise ReasoningUnavailable(f"no Anthropic credentials: {type(exc).__name__}") from None
        return self._client

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        from cha_bagan.adapters.resilience import BulkheadFull

        with contextlib.ExitStack() as stack:
            if self.bulkhead is not None:  # taken before the breaker, so a half-open trial is never stranded
                try:
                    stack.enter_context(self.bulkhead.slot())
                except BulkheadFull:
                    raise ReasoningUnavailable("too many AI calls in flight (bulkhead full)") from None
            return self._complete(request)

    def _create(self, **kwargs: Any) -> Any:
        """One call, and at most one retry of a passing failure, when the retry budget allows it."""
        kwargs.setdefault("cache_control", dict(CACHE_CONTROL))  # every Claude call, agent loop and Sardar alike
        if self.retry_budget is not None:
            self.retry_budget.record_call()
        try:
            return self._get_client().messages.create(**kwargs)
        except Exception as exc:
            if not _retryable(exc) or (self.retry_budget is not None and not self.retry_budget.try_retry()):
                raise
        time.sleep(self.retry_pause_s)
        return self._get_client().messages.create(**kwargs)

    def _complete(self, request: ReasoningRequest) -> ReasoningReply:
        import anthropic

        if self.breaker is not None and not self.breaker.allow():
            raise ReasoningUnavailable("the AI circuit breaker is open")
        self.calls += 1
        try:
            response = self._create(
                model=self.config.model,
                max_tokens=MAX_TOKENS,
                system=request.system,
                tools=to_anthropic_tools(request.tools),
                messages=to_anthropic_messages(request.messages),
                output_config={"effort": effort_for(request.system)},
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
            detail = ""
            if exc.status_code == 400:  # the provider's own words say what to fix; they never contain the key
                detail = ": " + " ".join(str(getattr(exc, "message", "")).split())[:200]
            raise ReasoningUnavailable(f"provider error {exc.status_code} ({type(exc).__name__}){detail}") from None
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
