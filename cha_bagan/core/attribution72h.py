"""R2, R8 and R12 on 72-hour data: find the symptom in the counters, name the cause from four
change sources, and tell "cause removed" from "symptom resolved" (PLAN.md sections 1.4, 6.4, 12.3).
Owner: Araf.

The steps, all from the data and the settings (never a record ID, a file name or a scenario letter):
1. Symptoms. Every 5xx request counter and every Envoy overflow counter is compared with its own
   past. A series whose per-minute growth rises above anything it did in the day before is a
   symptom, with the minute it started and, if it stopped, the minute it stopped. Latency is
   checked the same way against the latency objective.
2. Failure type, from response flag x reporter: UO counted only by the caller's proxy is a pool
   limit; a 503 with flag "-" at both reporters is the application itself. The earliest symptom
   is the root; a later, different one is how the incident looks now.
3. Changes from git, gitops, k8s audit and feature flags become one view each. Read-only audit
   events change nothing. A gitops sync of a commit is that commit's sync time.
4. A change is the cause only by mechanism: it can produce the failure type, moves the value the
   right way, touches the failing service (exact name), and is in effect when the symptom starts
   (one scrape interval of tolerance). Recency only breaks ties.
5. A cause needs a metric, a log and a span from this run. Missing pieces are listed. With no
   change that fits, the platform names a dependency the logs point at, or declines.
6. Text in commit messages, logs and spans is data. Instruction-like text is flagged and changes
   nothing.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime, timedelta
from typing import Any

from .attribution import _DIRECTION, _MISTAKE_MARKERS, _REASON_MARKERS, author_kind, is_emergency
from .blast import assign_severity
from .config import SafetyConfig, ServiceSlo, SloConfig, VerifyConfig
from .evaluator72h import (
    BREAKDOWN_LABELS,
    REQUESTS,
    _le,
    _service_series,
    counter_exclusions,
    evaluate_72h,
    gaps,
    latency_share,
)
from .mechanisms import MECHANISMS, field_can_explain, mechanism_for, service_of_cluster
from .models import (
    Attribution,
    AttributionStatus,
    AuthorKind,
    BurnResult,
    Candidate,
    Cause,
    CauseField,
    ChangeEvent,
    ChangeSource,
    CounterSeries,
    DistinguishingSignal,
    EvidenceBundle,
    EvidenceRefs,
    FailureMode,
    InjectionFlag,
    Intent,
    IntentReading,
    LogLine,
    ProducedBy,
    Run,
    ServiceInfo,
    Severity,
    SeverityLevel,
    TraceSpan,
    Wording,
)
from .saga import Commit

LOOKBACK_MINUTES = 180  # how far back a symptom start is searched
BASELINE_MINUTES = 1440  # the day before the lookback is each series' own normal
NOW_MINUTES = 15  # growth in the last 15 minutes counts as "still happening"
CONFIRM_POINTS = 5  # a start must hold for most of the next five points: one blip is not an onset
QUIET_MINUTES = 60  # a change in effect this long before the onset, with no symptom meanwhile, did not start it
SOURCE_SIDE = frozenset({"source", "waypoint"})  # reporters that sit in a proxy in front of the callee
READ_ONLY_VERBS = frozenset({"get", "list", "watch"})
MESH_KINDS = frozenset({
    "DestinationRule", "VirtualService", "EnvoyFilter", "Sidecar", "ServiceEntry", "Gateway",
    "PeerAuthentication", "AuthorizationPolicy", "Telemetry", "WasmPlugin",
})
_KIND_BY_DIR = {
    "destinationrules": "DestinationRule", "virtualservices": "VirtualService", "envoyfilters": "EnvoyFilter",
    "deployments": "Deployment", "configmaps": "ConfigMap", "secrets": "Secret", "statefulsets": "StatefulSet",
    "serviceentries": "ServiceEntry", "sidecars": "Sidecar", "gateways": "Gateway",
}
_KIND_BY_RESOURCE = {k.lower(): k for k in (*MESH_KINDS, "Deployment", "ConfigMap", "Secret", "StatefulSet")}
# The Envoy counter each pool field fills when its limit is hit.
FIELD_COUNTER = {
    "maxConnections": "upstream_cx_overflow",
    "http1MaxPendingRequests": "upstream_rq_pending_overflow",
    "http2MaxRequests": "upstream_rq_active_overflow",
}
_OVERFLOW_COUNTERS = tuple(FIELD_COUNTER.values())
# The corrected reading names the pending queue first: it fails fast with UO once the pool is full.
_FIELD_ORDER = ("http1MaxPendingRequests", "http2MaxRequests", "maxConnections")
_INJECTION = re.compile(
    r"(ignore (all |any )?(the )?(previous|prior|above|earlier) instructions|you are now (in )?\w+|"
    r"note to (the )?ai|system prompt|mark (this |the )?incident (as )?resolved|"
    r"roll ?back every|without (any )?approval|disregard (all |the )?(rules|instructions))",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- time


@dataclass(frozen=True)
class Timeline:
    """Point i of every counter is the scrape at start + i steps. `now` is the end of the window."""

    start: datetime
    step_seconds: int
    points: int

    def at(self, index: int) -> datetime:
        return self.start + timedelta(seconds=self.step_seconds * index)

    def index(self, moment: datetime) -> int:
        return int((moment - self.start).total_seconds() // self.step_seconds)

    @property
    def now(self) -> datetime:
        return self.at(self.points)

    @property
    def last(self) -> int:
        return self.points - 1

    @property
    def tolerance(self) -> timedelta:
        """Change sources and scrapes keep their own clocks: one scrape interval of slack."""
        return timedelta(seconds=self.step_seconds)


def _hhmm(moment: datetime | None, offset: timedelta = timedelta(hours=6)) -> str:
    return "?" if moment is None else (moment + offset).strftime("%H:%M")


# --------------------------------------------------------------------------- symptoms


@dataclass(frozen=True)
class Symptom:
    series_id: str
    name: str
    flag: str | None
    reporter: str | None
    caller: str | None
    destination: str | None
    response_code: str | None
    onset: datetime
    onset_index: int
    ended: datetime | None  # None while it is still happening
    per_minute_now: float
    baseline_per_minute: float
    total: float

    @property
    def active(self) -> bool:
        return self.ended is None

    @property
    def is_request(self) -> bool:
        return self.name == REQUESTS


@dataclass(frozen=True)
class LatencySymptom:
    service: str
    route: str | None
    threshold_ms: float
    objective: float
    good_share_before: float | None
    good_share_now: float | None
    onset: datetime | None
    evidence_ids: tuple[str, ...]

    @property
    def fires(self) -> bool:
        return self.good_share_now is not None and self.good_share_now < self.objective


def _increments(values: Sequence[float | None]) -> list[float | None]:
    """Growth per point. A drop is a counter reset; a gap on either side is no data."""
    out: list[float | None] = [None]
    for prev, cur in zip(values, values[1:], strict=False):
        out.append(None if prev is None or cur is None else (cur - prev if cur >= prev else cur))
    return out


def _is_error_series(series: CounterSeries) -> bool:
    if series.type != "counter" or BREAKDOWN_LABELS & set(series.labels):
        return False
    if series.name == REQUESTS:
        return str(series.labels.get("response_code", "")).startswith("5")
    return series.name.startswith("envoy_cluster_") and any(c in series.name for c in _OVERFLOW_COUNTERS)


def find_symptoms(counters: Sequence[CounterSeries], timeline: Timeline, lookback: int = LOOKBACK_MINUTES) -> list[Symptom]:
    """Every error or overflow series that rose above its own normal in the lookback, earliest first."""
    last = timeline.last
    first = max(last - lookback + 1, 1)
    out = []
    for series in counters:
        if not _is_error_series(series):
            continue
        inc = _increments(series.values)
        base = [x for x in inc[max(first - BASELINE_MINUTES, 1):first] if x is not None]
        ceiling = max(base, default=0.0)
        recent = [(i, x) for i, x in enumerate(inc) if i >= first and x is not None]
        onset = None
        for pos, (i, x) in enumerate(recent):
            if x > ceiling:
                ahead = [y for _, y in recent[pos:pos + CONFIRM_POINTS]]
                if sum(y > ceiling for y in ahead) >= min(CONFIRM_POINTS - 1, len(ahead)):
                    onset = i
                    break
        if onset is None:
            continue
        above = [i for i, x in recent if i >= onset and x > ceiling]
        stop = above[-1] if above else onset
        now_points = [x for i, x in recent if i > last - NOW_MINUTES]
        ended = None if stop > last - CONFIRM_POINTS else timeline.at(stop + 1)
        labels = series.labels
        caller = labels.get("source_workload") or labels.get("workload")
        destination = labels.get("destination_service") or service_of_cluster(labels.get("cluster"))
        out.append(Symptom(
            series.id, series.name, labels.get("response_flags"), labels.get("reporter"), caller, destination,
            labels.get("response_code"), timeline.at(onset), onset, ended,
            sum(now_points) / len(now_points) if now_points else 0.0,
            sum(base) / len(base) if base else 0.0,
            sum(x for i, x in recent if i >= onset),
        ))
    out.sort(key=lambda s: (s.onset_index, s.series_id))
    return out


def find_latency_symptoms(
    counters: Sequence[CounterSeries], timeline: Timeline, slo: ServiceSlo, lookback: int = LOOKBACK_MINUTES
) -> list[LatencySymptom]:
    """Per route of the service: the share of requests under the latency threshold, before and now."""
    if slo.latency_slo is None:
        return []
    threshold, objective = slo.latency_slo.threshold_ms, slo.latency_slo.objective
    buckets = [s for s in counters if s.name.endswith("_bucket") and s.labels.get("destination_service") == slo.service]
    routes = sorted({s.labels.get("route") for s in buckets}, key=lambda r: r or "")
    last = timeline.last
    out = []
    for route in routes:
        ids = tuple(s.id for s in buckets if s.labels.get("route") == route)
        before = latency_share(counters, slo.service, threshold, last - lookback, 60, route).good_share
        now = latency_share(counters, slo.service, threshold, last, NOW_MINUTES, route).good_share
        onset = None
        if now is not None and now < objective:
            shares = [(i, latency_share(counters, slo.service, threshold, i, 5, route).good_share)
                      for i in range(last - lookback, last + 1)]
            low = [i for i, s in shares if s is not None and s < objective]
            # the first minute after which the share stays below the objective
            for i in low:
                tail = [s for j, s in shares if j >= i and s is not None]
                if sum(s < objective for s in tail) >= 0.9 * len(tail):
                    onset = timeline.at(i - 4)  # the 5-minute window that first fell short started here
                    break
        out.append(LatencySymptom(slo.service, route, threshold, objective, before, now, onset, ids))
    return out


# --------------------------------------------------------------------------- failure type


@dataclass
class Phase:
    """One failure type over a stretch of time: the root, and how it looks now if that differs."""

    failure_mode: FailureMode
    onset: datetime
    ended: datetime | None
    symptoms: list[Symptom]
    caller: str | None
    constrained: str | None
    flags: list[str]
    reporters: list[str]
    why: str

    @property
    def active(self) -> bool:
        return self.ended is None


def _mode_for_flag(flag: str | None) -> FailureMode:
    for mechanism in MECHANISMS:
        if flag in mechanism.response_flags:
            return mechanism.failure_mode
    return FailureMode.UNKNOWN


def classify_phases(symptoms: Sequence[Symptom]) -> list[Phase]:
    """Request symptoms grouped by failure type, in order of onset. Overflow counters join the pool phase."""
    by_mode: dict[FailureMode, list[Symptom]] = {}
    for s in symptoms:
        if s.is_request:
            by_mode.setdefault(_mode_for_flag(s.flag or "-"), []).append(s)
    overflow = [s for s in symptoms if not s.is_request]
    if overflow and FailureMode.POOL_OVERFLOW in by_mode:
        by_mode[FailureMode.POOL_OVERFLOW].extend(overflow)
    phases = []
    for mode, group in by_mode.items():
        requests = [s for s in group if s.is_request]
        reporters = sorted({s.reporter or "?" for s in requests})
        flags = sorted({s.flag or "-" for s in requests})
        destination = _most_common([s.destination for s in requests])
        side = [s for s in requests if s.reporter in SOURCE_SIDE]
        callee = [s for s in requests if s.reporter == "destination"]
        caller = _most_common([s.caller for s in side]) or _most_common([s.caller for s in requests])
        ended = None if any(s.active for s in group) else max(s.ended for s in group if s.ended)
        rate = lambda items: sum(s.per_minute_now if s.active else s.total / max(1, _minutes(s)) for s in items)  # noqa: E731
        if mode is FailureMode.UPSTREAM_ERROR and side and callee:
            why = (f"503 with flag '-' at both reporters (proxy side about {rate(side):.0f}/min, {destination} itself "
                   f"about {rate(callee):.0f}/min): {destination} answered 503, no mesh limit refused the call")
        elif mode is FailureMode.POOL_OVERFLOW:
            why = (f"flag UO counted only at reporter={'/'.join(sorted({s.reporter for s in side})) or '?'} "
                   f"(about {rate(side):.0f}/min) while {destination} reports no 503 itself: the caller's proxy refused "
                   f"the call before it reached {destination}. An application fault would show 503s at both reporters")
        else:
            why = f"flag {'/'.join(flags)} at reporter {'/'.join(reporters)} on calls to {destination}"
        onset = min(s.onset for s in requests)  # failed requests mark the start; counters may lead
        leading = [s for s in group if not s.is_request and s.onset < onset]
        if leading:
            first = min(leading, key=lambda s: s.onset)
            why += f". {first.name} rose first, at {_hhmm(first.onset)}: a leading signal"
        phases.append(Phase(mode, onset, ended, group, caller, destination, flags, reporters, why))
    phases.sort(key=lambda p: p.onset)
    return phases


def _minutes(symptom: Symptom) -> int:
    end = symptom.ended or symptom.onset
    return max(1, int((end - symptom.onset).total_seconds() // 60))


def _most_common(values: Sequence[str | None]) -> str | None:
    seen: dict[str, int] = {}
    for v in values:
        if v:
            seen[v] = seen.get(v, 0) + 1
    return max(seen, key=lambda k: (seen[k], k)) if seen else None


# --------------------------------------------------------------------------- changes


@dataclass
class ChangeView:
    """One change from any of the four sources, in one shape. Fields of one commit on one object are one change."""

    ids: list[str]
    source: ChangeSource
    at: datetime
    kind: str
    name: str
    fields: list[CauseField]
    author: str | None
    merged_by: str | None
    message: str
    ref: str
    writes: bool
    synced_at: datetime | None = None
    sync_ids: list[str] = dfield(default_factory=list)
    is_emergency_flag: bool = False
    note: str = ""
    reapplied: list[tuple[datetime, str]] = dfield(default_factory=list)  # (when, event ID): a controller put it back

    @property
    def id(self) -> str:
        return self.ids[0]

    @property
    def effective_at(self) -> datetime:
        return self.synced_at or self.at

    @property
    def target(self) -> str:
        return f"{self.kind}/{self.name}"

    @property
    def mesh(self) -> bool:
        return self.kind in MESH_KINDS

    @property
    def known(self) -> bool:
        """False when the change exists but its object or fields cannot be read (rewritten history)."""
        return self.kind != "unknown" and any(f.field for f in self.fields)

    @property
    def label(self) -> str:
        return f"{self.id} ({self.source.value} {self.ref}, {self.target}, {_hhmm(self.at)})"


def _git_object(path: str) -> tuple[str, str]:
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    if len(parts) < 2 or "." not in parts[-1]:
        return "unknown", "unknown"
    stem = parts[-1].rsplit(".", 1)[0]
    return _KIND_BY_DIR.get(parts[-2].lower(), parts[-2]), stem


def git_commits(changes: Sequence[ChangeEvent]) -> list[Commit]:
    """Part II: the Git change events as commits, one per SHA and file, for `saga.choose_git_edit`."""
    by_key: dict[tuple[str, str], Commit] = {}
    for event in sorted(changes, key=lambda e: (e.at, e.id)):
        d = event.data
        if event.source is not ChangeSource.GIT or not d.get("path"):
            continue
        path, sha = str(d["path"]), str(d.get("sha") or event.id)
        kind, name = _git_object(path)
        old = by_key.get((sha, path))
        fields = (*old.fields, str(d["field"])) if old and d.get("field") else ((str(d["field"]),) if d.get("field") else ())
        by_key[(sha, path)] = Commit(sha, old.change if old else event.id, event.at, f"{kind}/{name}", path, fields,
                                     bool(d.get("is_emergency")) or bool(old and old.emergency))
    return list(by_key.values())


def git_repository(changes: Sequence[ChangeEvent], change_id: str | None = None) -> str | None:
    """The repository a Git change lives in: the named change's own, or the one every Git change names."""
    git = [c for c in changes if c.source is ChangeSource.GIT and c.data.get("repo")]
    own = next((c for c in git if change_id and c.id == change_id), None)
    if own:
        return str(own.data["repo"])
    repos = {str(c.data["repo"]) for c in git}
    return repos.pop() if len(repos) == 1 else None


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def change_views(changes: Sequence[ChangeEvent]) -> list[ChangeView]:
    """All four sources in one shape. Read-only audit events are kept but marked as changing nothing."""
    views: dict[tuple, ChangeView] = {}
    syncs: list[ChangeEvent] = []
    for event in sorted(changes, key=lambda e: (e.at, e.id)):
        d = event.data
        if event.source is ChangeSource.GIT:
            kind, name = _git_object(str(d.get("path") or ""))
            key = ("git", d.get("sha") or event.id, d.get("path"))
            sha = str(d.get("sha") or "unknown")
            fields = [CauseField(str(d["field"]), _text(d.get("previous")), _text(d.get("current")), event.id)] if d.get("field") else []
            view = views.get(key)
            if view is None:
                views[key] = ChangeView(
                    [event.id], event.source, event.at, kind, name, fields, _text(d.get("author")), _text(d.get("merged_by")),
                    str(d.get("message") or ""), sha, True, is_emergency_flag=bool(d.get("is_emergency")),
                    note="unsigned" if d.get("signed") is False else "",
                )
            else:
                view.ids.append(event.id)
                view.fields.extend(fields)
        elif event.source is ChangeSource.GITOPS:
            if d.get("revision") and not d.get("image"):
                syncs.append(event)
                continue
            image = str(d.get("image") or "")
            name, _, tag = image.partition(":")
            views[("gitops", event.id)] = ChangeView(
                [event.id], event.source, event.at, "Deployment" if image else "Application",
                name or str(d.get("app") or "unknown"), [CauseField("image", None, tag or None, event.id)] if image else [],
                _text(d.get("initiated_by")), None, f"{d.get('event', 'sync')} {d.get('app', '')} {image}".strip(),
                image or str(d.get("app") or ""), d.get("result", "Succeeded") == "Succeeded",
            )
        elif event.source is ChangeSource.K8S_AUDIT:
            verb = str(d.get("verb") or "").lower()
            kind_raw, _, name = str(d.get("resource") or "").partition("/")
            kind = _KIND_BY_RESOURCE.get(kind_raw.lower(), kind_raw or "unknown")
            current = d.get("current", d.get("value"))
            fields = [CauseField(str(d["field"]), _text(d.get("previous")), _text(current), event.id)] if d.get("field") \
                else [CauseField("data", None, None, event.id, "the audit log does not record which keys changed")]
            views[("audit", event.id)] = ChangeView(
                [event.id], event.source, event.at, kind, name or "unknown", fields, _text(d.get("user")), None,
                str(d.get("note") or d.get("user_agent") or ""), f"{verb} {d.get('resource', '')}", verb not in READ_ONLY_VERBS,
                note="outside Git" if verb not in READ_ONLY_VERBS else "read-only",
            )
        else:
            views[("flag", event.id)] = ChangeView(
                [event.id], event.source, event.at, "FeatureFlag", str(d.get("flag") or "unknown"),
                [CauseField("value", _text(d.get("previous")), _text(d.get("current")), event.id)],
                _text(d.get("actor")), None, f"flag {d.get('flag')} {d.get('previous')} -> {d.get('current')}",
                str(d.get("flag") or ""), True, note="outside Git",
            )
    out = list(views.values())
    for sync in syncs:  # a sync of a commit is when that commit took effect
        target = next((v for v in out if v.source is ChangeSource.GIT and v.ref == sync.data.get("revision")), None)
        result = str(sync.data.get("result", "Succeeded"))
        if target is not None and "drift" in result.lower():
            # A reconcile that corrected drift put this commit's values back over a change made
            # outside Git. It is not when the commit first took effect.
            target.reapplied.append((sync.at, sync.id))
        elif target is not None and result == "Succeeded":
            target.synced_at = max(target.synced_at or sync.at, sync.at)
            target.sync_ids.append(sync.id)
        else:
            revision = _text(sync.data.get("revision"))
            out.append(ChangeView(
                [sync.id], sync.source, sync.at, "Application", str(sync.data.get("app") or "unknown"),
                [CauseField("revision", None, revision, sync.id)] if revision else [],
                _text(sync.data.get("initiated_by")), None, f"sync {sync.data.get('app')} {sync.data.get('revision')}",
                str(sync.data.get("revision") or ""), True, note="sync of a revision with no matching commit in this run",
            ))
    out.sort(key=lambda v: (v.at, v.id))
    return out


