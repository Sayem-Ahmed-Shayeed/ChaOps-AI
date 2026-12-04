"""The Claude, rules and fault adapters behind the Reasoning port (PLAN.md section 8.2). No network."""

from __future__ import annotations

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from cha_bagan.adapters.reasoning import make_reasoning
from cha_bagan.adapters.reasoning.claude import (
    NON_STRICT_TOOLS,
    ClaudeReasoning,
    effort_for,
    to_anthropic_messages,
    to_anthropic_tools,
)
from cha_bagan.adapters.reasoning.fault import FaultReasoning
from cha_bagan.adapters.reasoning.rules import RulesContext, RulesReasoning
from cha_bagan.core.agent import tool_specs
from cha_bagan.core.config import ReasoningConfig, SafetyConfig
from cha_bagan.core.models import AgentRole, Reading
from cha_bagan.core.ports import ReasoningRequest, ReasoningUnavailable

from .conftest import FAULTS_FILE, INCIDENT, ScriptedReasoning, attribution_a

# --------------------------------------------------------------------------- claude


class FakeMessages:
    def __init__(self, responses=None, error=None):
        self.responses = list(responses or [])
        self.error = error
        self.kwargs: list[dict] = []

    def create(self, **kwargs):
        self.kwargs.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.responses.pop(0)


def fake_response(*blocks, stop_reason="tool_use"):
    return SimpleNamespace(
        content=list(blocks), stop_reason=stop_reason, usage=SimpleNamespace(input_tokens=1200, output_tokens=300)
    )


def tool_use(name, args, id_="toolu_1"):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=args)


def claude_with(messages: FakeMessages) -> ClaudeReasoning:
    return ClaudeReasoning(ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=messages))


def _all_objects_strict(schema, path="$"):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            assert schema.get("additionalProperties") is False, path
            assert set(schema.get("required", [])) == set(schema.get("properties", {})), path
        for key, value in schema.items():
            _all_objects_strict(value, f"{path}.{key}")
    elif isinstance(schema, list):
        for i, value in enumerate(schema):
            _all_objects_strict(value, f"{path}[{i}]")


def test_every_tool_schema_is_strict(agent_config):
    for spec in tool_specs(agent_config.tools):
        _all_objects_strict(spec.input_schema, spec.name)


def test_request_uses_strict_read_tools_and_no_sampling_params(agent_config):
    thinking = SimpleNamespace(type="thinking", thinking="", signature="sig")
    messages = FakeMessages([fake_response(thinking, tool_use("get_trace", {"trace_id": "tr-a01"}))])
    reply = claude_with(messages).complete(
        ReasoningRequest(
            system="[role:triage]\nhi",
            messages=[{"role": "user", "content": "go"}],
            tools=tool_specs(agent_config.tools),
            incident_id=INCIDENT,
        )
    )
    sent = messages.kwargs[0]
    assert sent["model"] == "claude-haiku-5-5"
    assert all(t["strict"] is True for t in sent["tools"] if t["name"] not in NON_STRICT_TOOLS)
    assert sent["output_config"] == {"effort": "low"}  # triage
    assert not {"temperature", "top_p", "top_k", "tool_choice"} & set(sent)
    assert reply.tool_calls[0].name == "get_trace" and reply.tool_calls[0].arguments == {"trace_id": "tr-a01"}
    assert (reply.tokens_in, reply.tokens_out) == (1200, 300)
    assert reply.raw[0] is thinking  # kept unchanged for the next turn


def test_the_large_proposal_tools_are_sent_non_strict(agent_config):
    """With them strict the API answers 400 "The compiled grammar is too large" (seen live by Sayem)."""
    sent = {t["name"]: t["strict"] for t in to_anthropic_tools(tool_specs(agent_config.tools))}
    assert sent["propose_attribution"] is False and sent["propose_plan"] is False
    assert all(strict for name, strict in sent.items() if name not in NON_STRICT_TOOLS)


