"""R8: SLO evaluation on 72 hours of 1-minute counters (PLAN.md sections 6.3 and 12.2). Owner: Araf.

The traps, all present in the Part II fixtures:
- A counter that drops is a reset (a pod restart). Count from the new value, never a negative.
- A null point is a scrape gap: "no data", never "zero errors". Increases bridge a gap.
- The latency histogram is inconsistent: use the +Inf bucket as the total and clamp to 0..1.
- One merchant can fail 100% inside healthy totals: a per-merchant indicator.
- A route with a handful of requests must not page on one failure: the low-traffic guard.
- About one HTTP 500 a minute at payments-api is baseline.
- Budgeting by occurrences or by timeslices gives different numbers. Say which one is used.
Points are indexed from 0. A window "ending at" index e covers the minutes after e - n up to e.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction

from .budget import allowed_rate, format_duration
from .config import ExclusionRule, ServiceSlo, SloConfig
from .models import BudgetResult, BurnResult, CounterSeries, Counts, ExclusionResult, SingleWindow, TierResult

# Labels that split a total into parts. A series carrying one is never added to its total.
BREAKDOWN_LABELS = frozenset({"pod", "route", "merchant", "rollout", "subset", "le"})
REQUESTS = "istio_requests_total"
STEP_SECONDS = 60


def increase(values: Sequence[float | None], start: int, end: int) -> float | None:
    """How much a cumulative counter grew from point `start` to point `end`.

    A drop is a counter reset, so the new value is the growth since the restart. A None point is
    a scrape gap: the increase bridges it from the last seen value. None when fewer than two
    points in the range were scraped.
    """
    start, end = max(start, 0), min(end, len(values) - 1)
    total = 0.0
    previous = None
    seen = 0
    for value in values[start : end + 1]:
        if value is None:
            continue
        seen += 1
        if previous is not None:
            total += value - previous if value >= previous else value
        previous = value
    return total if seen >= 2 else None


def gaps(values: Sequence[float | None], start: int, end: int) -> list[int]:
    return [i for i in range(max(start, 0), min(end, len(values) - 1) + 1) if values[i] is None]


def resets(values: Sequence[float | None]) -> list[int]:
    out, previous = [], None
    for index, value in enumerate(values):
        if value is None:
            continue
        if previous is not None and value < previous:
            out.append(index)
        previous = value
    return out


def _is_error(series: CounterSeries) -> bool:
    code = str(series.labels.get("response_code", series.labels.get("status", "")))
    outcome = series.labels.get("outcome")
    return code.startswith("5") or outcome == "error"


def _service_series(counters: Sequence[CounterSeries], service: str, **match: str) -> list[CounterSeries]:
    """The service's own totals at the destination reporter, without any breakdown series."""
    out = []
    for s in counters:
        if s.name != REQUESTS or s.type != "counter":
            continue
        if s.labels.get("destination_service") != service or s.labels.get("reporter", "destination") != "destination":
            continue
        if any(s.labels.get(k) != v for k, v in match.items()):
            continue
        if BREAKDOWN_LABELS & (set(s.labels) - set(match)):
            continue
        out.append(s)
    return out


@dataclass(frozen=True)
class WindowCounts:
    total: float | None
    errors: float | None
    gap_points: list[int]

    @property
    def error_rate(self) -> float | None:
        if not self.total or self.errors is None:
            return None
        return self.errors / self.total


def window_counts(series: Sequence[CounterSeries], end: int, minutes: int, is_error=_is_error,
                  minus: Sequence[CounterSeries] = ()) -> WindowCounts:
    """Growth of `series` over the window, less the growth of `minus` (parts an exclusion removed)."""
    start = end - minutes
    total = errors = 0.0
    gap_points: set[int] = set()
    seen_any = False
    for s in series:
        grew = increase(s.values, start, end)
        gap_points.update(gaps(s.values, start, end))
        if grew is None:
            continue
        seen_any = True
        total += grew
        if is_error(s):
            errors += grew
    for s in minus:
        grew = increase(s.values, start, end) or 0.0
        total -= grew
        if is_error(s):
            errors -= grew
    if not seen_any:
        return WindowCounts(None, None, sorted(gap_points))
    return WindowCounts(max(total, 0.0), max(errors, 0.0), sorted(gap_points))


def _burn(counts: WindowCounts, slo: ServiceSlo) -> Fraction | None:
    if not counts.total or counts.errors is None:
        return None
    return Fraction(counts.errors).limit_denominator(10**9) / Fraction(counts.total).limit_denominator(10**9) / allowed_rate(slo)