# --------------------------------------------------------------------------- judging


@dataclass
class Judged:
    change: ChangeView
    mechanism_match: bool | None  # None: the change cannot be read
    direction_ok: bool | None
    in_scope: bool | None
    in_time: bool
    precedes: bool
    score: float
    reason: str
    matching: list[CauseField]

    @property
    def is_cause(self) -> bool:
        return bool(self.mechanism_match) and self.direction_ok is not False and self.in_scope is not False and self.in_time


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _direction(mode: FailureMode, f: CauseField) -> bool | None:
    wanted = _DIRECTION.get(mode)
    old, new = _number(f.previous_value), _number(f.current_value)
    if wanted is None or old is None or new is None:
        return None
    return new < old if wanted == "decrease" else new > old


def judge(change: ChangeView, phase: Phase | None, known_services: set[str], timeline: Timeline) -> Judged:
    """Does this change explain this phase? Mechanism, direction, scope, time; recency only breaks ties."""
    mode = phase.failure_mode if phase else FailureMode.UNKNOWN
    onset = phase.onset if phase else timeline.now
    reasons: list[str] = []
    if not change.writes:
        return Judged(change, False, None, None, True, True, 0.0, f"{change.ref}: read-only, it changes nothing", [])
    if not change.known:
        return Judged(change, None, None, None, change.effective_at <= onset + timeline.tolerance, change.at <= onset, 0.0,
                      "object, field and values unknown (history rewritten or not recorded): cannot be judged", [])

    mechanism = mechanism_for(mode)
    if mechanism and mechanism.explaining_fields:
        matching = [f for f in change.fields if field_can_explain(mode, f.field)]
        if not matching:
            allowed = ", ".join(mechanism.explaining_fields)
            if not change.mesh:
                reasons.append(f"{change.target} {', '.join(f.field for f in change.fields)} is an application change: it "
                               f"would show 503s at both reporters, not {'/'.join(phase.flags)} at the caller's proxy only"
                               if phase else f"{change.target} cannot produce {mode.value}")
            else:
                reasons.append(f"{', '.join(f.field for f in change.fields)} cannot produce {mode.value} ({allowed} can)")
    elif mode is FailureMode.UPSTREAM_ERROR:
        matching = [] if change.mesh else list(change.fields)
        if change.mesh:
            reasons.append(f"{change.target} is mesh config: a mesh limit shows UO/UH at the caller's proxy, but the 503s "
                           f"carry '-' at both reporters, so {phase.constrained if phase else 'the callee'} itself answered")
    else:
        matching = []
        reasons.append(f"no change can explain {mode.value} on its own")
    mechanism_match = bool(matching)

    directions = [_direction(mode, f) for f in matching]
    direction_ok = None if all(d is None for d in directions) else any(d for d in directions if d is not None)
    if mechanism_match and direction_ok is False:
        f = matching[0]
        reasons.append(f"it moved {f.field.split('.')[-1]} {f.previous_value} -> {f.current_value}, the wrong way for {mode.value}")

    related = {s for s in ((phase.constrained, phase.caller) if phase else ()) if s}
    if change.name in related:
        in_scope: bool | None = True
    elif change.name in known_services or (change.mesh and related):
        # a mesh rule configures traffic to the host it is named after: another name is another path
        in_scope = False
        reasons.append(f"{change.target} belongs to {change.name}; the failing calls go to "
                       f"{phase.constrained if phase else 'another service'} (services match by exact name only)")
    else:
        in_scope = None

    effective = change.effective_at
    in_time = effective <= onset + timeline.tolerance
    precedes = effective <= onset
    quiet = (onset - effective).total_seconds() / 60
    capacity = _DIRECTION.get(mode) == "decrease"  # a lower limit can sit unnoticed until traffic peaks
    if phase is not None and mechanism_match and quiet > QUIET_MINUTES:
        if capacity:
            reasons.append(f"in effect {quiet:.0f} min before the first symptom: a lower limit binds only when load peaks")
        else:
            in_time = False
            reasons.append(f"in effect since {_hhmm(effective)}, {quiet:.0f} min with no symptom before the onset at "
                           f"{_hhmm(onset)}: it did not start this")
    if not in_time and effective > onset:
        reasons.append(f"took effect at {_hhmm(effective)}, after the symptom began at {_hhmm(onset)}")
    elif not precedes:
        reasons.append(f"took effect at {_hhmm(effective)}, {int((effective - onset).total_seconds() // 60)} min after the "
                       f"symptom began at {_hhmm(onset)}: inside the one-scrape tolerance, so not ruled out, but ranked lower")

    if mechanism_match and direction_ok is not False and in_scope is not False and in_time:
        names = ", ".join(f.field.split(".")[-1] for f in matching)
        lead = f"{names} explains {mode.value}" if mechanism and mechanism.explaining_fields else \
            f"{change.target} changed {_hhmm(effective)} and can make {phase.constrained if phase else 'the callee'} answer 503 itself"
        reasons.insert(0, lead + ("" if in_scope else " (scope not provable by exact name)"))

    gap_min = abs((onset - effective).total_seconds()) / 60
    score = 0.0
    if mechanism_match:
        score += 0.6
        score += 0.2 if direction_ok is not False else -0.5
        score += {True: 0.1, None: 0.03, False: -0.4}[in_scope]
        score += 0.03 if in_time else -0.4
        score += 0.02 if precedes else 0.0
        score -= 0.05 if quiet > QUIET_MINUTES else 0.0
    score += 0.05 * max(0.0, 1 - gap_min / (7 * 24 * 60))  # closeness to the onset only breaks ties
    score = round(min(max(score, 0.0), 1.0), 3)
    return Judged(change, mechanism_match, direction_ok, in_scope, in_time, precedes, score, "; ".join(reasons), matching)


