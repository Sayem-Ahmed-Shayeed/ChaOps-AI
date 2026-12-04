"""Circuit breaker, bulkhead and retry budget around every outbound adapter (statement section 19). Owner: Tomal.

TODO(Tomal). Used first around the Claude adapter (PLAN.md section 8.7): when the breaker is
open the rules adapter takes over and the incident is flagged "AI unavailable".

- CircuitBreaker: closed, open after N failures in a row, half-open after a cool-down.
  Expose the state for GET /api/ready and GET /api/platform.
- Bulkhead: a cap on calls in flight per adapter, so one slow dependency cannot use every worker.
- RetryBudget: retries allowed as a share of calls, so retries cannot amplify an outage.
"""

from __future__ import annotations
