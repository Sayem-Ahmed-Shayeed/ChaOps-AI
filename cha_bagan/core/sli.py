"""R1: the user-visible error rate and its exclusions (PLAN.md section 6.3). Owner: Araf.

compute_sli is implemented and tested against every Part I fixture. It is the worked example
for the rest of the core: plain records in, a result dataclass out, no I/O.
"""

from __future__ import annotations

import dataclasses
import operator
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields

from .config import ConfigError, ExclusionRule
from .models import (
    Counts,
    ExclusionResult,
    MetricSeries,
    MetricsPath,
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


def kept_requests(requests: Sequence[RequestObservation], rules: Sequence[ExclusionRule]) -> list[RequestObservation]:
    """The requests no enabled rule removes: what users saw."""
    active = [_conditions(rule) for rule in rules if rule.enabled]
    return [
        r for r in requests
        if not any(all(op(getattr(r, attr), value) for attr, op, _s, value in conds) for conds in active)
    ]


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


REQUESTS_TOTAL = "http_requests_total"
ERRORS_TOTAL = "http_requests_errors_total"


@dataclass(frozen=True)
class _Group:
    """The series of one counter at the edge, with the total and its breakdown kept apart."""

    total: float
    total_ids: list[str]
    parts: list[MetricSeries]  # series that carry an extra label (the breakdown)
    base_keys: frozenset[str]

    def matching(self, labels: dict[str, str]) -> tuple[float, list[str]] | None:
        """Sum of the breakdown series that carry every label in `labels`. None when no series has them."""
        keys = set(labels)
        carriers = [s for s in self.parts if keys <= set(s.labels)]
        if not carriers:
            return None
        hits = [s for s in carriers if all(s.labels.get(k) == v for k, v in labels.items())]
        return float(sum(s.value for s in hits)), [s.id for s in hits]


def _group(series: Sequence[MetricSeries], base: frozenset[str]) -> _Group | None:
    """`base` is the label set shared by both edge counters. Anything beyond it is a breakdown."""
    if not series:
        return None
    key_sets = [frozenset(s.labels) for s in series]
    totals = [s for s, keys in zip(series, key_sets) if keys == base]
    parts = [s for s, keys in zip(series, key_sets) if keys != base]
    if totals:
        # The series without the extra label is the total. Never add a total to its own parts.
        return _Group(float(sum(s.value for s in totals)), [s.id for s in totals], parts, base)
    # Only a breakdown: sum one dimension of it (the most common extra key set).
    dims: dict[frozenset[str], list[MetricSeries]] = {}
    for s, keys in zip(series, key_sets):
        dims.setdefault(keys - base, []).append(s)
    dim = max(dims.values(), key=len)
    return _Group(float(sum(s.value for s in dim)), [s.id for s in dim], parts, base)


def compute_sli_from_metrics(
    series: Sequence[MetricSeries],
    rules: Sequence[ExclusionRule],
    *,
    measured_at: str = "gateway-edge",
    service: str | None = None,
    window: Window | None = None,
) -> SliResult | None:
    """The same indicator from the metric series, using each rule's `metric_match` labels.

    - `http_requests_total` and `http_requests_errors_total` at `source=<measured_at>`.
    - The series without an extra label is the total when it exists, otherwise the breakdown is
      summed. A total is never added to its own parts (B carries both, C only a breakdown).
    - A rule without `metric_match` removes nothing here: the edge counters count each user
      request once.
    - When a rule's label exists only on the error counter (C: `status`), every matching request
      is an error, so the requests removed equal the errors removed. The explanation says so.
    - None when the needed series are not in the run.
    """

    def edge(name: str) -> list[MetricSeries]:
        return [
            s
            for s in series
            if s.name == name
            and s.labels.get("source") == measured_at
            and (service is None or s.labels.get("service") in (None, service))
        ]

    request_series, error_series = edge(REQUESTS_TOTAL), edge(ERRORS_TOTAL)
    if not request_series or not error_series:
        return None
    base = frozenset.intersection(*(frozenset(s.labels) for s in (*request_series, *error_series)))
    totals = _group(request_series, base)
    errors = _group(error_series, base)
    if totals is None or errors is None:
        return None

    raw_total, raw_errors = int(totals.total), int(errors.total)
    kept_total, kept_errors = raw_total, raw_errors
    evidence = [*totals.total_ids, *errors.total_ids]
    results: list[ExclusionResult] = []
    removed_per_rule: list[tuple[int, int]] = []

    for rule in rules:
        labels = rule.metric_match or {}
        shown = " and ".join(f"{k} = {v}" for k, v in labels.items())
        if not rule.enabled:
            results.append(
                ExclusionResult(rule.id, False, f"switched off: would match {shown or 'nothing here'}", 0, 0, None)
            )
            removed_per_rule.append((0, 0))
            continue
        if not labels:
            results.append(
                ExclusionResult(
                    rule.id, True, "removes nothing on the metric route: the edge counters count each user request once",
                    0, 0, None,
                )
            )
            removed_per_rule.append((0, 0))
            continue
        on_errors = errors.matching(labels)
        on_totals = totals.matching(labels)
        if on_errors is None and on_totals is None:
            results.append(
                ExclusionResult(rule.id, True, f"label {shown} is not on the metric series, so nothing removed here", 0, 0, None)
            )
            removed_per_rule.append((0, 0))
            continue
        removed_errors = int(on_errors[0]) if on_errors else 0
        if on_totals is not None:
            removed_requests = int(on_totals[0])
            note = f"removed {removed_requests:,} requests: {shown}"
        else:
            removed_requests = removed_errors
            note = f"removed {removed_requests:,} requests: {shown} (label only on the error counter, so every match is an error)"
        evidence += [*(on_errors[1] if on_errors else []), *(on_totals[1] if on_totals else [])]
        kept_total -= removed_requests
        kept_errors -= removed_errors
        removed_per_rule.append((removed_requests, removed_errors))
        results.append(ExclusionResult(rule.id, True, note, removed_requests, removed_errors, None))

    user_visible = Counts.of(kept_total, max(kept_errors, 0))
    final = []
    for result, (req, err) in zip(results, removed_per_rule):
        without = Counts.of(kept_total + req, kept_errors + err)
        final.append(dataclasses.replace(result, error_rate_without_rule=without.error_rate if result.enabled else user_visible.error_rate))

    return SliResult(
        measured_at=measured_at,
        path="metrics",
        window=window,
        raw=Counts.of(raw_total, raw_errors),
        exclusions=final,
        user_visible=user_visible,
        no_data=kept_total <= 0,
        evidence_ids=list(dict.fromkeys(evidence)),
    )


def compare_paths(requests_path: SliResult, metrics_path: SliResult | None, tolerance: float) -> PathAgreement:
    """Do the request route and the metric route agree within the tolerance?"""
    if metrics_path is None:
        return PathAgreement(
            agrees=False,
            difference=None,
            note=f"metric route unavailable: no {REQUESTS_TOTAL} and {ERRORS_TOTAL} series at "
            f"source={requests_path.measured_at} in this run. Using the request route",
        )
    a, b = requests_path.user_visible, metrics_path.user_visible
    if a.error_rate is None or b.error_rate is None:
        same = a.error_rate is None and b.error_rate is None
        return PathAgreement(same, None, "both routes have no data" if same else "one route has no data")
    difference = abs(a.error_rate - b.error_rate)
    agrees = difference <= tolerance
    counts = f"requests {a.errors:,}/{a.total:,}, metrics {b.errors:,}/{b.total:,}"
    if agrees:
        return PathAgreement(True, difference, f"the two routes agree: {counts}")
    return PathAgreement(
        False, difference, f"the two routes differ by {difference:.4%}, above the tolerance {tolerance:.4%}: {counts}"
    )


def with_metrics_path(requests_path: SliResult, metrics_path: SliResult | None, tolerance: float) -> SliResult:
    """The request-route result with the metric route attached as `metrics_path` (PLAN.md section 7.3)."""
    agreement = compare_paths(requests_path, metrics_path, tolerance)
    if metrics_path is None:
        requests_path.metrics_path = None
        return requests_path
    requests_path.metrics_path = MetricsPath(
        total=metrics_path.user_visible.total,
        errors=metrics_path.user_visible.errors,
        error_rate=metrics_path.user_visible.error_rate,
        agrees=agreement.agrees,
        evidence_ids=list(metrics_path.evidence_ids),
        note=agreement.note,
    )
    return requests_path
