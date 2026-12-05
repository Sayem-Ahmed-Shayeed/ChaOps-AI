"""Prompt caching on every Claude call: the request field, the recorded numbers, the stable prefix. No network."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

from cha_bagan.adapters.reasoning.chat import ChatReasoning
from cha_bagan.adapters.reasoning.claude import (
    CACHE_CONTROL,
    ClaudeReasoning,
    from_anthropic_response,
    to_anthropic_messages,
    to_anthropic_tools,
)
from cha_bagan.core.agent import tool_specs
from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.models import AgentRole
from cha_bagan.core.ports import ReasoningRequest

from .conftest import INCIDENT, ScriptedReasoning, happy_script


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.kwargs: list[dict] = []

    def create(self, **kwargs):
        self.kwargs.append(kwargs)
        return self.responses.pop(0)


def response(usage: SimpleNamespace, text: str = "ok"):
    block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(content=[block], stop_reason="end_turn", usage=usage)


def cached_usage(read: int = 0, write: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=40, output_tokens=12, cache_creation_input_tokens=write, cache_read_input_tokens=read
    )


def prefix_bytes(kwargs: dict) -> str:
    """What the cache keys on: tools, then system, then the first message. Must not change between steps."""
    first = kwargs["messages"][0]
    return json.dumps({"tools": kwargs["tools"], "system": kwargs["system"], "first": first}, sort_keys=True)


def request(agent_config, messages: list[dict]) -> ReasoningRequest:
    return ReasoningRequest(
        system="[role:triage]\nYou triage one incident.",
        messages=messages,
        tools=tool_specs(agent_config.tools),
        incident_id=INCIDENT,
    )


def test_every_claude_call_carries_automatic_caching(agent_config):
    fake = FakeMessages([response(cached_usage())])
    adapter = ClaudeReasoning(ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=fake))
    adapter.complete(request(agent_config, [{"role": "user", "content": "go"}]))
    assert fake.kwargs[0]["cache_control"] == {"type": "ephemeral"}


def test_sardar_chat_calls_carry_caching_too():
    fake = FakeMessages([response(cached_usage())])
    chat = ChatReasoning(ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=fake))
    chat.complete(
        ReasoningRequest(system="[role:chat]\nanswer", messages=[{"role": "user", "content": "why?"}], tools=[])
    )
    assert fake.kwargs[0]["cache_control"] == CACHE_CONTROL
    assert "tools" not in fake.kwargs[0]


def test_cache_numbers_are_recorded_on_the_reply():
    reply = from_anthropic_response(response(cached_usage(read=900, write=0)))
    assert (reply.cache_read_tokens, reply.cache_write_tokens) == (900, 0)
    reply = from_anthropic_response(response(cached_usage(read=0, write=1500)))
    assert (reply.cache_read_tokens, reply.cache_write_tokens) == (0, 1500)


def test_usage_without_cache_fields_still_works():
    old = SimpleNamespace(input_tokens=1200, output_tokens=300)  # an older response with no cache fields
    reply = from_anthropic_response(SimpleNamespace(content=[SimpleNamespace(type="text", text="x")],
                                                    stop_reason="end_turn", usage=old))
    assert (reply.tokens_in, reply.tokens_out) == (1200, 300)
    assert (reply.cache_read_tokens, reply.cache_write_tokens) == (0, 0)


def test_a_non_integer_cache_field_counts_as_zero():
    odd = SimpleNamespace(input_tokens=5, output_tokens=2, cache_read_input_tokens=None, cache_creation_input_tokens=True)
    reply = from_anthropic_response(SimpleNamespace(content=[], stop_reason="end_turn", usage=odd))
    assert (reply.cache_read_tokens, reply.cache_write_tokens) == (0, 0)


def test_the_cached_prefix_is_byte_identical_on_two_steps(agent_config):
    fake = FakeMessages([response(cached_usage()), response(cached_usage(read=800))])
    adapter = ClaudeReasoning(ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=fake))
    brief = {"role": "user", "content": "Incident brief, fixed for the whole phase."}
    first = request(agent_config, [brief])
    adapter.complete(first)
    second_messages = [brief, {"role": "assistant", "content": "calling a tool", "tool_calls": [], "raw": None},
                       {"role": "tool", "tool_call_id": "toolu_1", "content": "{}", "is_error": False}]
    adapter.complete(replace(first, messages=second_messages))
    assert prefix_bytes(fake.kwargs[0]) == prefix_bytes(fake.kwargs[1])


def test_the_agent_loop_steps_share_one_prefix(agent_config, ctx_a, run):
    reasoning = ScriptedReasoning(happy_script())
    run(ctx_a, reasoning)
    attribution = [r for r in reasoning.requests if r.system.startswith("[role:attribution]")]
    assert len(attribution) >= 2
    prefixes = {
        json.dumps(
            {"tools": to_anthropic_tools(r.tools), "system": r.system, "first": to_anthropic_messages(r.messages)[0]},
            sort_keys=True,
        )
        for r in attribution
    }
    assert len(prefixes) == 1


def test_agent_steps_record_the_cache_numbers(ctx_a, run):
    script = happy_script()
    triage = script[AgentRole.TRIAGE][0]
    script[AgentRole.TRIAGE][0] = replace(triage, cache_read_tokens=512, cache_write_tokens=700)
    outcome = run(ctx_a, ScriptedReasoning(script))
    # the first triage step is a guardrail entry without a reply: the reply's numbers sit on the next step
    carrying = [s for s in outcome.steps if s.tokens_in]
    assert [(s.cache_read_tokens, s.cache_write_tokens) for s in carrying if s.role is AgentRole.TRIAGE] == [(512, 700)]
    assert all(s.cache_read_tokens == 0 for s in outcome.steps if s not in carrying)