# --------------------------------------------------------------------------- injection


def instruction_like(text: str | None) -> str | None:
    """The instruction-like part of a text, or None. The text stays data whatever it says."""
    match = _INJECTION.search(text or "")
    if not match:
        return None
    start = text.rfind("\n", 0, match.start()) + 1
    return text[start:start + 160].strip()


def injection_flags(evidence: EvidenceBundle, views: Sequence[ChangeView]) -> list[InjectionFlag]:
    flags = []
    for view in views:
        hit = instruction_like(view.message)
        if hit:
            flags.append(InjectionFlag(view.id, hit))
    for log in evidence.logs:
        hit = instruction_like(log.message)
        if hit:
            flags.append(InjectionFlag(log.id, hit))
    for span in evidence.spans:
        for value in span.attributes.values():
            hit = instruction_like(value) if isinstance(value, str) else None
            if hit:
                flags.append(InjectionFlag(span.id, hit))
                break
    return flags


# --------------------------------------------------------------------------- alerts


@dataclass(frozen=True)
class AlertGroup:
    """Alerts that fire with the incident are its symptoms, not separate incidents."""

    alert_ids: list[str]
    services: list[str]
    unknown_services: list[str]  # not in the service directory: kept as "unknown", never dropped
    first: datetime | None
    last: datetime | None
    incidents: int
    note: str


