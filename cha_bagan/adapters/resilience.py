"""Circuit breaker, bulkhead and retry budget around every outbound adapter (statement section 19). Owner: Tomal.

- CircuitBreaker: closed, open after N failures in a row, half-open after a cool-down. Around Claude
  (PLAN.md section 8.7: when it is open the rules answer and the incident is flagged "AI unavailable")
  and around each live telemetry backend (when it is open the recorded files answer at once).
- Bulkhead: a cap on calls in flight per adapter, so one slow dependency cannot use every thread.
  A call waits a moment for a free slot, then is refused, and the fallback answers.
- RetryBudget: one retry of a failed call is allowed only while retries stay under a share of the
  calls in the last minute, so retries cannot amplify an outage (the same idea as M's fix).
One of each per adapter name for the whole process. The worker saves their state in the store so
every API copy can show it.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from cha_bagan.core.ports import Reasoning, ReasoningReply, ReasoningRequest, ReasoningUnavailable

log = logging.getLogger("cha_bagan.resilience")


class FallbackSafeReasoning:
    """Any failure of the model adapter means "unavailable", so the rules always take over."""

    def __init__(self, inner: Reasoning) -> None:
        self.inner = inner
        self.name = inner.name

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        try:
            return self.inner.complete(request)
        except ReasoningUnavailable:
            raise
        except Exception as exc:  # missing key, SDK or network error we did not foresee
            log.warning("the %s adapter failed: %s", self.name, type(exc).__name__)
            raise ReasoningUnavailable(f"{self.name} adapter failed: {type(exc).__name__}") from exc


class CircuitBreaker:
    """closed -> open after `failures_to_open` failures in a row -> half_open once `cool_down_s` has passed.

    In half_open one trial call goes through: a success closes the breaker, a failure opens it again.
    While it is open the adapter is not called at all, so the rules answer at once instead of after a timeout.
    """

    def __init__(
        self,
        name: str,
        failures_to_open: int = 3,
        cool_down_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.failures_to_open = failures_to_open
        self.cool_down_s = cool_down_s
        self._clock = clock
        self._lock = threading.Lock()
        self._state = "closed"
        self._failures = 0
        self._opened_at: float | None = None
        self._trial = False

    def _cool_down_over(self) -> None:
        if self._state == "open" and self._opened_at is not None and self._clock() - self._opened_at >= self.cool_down_s:
            self._state = "half_open"
            self._trial = False

    @property
    def state(self) -> str:
        with self._lock:
            self._cool_down_over()
            return self._state

    def allow(self) -> bool:
        with self._lock:
            self._cool_down_over()
            if self._state == "open":
                return False
            if self._state == "half_open":
                if self._trial:
                    return False
                self._trial = True
            return True

    def record_success(self) -> None:
        with self._lock:
            if self._state != "closed":
                log.info("the %s breaker closed", self.name)
            self._state, self._failures, self._opened_at, self._trial = "closed", 0, None, False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._state == "half_open" or self._failures >= self.failures_to_open:
                if self._state != "open":
                    log.warning("the %s breaker opened after %d failure(s)", self.name, self._failures)
                self._state, self._opened_at, self._trial = "open", self._clock(), False

    def snapshot(self) -> dict[str, Any]:
        """What GET /ready and the platform page show."""
        with self._lock:
            self._cool_down_over()
            reopens = None
            if self._state == "open" and self._opened_at is not None:
                reopens = round(max(0.0, self.cool_down_s - (self._clock() - self._opened_at)), 1)
            return {
                "name": self.name,
                "state": self._state,
                "failures_in_a_row": self._failures,
                "failures_to_open": self.failures_to_open,
                "half_open_in_s": reopens,
            }


class BulkheadFull(RuntimeError):
    """Every slot of a bulkhead stayed busy for the whole wait."""


class Bulkhead:
    """At most `max_in_flight` calls to one adapter at a time. A call waits up to `wait_s` for a slot."""

    def __init__(self, name: str, max_in_flight: int = 4, wait_s: float = 5.0) -> None:
        self.name = name
        self.max_in_flight = max_in_flight
        self.wait_s = wait_s
        self._slots = threading.BoundedSemaphore(max_in_flight)
        self._lock = threading.Lock()
        self._in_flight = 0
        self._refused = 0

    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._slots.acquire(timeout=self.wait_s):
            with self._lock:
                self._refused += 1
            log.warning("the %s bulkhead is full (%d in flight)", self.name, self.max_in_flight)
            raise BulkheadFull(f"{self.name}: {self.max_in_flight} calls already in flight")
        with self._lock:
            self._in_flight += 1
        try:
            yield
        finally:
            with self._lock:
                self._in_flight -= 1
            self._slots.release()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"name": self.name, "in_flight": self._in_flight, "max_in_flight": self.max_in_flight,
                    "refused": self._refused}


class RetryBudget:
    """Retries may add at most `ratio` of the calls made in the last `window_s`, and `min_retries` always.

    With 20%, an adapter that fails every call makes at most 1.2 calls per request instead of 2.
    """

    def __init__(
        self,
        name: str,
        ratio: float = 0.2,
        min_retries: int = 3,
        window_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.ratio = ratio
        self.min_retries = min_retries
        self.window_s = window_s
        self._clock = clock
        self._lock = threading.Lock()
        self._calls: deque[float] = deque()
        self._retries: deque[float] = deque()
        self._denied = 0

    def _trim(self) -> None:
        cut = self._clock() - self.window_s
        for times in (self._calls, self._retries):
            while times and times[0] < cut:
                times.popleft()

    def record_call(self) -> None:
        with self._lock:
            self._trim()
            self._calls.append(self._clock())

    def try_retry(self) -> bool:
        """True, and the retry is counted, when the budget allows one more retry now."""
        with self._lock:
            self._trim()
            if len(self._retries) < max(self.min_retries, int(self.ratio * len(self._calls))):
                self._retries.append(self._clock())
                return True
            self._denied += 1
            return False

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._trim()
            return {"name": self.name, "calls_last_minute": len(self._calls), "retries_last_minute": len(self._retries),
                    "ratio": self.ratio, "denied": self._denied}


_BREAKERS: dict[str, CircuitBreaker] = {}
_BULKHEADS: dict[str, Bulkhead] = {}
_BUDGETS: dict[str, RetryBudget] = {}
_BREAKERS_LOCK = threading.Lock()


def breaker_for(name: str) -> CircuitBreaker:
    """One breaker per adapter name for the whole process, so failures in one job count for the next."""
    with _BREAKERS_LOCK:
        if name not in _BREAKERS:
            _BREAKERS[name] = CircuitBreaker(name)
        return _BREAKERS[name]


def bulkhead_for(name: str, max_in_flight: int = 4, wait_s: float = 5.0) -> Bulkhead:
    with _BREAKERS_LOCK:
        if name not in _BULKHEADS:
            _BULKHEADS[name] = Bulkhead(name, max_in_flight, wait_s)
        return _BULKHEADS[name]


def retry_budget_for(name: str) -> RetryBudget:
    with _BREAKERS_LOCK:
        if name not in _BUDGETS:
            _BUDGETS[name] = RetryBudget(name)
        return _BUDGETS[name]


def resilience_snapshot() -> dict[str, list[dict[str, Any]]]:
    """Every breaker, bulkhead and retry budget this process has made, for the platform page."""
    with _BREAKERS_LOCK:
        breakers, bulkheads, budgets = list(_BREAKERS.values()), list(_BULKHEADS.values()), list(_BUDGETS.values())
    return {
        "breakers": [b.snapshot() for b in breakers],
        "bulkheads": [b.snapshot() for b in bulkheads],
        "retry_budgets": [b.snapshot() for b in budgets],
    }


def reset_breakers() -> None:
    """For tests: forget every breaker, bulkhead and retry budget."""
    with _BREAKERS_LOCK:
        _BREAKERS.clear()
        _BULKHEADS.clear()
        _BUDGETS.clear()
