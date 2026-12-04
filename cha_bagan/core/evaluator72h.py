"""R8: SLO evaluation on 72 hours of 1-minute counters (PLAN.md sections 6.3 and 12.2). Owner: Araf.

After 10 PM. The traps below are all present in the Part II fixtures.
"""

from __future__ import annotations

from collections.abc import Sequence

from .config import ServiceSlo, SloConfig
from .models import BurnResult, CounterSeries


def increase(values: Sequence[float | None], start: int, end: int) -> float | None:
    """The increase of a cumulative counter between two points.

    TODO(Araf):
    - A drop is a counter reset (a pod restart). Count from the new value, never a negative.
    - A None point is a scrape gap. It is "no data", never "zero errors".
    """
    raise NotImplementedError("increase: see PLAN.md section 12.2")


def evaluate_72h(counters: Sequence[CounterSeries], slo: ServiceSlo, config: SloConfig) -> BurnResult:
    """All four tiers measured from real data.

    TODO(Araf):
    - Latency SLI: use the +Inf bucket as the total and clamp the share to 0..1, because the
      histogram is inconsistent (`_count` differs from +Inf, a few buckets out of order).
    - Per-merchant SLI: one merchant can fail 100% inside healthy totals.
    - Low-traffic guard: a route with a handful of requests must not page on one failure.
    - About one HTTP 500 a minute at payments-api is baseline.
    - Budgeting method: occurrences or timeslices. Show which one is used.
    """
    raise NotImplementedError("evaluate_72h: see PLAN.md section 12.2")