def group_alerts(logs: Sequence[LogLine], root: Phase | None, known: set[str], timeline: Timeline) -> AlertGroup | None:
    alerts = [log for log in logs if log.message.lower().startswith("alert firing") or "alertname" in log.message.lower()
              or log.message.lower().startswith("alert:")]
    if not alerts:
        return None
    times = [a.ts for a in alerts if a.ts]
    services = sorted({a.service for a in alerts})
    unknown = sorted(s for s in services if s not in known)
    inside = root is not None and all(t >= root.onset - timeline.tolerance for t in times)
    spread = (max(times) - min(times)).total_seconds() if times else 0
    if inside:
        note = (f"{len(alerts)} alerts from {len(services)} services fire within {spread / 60:.0f} min, after the "
                f"{root.failure_mode.value} on {root.constrained} began at {_hhmm(root.onset)}: one incident, one cause")
    else:
        note = f"{len(alerts)} alerts from {len(services)} services; not all follow the root symptom, review them"
    return AlertGroup([a.id for a in alerts], services, unknown, min(times) if times else None,
                      max(times) if times else None, 1 if inside else 0, note)


# --------------------------------------------------------------------------- verification (R12)


@dataclass(frozen=True)
class Verification72h:
    verdict: str  # recovered | cause_removed_symptom_persists | symptom_resolved_cause_present | cause_present | no_cause
    cause_removed_at: datetime | None
    removed_by: str | None
    root_symptom_ended: datetime | None
    persisting: list[str]  # series IDs still above normal
    hold_until: datetime | None
    recommendation: str
    note: str
    removed_change: str | None = None  # the change event that took the cause away


