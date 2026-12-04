"""Circuit breaker, bulkhead and retry budget around every outbound adapter (statement section 19). Owner: Tomal.

TODO(Tomal). Used first around the Claude adapter (PLAN.md section 8.7): when the breaker is
open the rules adapter takes over and the incident is flagged "AI unavailable".

- CircuitBreaker: closed, open after N failures in a row, half-open after a cool-down.
  Expose the state for GET /api/ready and GET /api/platform.
- Bulkhead: a cap on calls in flight per adapter, so one slow dependency cannot use every worker.
- RetryBudget: retries allowed as a share of calls, so retries cannot amplify an outage.
Done: FallbackSafeReasoning. The breaker, bulkhead and retry budget are still to do.
"""

from __future__ import annotations

import logging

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
