"""Failure types and the settings that can explain each one (PLAN.md section 6.4). Owner: Araf.

Classification, attribution and the simulator all read this table. A candidate change can only
be the cause when its field appears in the row for the observed failure type. That is
"attribute by mechanism, not by recency".
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import EvidenceBundle, FailureMode, Reading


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


@dataclass(frozen=True)
class FailureModeResult:
    failure_mode: FailureMode
    distinguishing_metric: str | None
    evidence_ids: tuple[str, ...]
    why: str


def classify_failure(evidence: EvidenceBundle, reading: Reading) -> FailureModeResult:
    """Name the failure type from response flags, reporter, metrics and logs.

    TODO(Araf). Rules from PLAN.md section 6.4:
    - An unknown response flag is "unknown". Ask for review. Never guess.
    - Stats that were not collected are "not collected", never zero.
    - On the original reading `upstream_cx_overflow` is the distinguishing metric for a pool
      overflow and `upstream_rq_pending_overflow` is its leading indicator. On the corrected
      reading `upstream_rq_pending_overflow` counts the 503s and `upstream_cx_overflow` is the
      early signal. Cite both and label them by the active reading.
    """
    raise NotImplementedError("classify_failure: see PLAN.md section 6.4")
