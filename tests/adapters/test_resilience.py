"""The AI circuit breaker (PLAN.md 8.7): closed, open after failures in a row, half-open after a cool-down."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cha_bagan.adapters.reasoning.claude import ClaudeReasoning
from cha_bagan.adapters.resilience import CircuitBreaker, breaker_for, reset_breakers
from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.ports import ReasoningRequest, ReasoningUnavailable


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def test_it_opens_after_failures_in_a_row_and_a_success_resets_the_count():
    breaker = CircuitBreaker("llm", failures_to_open=3, clock=Clock())

    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == "closed" and breaker.allow()

    breaker.record_failure()
    assert breaker.state == "open"
    assert not breaker.allow()


def test_after_the_cool_down_one_trial_call_decides():
    clock = Clock()
    breaker = CircuitBreaker("llm", failures_to_open=1, cool_down_s=60, clock=clock)
    breaker.record_failure()

    clock.t = 59
    assert not breaker.allow()
    assert breaker.snapshot()["half_open_in_s"] == 1

    clock.t = 60
    assert breaker.state == "half_open"
    assert breaker.allow()
    assert not breaker.allow()  # only one trial at a time
    breaker.record_failure()
    assert breaker.state == "open"

    clock.t = 120
    assert breaker.allow()
    breaker.record_success()
    assert breaker.state == "closed"
    assert breaker.snapshot() == {
        "name": "llm",
        "state": "closed",
        "failures_in_a_row": 0,
        "failures_to_open": 1,
        "half_open_in_s": None,
    }


def test_one_breaker_per_adapter_name_for_the_whole_process():
    reset_breakers()
    assert breaker_for("llm") is breaker_for("llm")
    assert breaker_for("llm") is not breaker_for("other")
    reset_breakers()


def test_once_open_the_claude_adapter_stops_calling_the_provider():
    class Down:
        calls = 0

        def create(self, **kwargs):
            Down.calls += 1
            raise ReasoningUnavailable("could not reach the provider")

    breaker = CircuitBreaker("llm", failures_to_open=2, clock=Clock())
    adapter = ClaudeReasoning(ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=Down()), breaker=breaker)
    request = ReasoningRequest(system="x", messages=[{"role": "user", "content": "go"}])

    for _ in range(4):
        with pytest.raises(ReasoningUnavailable):
            adapter.complete(request)

    assert Down.calls == 2
    assert breaker.state == "open"