def _ladder(series_counts, slo: ServiceSlo, config: SloConfig, data_points: int, end: int) -> tuple[list[TierResult], list[str]]:
    tiers, notes = [], []
    for tier in config.burn_rate_ladder:
        short_m, long_m = tier.short_seconds // STEP_SECONDS, tier.long_seconds // STEP_SECONDS
        base = dict(tier=tier.tier, long=tier.long, short=tier.short, factor=tier.factor, action=tier.action)
        if long_m > data_points:
            tiers.append(TierResult(**base, evaluable=False, fired=False, note="long window not covered by the data"))
            continue
        short, long = series_counts(end, short_m), series_counts(end, long_m)
        sb, lb = _burn(short, slo), _burn(long, slo)
        if sb is None or lb is None:
            tiers.append(TierResult(**base, evaluable=True, fired=False, note="no data in a window: never pages"))
            continue
        factor = Fraction(str(tier.factor))
        fired = sb >= factor and lb >= factor
        note = f"gap points {short.gap_points} bridged" if short.gap_points else ""
        if fired and (short.total or 0) < slo.min_requests_to_page:
            fired, note = False, f"low-traffic guard: {short.total:.0f} requests in {tier.short}, fewer than {slo.min_requests_to_page}"
        tiers.append(TierResult(**base, evaluable=True, fired=fired, short_burn=float(sb), short_source="measured",
                                long_burn=float(lb), long_source="measured", note=note))
        if short.gap_points:
            notes.append(f"tier {tier.tier}: scrape gap at points {short.gap_points}, treated as no data, never as zero errors")
    return tiers, notes


