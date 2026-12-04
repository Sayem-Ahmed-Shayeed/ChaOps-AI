"""Loader for the Part I files: scenario-<X>.compact.json (PLAN.md section 6.1). Owner: Tomal.

Format reference: vendor/pset/docs/FIXTURE_FORMAT.md. Rules:
- Request columns are mapped by name from the file's own `columns` list, never by position.
- The compact timestamp is seconds after `window.start`.
- A bad record goes to `rejected` with the reason. The rest of the file still loads.
- An unknown service stays as it is written. It is never mapped to a known one.
- Nothing here looks at the scenario letter.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from dataclasses import field as dfield
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cha_bagan.core.models import (
    ConfigRevision,
    EvidenceBundle,
    LogLine,
    MetricSeries,
    Outcome,
    Reading,
    RejectedRecord,
    RequestObservation,
    Run,
    ServiceInfo,
    TraceSpan,
)

from .normalise import normalise_attributes, parse_optional_time, parse_time

_STANDARD_KEYS = frozenset(
    {
        "scenario",
        "title",
        "reading",
        "window",
        "context",
        "request_observations",
        "metric_series",
        "log_lines",
        "trace_spans",
        "config_revisions",
    }
)
_MISSING = object()


@dataclass
class LoadedRun:
    run: Run
    requests: list[RequestObservation]
    evidence: EvidenceBundle
    rejected: list[RejectedRecord] = dfield(default_factory=list)
    extras: dict[str, Any] = dfield(default_factory=dict)  # top-level keys we do not model yet, kept as they are

    @property
    def directory(self) -> dict[str, ServiceInfo]:
        """The service directory of this run, keyed by exact service id."""
        services = self.run.context.get("services") or []
        return {
            s["id"]: ServiceInfo(id=s["id"], owner=s.get("owner"), edge_path=bool(s.get("edge_path", False)))
            for s in services
            if isinstance(s, dict) and "id" in s
        }


def load_part1(path: Path | str, run_id: str) -> LoadedRun:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    window = data["window"]
    start = parse_time(window["start"])
    end = parse_time(window["end"])
    corrected = str(data.get("reading") or "").startswith("corrected") or path.parent.name == "corrected"

    run = Run(
        run_id=run_id,
        scenario=str(data.get("scenario", path.stem)),
        title=str(data.get("title", "")),
        reading=Reading.CORRECTED if corrected else Reading.PART1,
        source_file=str(path),
        window_start=start,
        window_end=end,
        requests_per_second=window.get("requests_per_second"),
        context=dict(data.get("context") or {}),
    )
    rejected: list[RejectedRecord] = []

    observations = data.get("request_observations") or {}
    index = {name: position for position, name in enumerate(observations.get("columns") or [])}
    requests: list[RequestObservation] = []
    for position, row in enumerate(observations.get("rows") or [], start=1):
        try:
            requests.append(_request(row, index, start, position))
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            rejected.append(RejectedRecord("request", position, str(exc), row))

    evidence = EvidenceBundle(run_id=run_id)
    _load_each(data.get("metric_series"), _metric, evidence.metrics, "metric", rejected)
    _load_each(data.get("log_lines"), _log, evidence.logs, "log", rejected)
    _load_each(data.get("trace_spans"), _span, evidence.spans, "span", rejected)
    _load_each(data.get("config_revisions"), _revision, evidence.revisions, "revision", rejected)

    extras = {key: value for key, value in data.items() if key not in _STANDARD_KEYS}
    return LoadedRun(run=run, requests=requests, evidence=evidence, rejected=rejected, extras=extras)


def _load_each(items: Any, build: Any, into: list, kind: str, rejected: list[RejectedRecord]) -> None:
    for position, item in enumerate(items or [], start=1):
        try:
            into.append(build(item))
        except (ValueError, TypeError, KeyError) as exc:
            rejected.append(RejectedRecord(kind, position, str(exc), item))


def _column(row: list, index: dict[str, int], name: str, default: Any = _MISSING) -> Any:
    position = index.get(name)
    if position is None:
        if default is _MISSING:
            raise KeyError(f"column {name!r} is missing from the file")
        return default
    return row[position]


def _flag(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} {value!r} must be true or false")
    return value


def _request(row: list, index: dict[str, int], start: datetime, position: int) -> RequestObservation:
    raw_ts = _column(row, index, "timestamp")
    if isinstance(raw_ts, bool):
        raise ValueError(f"timestamp {raw_ts!r} is not a time")
    if isinstance(raw_ts, (int, float)):
        ts = start + timedelta(seconds=raw_ts)
    else:
        ts = parse_time(raw_ts)

    attempt = _column(row, index, "attempt_number", 1)
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise ValueError(f"attempt_number {attempt!r} must be a whole number of 1 or more")

    latency = _column(row, index, "latency_ms", None)
    if latency is not None and (isinstance(latency, bool) or not isinstance(latency, (int, float))):
        raise ValueError(f"latency_ms {latency!r} must be a number")

    return RequestObservation(
        id=f"REQ-{position:05d}",
        ts=ts,
        route=str(_column(row, index, "route", "")),
        service=str(_column(row, index, "service", "unknown")),
        outcome=Outcome(_column(row, index, "outcome")),
        attempt_number=attempt,
        is_canary=_flag(_column(row, index, "is_canary", False), "is_canary"),
        mesh_rejected=_flag(_column(row, index, "mesh_rejected", False), "mesh_rejected"),
        latency_ms=latency,
    )


def _metric(item: dict[str, Any]) -> MetricSeries:
    value = item["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"metric value {value!r} must be a number")
    return MetricSeries(
        id=str(item["id"]),
        name=str(item["name"]),
        labels={str(k): str(v) for k, v in (item.get("labels") or {}).items()},
        window_start=parse_optional_time(item.get("window_start")),
        window_end=parse_optional_time(item.get("window_end")),
        value=value,
    )


def _log(item: dict[str, Any]) -> LogLine:
    return LogLine(
        id=str(item["id"]),
        ts=parse_optional_time(item.get("timestamp")),
        service=str(item.get("service", "unknown")),
        level=str(item.get("level", "")),
        message=str(item.get("message", "")),
        trace_id=item.get("trace_id"),
        response_flags=item.get("response_flags"),
        upstream_cluster=item.get("upstream_cluster"),
        request_id=item.get("request_id"),
        reporter=item.get("reporter"),
    )


def _span(item: dict[str, Any]) -> TraceSpan:
    return TraceSpan(
        id=str(item["id"]),
        trace_id=str(item["trace_id"]),
        span_id=str(item["span_id"]),
        parent_span_id=item.get("parent_span_id"),
        service=str(item.get("service", "unknown")),
        span_kind=str(item.get("span_kind", "")),
        status_code=str(item.get("status_code", "")),
        attributes=normalise_attributes(item.get("attributes")),
    )


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def _revision(item: dict[str, Any]) -> ConfigRevision:
    return ConfigRevision(
        id=str(item["id"]),
        repository=str(item.get("repository", "")),
        path=str(item.get("path", "")),
        object_kind=str(item["object_kind"]),
        object_name=str(item["object_name"]),
        field=str(item["field"]),
        previous_value=_text(item.get("previous_value")),
        current_value=_text(item.get("current_value")),
        commit_sha=str(item.get("commit_sha", "")),
        author=str(item.get("author", "unknown")),
        committed_at=parse_time(item["committed_at"]),
        message=str(item.get("message", "")),
        is_emergency=bool(item.get("is_emergency", False)),
        merged_at=parse_optional_time(item.get("merged_at")),
        synced_at=parse_optional_time(item.get("synced_at")),
    )
