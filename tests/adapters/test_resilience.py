"""Resilience (statement section 19): the circuit breaker (PLAN.md 8.7), the bulkhead and the retry budget."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from cha_bagan.adapters.reasoning.claude import ClaudeReasoning
from cha_bagan.adapters.resilience import (
    Bulkhead,
    BulkheadFull,
    CircuitBreaker,
    RetryBudget,
    breaker_for,
    bulkhead_for,
    reset_breakers,
    resilience_snapshot,
    retry_budget_for,
)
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


# ------------------------------------------------------------------- bulkhead and retry budget


def test_a_full_bulkhead_refuses_after_its_wait_and_frees_the_slot_afterwards():
    bulkhead = Bulkhead("llm", max_in_flight=1, wait_s=0.01)
    with bulkhead.slot():
        assert bulkhead.snapshot()["in_flight"] == 1
        with pytest.raises(BulkheadFull):
            with bulkhead.slot():
                pass
    with bulkhead.slot():  # free again
        pass
    assert bulkhead.snapshot() == {"name": "llm", "in_flight": 0, "max_in_flight": 1, "refused": 1}


def test_a_waiting_call_gets_the_slot_when_it_is_released():
    bulkhead = Bulkhead("loki", max_in_flight=1, wait_s=2.0)
    entered, release, got = threading.Event(), threading.Event(), []

    def holder():
        with bulkhead.slot():
            entered.set()
            release.wait(2)

    thread = threading.Thread(target=holder)
    thread.start()
    entered.wait(2)
    threading.Timer(0.05, release.set).start()
    with bulkhead.slot():
        got.append(True)
    thread.join()
    assert got == [True] and bulkhead.snapshot()["refused"] == 0


def test_the_retry_budget_allows_retries_up_to_its_share_of_calls():
    now = [0.0]
    budget = RetryBudget("llm", ratio=0.2, min_retries=3, window_s=60, clock=lambda: now[0])
    for _ in range(10):
        budget.record_call()
    assert [budget.try_retry() for _ in range(4)] == [True, True, True, False]  # the minimum of 3, then refused
    for _ in range(10):
        budget.record_call()
    assert budget.try_retry() is True  # 20 calls: 20% is 4
    assert budget.try_retry() is False
    now[0] = 61.0  # the minute has passed
    assert budget.try_retry() is True
    assert budget.snapshot()["denied"] == 2


def test_the_snapshot_lists_every_guard_the_process_made():
    bulkhead_for("llm")
    retry_budget_for("llm")
    breaker_for("llm")
    snapshot = resilience_snapshot()
    assert [b["name"] for b in snapshot["breakers"]] == ["llm"]
    assert [b["name"] for b in snapshot["bulkheads"]] == ["llm"]
    assert [b["name"] for b in snapshot["retry_budgets"]] == ["llm"]


class _Flaky:
    """Fails with each of `errors` in turn, then answers with a refusal-free empty reply."""

    def __init__(self, *errors):
        self.errors = list(errors)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return SimpleNamespace(content=[], stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def _timeout():
    import anthropic
    import httpx

    return anthropic.APITimeoutError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))


def _bad_request():
    import anthropic
    import httpx

    response = httpx.Response(400, request=httpx.Request("POST", "https://x"))
    return anthropic.BadRequestError("bad", response=response, body=None)


def _claude(messages, **guards):
    adapter = ClaudeReasoning(ReasoningConfig(adapter="llm"), client=SimpleNamespace(messages=messages), **guards)
    adapter.retry_pause_s = 0
    return adapter


REQUEST = ReasoningRequest(system="x", messages=[{"role": "user", "content": "go"}])


def test_claude_retries_a_timeout_once_within_the_budget():
    flaky = _Flaky(_timeout())
    budget = RetryBudget("llm")

    _claude(flaky, retry_budget=budget).complete(REQUEST)

    assert flaky.calls == 2
    assert budget.snapshot()["retries_last_minute"] == 1


def test_claude_never_retries_a_bad_request():
    flaky = _Flaky(_bad_request())
    with pytest.raises(ReasoningUnavailable):
        _claude(flaky, retry_budget=RetryBudget("llm")).complete(REQUEST)
    assert flaky.calls == 1


def test_a_spent_retry_budget_means_no_retry():
    budget = RetryBudget("llm", min_retries=0)
    flaky = _Flaky(_timeout())
    with pytest.raises(ReasoningUnavailable):
        _claude(flaky, retry_budget=budget).complete(REQUEST)
    assert flaky.calls == 1 and budget.snapshot()["denied"] == 1


def test_a_full_bulkhead_hands_over_to_the_rules_without_calling_claude():
    bulkhead = Bulkhead("llm", max_in_flight=1, wait_s=0.01)
    breaker = CircuitBreaker("llm", failures_to_open=1, clock=Clock())
    flaky = _Flaky()
    with bulkhead.slot():
        with pytest.raises(ReasoningUnavailable, match="bulkhead"):
            _claude(flaky, bulkhead=bulkhead, breaker=breaker).complete(REQUEST)
    assert flaky.calls == 0
    assert breaker.state == "closed"  # our own limit is not the provider failing