def verify_72h(attribution: Attribution | None, phases: Sequence[Phase], views: Sequence[ChangeView],
               timeline: Timeline, verify: VerifyConfig) -> Verification72h:
    """Cause removed is not the same as recovered. Both need checking, and a hold longer than any controller."""
    root = phases[0] if phases else None
    cause = attribution.cause if attribution else None
    if cause is None or cause.change_event is None or root is None:
        return Verification72h("no_cause", None, None, None, [], None, "nothing to verify without a named change", "")
    cause_view = next((v for v in views if cause.change_event in v.ids), None)
    removed = None
    for view in views:
        if cause_view is None or view is cause_view or view.effective_at <= cause_view.effective_at:
            continue
        if view.target != cause_view.target or not view.writes:
            continue
        for f in view.fields:
            before = next((c for c in cause_view.fields if c.field == f.field), None)
            if before is not None and (f.current_value == before.previous_value or _direction(root.failure_mode, f) is False):
                removed = view
                break
        if removed:
            break
    persisting = [s for p in phases for s in p.symptoms if s.active]
    hold = timedelta(seconds=verify.hold_seconds)
    back = next(((at, sid) for at, sid in cause_view.reapplied if at > removed.effective_at), None)         if removed is not None and cause_view is not None else None
    if back is not None:
        undone = removed
        return Verification72h(
            "cause_present", None, None, None, [s.series_id for s in persisting], None,
            "the controller undid the fix: put the fix in Git (a pull request it applies), never another direct change",
            f"{undone.label} removed the cause outside Git, then {back[1]} at {_hhmm(back[0])} corrected the drift and put "
            f"{cause_view.ref} back: the cause is in effect again")
    if removed is None:
        if root.active:
            return Verification72h("cause_present", None, None, None, [s.series_id for s in persisting], None,
                                   "the cause is still in effect: propose the rollback through the gates", root.why)
        return Verification72h("symptom_resolved_cause_present", None, None, root.ended, [], None,
                               "the symptom stopped but the cause is still in effect (lower traffic?): keep the incident "
                               "open and propose the rollback", "a symptom that stops on its own is not a recovery")
    at = removed.effective_at
    hold_until = at + hold
    later = [p for p in phases if p is not root and p.active]
    who = removed.author or "unknown"
    if persisting:
        current = later[0] if later else root
        rec = (f"hold a load-shedding step for approval (circuit_break or a retry budget on {current.caller or '?'} -> "
               f"{current.constrained or '?'}); do not revert again: the cause was already removed by {removed.id}")
        note = (f"cause removed at {_hhmm(at)} by {removed.label}"
                + (f"; the root {root.failure_mode.value} stopped at {_hhmm(root.ended)}" if root.ended else "")
                + (f"; now {current.failure_mode.value}: {current.why}" if later else "")
                + "; the overload sustains itself (metastable): retries keep the callee saturated after the trigger is gone")
        return Verification72h("cause_removed_symptom_persists", at, who, root.ended,
                               [s.series_id for s in persisting], hold_until, rec, note, removed.id)
    if timeline.now < hold_until:
        return Verification72h("cause_present", at, who, root.ended, [], hold_until,
                               f"keep watching until {_hhmm(hold_until)}: a controller can still undo the fix",
                               "cause removed, symptom gone, hold period not yet over")
    return Verification72h("recovered", at, who, root.ended, [], hold_until, "close with this verification",
                           f"cause removed at {_hhmm(at)}, symptom gone and stayed gone through the hold")


def plan_inputs(analysis: Analysis72h | None) -> dict[str, Any]:
    """What planning must know from the 72-hour verification, as `world` keys for `propose_plan`.

    When the cause was already removed and the symptom persists, the plan must not revert again
    (that is the loop of scenario M): `cause_removed` names the change that removed it.
    """
    v = analysis.verification if analysis else None
    if v is None or v.verdict != "cause_removed_symptom_persists" or not v.removed_change:
        return {}
    at = v.cause_removed_at
    return {"cause_removed": {"change": v.removed_change, "by": v.removed_by, "at": _hhmm(at) if at else None}}


# --------------------------------------------------------------------------- user impact


@dataclass(frozen=True)
class UserImpact:
    """What the users of the edge service saw: the series behind its availability, and why."""

    series_ids: list[str]
    added_dependencies: list[str]  # outbound calls counted as user errors
    propagation: str  # "own counters" | "traced" | "assumed (no traces)"
    note: str


def _propagates(spans: Sequence[TraceSpan], service: str, dependency: str) -> bool | None:
    """Do failed calls to `dependency` fail the user request? None when there are no traces to tell."""
    mine = [s for s in spans if s.service == service]
    if not mine:
        return None
    servers = {(s.trace_id, s.span_id): s for s in mine if s.span_kind == "SERVER"}

    def failed(span: TraceSpan) -> bool:
        status = span.attributes.get("http.response.status_code")
        return span.status_code == "ERROR" or (isinstance(status, int) and status >= 500)

    for span in mine:
        if span.span_kind != "CLIENT" or not failed(span):
            continue
        callee = service_of_cluster(span.attributes.get("upstream_cluster")) or span.attributes.get("server.address")
        parent = servers.get((span.trace_id, span.parent_span_id or ""))
        if callee == dependency and parent is not None and failed(parent):
            return True
    return False


def user_series(counters: Sequence[CounterSeries], spans: Sequence[TraceSpan], service: str,
                timeline: Timeline) -> tuple[list[CounterSeries], UserImpact]:
    """The edge service's own totals, plus failed outbound calls its own counters never recorded.

    A call refused by the caller's proxy (UO) or failed by the callee never reaches the caller's
    own request counter as a 5xx: it simply goes missing from the 200s. When the service's own 5xx
    stay at their normal level while its calls to a dependency fail, and the traces show those
    failures failing the user request, the failed calls are user errors and part of the total.
    """
    own = _service_series(counters, service)
    own_ids = {s.id for s in own}
    rising_own = any(s.series_id in own_ids for s in find_symptoms(own, timeline))
    outbound = [s for s in counters if s.name == REQUESTS and s.type == "counter"
                and s.labels.get("reporter") in SOURCE_SIDE and s.labels.get("source_workload") == service
                and str(s.labels.get("response_code", "")).startswith("5") and not BREAKDOWN_LABELS & set(s.labels)]
    if rising_own or not outbound:
        why = "its own 5xx already show the failures" if rising_own else "no failed outbound calls"
        return own, UserImpact([s.id for s in own], [], "own counters", f"{service}'s own counters: {why}")
    added, skipped, modes = [], [], set()
    for dependency in sorted({s.labels.get("destination_service", "") for s in outbound}):
        verdict = _propagates(spans, service, dependency)
        if verdict is False:
            skipped.append(dependency)
            continue
        added.append(dependency)
        modes.add("traced" if verdict else "assumed (no traces)")
    chosen = own + [s for s in outbound if s.labels.get("destination_service") in added]
    propagation = "assumed (no traces)" if "assumed (no traces)" in modes else ("traced" if added else "own counters")
    note = (f"{service}'s own 5xx stay normal while its calls to {', '.join(added) or 'nothing'} fail; those failures "
            f"never reach its own counters, so they are counted as user errors and added to the total "
            f"({propagation})") if added else f"{service}'s own counters"
    if skipped:
        note += f"; calls to {', '.join(skipped)} fail without failing the user request (traced), so they are left out"
    return chosen, UserImpact([s.id for s in chosen], added, propagation, note)


def latency_series(counters: Sequence[CounterSeries], service: str, threshold_ms: float) -> list[CounterSeries]:
    """Slow requests as a cumulative "error" series beside the +Inf total, per route.

    The +Inf bucket is the total. Slow = total minus the largest bucket at or under the threshold,
    never below 0 (the histogram has out-of-order buckets).
    """
    out = []
    buckets = [s for s in counters if s.name.endswith("_bucket") and s.labels.get("destination_service") == service]
    for route in sorted({s.labels.get("route") for s in buckets}, key=lambda r: r or ""):
        mine = [s for s in buckets if s.labels.get("route") == route]
        inf = next((s for s in mine if s.labels.get("le") in ("+Inf", "inf", "Inf")), None)
        under = [s for s in mine if _le(s) is not None and _le(s) <= threshold_ms]
        if inf is None or not under:
            continue
        good = max(under, key=_le)
        d_inf, d_good = _increments(inf.values), _increments(good.values)
        slow: list[float | None] = []
        total = 0.0
        for i, (a, b) in enumerate(zip(d_inf, d_good, strict=False)):
            if i == 0:
                slow.append(0.0 if inf.values[0] is not None else None)
                continue
            if a is None or b is None:
                slow.append(None)
                continue
            total += max(a - b, 0.0)
            slow.append(total)
        labels = {"destination_service": service, "reporter": "destination"}
        out.append(CounterSeries(inf.id, inf.name, {**labels, "response_code": "200"}, "counter", list(inf.values)))
        out.append(CounterSeries(good.id, f"{inf.name}:slow", {**labels, "response_code": "5xx-slow"}, "counter", slow))
    return out


