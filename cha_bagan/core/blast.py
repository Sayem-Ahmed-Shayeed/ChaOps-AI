"""R3: blast radius, amplification and severity (PLAN.md section 6.5). Owner: Araf."""

from __future__ import annotations

from collections.abc import Sequence

from .models import (
    Attribution,
    BlastRadius,
    BurnResult,
    MetricSeries,
    RequestObservation,
    ServiceInfo,
    Severity,
)


def compute_blast_radius(
    requests: Sequence[RequestObservation],
    metrics: Sequence[MetricSeries],
    directory: dict[str, ServiceInfo],
    edge_path: list,
    attribution: Attribution | None,
) -> BlastRadius:
    """Who and what is affected, and the topology for the victim-versus-culprit map.

    TODO(Araf). Rules from PLAN.md section 6.5:
    - Roles: victim (shows the errors), constrained (its setting is the limit), affected,
      unaffected, off_path (not on the edge request path).
    - Never widen to services that only share a namespace, a team, or a dependency in the
      other direction.
    - Internal versus user-visible error rates are separate numbers.
    - Scenario D: show both amplification readings and the counters they came from
      (`upstream_rq_total`, `upstream_rq_retry`).
    """
    raise NotImplementedError("compute_blast_radius: see PLAN.md section 6.5")


def assign_severity(burn: BurnResult | None, blast: BlastRadius | None, attribution: Attribution | None) -> Severity:
    """Severity with its reason.

    TODO(Araf). Policy from PLAN.md section 6.5:
    - SEV-1: a "page" tier fired on the user-visible indicator.
    - SEV-2: measured user-visible impact below the page threshold, or impact confined to a
      subset (canary, one pod, one route, one merchant, one internal dependency).
    - SEV-3: a config or health anomaly with no measured user-visible impact.
    - UNATTRIBUTED: an anomaly with no supported cause and no page-level impact.
    Error count alone never sets severity.
    """
    raise NotImplementedError("assign_severity: see PLAN.md section 6.5")
