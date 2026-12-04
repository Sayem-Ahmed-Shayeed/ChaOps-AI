"""R1 and R8: error budget and the multi-window burn-rate ladder (PLAN.md section 6.3). Owner: Araf."""

from __future__ import annotations

from .config import ServiceSlo, SloConfig
from .models import BurnResult, SliResult


def burn_rate(error_rate: float | None, slo: ServiceSlo) -> float | None:
    """Observed error rate divided by the allowed error rate. 14.2% at 99.9% is 142x."""
    if error_rate is None:
        return None
    return error_rate / slo.allowed_error_rate


def compute_burn(
    sli: SliResult,
    slo: ServiceSlo,
    config: SloConfig,
    *,
    data_seconds: int,
    requests_per_second: float | None,
) -> BurnResult:
    """Evaluate every tier of the ladder for one indicator.

    TODO(Araf). Rules from PLAN.md section 6.3:
    - A tier is evaluable only when its short window is fully covered by `data_seconds` of data.
      With a 5-minute file only tier 1 is evaluable. The others say "short window not covered".
    - The long window is measured when the data covers it. Otherwise `config.long_window_assumption`
      fills it: "rate_held" (the observed rate held for the whole window) or "clean_before" (no
      errors before the data starts). Report the value under the other assumption beside it.
    - A tier fires when both windows are at or above its factor. Compare unrounded numbers, and
      exactly 14.4x fires.
    - No tier fires when the short window holds fewer than `slo.min_requests_to_page` requests.
    - `page` is true when a tier with action "page" fired.
    - Budget: consumed fraction = burn x (window length / SLO window length). Remaining may be
      negative. Do not clamp it. "No data" never pages.

    Check: scenario A gives 142x, tier 1 fires, 1.64% of the budget consumed, and 11.8x for the
    long window under "clean_before".
    """
    raise NotImplementedError("compute_burn: see PLAN.md section 6.3")