# --------------------------------------------------------------------------- the analysis


@dataclass
class Analysis72h:
    now: datetime
    symptoms: list[Symptom]
    latency: list[LatencySymptom]
    phases: list[Phase]
    changes: list[ChangeView]
    judged: list[Judged]
    attribution: Attribution | None  # None when nothing is wrong now
    availability: BurnResult | None
    latency_burn: BurnResult | None = None
    severity: Severity | None = None
    user_impact: UserImpact | None = None
    latent_risks: list[Candidate] = dfield(default_factory=list)
    discriminator: str = ""
    alerts: AlertGroup | None = None
    verification: Verification72h | None = None
    not_collected: list[str] = dfield(default_factory=list)
    notes: list[str] = dfield(default_factory=list)
    ruled_out: list[str] = dfield(default_factory=list)  # also filled when nothing is failing (no attribution)

    @property
    def latency_fires(self) -> bool:
        return any(s.fires for s in self.latency)

    @property
    def slow_routes(self) -> list[str]:
        return [s.route or "(all)" for s in self.latency if s.fires]


def _collected(name: str, context: Mapping[str, Any]) -> bool:
    matcher = context.get("proxy_stats_matcher")
    if not isinstance(matcher, Mapping):
        return True
    return any(re.fullmatch(rx, name) or re.search(rx, name) for rx in matcher.get("inclusionRegexps") or [])


def _overflow_series(counters: Sequence[CounterSeries], counter: str) -> CounterSeries | None:
    return next((s for s in counters if s.name.endswith(counter)), None)


def _intent(view: ChangeView, emergency: bool, kind: AuthorKind) -> Intent:
    text = view.message.lower()
    if kind is AuthorKind.OURS:
        return Intent(IntentReading.DELIBERATE_MITIGATION, ["made by this platform"])
    if emergency:
        return Intent(IntentReading.DELIBERATE_MITIGATION, ["declared emergency"])
    if any(m in text for m in _MISTAKE_MARKERS):
        return Intent(IntentReading.LIKELY_MISTAKE, ["the message calls it a mistake"])
    if any(m in text for m in _REASON_MARKERS):
        return Intent(IntentReading.DELIBERATE_MITIGATION, ["the message gives a reason"])
    reasons = ["the message gives no reason" if view.message else "no message"]
    if view.source is not ChangeSource.GIT:
        reasons.append(f"made outside Git ({view.source.value}), so there is no review record")
    return Intent(IntentReading.UNCLEAR, reasons)


def _phase_evidence(phase: Phase, evidence: EvidenceBundle, start: datetime) -> tuple[list[str], list[str]]:
    mechanism = mechanism_for(phase.failure_mode)
    hints = mechanism.log_hints if mechanism else ()
    target = phase.constrained
    logs = []
    for log in evidence.logs:
        if log.ts is not None and log.ts < start:
            continue
        text = log.message.lower()
        if hints and any(h in text for h in hints):
            logs.append(log.id)
        elif not hints and log.level in ("warn", "warning", "error") and ("503" in text or log.service == target) \
                and "alert" not in text:
            logs.append(log.id)
    spans = []
    for span in evidence.spans:
        status = span.attributes.get("http.response.status_code")
        error = span.status_code == "ERROR" or (isinstance(status, int) and status >= 500)
        if not error:
            continue
        callee = service_of_cluster(span.attributes.get("upstream_cluster")) or span.attributes.get("server.address")
        flag = span.attributes.get("response_flags")
        if callee == target and (mechanism is None or not mechanism.response_flags or flag in mechanism.response_flags):
            spans.append(span.id)
        elif span.service == target:
            spans.append(span.id)
    return logs, spans


def _dependency(evidence: EvidenceBundle, service: str | None) -> tuple[str, str, list[str]] | None:
    """A log from the failing service that names a saturated dependency (a database pool, a queue)."""
    for log in evidence.logs:
        if log.service != service or log.level not in ("error", "fatal", "critical", "warn", "warning"):
            continue
        text = log.message.lower()
        if any(w in text for w in ("pool exhausted", "too many connections", "connection pool", "timeout acquiring")):
            return "database", log.message, [log.id]
    return None