def test_non_strict_proposals_are_still_checked_against_their_schema(ctx_a, run):
    from .conftest import call_reply, happy_script

    script = happy_script()
    broken = {k: v for k, v in attribution_a().items() if k != "evidence"}  # a required key missing
    script[AgentRole.ATTRIBUTION].insert(1, call_reply(("propose_attribution", {**broken, "confidence": "97%"})))
    outcome = run(ctx_a, ScriptedReasoning(script))
    rejected = [d for s in outcome.steps for d in s.guardrail_decisions if d.verdict == "reject"]
    assert rejected and rejected[0].layer.value in ("tool", "output")
    assert outcome.attribution.cause.change_event == "a41f9c2"  # the corrected call that followed was accepted


@pytest.mark.parametrize(
    ("role", "effort"),
    [("triage", "low"), ("attribution", "medium"), ("planner", "medium"), ("verifier", "low")],
)
def test_effort_follows_the_role(role, effort):
    assert effort_for(f"[role:{role}]\nYou are Sardar") == effort
    assert effort_for("") == "medium"


def test_a_400_says_what_the_provider_objected_to():
    error = anthropic.BadRequestError(
        "The compiled grammar is too large, which would cause performance issues.",
        response=httpx2.Response(400, request=httpx2.Request("POST", "https://x")),
        body=None,
    )
    with pytest.raises(ReasoningUnavailable) as caught:
        claude_with(FakeMessages(error=error)).complete(
            ReasoningRequest(system="x", messages=[{"role": "user", "content": "go"}])
        )
    assert "compiled grammar is too large" in str(caught.value)


def test_conversation_passes_raw_blocks_back_and_groups_tool_results():
    raw = [SimpleNamespace(type="thinking"), SimpleNamespace(type="tool_use")]
    converted = to_anthropic_messages(
        [
            {"role": "user", "content": "brief"},
            {"role": "assistant", "content": None, "tool_calls": [], "raw": raw},
            {"role": "tool", "tool_call_id": "a", "content": "{}", "is_error": False},
            {"role": "tool", "tool_call_id": "b", "content": "{}", "is_error": True},
            {"role": "user", "content": "feedback"},
        ]
    )
    assert [m["role"] for m in converted] == ["user", "assistant", "user"]
    assert converted[1]["content"] is raw
    blocks = converted[2]["content"]
    assert [b["type"] for b in blocks] == ["tool_result", "tool_result", "text"]
    assert blocks[1]["is_error"] is True


@pytest.mark.parametrize(
    "error",
    [
        anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
        anthropic.RateLimitError(
            "slow down", response=httpx2.Response(429, request=httpx2.Request("POST", "https://x")), body=None
        ),
        anthropic.InternalServerError(
            "boom", response=httpx2.Response(500, request=httpx2.Request("POST", "https://x")), body=None
        ),
        anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
    ],
)
def test_provider_failures_become_reasoning_unavailable(error, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-value")
    with pytest.raises(ReasoningUnavailable) as caught:
        claude_with(FakeMessages(error=error)).complete(
            ReasoningRequest(system="x", messages=[{"role": "user", "content": "go"}])
        )
    assert "sk-ant" not in str(caught.value)


def test_refusal_becomes_reasoning_unavailable():
    response = fake_response(SimpleNamespace(type="text", text=""), stop_reason="refusal")
    with pytest.raises(ReasoningUnavailable):
        claude_with(FakeMessages([response])).complete(
            ReasoningRequest(system="x", messages=[{"role": "user", "content": "go"}])
        )


def test_open_breaker_skips_the_call():
    class OpenBreaker:
        def allow(self):
            return False

        def record_success(self):
            raise AssertionError

        def record_failure(self):
            raise AssertionError

    messages = FakeMessages([])
    adapter = ClaudeReasoning(
        ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=messages), breaker=OpenBreaker()
    )
    with pytest.raises(ReasoningUnavailable):
        adapter.complete(ReasoningRequest(system="x", messages=[]))
    assert messages.kwargs == []


