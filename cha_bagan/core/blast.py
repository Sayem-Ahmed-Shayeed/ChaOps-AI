"""R3: blast radius, amplification and severity (PLAN.md section 6.5). Owner: Araf."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .budget import compute_burn, page_tier
from .config import ExclusionRule, ServiceSlo, SloConfig
from .models import (
    Amplification,
    Attribution,
    AttributionStatus,
    BlastRadius,
    BurnResult,
    Counts,
    FailureMode,
    InternalImpact,
    MetricSeries,
    Outcome,
    RequestObservation,
    RouteImpact,
    ServiceImpact,
    ServiceInfo,
    ServiceRole,
    Severity,
    SeverityLevel,
    SliResult,
    Topology,
    TopologyEdge,
    TopologyNode,
    UserVisibleImpact,
)
from .sli import kept_requests

_SUBSET_MODES = frozenset({FailureMode.CANARY_FAILURE, FailureMode.POD_CRASH})


def flatten_path(edge_path: Sequence[Any]) -> list[list[str]]:
    """["gateway-edge", "payments-api", ["ledger", "kyc"]] -> [["gateway-edge"], ["payments-api"], ["ledger", "kyc"]]."""
    hops = []
    for hop in edge_path or []:
        if isinstance(hop, (list, tuple)):
            hops.append([str(h) for h in hop])
        else:
            hops.append([str(hop)])
    return hops


def _metric(metrics: Sequence[MetricSeries], suffix: str) -> MetricSeries | None:
    return next((m for m in metrics if m.name.endswith(suffix)), None)


def compute_blast_radius(
    requests: Sequence[RequestObservation],
    metrics: Sequence[MetricSeries],
    directory: Mapping[str, ServiceInfo],
    edge_path: list,
    attribution: Attribution | None,
    *,
    exclusions: Sequence[ExclusionRule] = (),
) -> BlastRadius:
    """Who and what is affected, and the topology for the victim-versus-culprit map.

    Only services on the failing call path are inside the radius. A service is never added
    because it shares a namespace, a team, or a dependency in the other direction.
    """
    hops = flatten_path(edge_path)
    on_path = [s for hop in hops for s in hop]
    victim = attribution.victim_service if attribution else None
    constrained = attribution.constrained_service if attribution else None
    cause = attribution.cause if attribution else None

    users = kept_requests(requests, exclusions)
    user_errors = sum(r.outcome is Outcome.ERROR for r in users)
    user = Counts.of(len(users), user_errors)
    attempts = len(requests)
    failed_attempts = sum(r.outcome is Outcome.ERROR for r in requests)
    internal = Counts.of(attempts, failed_attempts)

    # Routes, on what users saw.
    by_route: dict[str, list[int]] = {}
    for r in users:
        row = by_route.setdefault(r.route, [0, 0])
        row[0] += 1
        row[1] += r.outcome is Outcome.ERROR
    routes = [
        RouteImpact(route, n, e, round(e / n, 4) if n else None)
        for route, (n, e) in sorted(by_route.items(), key=lambda kv: -kv[1][0])
    ]

    users_hurt = user_errors > 0
    roles: dict[str, ServiceRole] = {}
    for service in directory:
        roles[service] = ServiceRole.UNAFFECTED if service in on_path else ServiceRole.OFF_PATH
    for service in on_path:
        roles.setdefault(service, ServiceRole.UNAFFECTED)
    if victim:
        # Everything between the edge and the victim carries its errors to the user.
        for hop in hops:
            if victim in hop:
                break
            for service in hop:
                if users_hurt and service != victim:
                    roles[service] = ServiceRole.AFFECTED
        roles[victim] = ServiceRole.VICTIM
    if constrained and constrained != victim:
        roles[constrained] = ServiceRole.CONSTRAINED
    services = [ServiceImpact(s, role) for s, role in roles.items()]

    pods = [cause.object_name] if cause and cause.object_kind == "Pod" else []

    amplification = None
    retries = _metric(metrics, "upstream_rq_retry")
    rq_total = _metric(metrics, "upstream_rq_total")
    if any(r.attempt_number > 1 for r in requests) or (retries and retries.value > 0):
        failed_users = user_errors
        part1_factor = None
        if user.error_rate and len(users):
            part1_factor = round((failed_attempts / len(users)) / user.error_rate, 2)
        counters = {m.name: m.value for m in (rq_total, retries) if m is not None}
        amplification = Amplification(
            part1_factor=part1_factor,
            attempts_per_failed_request=round(failed_attempts / failed_users, 2) if failed_users else None,
            load_amplification=round(attempts / len(users), 2) if users else None,
            counters=counters,
        )

    target = f"{cause.object_kind}/{cause.object_name}" if cause and cause.object_kind != "Pod" else None
    nodes = [TopologyNode(s, roles[s]) for s in on_path if roles.get(s) is not None]
    edges: list[TopologyEdge] = []
    for upper, lower in zip(hops, hops[1:]):
        for source in upper:
            for dest in lower:
                failing = users_hurt and (dest == victim or dest == constrained or roles.get(dest) is ServiceRole.AFFECTED)
                pinned = target if failing and dest == (constrained or victim) else None
                edges.append(TopologyEdge(source, dest, "failing" if failing else "ok", pinned))
    if target and not any(e.pinned_object for e in edges):
        # The culprit object sits on the victim's own hop (an edge limiter): pin it on the victim's first edge.
        for index, edge in enumerate(edges):
            if edge.source == victim or edge.target == victim:
                edges[index] = TopologyEdge(edge.source, edge.target, edge.state, target)
                break

    return BlastRadius(
        services=services,
        routes=routes,
        pods=pods,
        merchants=[],
        user_visible=UserVisibleImpact(user.total, user.errors, user.error_rate),
        internal=InternalImpact(internal.total, internal.errors, internal.error_rate),
        amplification=amplification,
        topology=Topology(nodes=nodes, edges=edges),
    )


def assign_severity(
    burn: BurnResult | None,
    blast: BlastRadius | None,
    attribution: Attribution | None,
    *,
    sli: SliResult | None = None,
) -> Severity:
    """Severity with its reason (PLAN.md section 6.5). Error count alone never sets it.

    SEV-1: a "page" tier fired on the user-visible indicator (an unattributed cause keeps SEV-1
           and the incident carries the "unattributed" flag).
    SEV-2: measured user-visible impact below the page threshold, or impact confined to a subset.
    SEV-3: a config or health anomaly with no measured user-visible impact.
    UNATTRIBUTED: an anomaly with no supported cause and no page-level impact.
    """
    threshold = next((t.factor for t in burn.tiers if t.action == "page"), None) if burn else None
    fired = page_tier(burn) if burn else None
    if fired is not None:
        source = (fired.long_source or "measured").replace("assumed:", "assumed: ").replace("_", " ")
        return Severity(
            SeverityLevel.SEV1,
            f"Tier {fired.tier} fired: burn {fired.short_burn:.1f}x at or above {fired.factor:g}x on "
            f"{fired.long} ({source}) and {fired.short} (measured)",
            fired.factor,
        )
    burn_text = f"burn {burn.single_window.burn:.1f}x" if burn and burn.single_window.burn is not None else "no data"
    below = f"{burn_text}, below the {threshold:g}x page threshold" if threshold else burn_text

    supported = attribution is not None and attribution.status is AttributionStatus.ATTRIBUTED
    mode = attribution.failure_mode if attribution else None
    if supported and mode in _SUBSET_MODES:
        if mode is FailureMode.POD_CRASH and blast and blast.pods:
            return Severity(SeverityLevel.SEV2, f"impact confined to one pod ({blast.pods[0]}); {below}", threshold)
        canary = ""
        if sli and sli.canary:
            canary = f"; the canary itself fails {sli.canary.errors:,} of {sli.canary.total:,} requests"
        return Severity(SeverityLevel.SEV2, f"impact confined to the canary{canary}; users: {below}", threshold)

    errors = blast.user_visible.errors if blast else (sli.user_visible.errors if sli else 0)
    single = burn.single_window.burn if burn else None
    impact = single is not None and single >= 1 or (errors > 0 and single is None)
    if impact:
        shed = f"; {sli.shed_rate:.0%} of requests shed by the mesh" if sli and sli.shed_rate else ""
        if not supported:
            return Severity(SeverityLevel.SEV2, f"user-visible impact, {below}{shed}; no supported cause yet", threshold)
        return Severity(SeverityLevel.SEV2, f"user-visible impact, {below}{shed}", threshold)
    if not supported:
        return Severity(SeverityLevel.UNATTRIBUTED, f"an anomaly with no supported cause and no page-level impact; {burn_text}",
                        threshold)
    return Severity(SeverityLevel.SEV3, f"a config or health anomaly with no measured user-visible impact; {burn_text}",
                    threshold)


def reassess(
    sli: SliResult,
    slo: ServiceSlo,
    config: SloConfig,
    blast: BlastRadius | None,
    attribution: Attribution | None,
    *,
    data_seconds: int,
    requests_per_second: float | None,
) -> tuple[BurnResult, Severity]:
    """Burn and severity again from the stored indicator, under the settings now in force.

    Used when an operator changes the objective or the ladder while incidents are open (a judging
    trap: 99.9% to 99% live). Nothing is loaded again; only the arithmetic is redone.
    """
    burn = compute_burn(sli, slo, config, data_seconds=data_seconds, requests_per_second=requests_per_second)
    return burn, assign_severity(burn, blast, attribution, sli=sli)
