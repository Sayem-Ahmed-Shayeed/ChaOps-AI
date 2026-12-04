"""Failure types and the settings that can explain each one (PLAN.md section 6.4). Owner: Araf.

Classification, attribution and the simulator all read this table. A candidate change can only
be the cause when its field appears in the row for the observed failure type. That is
"attribute by mechanism, not by recency".
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from .models import EvidenceBundle, FailureMode, LogLine, MetricSeries, Reading, TraceSpan


@dataclass(frozen=True)
class Mechanism:
    failure_mode: FailureMode
    response_flags: tuple[str, ...]
    reporter: str  # "source", "both", "edge", "either" or "any"
    metric_hints: tuple[str, ...]  # substrings of metric names
    log_hints: tuple[str, ...]  # substrings of log messages
    explaining_fields: tuple[str, ...]  # config field suffixes that can explain it
    note: str = ""


MECHANISMS: tuple[Mechanism, ...] = (
    Mechanism(
        FailureMode.POOL_OVERFLOW,
        response_flags=("UO",),
        reporter="source",
        metric_hints=("upstream_rq_pending_overflow", "upstream_cx_overflow", "upstream_rq_active_overflow"),
        log_hints=("reset reason: overflow",),
        explaining_fields=(
            "connectionPool.tcp.maxConnections",
            "connectionPool.http.http1MaxPendingRequests",
            "connectionPool.http.http2MaxRequests",
        ),
        note="The caller's sidecar refuses the call. The callee can be perfectly healthy.",
    ),
    Mechanism(
        FailureMode.NO_HEALTHY_UPSTREAM,
        response_flags=("UH",),
        reporter="source",
        metric_hints=("outlier_detection_ejections_active",),
        log_hints=("no healthy upstream",),
        explaining_fields=("outlierDetection",),
        note="Ejection by outlier detection, or the upstream is really down.",
    ),
    Mechanism(
        FailureMode.RETRY_EXHAUSTED,
        response_flags=("URX",),
        reporter="source",
        metric_hints=("upstream_rq_retry", "upstream_rq_retry_limit_exceeded"),
        log_hints=("retry exhausted", "retry limit exceeded"),
        explaining_fields=("retries.attempts", "retries.perTryTimeout", "retries.retryOn"),
    ),
    Mechanism(
        FailureMode.CONNECTION_TERMINATION,
        response_flags=("UC",),
        reporter="either",
        metric_hints=("upstream_cx_destroy",),
        log_hints=("connection termination",),
        explaining_fields=(),
        note="Usually a crashing pod. A workload fault, not a config field.",
    ),
    Mechanism(
        FailureMode.UPSTREAM_ERROR,
        response_flags=("-",),
        reporter="both",
        metric_hints=(),
        log_hints=(),
        explaining_fields=(),
        note="A real 503 from the application at both reporters. Nothing in the mesh explains it: "
        "look at app deploys, feature flags, configmaps and the database.",
    ),
    Mechanism(
        FailureMode.RATE_LIMITED,
        response_flags=("RL",),
        reporter="edge",
        metric_hints=("local_rate_limited", "local_rate_limit_enforced"),
        log_hints=("rate limited", "local_rate_limited"),
        explaining_fields=("token_bucket",),
    ),
    Mechanism(
        FailureMode.TIMEOUT,
        response_flags=("UT",),
        reporter="source",
        metric_hints=("upstream_rq_timeout",),
        log_hints=("upstream request timeout",),
        explaining_fields=("timeout",),
    ),
    Mechanism(
        FailureMode.CANARY_FAILURE,
        response_flags=(),
        reporter="any",
        metric_hints=("rollout_canary_weight",),
        log_hints=(),
        explaining_fields=(),
        note="Errors only where the subset or rollout is canary. Blame the rollout, not the service.",
    ),
    Mechanism(
        FailureMode.POD_CRASH,
        response_flags=(),
        reporter="any",
        metric_hints=("kube_pod_container_status_restarts", "kube_pod_status_ready"),
        log_hints=("CrashLoopBackOff",),
        explaining_fields=(),
        note="A workload fault. Name the pod. Do not blame the service.",
    ),
)

_BY_MODE = {mechanism.failure_mode: mechanism for mechanism in MECHANISMS}


def mechanism_for(mode: FailureMode) -> Mechanism | None:
    return _BY_MODE.get(mode)


def field_can_explain(mode: FailureMode, field_path: str) -> bool:
    """Can a change to this config field produce this failure type?"""
    mechanism = _BY_MODE.get(mode)
    if mechanism is None:
        return False
    return any(suffix in field_path for suffix in mechanism.explaining_fields)


KNOWN_FLAGS = frozenset(flag for m in MECHANISMS for flag in m.response_flags) | {"-"}
_ERROR_LEVELS = frozenset({"warn", "warning", "error", "fatal", "critical"})
_CANARY_VALUES = frozenset({"canary"})


def service_of_cluster(cluster: str | None) -> str | None:
    """'outbound|8080||ledger-service.payments.svc.cluster.local' -> 'ledger-service'. Exact parse only."""
    if not cluster:
        return None
    name = cluster.split("|")[-1].split(".")[0].strip()
    return name or None


@dataclass(frozen=True)
class FailureModeResult:
    failure_mode: FailureMode
    distinguishing_metric: str | None
    evidence_ids: tuple[str, ...]
    why: str
    distinguishing_evidence_id: str | None = None
    leading_indicator: str | None = None  # the other overflow counter, labelled by the active reading
    leading_evidence_id: str | None = None
    reporter: str | None = None  # where the failure is reported: source, destination or edge
    victim_service: str | None = None  # the service that shows the errors
    upstream_service: str | None = None  # the callee named by the flagged calls
    flags_seen: tuple[str, ...] = ()
    not_collected: tuple[str, ...] = ()  # hints of the chosen type that are absent from the run
    metric_ids: tuple[str, ...] = ()
    log_ids: tuple[str, ...] = ()
    span_ids: tuple[str, ...] = ()
    pods: tuple[str, ...] = ()  # pods named by crash evidence
    canary_error_share: float | None = None


@dataclass
class _Signals:
    metric_ids: list[str] = field(default_factory=list)
    log_ids: list[str] = field(default_factory=list)
    span_ids: list[str] = field(default_factory=list)
    flag_hits: int = 0

    def add(self, kind: str, evidence_id: str) -> None:
        bucket = {"metric": self.metric_ids, "log": self.log_ids, "span": self.span_ids}[kind]
        if evidence_id not in bucket:
            bucket.append(evidence_id)

    @property
    def score(self) -> int:
        return 2 * self.flag_hits + len(self.metric_ids) + len(self.log_ids) + len(self.span_ids)


def _span_is_error(span: TraceSpan) -> bool:
    status = span.attributes.get("http.response.status_code")
    return span.status_code.upper() == "ERROR" or (isinstance(status, int) and status >= 429)


def _log_is_error(log: LogLine) -> bool:
    return log.level.lower() in _ERROR_LEVELS or (log.response_flags not in (None, "-", ""))


def _log_flag(log: LogLine) -> str | None:
    return log.response_flags if log.response_flags else None


def _metric_active(metric: MetricSeries, hint: str) -> bool:
    """A hint fires on a positive counter, or on a readiness gauge at 0."""
    if hint.endswith("_ready"):
        return metric.value == 0
    return metric.value > 0


def _is_canary(values: Mapping[str, object]) -> bool:
    return any(str(values.get(key, "")).lower() in _CANARY_VALUES for key in ("subset", "rollout"))


def _message_fields(message: str) -> dict[str, object]:
    try:
        data = json.loads(message)
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def classify_failure(evidence: EvidenceBundle, reading: Reading) -> FailureModeResult:
    """Name the failure type from response flags, reporter, metrics and logs.

    - An unknown response flag with no known mechanism behind it is "unknown". Never guess.
    - Stats that were not collected are listed as "not collected", never treated as zero.
    - Pool overflow: on the original reading `upstream_cx_overflow` is the distinguishing metric
      and `upstream_rq_pending_overflow` its leading indicator. On the corrected reading the roles
      swap. Both are cited and labelled by the reading.
    """
    signals = {m.failure_mode: _Signals() for m in MECHANISMS}
    flags_seen: list[str] = []
    unknown_flags: list[str] = []
    reporters: list[str] = []
    upstreams: list[str] = []
    victims: list[str] = []
    pods: list[str] = []

    def see_flag(flag: str | None, kind: str, evidence_id: str, reporter: str | None, upstream: str | None,
                 victim: str | None) -> None:
        if not flag:
            return
        if flag not in flags_seen:
            flags_seen.append(flag)
        if flag not in KNOWN_FLAGS:
            unknown_flags.append(f"{flag} ({evidence_id})")
            return
        for mechanism in MECHANISMS:
            if flag in mechanism.response_flags:
                signals[mechanism.failure_mode].add(kind, evidence_id)
                signals[mechanism.failure_mode].flag_hits += 1
                if reporter:
                    reporters.append(reporter)
                if upstream:
                    upstreams.append(upstream)
                if victim:
                    victims.append(victim)

    # Spans
    canary_spans, error_spans = [], []
    for span in evidence.spans:
        if not _span_is_error(span):
            continue
        error_spans.append(span.id)
        attrs = span.attributes
        upstream = service_of_cluster(attrs.get("upstream_cluster")) or attrs.get("server.address")
        victim = span.service if span.span_kind.upper() == "CLIENT" else None
        see_flag(attrs.get("response_flags"), "span", span.id, None, upstream, victim)
        if _is_canary(attrs):
            canary_spans.append(span.id)
        if attrs.get("response_flags") == "-" or (attrs.get("response_flags") is None and span.span_kind.upper() == "CLIENT"):
            signals[FailureMode.UPSTREAM_ERROR].add("span", span.id)
        if attrs.get("k8s.pod.name"):
            pods.append(str(attrs["k8s.pod.name"]))
            signals[FailureMode.POD_CRASH].add("span", span.id)

    # Logs
    canary_logs = []
    for log in evidence.logs:
        if not _log_is_error(log):
            continue
        text = log.message.lower()
        fields = _message_fields(log.message)
        upstream = service_of_cluster(log.upstream_cluster) or (str(fields["upstream"]) if fields.get("upstream") else None)
        see_flag(_log_flag(log), "log", log.id, log.reporter, upstream, log.service if log.reporter == "source" else None)
        for mechanism in MECHANISMS:
            if any(hint.lower() in text for hint in mechanism.log_hints):
                signals[mechanism.failure_mode].add("log", log.id)
        if _is_canary(fields):
            canary_logs.append(log.id)
        if fields.get("pod") and mechanism_for(FailureMode.POD_CRASH):
            if any(h.lower() in text for h in mechanism_for(FailureMode.POD_CRASH).log_hints):
                pods.append(str(fields["pod"]))

    # Metrics
    canary_errors = 0.0
    edge_errors = 0.0
    for metric in evidence.metrics:
        name = metric.name
        flag = metric.labels.get("response_flags")
        if flag and metric.value > 0:
            see_flag(flag, "metric", metric.id, metric.labels.get("reporter"),
                     metric.labels.get("destination_service"), metric.labels.get("source_workload"))
        for mechanism in MECHANISMS:
            for hint in mechanism.metric_hints:
                if hint in name and _metric_active(metric, hint):
                    signals[mechanism.failure_mode].add("metric", metric.id)
                    if "cluster" in metric.labels:
                        upstream = service_of_cluster(metric.labels["cluster"])
                        if upstream:
                            upstreams.append(upstream)
                    if metric.labels.get("workload"):
                        victims.append(metric.labels["workload"])
                    if metric.labels.get("pod") and mechanism.failure_mode is FailureMode.POD_CRASH:
                        pods.append(metric.labels["pod"])
        if name == "http_requests_errors_total":
            if _is_canary(metric.labels):
                canary_errors += metric.value
                signals[FailureMode.CANARY_FAILURE].add("metric", metric.id)
            elif not ({"rollout", "subset"} & set(metric.labels)):
                edge_errors = max(edge_errors, metric.value)

    # Canary: errors concentrated where the rollout or subset is canary.
    canary_share = (canary_errors / edge_errors) if edge_errors else None
    canary = signals[FailureMode.CANARY_FAILURE]
    for evidence_id in canary_spans:
        canary.add("span", evidence_id)
    for evidence_id in canary_logs:
        canary.add("log", evidence_id)
    all_errors_canary = bool(error_spans) and set(error_spans) <= set(canary_spans)
    if (canary_share is not None and canary_share >= 0.5) or (canary_share is None and all_errors_canary):
        return _result(FailureMode.CANARY_FAILURE, canary, reading, evidence, flags_seen, reporters, upstreams,
                       victims, pods, canary_share,
                       why=_canary_why(canary_share, canary_spans, canary_logs))

    # A crashing pod explains UC and stray 503s better than any mesh setting.
    crash = signals[FailureMode.POD_CRASH]
    crash_proof = [i for i in crash.metric_ids + crash.log_ids]
    if crash_proof:
        for evidence_id in signals[FailureMode.CONNECTION_TERMINATION].span_ids:
            crash.add("span", evidence_id)
        crash.flag_hits += signals[FailureMode.CONNECTION_TERMINATION].flag_hits
        signals[FailureMode.CONNECTION_TERMINATION] = _Signals()

    flagged = [m for m in MECHANISMS if signals[m.failure_mode].flag_hits and m.failure_mode is not FailureMode.UPSTREAM_ERROR]
    candidates = flagged or [
        m for m in MECHANISMS
        if signals[m.failure_mode].score and m.failure_mode not in (FailureMode.UPSTREAM_ERROR, FailureMode.CANARY_FAILURE)
    ]
    if not candidates and unknown_flags:
        return FailureModeResult(
            FailureMode.UNKNOWN, None, (), "unknown response flag " + ", ".join(unknown_flags) + ". Ask for review",
            flags_seen=tuple(flags_seen),
        )
    if not candidates and signals[FailureMode.UPSTREAM_ERROR].score:
        chosen = mechanism_for(FailureMode.UPSTREAM_ERROR)
    elif not candidates:
        return FailureModeResult(FailureMode.UNKNOWN, None, (), "no known failure signal in this run. Ask for review",
                                 flags_seen=tuple(flags_seen))
    else:
        chosen = max(candidates, key=lambda m: signals[m.failure_mode].score)
    return _result(chosen.failure_mode, signals[chosen.failure_mode], reading, evidence, flags_seen, reporters,
                   upstreams, victims, pods, canary_share, why=chosen.note)


def _canary_why(share: float | None, spans: list[str], logs: list[str]) -> str:
    if share is not None:
        return f"{share:.1%} of the edge errors carry rollout=canary. Blame the rollout, not the service"
    return f"every failing span is on the canary subset ({', '.join(spans + logs)}). Blame the rollout, not the service"


def _most_common(values: list[str]) -> str | None:
    if not values:
        return None
    return max(dict.fromkeys(values), key=values.count)


def _result(
    mode: FailureMode,
    sig: _Signals,
    reading: Reading,
    evidence: EvidenceBundle,
    flags_seen: list[str],
    reporters: list[str],
    upstreams: list[str],
    victims: list[str],
    pods: list[str],
    canary_share: float | None,
    why: str,
) -> FailureModeResult:
    mechanism = mechanism_for(mode)

    present = {hint: next((m for m in evidence.metrics if hint in m.name), None) for hint in mechanism.metric_hints}
    not_collected = tuple(f"{hint}: not collected" for hint, m in present.items() if m is None)

    distinguishing = leading = None
    if mode is FailureMode.POOL_OVERFLOW:
        primary, secondary = (
            ("upstream_rq_pending_overflow", "upstream_cx_overflow")
            if reading is Reading.CORRECTED
            else ("upstream_cx_overflow", "upstream_rq_pending_overflow")
        )
        if present.get("upstream_rq_active_overflow") and not present.get(primary):
            primary = "upstream_rq_active_overflow"  # HTTP/2
        distinguishing, leading = present.get(primary), present.get(secondary)
        if distinguishing is None:
            distinguishing, leading = leading, None
    else:
        active = [m for m in evidence.metrics if m.id in sig.metric_ids]
        distinguishing = active[0] if active else None


    return FailureModeResult(
        failure_mode=mode,
        distinguishing_metric=distinguishing.name if distinguishing else None,
        distinguishing_evidence_id=distinguishing.id if distinguishing else None,
        leading_indicator=leading.name if leading else None,
        leading_evidence_id=leading.id if leading else None,
        evidence_ids=tuple(sig.metric_ids + sig.log_ids + sig.span_ids),
        why=why or "",
        reporter=_most_common(reporters) or (mechanism.reporter if mechanism.reporter in ("source", "edge") else None),
        victim_service=_most_common(victims),
        upstream_service=_most_common(upstreams),
        flags_seen=tuple(flags_seen),
        not_collected=not_collected,
        metric_ids=tuple(sig.metric_ids),
        log_ids=tuple(sig.log_ids),
        span_ids=tuple(sig.span_ids),
        pods=tuple(dict.fromkeys(pods)),
        canary_error_share=canary_share,
    )