def evaluate_72h(
    counters: Sequence[CounterSeries],
    slo: ServiceSlo,
    config: SloConfig,
    *,
    end: int | None = None,
    series: Sequence[CounterSeries] | None = None,
    indicator: str = "availability",
    minus: Sequence[CounterSeries] = (),
) -> BurnResult:
    """All four tiers measured from real data, ending at point `end` (default: the last point).

    `series` narrows the indicator to a subset (one route, one merchant). By default it is the
    service's own destination totals, with every breakdown series left out. `minus` holds the
    breakdown series an exclusion rule removed (see `counter_exclusions`).
    """
    chosen = list(series) if series is not None else _service_series(counters, slo.service)
    points = max((len(s.values) for s in chosen), default=0)
    end = points - 1 if end is None else end
    notes: list[str] = []
    for s in chosen:
        for index in resets(s.values):
            notes.append(f"{s.id or s.name}: counter reset at point {index}, counted from the new value")

    def counts(at: int, minutes: int) -> WindowCounts:
        return window_counts(chosen, at, minutes, minus=minus)

    tiers, tier_notes = _ladder(counts, slo, config, points, end)
    notes += tier_notes
    first = config.burn_rate_ladder[0]
    single = counts(end, first.short_seconds // STEP_SECONDS)
    single_burn = _burn(single, slo)

    budget = None
    if config.services and slo.budgeting_method == "timeslices":
        budget = timeslice_budget(chosen, slo, end, points, minus)
    else:
        whole = counts(end, end)
        burn = _burn(whole, slo)
        if burn is not None:
            fraction = burn * Fraction(end * STEP_SECONDS, slo.window_days * 86400)
            budget = BudgetResult(
                allowed_errors=float(Fraction(whole.total).limit_denominator(10**9) * allowed_rate(slo)
                                     * Fraction(slo.window_days * 86400, end * STEP_SECONDS)),
                consumed_errors=float(whole.errors or 0),
                consumed_fraction=float(fraction),
                remaining_fraction=float(1 - fraction),
            )
    return BurnResult(
        objective=slo.objective,
        window_days=slo.window_days,
        allowed_error_rate=float(allowed_rate(slo)),
        single_window=SingleWindow(format_duration(first.short_seconds), None if single_burn is None else float(single_burn)),
        long_window_assumption="measured",
        tiers=tiers,
        page=any(t.fired and t.action == "page" for t in tiers),
        budget=budget,
        budgeting_method=slo.budgeting_method,
        indicator=indicator,
        notes=notes,
    )


# --------------------------------------------------------------------------- exclusions (R1 on counters)

# A rule's metric_match is written for the 5-minute edge counters, which say `status`. Istio says `response_code`.
LABEL_ALIASES = {"status": "response_code"}


def _label(series: CounterSeries, key: str) -> str | None:
    if key in series.labels:
        return str(series.labels[key])
    alias = LABEL_ALIASES.get(key)
    return str(series.labels[alias]) if alias and alias in series.labels else None


def _matches(series: CounterSeries, labels: dict[str, str]) -> bool:
    return all(_label(series, k) == str(v) for k, v in labels.items())


def _part_of(part: CounterSeries, total: CounterSeries) -> bool:
    """`part` splits `total` by one more label: same name, every label of the total, and more."""
    return (part.name == total.name and part.id != total.id and set(part.labels) > set(total.labels)
            and all(part.labels.get(k) == v for k, v in total.labels.items()))


@dataclass(frozen=True)
class CounterExclusions:
    """What the exclusion rules leave of the indicator's series, and what each rule removed in the window."""

    kept: list[CounterSeries]   # totals still counted
    minus: list[CounterSeries]  # breakdown series removed from a kept total
    raw: Counts
    user_visible: Counts
    results: list[ExclusionResult]
    evidence_ids: list[str]
    no_data: bool


def counter_exclusions(
    counters: Sequence[CounterSeries],
    series: Sequence[CounterSeries],
    rules: Sequence[ExclusionRule],
    end: int,
    minutes: int,
    *,
    _with_rates: bool = True,
) -> CounterExclusions:
    """Apply the rules in config order to the indicator's counter series, like `sli.compute_sli`.

    - A rule matches on its `metric_match` labels (`status` also reads `response_code`).
    - A series of the indicator that carries the labels is removed whole. A breakdown of one of
      its series that carries them (for example `rollout = canary`) is subtracted from it.
    - The first enabled rule that matches removes the requests. A later rule never counts them again.
    - A rule without `metric_match` removes nothing: these counters count each request once.
    - The counts cover the `minutes` before point `end`, the same window as the indicator.
    """
    def growth(group: Sequence[CounterSeries]) -> tuple[float, float]:
        c = window_counts(group, end, minutes)
        return c.total or 0.0, c.errors or 0.0

    kept, minus = list(series), []
    raw = window_counts(kept, end, minutes)
    evidence = [s.id for s in kept]
    staged: list[tuple[ExclusionResult, bool]] = []
    for rule in rules:
        labels = {k: str(v) for k, v in (rule.metric_match or {}).items()}
        shown = " and ".join(f"{k} = {v}" for k, v in labels.items())
        if not rule.enabled:
            staged.append((ExclusionResult(rule.id, False, f"switched off: would match {shown or 'nothing here'}", 0, 0, None), False))
            continue
        if not labels:
            staged.append((ExclusionResult(rule.id, True, "removes nothing on the counters: they count each request once",
                                           0, 0, None), False))
            continue
        whole = [s for s in kept if _matches(s, labels)]
        rest = [s for s in kept if s not in whole]
        parts = [p for p in counters if p not in minus and _matches(p, labels) and any(_part_of(p, t) for t in rest)]
        if not whole and not parts:
            staged.append((ExclusionResult(rule.id, True, f"label {shown} is not on the counters, so nothing removed here",
                                           0, 0, None), False))
            continue
        # A whole series also takes the parts an earlier rule removed from it: those are not counted twice.
        earlier = [p for p in minus if any(_part_of(p, t) for t in whole)]
        w_total, w_errors = growth(whole)
        e_total, e_errors = growth(earlier)
        p_total, p_errors = growth(parts)
        requests, errors = int(w_total - e_total + p_total), int(w_errors - e_errors + p_errors)
        kept = rest
        minus = [p for p in minus if p not in earlier] + parts
        evidence += [s.id for s in parts]
        staged.append((ExclusionResult(rule.id, True, f"removed {requests:,} requests: {shown}", requests, errors, None), True))

    left = window_counts(kept, end, minutes, minus=minus)
    visible = Counts.of(int(left.total or 0), int(left.errors or 0))
    results = []
    for i, (result, _removed) in enumerate(staged):
        rate = visible.error_rate
        if _with_rates and result.enabled:
            off = [replace(r, enabled=False) if j == i else r for j, r in enumerate(rules)]
            rate = counter_exclusions(counters, series, off, end, minutes, _with_rates=False).user_visible.error_rate
        results.append(replace(result, error_rate_without_rule=rate))
    return CounterExclusions(kept, minus, Counts.of(int(raw.total or 0), int(raw.errors or 0)), visible, results,
                             list(dict.fromkeys(evidence)), not left.total)


def timeslice_budget(series: Sequence[CounterSeries], slo: ServiceSlo, end: int, points: int,
                     minus: Sequence[CounterSeries] = ()) -> BudgetResult:
    """A minute is bad when its error rate is above the allowed rate. Gap minutes are not counted at all."""
    bad = good = 0
    allowed = float(allowed_rate(slo))
    for minute in range(1, end + 1):
        counts = window_counts(series, minute, 1, minus=minus)
        if counts.error_rate is None:
            continue
        if counts.error_rate > allowed:
            bad += 1
        else:
            good += 1
    slo_minutes = slo.window_days * 1440
    allowed_bad = allowed * slo_minutes
    fraction = bad / allowed_bad if allowed_bad else 0.0
    return BudgetResult(allowed_errors=allowed_bad, consumed_errors=float(bad), consumed_fraction=fraction,
                        remaining_fraction=1 - fraction)


# --------------------------------------------------------------------------- latency, merchants, routes


@dataclass(frozen=True)
class LatencyResult:
    route: str | None
    threshold_ms: float
    good_share: float | None  # share of requests at or under the threshold, clamped to 0..1
    total: float | None
    bucket_used: str | None
    note: str = ""


def latency_share(
    counters: Sequence[CounterSeries], service: str, threshold_ms: float, end: int, minutes: int, route: str | None = None
) -> LatencyResult:
    """Share of requests under the threshold. The +Inf bucket is the total, never `_count`."""
    buckets = [
        s for s in counters
        if s.name.endswith("_bucket") and s.labels.get("destination_service") == service
        and (route is None or s.labels.get("route") == route)
    ]
    routes = sorted({s.labels.get("route") for s in buckets if s.labels.get("route")}) if route is None else [route]
    good = total = 0.0
    used = None
    for r in routes or [None]:
        mine = [s for s in buckets if s.labels.get("route") == r]
        inf = next((s for s in mine if s.labels.get("le") in ("+Inf", "inf", "Inf")), None)
        under = [s for s in mine if _le(s) is not None and _le(s) <= threshold_ms]
        if inf is None or not under:
            continue
        best = max(under, key=lambda s: _le(s))
        g, t = increase(best.values, end - minutes, end), increase(inf.values, end - minutes, end)
        if g is None or t is None:
            continue
        good += min(g, t)  # an out-of-order bucket never counts more good requests than the total
        total += t
        used = best.labels.get("le")
    if not total:
        return LatencyResult(route, threshold_ms, None, None, used, "no data")
    share = min(max(good / total, 0.0), 1.0)
    return LatencyResult(route, threshold_ms, share, total, used, "total from the +Inf bucket, share clamped to 0..1")


def _le(series: CounterSeries) -> float | None:
    try:
        return float(series.labels.get("le", ""))
    except ValueError:
        return None


@dataclass(frozen=True)
class SubsetIndicator:
    label: str
    value: str
    total: float | None
    errors: float | None
    error_rate: float | None
    pages: bool
    note: str = ""


def subset_indicators(
    counters: Sequence[CounterSeries], label: str, slo: ServiceSlo, end: int, minutes: int
) -> list[SubsetIndicator]:
    """One indicator per merchant (or route, or pod): a subset can fail inside healthy totals.

    A subset with fewer requests than `min_requests_to_page` in the window never pages.
    """
    groups: dict[str, list[CounterSeries]] = {}
    for s in counters:
        if s.type == "counter" and label in s.labels and not s.name.endswith(("_bucket", "_count", "_sum")):
            groups.setdefault(s.labels[label], []).append(s)
    out = []
    allowed = float(allowed_rate(slo))
    for value, series in sorted(groups.items()):
        counts = window_counts(series, end, minutes)
        rate = counts.error_rate
        enough = (counts.total or 0) >= slo.min_requests_to_page
        pages = bool(rate is not None and rate > allowed and enough)
        note = "" if enough else f"low-traffic guard: {counts.total or 0:.0f} requests, fewer than {slo.min_requests_to_page}"
        out.append(SubsetIndicator(label, value, counts.total, counts.errors, rate, pages, note))
    return out


def openslo(slo: ServiceSlo) -> dict:
    """The service's objective as an OpenSLO v1 document (as a plain dict, ready for YAML or JSON)."""
    return {
        "apiVersion": "openslo/v1",
        "kind": "SLO",
        "metadata": {"name": f"{slo.service}-availability"},
        "spec": {
            "service": slo.service,
            "budgetingMethod": "Occurrences" if slo.budgeting_method == "occurrences" else "Timeslices",
            "timeWindow": [{"duration": f"{slo.window_days}d", "isRolling": True}],
            "objectives": [{"target": slo.objective, "displayName": f"measured at {slo.measured_at}"}],
            "indicator": {
                "metadata": {"name": f"{slo.service}-good-requests"},
                "spec": {"ratioMetric": {
                    "good": {"metricSource": {"type": "Prometheus", "spec": {
                        "query": f'sum(rate({REQUESTS}{{destination_service="{slo.service}",response_code!~"5.."}}[5m]))'}}},
                    "total": {"metricSource": {"type": "Prometheus", "spec": {
                        "query": f'sum(rate({REQUESTS}{{destination_service="{slo.service}"}}[5m]))'}}},
                }},
            },
        },
    }
