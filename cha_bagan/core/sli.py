"""R1: the user-visible error rate and its exclusions (PLAN.md section 6.3). Owner: Araf.

compute_sli is implemented and tested against every Part I fixture. It is the worked example
for the rest of the core: plain records in, a result dataclass out, no I/O.
"""

from __future__ import annotations

import operator
from collections.abc import Callable, Sequence
from dataclasses import fields

from .config import ConfigError, ExclusionRule
from .models import (
    Counts,
    ExclusionResult,
    MetricSeries,
    Outcome,
    PathAgreement,
    RequestObservation,
    SliResult,
    Window,
)

_SUFFIX_OPS: tuple[tuple[str, Callable[[object, object], bool], str], ...] = (
    ("_gte", operator.ge, ">="),
    ("_lte", operator.le, "<="),
    ("_gt", operator.gt, ">"),
    ("_lt", operator.lt, "<"),
)
_REQUEST_FIELDS = {f.name for f in fields(RequestObservation)}


def _conditions(rule: ExclusionRule) -> list[tuple[str, Callable[[object, object], bool], str, object]]:
    """Turn `match: {attempt_number_gt: 1}` into (field, test, symbol, value) tuples."""
    out = []
    for key, expected in rule.match.items():
        attr, op, symbol = key, operator.eq, "="
        for suffix, suffix_op, suffix_symbol in _SUFFIX_OPS:
            if key.endswith(suffix):
                attr, op, symbol = key[: -len(suffix)], suffix_op, suffix_symbol
                break
        if attr not in _REQUEST_FIELDS:
            raise ConfigError(f"exclusion rule {rule.id!r}: {attr!r} is not a field of a request")
        out.append((attr, op, symbol, expected))
    if not out:
        raise ConfigError(f"exclusion rule {rule.id!r}: match is empty, so it would remove every request")
    return out


def _describe(conditions: list[tuple[str, Callable[[object, object], bool], str, object]]) -> str:
    parts = []
    for attr, _op, symbol, expected in conditions:
        shown = str(expected).lower() if isinstance(expected, bool) else str(expected)
        parts.append(f"{attr} {symbol} {shown}")
    return " and ".join(parts)


def compute_sli(
    requests: Sequence[RequestObservation],
    rules: Sequence[ExclusionRule],
    *,
    measured_at: str = "gateway-edge",
    window: Window | None = None,
) -> SliResult:
    """Apply the exclusion rules in order and count what is left.

    A request is removed by the first enabled rule that matches it, so it is never counted
    twice. For each rule we also report the error rate we would get with that one rule
    switched off. No requests left after the exclusions means "no data".
    """
    compiled = [(rule, _conditions(rule)) for rule in rules]
    active = [(index, conds) for index, (rule, conds) in enumerate(compiled) if rule.enabled]

    raw_total = len(requests)
    raw_errors = 0
    kept_total = 0
    kept_errors = 0
    removed = [[0, 0] for _ in compiled]  # per rule: requests, errors (first match wins)
    only = [[0, 0] for _ in compiled]  # per rule: requests, errors matched by this rule and no other
    shed = 0
    canary_total = 0
    canary_errors = 0

    for request in requests:
        is_error = request.outcome is Outcome.ERROR
        raw_errors += is_error
        if request.mesh_rejected:
            shed += 1
        if request.is_canary:
            canary_total += 1
            canary_errors += is_error
        matched = [
            index for index, conds in active if all(op(getattr(request, attr), value) for attr, op, _s, value in conds)
        ]
        if not matched:
            kept_total += 1
            kept_errors += is_error
            continue
        first = matched[0]
        removed[first][0] += 1
        removed[first][1] += is_error
        if len(matched) == 1:
            only[first][0] += 1
            only[first][1] += is_error

    user_visible = Counts.of(kept_total, kept_errors)
    results = []
    for index, (rule, conds) in enumerate(compiled):
        description = _describe(conds)
        if not rule.enabled:
            results.append(
                ExclusionResult(
                    rule_id=rule.id,
                    enabled=False,
                    explanation=f"switched off: would match {description}",
                    removed_requests=0,
                    removed_errors=0,
                    error_rate_without_rule=user_visible.error_rate,
                )
            )
            continue
        without = Counts.of(kept_total + only[index][0], kept_errors + only[index][1])
        results.append(
            ExclusionResult(
                rule_id=rule.id,
                enabled=True,
                explanation=f"removed {removed[index][0]:,} requests: {description}",
                removed_requests=removed[index][0],
                removed_errors=removed[index][1],
                error_rate_without_rule=without.error_rate,
            )
        )

    return SliResult(
        measured_at=measured_at,
        path="requests",
        window=window,
        raw=Counts.of(raw_total, raw_errors),
        exclusions=results,
        user_visible=user_visible,
        no_data=kept_total == 0,
        shed_rate=(shed / raw_total) if raw_total else None,
        canary=Counts.of(canary_total, canary_errors) if canary_total else None,
    )


def compute_sli_from_metrics(series: Sequence[MetricSeries], rules: Sequence[ExclusionRule]) -> SliResult | None:
    """The same indicator from the metric series, using each rule's `metric_match` labels.

    TODO(Araf). Rules from PLAN.md section 6.3:
    - Use `http_requests_total` and `http_requests_errors_total` at `source=gateway-edge`.
    - A file may carry a total and its own breakdown (scenario B: with and without `rollout`).
      Another may carry only the breakdown (scenario C: errors only per `status`). Use the series
      without the extra label as the total when it exists, otherwise sum the breakdown.
      Never add a total to its own parts.
    - A rule without `metric_match` removes nothing here (the edge counters already count each
      user request once).
    - Return None when the needed series are not in the file, so the caller can say so.
    """
    raise NotImplementedError("compute_sli_from_metrics: see PLAN.md section 6.3")


def compare_paths(requests_path: SliResult, metrics_path: SliResult | None, tolerance: float) -> PathAgreement:
    """Do the request route and the metric route agree within the tolerance?

    TODO(Araf). When metrics_path is None, say the metric route is unavailable and why.
    """
    raise NotImplementedError("compare_paths: see PLAN.md section 6.3")
