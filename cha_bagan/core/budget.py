"""R1 and R8: error budget and the multi-window burn-rate ladder (PLAN.md section 6.3). Owner: Araf.

Comparisons use exact fractions, so 14.4x fires at exactly 14.4x and float noise such as
1 - 0.999 = 0.0010000000000000009 never moves a tier.
"""

from __future__ import annotations

from fractions import Fraction

from .config import BurnTier, ServiceSlo, SloConfig
from .models import BudgetResult, BurnResult, SingleWindow, SliResult, TierResult

_UNITS = (("d", 86400), ("h", 3600), ("m", 60), ("s", 1))
OTHER_ASSUMPTION = {"rate_held": "clean_before", "clean_before": "rate_held"}


def format_duration(seconds: int) -> str:
    """300 -> '5m', 3600 -> '1h', 90 -> '90s'."""
    for unit, size in _UNITS:
        if seconds >= size and seconds % size == 0:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


def allowed_rate(slo: ServiceSlo) -> Fraction:
    return 1 - Fraction(str(slo.objective))


def burn_rate(error_rate: float | None, slo: ServiceSlo) -> float | None:
    """Observed error rate divided by the allowed error rate. 14.2% at 99.9% is 142x."""
    if error_rate is None:
        return None
    return float(Fraction(str(error_rate)) / allowed_rate(slo))


def _exact_burn(sli: SliResult, slo: ServiceSlo) -> Fraction | None:
    counts = sli.user_visible
    if sli.no_data or counts.total <= 0:
        return None
    return Fraction(counts.errors, counts.total) / allowed_rate(slo)


def _long_burn(burn: Fraction, data_seconds: int, long_seconds: int, assumption: str) -> tuple[Fraction, str]:
    if data_seconds >= long_seconds:
        return burn, "measured"
    if assumption == "clean_before":
        # No errors before the data starts: the errors we saw, spread over the whole long window.
        return burn * Fraction(data_seconds, long_seconds), "assumed:clean_before"
    return burn, "assumed:rate_held"


def _tier(
    tier: BurnTier,
    burn: Fraction | None,
    sli: SliResult,
    slo: ServiceSlo,
    config: SloConfig,
    data_seconds: int,
) -> TierResult:
    base = dict(tier=tier.tier, long=tier.long, short=tier.short, factor=tier.factor, action=tier.action)
    short_s, long_s = tier.short_seconds, tier.long_seconds
    if data_seconds < short_s:
        return TierResult(
            **base, evaluable=False, fired=False,
            note=f"short window not covered by {format_duration(data_seconds)} of data",
        )
    if burn is None:
        return TierResult(**base, evaluable=True, fired=False, note="no data: no requests left after the exclusions. Never pages")

    assumption = config.long_window_assumption
    long_burn, long_source = _long_burn(burn, data_seconds, long_s, assumption)
    other = None
    if long_source != "measured":
        other = float(_long_burn(burn, data_seconds, long_s, OTHER_ASSUMPTION[assumption])[0])

    factor = Fraction(str(tier.factor))
    fired = burn >= factor and long_burn >= factor
    note = ""
    short_requests = sli.user_visible.total * Fraction(short_s, data_seconds)
    if fired and short_requests < slo.min_requests_to_page:
        fired = False
        note = (
            f"low-traffic guard: {float(short_requests):.0f} requests in the {tier.short} window, "
            f"fewer than {slo.min_requests_to_page}"
        )
    elif fired:
        note = f"both windows at or above {tier.factor}x"
    elif burn >= factor:
        note = f"short window at or above {tier.factor}x, long window below"
    return TierResult(
        **base,
        evaluable=True,
        fired=fired,
        short_burn=float(burn),
        short_source="measured",
        long_burn=float(long_burn),
        long_source=long_source,
        long_burn_other_assumption=other,
        note=note,
    )


def compute_burn(
    sli: SliResult,
    slo: ServiceSlo,
    config: SloConfig,
    *,
    data_seconds: int,
    requests_per_second: float | None,
) -> BurnResult:
    """Evaluate every tier of the ladder for one indicator, and the budget it consumed.

    - A tier is evaluable only when its short window is fully covered by `data_seconds`.
    - A long window the data does not cover is filled by `config.long_window_assumption`.
      The value under the other assumption is reported beside it.
    - A tier fires when both windows are at or above its factor (exact comparison).
    - No tier fires when the short window holds fewer than `slo.min_requests_to_page` requests.
    - Budget consumed = burn x (data length / SLO window). Remaining may be negative.
    - "No data" never pages and consumes no budget.
    """
    if data_seconds <= 0:
        raise ValueError("data_seconds must be above 0")
    burn = _exact_burn(sli, slo)
    tiers = [_tier(tier, burn, sli, slo, config, data_seconds) for tier in config.burn_rate_ladder]
    page = any(t.fired and t.action == "page" for t in tiers)

    budget = None
    if burn is not None:
        slo_seconds = slo.window_days * 86400
        rps = Fraction(str(requests_per_second)) if requests_per_second else Fraction(sli.user_visible.total, data_seconds)
        allowed_errors = rps * slo_seconds * allowed_rate(slo)
        consumed_fraction = burn * Fraction(data_seconds, slo_seconds)
        budget = BudgetResult(
            allowed_errors=float(allowed_errors),
            consumed_errors=float(sli.user_visible.errors),
            consumed_fraction=float(consumed_fraction),
            remaining_fraction=float(1 - consumed_fraction),
        )

    return BurnResult(
        objective=slo.objective,
        window_days=slo.window_days,
        allowed_error_rate=float(allowed_rate(slo)),
        single_window=SingleWindow(window=format_duration(data_seconds), burn=None if burn is None else float(burn)),
        long_window_assumption=config.long_window_assumption,
        tiers=tiers,
        page=page,
        budget=budget,
    )


def page_tier(burn: BurnResult) -> TierResult | None:
    """The first tier that fired with action "page", if any."""
    return next((t for t in burn.tiers if t.fired and t.action == "page"), None)
