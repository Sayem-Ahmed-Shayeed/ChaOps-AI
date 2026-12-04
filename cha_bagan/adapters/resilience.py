"""Circuit breaker, bulkhead and retry budget around every outbound adapter (statement section 19). Owner: Tomal.

TODO(Tomal). Used first around the Claude adapter (PLAN.md section 8.7): when the breaker is
open the rules adapter takes over and the incident is flagged "AI unavailable".

- CircuitBreaker: closed, open after N failures in a row, half-open after a cool-down.
  Expose the state for GET /api/ready and GET /api/platform.
- Bulkhead: a cap on calls in flight per adapter, so one slow dependency cannot use every worker.
- RetryBudget: retries allowed as a share of calls, so retries cannot amplify an outage.
Done: FallbackSafeReasoning and CircuitBreaker (one per adapter name, shared by every job in the worker;
the worker saves its state in the store so every API copy can show it). Bulkhead and retry budget: to do.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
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


_BREAKERS: dict[str, CircuitBreaker] = {}
_BREAKERS_LOCK = threading.Lock()


def breaker_for(name: str) -> CircuitBreaker:
    """One breaker per adapter name for the whole process, so failures in one job count for the next."""
    with _BREAKERS_LOCK:
        if name not in _BREAKERS:
            _BREAKERS[name] = CircuitBreaker(name)
        return _BREAKERS[name]


def reset_breakers() -> None:
    """For tests."""
    with _BREAKERS_LOCK:
        _BREAKERS.clear()