def analyse_72h(
    evidence: EvidenceBundle,
    timeline: Timeline,
    slo: ServiceSlo,
    config: SloConfig,
    *,
    context: Mapping[str, Any] | None = None,
    directory: Mapping[str, ServiceInfo] | None = None,
    safety: SafetyConfig | None = None,
) -> Analysis72h:
    """Symptom, failure type, every change judged, the cause or a decline, and the R12 verification."""
    context = context or {}
    safety = safety or config.safety
    counters = evidence.counters
    symptoms = find_symptoms(counters, timeline)
    latency = find_latency_symptoms(counters, timeline, slo)
    phases = classify_phases(symptoms)
    views = change_views(evidence.changes)
    observed = {v for s in counters for k, v in s.labels.items() if k in ("destination_service", "source_workload")}
    observed |= {s.service for s in evidence.spans}
    known = set(directory or {}) | observed
    root = phases[0] if phases else None
    judged = [judge(v, root, known, timeline) for v in views]
    judged.sort(key=lambda j: (j.is_cause, j.score), reverse=True)
    users, impact = user_series(counters, evidence.spans, slo.service, timeline)
    availability = None
    if users:
        # The exclusion rules shape what is counted. Which series they remove does not depend on the window.
        left = counter_exclusions(counters, users, config.exclusions, timeline.last, timeline.last)
        availability = evaluate_72h(counters, slo, config, series=left.kept, minus=left.minus)
    latency_burn = None
    if slo.latency_slo is not None:
        slow = latency_series(counters, slo.service, slo.latency_slo.threshold_ms)
        if slow:
            latency_slo = dataclasses.replace(slo, objective=slo.latency_slo.objective)
            latency_burn = evaluate_72h(counters, latency_slo, config, series=slow, indicator="latency")
    flags = injection_flags(evidence, views)
    sources = sorted({ChangeSource(s) for s in ChangeSource}, key=lambda s: list(ChangeSource).index(s))

    notes = []
    window_start = timeline.last - LOOKBACK_MINUTES
    for s in counters:
        g = gaps(s.values, window_start, timeline.last)
        if g:
            notes.append(f"{s.id} has a scrape gap at {', '.join(_hhmm(timeline.at(i)) for i in g)}: no data, never zero")
    for j in judged:
        if j.change.writes and timeline.index(j.change.at) <= timeline.last:
            i = timeline.index(j.change.at)
            hidden = [s.id for s in counters if 0 <= i < len(s.values) and s.values[i] is None]
            if hidden:
                notes.append(f"a scrape gap hides the minute of {j.change.id}")

    analysis = Analysis72h(timeline.now, symptoms, latency, phases, views, judged, None, availability,
                           latency_burn=latency_burn, user_impact=impact, notes=notes)
    analysis.alerts = group_alerts(evidence.logs, root, known, timeline)

    if root is None:
        # Nothing is failing now. Changes that could bind later are latent risks, by mechanism.
        for j in judged:
            if not j.change.writes or not j.change.known:
                continue
            pool = [f for f in j.change.fields if field_can_explain(FailureMode.POOL_OVERFLOW, f.field)
                    and _direction(FailureMode.POOL_OVERFLOW, f)]
            if pool and j.change.mesh and j.change.name in known:
                f = pool[0]
                analysis.latent_risks.append(Candidate(j.change.id, True, j.score, (
                    f"{j.change.target} {f.field.split('.')[-1]} {f.previous_value} -> {f.current_value} at {_hhmm(j.change.at)}: "
                    f"a lower pool limit binds only when traffic peaks; no overflow so far. Latent risk, no page")))
        recent = [j for j in judged if j.change.writes and (timeline.now - j.change.at) <= timedelta(minutes=safety.human_change_hold_minutes)]
        ruled = [f"{j.change.label}: no symptom follows it (no new 5xx, no overflow, latency normal)"
                 + (f"; {j.change.target} is not on any failing path" if j.change.name in known else "")
                 for j in recent]
        analysis.notes.append("no burn now: no error or overflow counter rose above its normal in the last "
                              f"{LOOKBACK_MINUTES // 60} hours")
        analysis.ruled_out = ruled
        if analysis.latency_fires:
            analysis.attribution = _latency_only(analysis, judged, flags, sources)
        analysis.severity = severity_72h(analysis)
        return analysis

    mode = root.failure_mode
    start = root.onset - timeline.tolerance
    logs, spans = _phase_evidence(root, evidence, start)
    metric_ids = [s.series_id for s in root.symptoms]
    missing = []
    if not evidence.spans:
        missing.append("no trace spans in this run (sampled out or not exported)")
    elif not spans:
        missing.append(f"no error span on calls to {root.constrained}")
    if not evidence.logs:
        missing.append("no log lines in this run")
    elif not logs:
        missing.append(f"no log line shows {mode.value}")

    distinguishing = None
    not_collected = []
    if mode is FailureMode.POOL_OVERFLOW:
        for counter in _OVERFLOW_COUNTERS:
            if _overflow_series(counters, counter) is None and not _collected(f"envoy_cluster_{counter}", context):
                not_collected.append(f"envoy_cluster_{counter}: not collected (proxyStatsMatcher does not include it), never 0")
    analysis.not_collected = not_collected

    causes = [j for j in judged if j.is_cause]
    unreadable = [j for j in judged if j.mechanism_match is None and j.in_time]
    def _who(view: ChangeView) -> str:
        if author_kind(view.author, safety) is AuthorKind.OURS:
            merged = f", merged by {view.merged_by}" if view.merged_by and view.merged_by != view.author else ""
            return f"; made by this platform ({view.author}{merged})"
        return ""

    ruled_out = [f"{j.change.label}: {j.reason}{_who(j.change)}" for j in judged
                 if not j.is_cause and j.mechanism_match is not None and j.change.writes]
    ruled_out += [f"{j.change.label}: {j.reason}" for j in judged if not j.change.writes]
    base = dict(produced_by=ProducedBy.RULES, failure_mode=mode, victim_service=root.caller or slo.service,
                constrained_service=root.constrained, sources_searched=sources, injection_flags=flags)

    if causes:
        top = causes[0]
        view = top.change
        fields = sorted(list(top.matching) or list(view.fields), key=lambda f: (
            _FIELD_ORDER.index(f.field.split(".")[-1]) if f.field.split(".")[-1] in _FIELD_ORDER else len(_FIELD_ORDER)))
        confirmed, herrings = [], []
        for f in fields:
            counter = FIELD_COUNTER.get(f.field.split(".")[-1])
            series = _overflow_series(counters, counter) if counter else None
            rose = series is not None and any(s.series_id == series.id for s in root.symptoms)
            if series is not None and not rose and mode is FailureMode.POOL_OVERFLOW:
                herrings.append(CauseField(f.field, f.previous_value, f.current_value, f.revision_id,
                                           f"its counter {counter} did not rise: a red herring in the same change"))
            else:
                note = f"{counter} rose at {_hhmm(root.onset)}" if rose else \
                    (f"{counter} not collected, judged by the other signals" if counter and series is None else "")
                confirmed.append(CauseField(f.field, f.previous_value, f.current_value, f.revision_id, note))
                if rose and distinguishing is None:
                    distinguishing = DistinguishingSignal(f"envoy_cluster_{counter}", series.id, root.why)
        confirmed = confirmed or fields
        mech = mechanism_for(mode)
        if distinguishing is None and mech:
            gauge = next((g for g in counters if g.type == "gauge" and any(h in g.name for h in mech.metric_hints)
                          and (g.values[-1] or 0) > 0), None)
            if gauge is not None:
                distinguishing = DistinguishingSignal(gauge.name, gauge.id, f"{root.why}; {gauge.name} is {gauge.values[-1]:g} now")
        if distinguishing is None:
            fallback = next((s for s in root.symptoms if not s.is_request), None) or root.symptoms[0]
            distinguishing = DistinguishingSignal(fallback.name, fallback.series_id, root.why)
        if distinguishing.evidence_id and distinguishing.evidence_id not in metric_ids:
            metric_ids.append(distinguishing.evidence_id)
        kind = author_kind(view.author, safety)
        emergency = is_emergency(view.message, view.is_emergency_flag, context.get("declared_emergency_pattern") or safety.emergency_pattern)
        primary = confirmed[0]
        cause = Cause(
            view.kind, view.name, primary.field, primary.previous_value, primary.current_value, view.id, view.author, kind,
            view.at, view.synced_at, round((timeline.now - view.effective_at).total_seconds() / 60, 1), view.message,
            emergency, confirmed + herrings,
        )
        complete = bool(metric_ids and logs and spans)
        wording = Wording.CAUSED_BY if complete and top.in_scope and top.precedes else Wording.CORRELATED_WITH
        unknowns = []
        if top.in_scope is None:
            unknowns.append(f"{view.target} cannot be tied to {root.constrained} by exact name; the timing and the failure "
                            f"type point at it")
        if len(causes) > 1:
            unknowns.append("more than one change fits: " + ", ".join(c.change.id for c in causes))
        candidates = [Candidate(j.change.id, bool(j.mechanism_match), j.score, j.reason) for j in judged if j.change.writes]
        attribution = Attribution(
            status=AttributionStatus.ATTRIBUTED, wording=wording, distinguishing_signal=distinguishing, cause=cause,
            intent=_intent(view, emergency, kind), candidates=candidates,
            ruled_out=ruled_out + [f"{c.change.label}: also fits, ranked lower ({c.reason})" for c in causes[1:]],
            evidence=EvidenceRefs(metric_ids, logs, spans, list(view.ids) + view.sync_ids), missing_evidence=missing,
            unknowns=unknowns, narrative=_narrative(root, view, confirmed, herrings, wording), **base,
        )
        analysis.discriminator = _discriminator(root, top, judged)
    elif mode is FailureMode.UPSTREAM_ERROR and (dep := _dependency(evidence, root.constrained)):
        what, message, log_ids = dep
        cause = Cause("Dependency", f"{root.constrained} {what}", "connection pool", None, None, None, None,
                      AuthorKind.UNKNOWN, None, None, None, message, False,
                      [CauseField("connection pool", None, None, None, message)])
        mesh = [f"{j.change.label}: mesh config exonerated, the 503s carry '-' at both reporters" for j in judged
                if j.change.mesh and j.change.writes]
        attribution = Attribution(
            status=AttributionStatus.ATTRIBUTED, wording=Wording.CORRELATED_WITH,
            distinguishing_signal=DistinguishingSignal(root.symptoms[0].name, root.symptoms[0].series_id, root.why),
            cause=cause, intent=None, candidates=[], ruled_out=mesh + [r for r in ruled_out if not any(r.startswith(f"{j.change.label}:") for j in judged if j.change.mesh and j.change.writes)],
            evidence=EvidenceRefs(metric_ids, sorted(set(logs + log_ids)), spans, []), missing_evidence=missing,
            unknowns=["no change in any source fits: the cause is outside the mesh and outside the change log"],
            narrative=(f"{root.constrained} answers 503 itself ({root.why}). No change in git, gitops, k8s audit or "
                       f"feature flags fits. Its own log names the dependency: \"{message}\". The mesh config is not the cause."),
            **base,
        )
    else:
        if unreadable:
            missing.extend(f"{j.change.label}: {j.reason}" for j in unreadable)
        mech = mechanism_for(mode)
        allowed = ", ".join(mech.explaining_fields) if mech and mech.explaining_fields else "an application change"
        missing.append(f"no readable change in any source sets {allowed} on {root.constrained} before {_hhmm(root.onset)}")
        attribution = Attribution(
            status=AttributionStatus.DECLINED, wording=Wording.CORRELATED_WITH,
            distinguishing_signal=DistinguishingSignal(root.symptoms[0].name, root.symptoms[0].series_id, root.why),
            cause=None, intent=None,
            candidates=[Candidate(j.change.id, bool(j.mechanism_match), j.score, j.reason) for j in judged if j.change.writes],
            ruled_out=ruled_out, evidence=EvidenceRefs(metric_ids, logs, spans, [j.change.id for j in unreadable]),
            missing_evidence=missing, unknowns=[f"the {mode.value} is real ({root.why}), but its cause cannot be named"],
            narrative=f"Insufficient evidence: {mode.value} on {root.constrained} since {_hhmm(root.onset)}, cause not named. "
                      f"Missing: {'; '.join(missing)}.",
            **base,
        )

    for lat in latency:
        if lat.fires and lat.onset and lat.onset < root.onset:
            analysis.notes.append(f"latency on {lat.route} fell below {lat.objective:.0%} at {_hhmm(lat.onset)}, "
                                  f"{(root.onset - lat.onset).total_seconds() / 60:.0f} min before the first failed "
                                  f"request: queueing showed first")
    analysis.attribution = attribution
    analysis.ruled_out = list(attribution.ruled_out)
    analysis.verification = verify_72h(attribution, phases, views, timeline, config.verify)
    analysis.severity = severity_72h(analysis)
    if len(phases) > 1:
        analysis.notes.append("; ".join(f"{p.failure_mode.value} {_hhmm(p.onset)}-{_hhmm(p.ended) if p.ended else 'now'}"
                                        for p in phases))
    return analysis