def test_claude_drives_the_agent_loop_end_to_end(ctx_a, run):
    """A fake Messages API speaking the real block shapes takes scenario A to a held rollback."""
    turns = [
        fake_response(
            SimpleNamespace(
                type="text", text=json.dumps({"incident_id": INCIDENT, "summary": "UO", "hypothesis": "pool_overflow"})
            ),
            stop_reason="end_turn",
        ),
        fake_response(tool_use("propose_attribution", attribution_a(), "toolu_a")),
        fake_response(
            SimpleNamespace(type="text", text='Done.\n```json\n{"incident_id": "INC-0001", "summary": "a41f9c2"}\n```'),
            stop_reason="end_turn",
        ),
        fake_response(
            SimpleNamespace(type="text", text=json.dumps({"incident_id": INCIDENT, "summary": "no action"})),
            stop_reason="end_turn",
        ),
        fake_response(
            SimpleNamespace(
                type="text",
                text=json.dumps(
                    {"incident_id": INCIDENT, "summary": "ok", "agree": True, "concerns": [], "question": None}
                ),
            ),
            stop_reason="end_turn",
        ),
    ]
    messages = FakeMessages(turns)
    outcome = run(ctx_a, claude_with(messages))
    assert outcome.status == "completed", outcome.reason
    assert outcome.attribution.produced_by.value == "ai"
    second_attribution_turn = messages.kwargs[2]["messages"]
    assert second_attribution_turn[-1]["content"][0]["type"] == "tool_result"
    assert second_attribution_turn[-1]["content"][0]["tool_use_id"] == "toolu_a"


# --------------------------------------------------------------------------- fault


def test_fault_adapter_swaps_the_placeholder_and_keeps_raw_text():
    fault = FaultReasoning(FAULTS_FILE)
    first = fault.complete(ReasoningRequest(system="x", messages=[], incident_id="INC-0042"))
    assert first.text.startswith('{"incident_id": "INC-0042"') and first.text.endswith('"MET-A4", ')
    assert "INC-R01" not in fault.complete(ReasoningRequest(system="x", messages=[], incident_id="INC-0042")).text


# --------------------------------------------------------------------------- rules


def test_rules_adapter_runs_the_same_loop(ctx_a, run, run_a, monkeypatch, clock_a):
    from cha_bagan.core import agent as agent_module

    scripted = ScriptedReasoning({})
    expected, _ = agent_module.attribution_from_args(
        attribution_a(), ctx_a, clock_a.now(), agent_module.ProducedBy.RULES
    )
    monkeypatch.setattr("cha_bagan.core.attribution.attribute", lambda *a, **k: expected)
    monkeypatch.setattr("cha_bagan.core.ladder.propose_plan", lambda *a, **k: None)
    rules = RulesReasoning(
        lambda incident_id: RulesContext(
            run_a.evidence, run_a.directory, clock_a.now(), Reading.CORRECTED, SafetyConfig()
        )
    )
    outcome = run(ctx_a, rules)
    assert outcome.status == "completed", outcome.reason
    assert outcome.attribution.produced_by.value == "rules"
    assert outcome.attribution.cause.change_event == "a41f9c2"
    assert scripted.requests == []


def test_rules_adapter_without_the_brain_is_unavailable(run_a, clock_a):
    rules = RulesReasoning(
        lambda incident_id: RulesContext(
            run_a.evidence, run_a.directory, clock_a.now(), Reading.CORRECTED, SafetyConfig()
        )
    )
    try:
        from cha_bagan.core.attribution import attribute

        attribute(run_a.evidence, run_a.directory, clock_a.now(), Reading.CORRECTED, SafetyConfig())
    except NotImplementedError:
        with pytest.raises(ReasoningUnavailable):
            rules.complete(
                ReasoningRequest(system=f"[role:{AgentRole.TRIAGE.value}]", messages=[], incident_id=INCIDENT)
            )
    else:
        pytest.skip("the Brain's attribute() is implemented")


def test_make_reasoning_picks_the_configured_adapter():
    assert make_reasoning(ReasoningConfig(adapter="llm")).name == "claude"
    assert make_reasoning(ReasoningConfig(adapter="rules")).name == "rules"
    assert make_reasoning(ReasoningConfig(adapter="fault")).name == "fault"
