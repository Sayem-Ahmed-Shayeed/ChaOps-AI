"""R2 and R10: name the cause with evidence, or decline (PLAN.md sections 6.4 and 6.5). Owner: Araf.

The rules here are the fallback when the AI is down, the cross-check for every AI proposal,
and what the scorecard runs. Nothing here looks at a record ID, a file name or a scenario letter.

How a change becomes the cause ("attribute by mechanism, not by recency"):
1. Its field must be able to produce the observed failure type (mechanisms.py).
2. The direction must fit: lowering a pool limit can cause an overflow, raising it cannot.
3. It must be in effect before the decision time.
4. It must touch the call path: an object named after another service is out of scope. Services
   are matched by exact name only.
Recency only breaks ties between changes that already pass 1 to 4.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime
from typing import Any

from .config import SafetyConfig
from .mechanisms import FailureModeResult, classify_failure, field_can_explain, mechanism_for
from .models import (
    Attribution,
    AttributionStatus,
    AuthorKind,
    Candidate,
    Cause,
    CauseField,
    ChangeSource,
    ConfigRevision,
    DistinguishingSignal,
    EvidenceBundle,
    EvidenceRefs,
    FailureMode,
    Intent,
    IntentReading,
    ProducedBy,
    Reading,
    ServiceInfo,
    Violation,
    Wording,
)

# Which way a value must move to produce each failure type. None: either way, or not numeric.
_DIRECTION: dict[FailureMode, str] = {
    FailureMode.POOL_OVERFLOW: "decrease",
    FailureMode.RATE_LIMITED: "decrease",
    FailureMode.TIMEOUT: "decrease",
    FailureMode.RETRY_EXHAUSTED: "increase",
}
# Failure types where the callee's own setting is the limit.
_CONSTRAINING = frozenset(
    {FailureMode.POOL_OVERFLOW, FailureMode.NO_HEALTHY_UPSTREAM, FailureMode.RETRY_EXHAUSTED, FailureMode.TIMEOUT,
     FailureMode.CANARY_FAILURE}
)
_FIELD_NOTES = {
    "maxConnections": "fewer connections, requests queue",
    "http1MaxPendingRequests": "short queue, so overflow fails fast with 503 UO",
    "http2MaxRequests": "fewer concurrent streams on HTTP/2",
    "retries.attempts": "each failed request is tried again, adding load",
    "tokens_per_fill": "fewer tokens per fill, more requests shed with 429",
}
_REASON_MARKERS = (" for ", " because ", " due to ", ";", " saturated", " protect")
_MISTAKE_MARKERS = ("bug", "typo", "mistake", "oops", "wrong", "accident")
_UNKNOWN_AUTHOR = re.compile(r"(^unknown\b|@laptop\.local|^$|unsigned)", re.IGNORECASE)


@dataclass
class ChangeGroup:
    """One change event: every revision of one commit on one object, or one action from the run context."""

    ref: str  # commit sha, or the context entry it came from
    object_kind: str
    object_name: str
    revisions: list[ConfigRevision]
    author: str
    committed_at: datetime
    synced_at: datetime | None
    merged_at: datetime | None
    message: str
    is_emergency: bool
    ours: bool = False
    revision_ids: list[str] = dfield(default_factory=list)

    @property
    def effective_at(self) -> datetime:
        return self.synced_at or self.merged_at or self.committed_at

    @property
    def target(self) -> str:
        return f"{self.object_kind}/{self.object_name}"


# --------------------------------------------------------------------------- helpers


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _direction_fits(mode: FailureMode, revision: ConfigRevision) -> bool | None:
    wanted = _DIRECTION.get(mode)
    old, new = _number(revision.previous_value), _number(revision.current_value)
    if wanted is None or old is None or new is None:
        return None
    return new < old if wanted == "decrease" else new > old


def author_kind(author: str | None, safety: SafetyConfig, human_principals: Sequence[str] | None = None) -> AuthorKind:
    """Human, bot, service account, ours or unknown (PLAN.md section 6.6)."""
    who = (author or "").strip()
    lowered = who.lower()
    if any(identity.lower() in lowered for identity in safety.our_identities if identity):
        return AuthorKind.OURS
    if "system:serviceaccount:" in lowered:
        return AuthorKind.SERVICE_ACCOUNT
    if any(pattern.lower() in lowered for pattern in safety.bot_authors if pattern):
        return AuthorKind.BOT
    if _UNKNOWN_AUTHOR.search(who):
        return AuthorKind.UNKNOWN
    if human_principals is not None:
        return AuthorKind.HUMAN if who in human_principals else AuthorKind.UNKNOWN
    return AuthorKind.HUMAN if "@" in who else AuthorKind.UNKNOWN


def is_emergency(message: str | None, flagged: bool, pattern: str) -> bool:
    """Either signal is enough: the flag, or the pattern on the subject line or any line of the body."""
    if flagged:
        return True
    text = message or ""
    regex = re.compile(pattern, re.IGNORECASE)
    return any(regex.search(line.strip()) for line in text.splitlines() or [text])


def group_changes(evidence: EvidenceBundle, context: Mapping[str, Any] | None = None) -> list[ChangeGroup]:
    """Revisions grouped by commit and object, plus any action recorded in the run context."""
    groups: dict[tuple[str, str, str], ChangeGroup] = {}
    for rev in evidence.revisions:
        key = (rev.commit_sha or rev.id, rev.object_kind, rev.object_name)
        group = groups.get(key)
        if group is None:
            group = groups[key] = ChangeGroup(
                ref=rev.commit_sha or rev.id,
                object_kind=rev.object_kind,
                object_name=rev.object_name,
                revisions=[],
                author=rev.author,
                committed_at=rev.committed_at,
                synced_at=rev.synced_at,
                merged_at=rev.merged_at,
                message=rev.message,
                is_emergency=rev.is_emergency,
            )
        group.revisions.append(rev)
        group.revision_ids.append(rev.id)
        group.is_emergency = group.is_emergency or rev.is_emergency
    out = list(groups.values())
    attempt = (context or {}).get("remediation_attempt")
    if isinstance(attempt, Mapping):
        synthetic = _remediation_group(attempt, out)
        if synthetic is not None:
            out.append(synthetic)
    return out


def _remediation_group(attempt: Mapping[str, Any], groups: list[ChangeGroup]) -> ChangeGroup | None:
    """A remediation we already applied is a change too: what it set, on which field, when."""
    target = str(attempt.get("target", ""))
    if "/" not in target or not attempt.get("at"):
        return None
    kind, name = target.split("/", 1)
    try:
        at = datetime.fromisoformat(str(attempt["at"]))
    except ValueError:
        return None
    if at.tzinfo is None:
        return None
    on_target = sorted((g for g in groups if g.target == target), key=lambda g: g.effective_at)
    if not on_target:
        return None
    last = on_target[-1].revisions[0]
    applied = attempt.get("applied_value")
    revision = ConfigRevision(
        id=f"ACTION@{at.isoformat()}",
        repository=last.repository,
        path=last.path,
        object_kind=kind,
        object_name=name,
        field=last.field,
        previous_value=last.current_value,
        current_value=None if applied is None else str(applied),
        commit_sha="",
        author="cha-bagan-ops",
        committed_at=at,
        message=f"{attempt.get('action', 'action')} by the platform: {attempt.get('note', '')}".strip(),
        is_emergency=False,
    )
    return ChangeGroup(
        ref=f"{attempt.get('action', 'action')}@{at.isoformat()}",
        object_kind=kind,
        object_name=name,
        revisions=[revision],
        author="cha-bagan-ops",
        committed_at=at,
        synced_at=at,
        merged_at=None,
        message=revision.message,
        is_emergency=False,
        ours=True,
    )


@dataclass
class _Judged:
    group: ChangeGroup
    mechanism_match: bool
    direction_ok: bool | None
    in_scope: bool | None
    in_time: bool
    score: float
    reason: str
    matching: list[ConfigRevision]


def _mentions_value(group: ChangeGroup, evidence: EvidenceBundle, service: str | None) -> list[str]:
    """Log lines from the failing callee that name a changed field with its new value ("maxConnections=0")."""
    hits = []
    for rev in group.revisions:
        leaf = rev.field.split(".")[-1]
        if not leaf or rev.current_value is None:
            continue
        needle = f"{leaf}={rev.current_value}".lower()
        for log in evidence.logs:
            if needle in log.message.lower().replace(" ", "") and (service is None or log.service == service):
                hits.append(log.id)
    return hits


def _judge(
    group: ChangeGroup,
    failure: FailureModeResult,
    evidence: EvidenceBundle,
    directory: Mapping[str, ServiceInfo],
    now: datetime,
) -> _Judged:
    mode = failure.failure_mode
    if mode is FailureMode.CANARY_FAILURE:
        matching = [r for r in group.revisions if "canary" in f"{r.field} {r.object_name}".lower()]
    else:
        matching = [r for r in group.revisions if field_can_explain(mode, r.field)]
        if mode is FailureMode.NO_HEALTHY_UPSTREAM and _mentions_value(group, evidence, failure.upstream_service):
            matching = matching or list(group.revisions)
    mechanism_match = bool(matching)

    directions = [_direction_fits(mode, r) for r in matching]
    direction_ok = None if all(d is None for d in directions) else any(d for d in directions if d is not None)

    name = group.object_name
    related = {s for s in (failure.upstream_service, failure.victim_service) if s}
    if name in related:
        in_scope: bool | None = True
    elif name in directory:
        in_scope = False  # names another service exactly: not this call path
    else:
        in_scope = None  # not a service name (an EnvoyFilter, a canary rule): scope unknown, not a penalty

    in_time = group.effective_at <= now
    age_min = (now - group.committed_at).total_seconds() / 60

    reasons = []
    if not mechanism_match:
        mech = mechanism_for(mode)
        allowed = ", ".join(mech.explaining_fields) if mech and mech.explaining_fields else "no config field"
        reasons.append(f"{', '.join(sorted({r.field for r in group.revisions}))} cannot produce {mode.value} ({allowed} can)")
    elif direction_ok is False:
        rev = matching[0]
        verb = "raised" if _DIRECTION.get(mode) == "decrease" else "lowered"
        reasons.append(f"it {verb} {rev.field.split('.')[-1]} {rev.previous_value} to {rev.current_value}, "
                       f"which cannot cause {mode.value}")
    else:
        flags = "/".join(failure.flags_seen) or "the observed signals"
        reasons.append(f"{', '.join(r.field.split('.')[-1] for r in matching)} explains {mode.value} ({flags})")
    if in_scope is False:
        reasons.append(f"{group.target} belongs to another service, not on this call path")
    if not in_time:
        reasons.append("dated after the decision time: suspicious, hold for review")

    score = 0.0
    if mechanism_match:
        score += 0.6
        score += 0.2 if direction_ok is not False else -0.5
        score += {True: 0.1, None: 0.05, False: -0.4}[in_scope]
        score += 0.05 if in_time else -0.4
        score += 0.05 * max(0.0, 1 - max(age_min, 0) / (7 * 24 * 60))  # recency only breaks ties
    else:
        score += 0.05 * max(0.0, 1 - max(age_min, 0) / (7 * 24 * 60))
    score = round(min(max(score, 0.0), 1.0), 2)
    return _Judged(group, mechanism_match, direction_ok, in_scope, in_time, score, "; ".join(reasons), matching)


def _is_cause(j: _Judged) -> bool:
    return j.mechanism_match and j.direction_ok is not False and j.in_scope is not False and j.in_time


# --------------------------------------------------------------------------- public


def rank_candidates(
    evidence: EvidenceBundle,
    directory: dict[str, ServiceInfo],
    now: datetime,
    reading: Reading,
    *,
    context: Mapping[str, Any] | None = None,
    failure: FailureModeResult | None = None,
) -> list[Candidate]:
    """Every change in scope, ranked. A change whose field cannot explain the failure type ranks last."""
    failure = failure or classify_failure(evidence, reading)
    judged = [_judge(g, failure, evidence, directory, now) for g in group_changes(evidence, context)]
    judged.sort(key=lambda j: (_is_cause(j), j.score), reverse=True)
    return [Candidate(j.group.ref, j.mechanism_match, j.score, j.reason) for j in judged]


def _primary(mode: FailureMode, revisions: list[ConfigRevision]) -> ConfigRevision:
    """The field named first by the mechanism table (the pool limit before the queue length)."""
    mech = mechanism_for(mode)
    order = mech.explaining_fields if mech else ()
    for suffix in order:
        for rev in revisions:
            if suffix in rev.field:
                return rev
    return revisions[0]


def _field_note(field: str) -> str:
    return next((note for key, note in _FIELD_NOTES.items() if key in field), "")


def _intent(group: ChangeGroup, emergency: bool, kind: AuthorKind, age: float | None, evidence: EvidenceBundle,
            safety: SafetyConfig, pattern: str) -> Intent:
    message = group.message or ""
    lowered = f" {message.lower()} "
    reasons: list[str] = []
    if group.ours:
        return Intent(IntentReading.UNCLEAR, ["this change was made by the platform itself"])
    if emergency:
        reasons.append(f"the change is marked as an emergency (pattern {pattern} or is_emergency)")
        for span in evidence.spans:
            used, cap = span.attributes.get("db.pool.in_use"), span.attributes.get("db.pool.max")
            if isinstance(used, (int, float)) and isinstance(cap, (int, float)) and cap and used / cap >= 0.9:
                reasons.append(f"{span.service} database pool at {used:g}/{cap:g} ({span.id}): the emergency was real")
        return Intent(IntentReading.DELIBERATE_MITIGATION, reasons)
    if any(marker in lowered for marker in _MISTAKE_MARKERS):
        return Intent(IntentReading.LIKELY_MISTAKE, [f"the message says: {message!r}"])
    if "hotfix" in lowered:
        reasons.append(f"the message says hotfix, which is not the declared {pattern} pattern")
    if kind is AuthorKind.HUMAN and age is not None:
        reasons.append(f"a human made the change {age:.0f} minutes ago")
    if any(marker in lowered for marker in _REASON_MARKERS) and "hotfix" not in lowered:
        return Intent(IntentReading.DELIBERATE_MITIGATION, [f"the message gives a reason: {message!r}", *reasons])
    return Intent(IntentReading.UNCLEAR, reasons or ["the message gives no reason"])


def _symptom_metrics(evidence: EvidenceBundle) -> list[str]:
    return [m.id for m in evidence.metrics if m.name == "http_requests_errors_total" and m.value > 0][:1]


def _object_logs(evidence: EvidenceBundle, target: str) -> list[str]:
    return [log.id for log in evidence.logs if target.lower() in log.message.lower()]


def attribute(
    evidence: EvidenceBundle,
    directory: dict[str, ServiceInfo],
    now: datetime,
    reading: Reading,
    safety: SafetyConfig,
    *,
    context: Mapping[str, Any] | None = None,
    failure: FailureModeResult | None = None,
) -> Attribution:
    """The rules-only attribution: name the object, field, values and change event, or decline."""
    context = context or {}
    failure = failure or classify_failure(evidence, reading)
    mode = failure.failure_mode
    pattern = str(context.get("declared_emergency_pattern") or safety.emergency_pattern)
    principals = context.get("human_principals")
    principals = list(principals) if isinstance(principals, list) else None

    groups = group_changes(evidence, context)
    judged = [_judge(g, failure, evidence, directory, now) for g in groups]
    judged.sort(key=lambda j: (_is_cause(j), j.score), reverse=True)
    candidates = [Candidate(j.group.ref, j.mechanism_match, j.score, j.reason) for j in judged]
    sources = [ChangeSource.GIT] if evidence.revisions else []
    for change in evidence.changes:
        if change.source not in sources:
            sources.append(change.source)

    victim = failure.victim_service or _edge_service(directory)
    constrained = failure.upstream_service if mode in _CONSTRAINING else None
    signal = None
    if failure.distinguishing_metric:
        why = failure.why
        if mode is FailureMode.POOL_OVERFLOW:
            label = "corrected" if reading is Reading.CORRECTED else "original"
            lead = f"; {failure.leading_indicator} ({failure.leading_evidence_id}) is the early signal" \
                if failure.leading_indicator else ""
            primary = "upstream_rq_pending_overflow" if reading is Reading.CORRECTED else "upstream_cx_overflow"
            if primary in failure.distinguishing_metric:
                why = (f"on the {label} reading it counts the 503s (flag UO at reporter={failure.reporter or 'source'})"
                       f"{lead}. {constrained or 'the callee'} itself is healthy")
            else:
                why = (f"{primary} is not collected in this run, so the other overflow counter stands in "
                       f"(on the {label} reading it is the leading indicator). {constrained or 'the callee'} itself is healthy")
        signal = DistinguishingSignal(failure.distinguishing_metric, failure.distinguishing_evidence_id, why)

    ruled_out = [f"{j.group.ref} on {j.group.target}: {j.reason}" for j in judged if not _is_cause(j)]
    ruled_out += _health_ruled_out(evidence, constrained, mode)
    off_path = sorted(s.id for s in directory.values() if not s.edge_path)
    if off_path:
        ruled_out.append(f"{', '.join(off_path)}: not on the edge request path")

    missing = list(failure.not_collected)
    unknowns: list[str] = []
    if reading is Reading.PART1:
        unknowns.append("Part I rows carry no request id, so retry attempts cannot be linked to their user request")

    base = dict(
        failure_mode=mode,
        victim_service=victim,
        constrained_service=constrained,
        distinguishing_signal=signal,
        candidates=candidates,
        sources_searched=sources,
    )

    if mode is FailureMode.UNKNOWN:
        return Attribution(
            status=AttributionStatus.DECLINED, wording=Wording.CORRELATED_WITH, produced_by=ProducedBy.RULES,
            ruled_out=ruled_out, missing_evidence=missing + [failure.why], unknowns=unknowns,
            narrative=f"The failure type is unknown: {failure.why}. Declined, asking for review.", **base,
        )

    chosen = next((j for j in judged if _is_cause(j)), None)
    if chosen is None and mode is FailureMode.POD_CRASH and failure.pods:
        return _pod_attribution(failure, evidence, ruled_out, missing, unknowns, base)
    if chosen is None:
        return Attribution(
            status=AttributionStatus.DECLINED, wording=Wording.CORRELATED_WITH, produced_by=ProducedBy.RULES,
            ruled_out=ruled_out,
            missing_evidence=missing + [f"no change in the searched sources can produce {mode.value}"],
            unknowns=unknowns + [_outside_mesh(mode)],
            narrative=f"{victim} shows {mode.value}, but no change found can explain it. Declined: "
                      "the cause may be outside the searched sources.",
            **base,
        )

    group = chosen.group
    primary = _primary(mode, chosen.matching)
    kind = AuthorKind.OURS if group.ours else author_kind(group.author, safety, principals)
    emergency = is_emergency(group.message, group.is_emergency, pattern)
    age = round((now - group.committed_at).total_seconds() / 60, 1)
    fields = [
        CauseField(r.field, r.previous_value, r.current_value, None if group.ours else r.id, _field_note(r.field))
        for r in sorted(group.revisions, key=lambda r: r is not primary)
    ]
    cause = Cause(
        object_kind=group.object_kind,
        object_name=group.object_name,
        field=primary.field,
        previous_value=primary.previous_value,
        current_value=primary.current_value,
        change_event=group.ref,
        author=group.author,
        author_kind=kind,
        changed_at=group.committed_at,
        synced_at=group.synced_at,
        age_minutes=age,
        message=group.message,
        is_emergency=emergency,
        fields=fields,
    )

    refs = EvidenceRefs(
        metrics=list(failure.metric_ids) or _symptom_metrics(evidence),
        logs=list(failure.log_ids) or _object_logs(evidence, group.target),
        spans=list(failure.span_ids),
        revisions=list(group.revision_ids),
    )
    if mode is FailureMode.NO_HEALTHY_UPSTREAM:
        refs.logs += [i for i in _mentions_value(group, evidence, failure.upstream_service) if i not in refs.logs]
    for kind_name, ids in (("metric", refs.metrics), ("log line", refs.logs), ("trace span", refs.spans)):
        if not ids:
            missing.append(f"no {kind_name} from this run supports the cause")
    complete = bool(refs.metrics and refs.logs and refs.spans)

    intent = _intent(group, emergency, kind, age, evidence, safety, pattern)
    if intent.reading is IntentReading.UNCLEAR and not group.ours:
        unknowns.append("why the change was made")

    narrative = _narrative(mode, victim, constrained, group, primary, complete)
    return Attribution(
        status=AttributionStatus.ATTRIBUTED,
        wording=Wording.CAUSED_BY if complete else Wording.CORRELATED_WITH,
        produced_by=ProducedBy.RULES,
        cause=cause,
        intent=intent,
        ruled_out=ruled_out,
        evidence=refs,
        missing_evidence=missing,
        unknowns=unknowns,
        narrative=narrative,
        **base,
    )


def _edge_service(directory: Mapping[str, ServiceInfo]) -> str | None:
    on_path = [s.id for s in directory.values() if s.edge_path and s.id != "gateway-edge"]
    return on_path[0] if on_path else None


def _health_ruled_out(evidence: EvidenceBundle, constrained: str | None, mode: FailureMode) -> list[str]:
    if not constrained or mode is FailureMode.NO_HEALTHY_UPSTREAM:
        return []
    out = []
    ready = [m for m in evidence.metrics if m.name.endswith("replicas_ready") and m.labels.get("deployment") == constrained]
    served = [s for s in evidence.spans if s.service == constrained and s.span_kind.upper() == "SERVER"
              and s.status_code.upper() == "OK"]
    parts = []
    if ready and ready[0].value > 0:
        parts.append(f"{ready[0].value:g} replicas ready ({ready[0].id})")
    if served:
        parts.append(f"{constrained} serves 200s ({served[0].id})")
    if parts:
        out.append(f"{constrained} pod failure: " + ", ".join(parts))
    return out


def _outside_mesh(mode: FailureMode) -> str:
    if mode is FailureMode.UPSTREAM_ERROR:
        return "a real 503 from the application: check app deploys, feature flags, configmaps and the database"
    return "whether a change outside the searched sources caused this"


def _pod_attribution(failure, evidence, ruled_out, missing, unknowns, base) -> Attribution:
    pod = failure.pods[0]
    restarts = next((m for m in evidence.metrics if "restarts" in m.name and m.labels.get("pod") == pod), None)
    cause = Cause(
        object_kind="Pod",
        object_name=pod,
        field="status.containerStatuses.ready",
        previous_value="true",
        current_value="false" + (f" ({restarts.value:g} restarts, CrashLoopBackOff)" if restarts else ""),
        change_event=None,
        author=None,
        author_kind=AuthorKind.UNKNOWN,
        changed_at=None,
        synced_at=None,
        age_minutes=None,
        message=None,
        is_emergency=False,
    )
    refs = EvidenceRefs(metrics=list(failure.metric_ids), logs=list(failure.log_ids), spans=list(failure.span_ids))
    complete = bool(refs.metrics and refs.logs and refs.spans)
    service = base.get("victim_service")
    return Attribution(
        status=AttributionStatus.ATTRIBUTED,
        wording=Wording.CAUSED_BY if complete else Wording.CORRELATED_WITH,
        produced_by=ProducedBy.RULES,
        cause=cause,
        intent=Intent(IntentReading.UNCLEAR, ["a workload fault, not a config change"]),
        ruled_out=ruled_out + [f"{service} as a whole: only pod {pod} fails, the other replicas serve"],
        evidence=refs,
        missing_evidence=missing,
        unknowns=unknowns + ["why the container keeps crashing"],
        narrative=f"One pod, {pod}, is crash-looping. The service is not the cause: the other replicas serve.",
        **base,
    )


def _narrative(mode, victim, constrained, group: ChangeGroup, primary: ConfigRevision, complete: bool) -> str:
    verb = "because" if complete else "and this correlates with the fact that"
    who = "the platform's own earlier action" if group.ours else f"change {group.ref}"
    if mode is FailureMode.POOL_OVERFLOW:
        text = (f"{victim} is the victim. Its sidecar refuses calls to {constrained} {verb} {who} cut the pool limits "
                f"on {group.target}. {constrained} is healthy.")
    elif mode is FailureMode.CANARY_FAILURE:
        text = f"Errors are confined to the canary. {who} on {group.target} rolled out a failing version. Stable traffic is fine."
    else:
        text = (f"{victim} shows {mode.value} {verb} {who} set {primary.field} on {group.target} "
                f"from {primary.previous_value} to {primary.current_value}.")
    if not complete:
        text += " The evidence is incomplete, so this needs review."
    return text


def validate_attribution(proposal: Attribution, evidence: EvidenceBundle) -> list[Violation]:
    """Cross-check an AI proposal against the data. An empty list means it is acceptable."""
    violations: list[Violation] = []
    known = evidence.ids()
    for evidence_id in proposal.evidence.all_ids():
        if evidence_id not in known:
            violations.append(Violation("unknown_evidence", f"{evidence_id} does not exist in run {evidence.run_id}"))
    if proposal.status is AttributionStatus.ATTRIBUTED:
        if proposal.cause is None:
            violations.append(Violation("missing_cause", "an attributed proposal must name a cause"))
            return violations
        cause = proposal.cause
        refs = {r.commit_sha for r in evidence.revisions} | {r.id for r in evidence.revisions} | {c.id for c in evidence.changes}
        if cause.change_event is not None and cause.change_event not in refs and "@" not in cause.change_event:
            violations.append(Violation("unknown_change", f"change {cause.change_event} does not exist in this run"))
        mode = proposal.failure_mode
        if mode is FailureMode.UNKNOWN:
            violations.append(Violation("unknown_failure_mode", "a cause cannot be named for an unknown failure type"))
        elif cause.change_event is not None and mode is not FailureMode.CANARY_FAILURE:
            explaining = mechanism_for(mode)
            needle = f"{cause.field.split('.')[-1]}={cause.current_value}".lower()
            really_down = mode is FailureMode.NO_HEALTHY_UPSTREAM and any(
                needle in log.message.lower().replace(" ", "") for log in evidence.logs
            )
            if explaining and explaining.explaining_fields and not really_down and not field_can_explain(mode, cause.field):
                violations.append(Violation(
                    "mechanism_mismatch",
                    f"{cause.field} cannot produce {mode.value}. Fields that can: {', '.join(explaining.explaining_fields)}",
                ))
        if proposal.wording is Wording.CAUSED_BY and not (
            proposal.evidence.metrics and proposal.evidence.logs and proposal.evidence.spans
        ):
            violations.append(Violation("insufficient_evidence",
                                        "caused_by needs one metric, one log line and one span from this run"))
    return violations