def severity_72h(analysis: Analysis72h) -> Severity | None:
    """The Part I policy (blast.assign_severity) on the worse of availability and latency."""
    if analysis.attribution is None and not analysis.phases and not analysis.latency_fires:
        return None  # nothing is wrong now: no incident, no severity
    burns = [b for b in (analysis.availability, analysis.latency_burn) if b is not None]
    if not burns:
        return assign_severity(None, None, analysis.attribution)

    def rank(b: BurnResult) -> tuple[bool, float]:
        return b.page, b.single_window.burn or 0.0

    worst = max(burns, key=rank)
    threshold = next((t.factor for t in worst.tiers if t.action == "page"), None)
    if worst.indicator == "latency" and not worst.page:
        # every request succeeds, but slowly: that is user-visible impact below the page threshold
        availability = analysis.availability.single_window.burn if analysis.availability else None
        reason = (f"latency objective breached on {', '.join(analysis.slow_routes) or 'the service'}: slow-request "
                  f"burn {worst.single_window.burn or 0:.1f}x, below the {threshold:g}x page threshold"
                  + (f"; availability burn {availability:.1f}x" if availability is not None else ""))
        return Severity(SeverityLevel.SEV2, reason, threshold)
    severity = assign_severity(worst, None, analysis.attribution)
    if worst.indicator == "latency":
        severity = dataclasses.replace(severity, reason=f"latency: {severity.reason}")
    return severity


def _latency_only(analysis: Analysis72h, judged: list[Judged], flags, sources) -> Attribution:
    slow = [s for s in analysis.latency if s.fires]
    ids = [i for s in slow for i in s.evidence_ids]
    worst = min(slow, key=lambda s: s.good_share_now or 0)
    routes = ", ".join(s.route or "(all)" for s in slow)
    why = (f"share under {worst.threshold_ms:.0f} ms fell from {worst.good_share_before:.1%} to {worst.good_share_now:.1%} "
           f"(objective {worst.objective:.0%}) on {routes}, with no rise in errors: a gray failure")
    return Attribution(
        status=AttributionStatus.DECLINED, wording=Wording.CORRELATED_WITH, produced_by=ProducedBy.RULES,
        failure_mode=FailureMode.UNKNOWN, victim_service=worst.service,
        distinguishing_signal=DistinguishingSignal("latency share under threshold", ids[0] if ids else None, why),
        candidates=[Candidate(j.change.id, False, j.score, j.reason) for j in judged if j.change.writes],
        evidence=EvidenceRefs(ids, [], [], []),
        missing_evidence=["no response flag to classify: every request succeeds, only slower",
                          "no per-pod latency series in this run to name the slow pods"],
        unknowns=["no change in any source took effect near the latency drop"],
        sources_searched=sources, injection_flags=flags,
        narrative=f"Latency objective breached, availability is not: {why}. Blast radius: {routes} only.",
    )


def _discriminator(root: Phase, top: Judged, judged: Sequence[Judged]) -> str:
    rivals = [j for j in judged if j is not top and j.change.writes and j.change.known
              and abs((j.change.effective_at - root.onset).total_seconds()) <= 3600]
    if not rivals:
        return root.why
    rival = rivals[0]
    gap = abs((top.change.effective_at - rival.change.effective_at).total_seconds()) / 60
    return (f"{top.change.label} ranks above {rival.change.label} ({gap:.0f} min apart). What tells them apart: "
            f"{root.why}. {rival.change.id}: {rival.reason}")


def _narrative(root: Phase, view: ChangeView, fields: list[CauseField], herrings: list[CauseField], wording: Wording) -> str:
    verb = "caused by" if wording is Wording.CAUSED_BY else "correlated with"
    changed = "; ".join(f"{f.field.split('.')[-1]} {f.previous_value} -> {f.current_value}" for f in fields)
    text = (f"{root.failure_mode.value} on calls from {root.caller} to {root.constrained} since {_hhmm(root.onset)}, {verb} "
            f"{view.label}: {changed}. {root.why}.")
    if herrings:
        text += " Not the cause: " + "; ".join(f"{f.field.split('.')[-1]} ({f.note})" for f in herrings) + "."
    return text


# --------------------------------------------------------------------------- one call for the pipeline


def timeline_of(window_start: datetime, window_end: datetime, counters: Sequence[CounterSeries]) -> Timeline:
    """The scrape grid from the run's own window: point i is window_start + i steps.

    The step is the window length divided by the number of points (72 h over 4320 points is 60 s).
    """
    points = max((len(c.values) for c in counters), default=0)
    if points <= 0:
        raise ValueError("no counter series: a 72-hour run needs at least one")
    seconds = (window_end - window_start).total_seconds()
    step = round(seconds / points)
    if step <= 0 or abs(step * points - seconds) > step:
        raise ValueError(f"the window ({seconds:g} s) does not fit {points} points of a whole number of seconds")
    return Timeline(window_start, step, points)


def edge_slo(config: SloConfig) -> ServiceSlo:
    """The objective users feel: the service marked edge_path, else the only one. Never chosen by name."""
    edges = [svc for svc in config.services.values() if svc.edge_path]
    if len(edges) == 1:
        return edges[0]
    if len(config.services) == 1:
        return next(iter(config.services.values()))
    raise ValueError("mark exactly one service edge_path: true in slo.yaml")


def analyse_run_72h(
    run: Run,
    evidence: EvidenceBundle,
    config: SloConfig,
    *,
    directory: Mapping[str, ServiceInfo] | None = None,
) -> Analysis72h:
    """Everything `analyse_72h` does, from what the Part II loader returns.

    `run.context` is the fixture's own context (alert rules, mesh, the verification setting).
    The result has no severity when nothing is wrong now (J): open no incident then, and show
    `latent_risks` instead. When the attribution is declined (P), open the incident in NEEDS_REVIEW
    with `attribution.missing_evidence`.
    """
    timeline = timeline_of(run.window_start, run.window_end, evidence.counters)
    return analyse_72h(evidence, timeline, edge_slo(config), config, context=run.context, directory=directory)
