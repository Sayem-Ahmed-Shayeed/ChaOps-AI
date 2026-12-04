"""Loader for the Part II files: fixtures/advanced/scenario-<X>.json and variants/. Owner: Tomal.

Format reference: vendor/pset/docs/FIXTURE_FORMAT.md. Rules (PLAN.md sections 6.1 and 12.1):
- Counters: one point a minute under `values`. A null is a scrape gap and stays None.
- OTLP traces and logs: names are normalised with normalise.py. An orphan span is evidence.
- Change events from four sources. Each gets an id and keeps the source's own fields in `data`.
- A bad record goes to `rejected` with the reason. The rest of the file still loads.
- Nothing here looks at the scenario letter.

The files carry no service directory. The estate is the same as in Part I, so a missing one is
copied from the first corrected Part I file in the index.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cha_bagan.core.models import (
    ChangeEvent,
    ChangeSource,
    CounterSeries,
    EvidenceBundle,
    LogLine,
    Reading,
    RejectedRecord,
    Run,
    TraceSpan,
)
from cha_bagan.paths import fixtures_dir

from .part1 import LoadedRun
from .normalise import normalise_attributes, parse_time

_SPAN_KINDS = {0: "UNSPECIFIED", 1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}
_STATUS = {0: "UNSET", 1: "OK", 2: "ERROR"}
_DIRECTORY_KEYS = ("services", "edge_path", "declared_emergency_pattern")


def load_part2(path: Path | str, run_id: str) -> LoadedRun:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    window = data["window"]
    start = parse_time(window["start"])
    step, points = int(window.get("step_seconds", 60)), int(window["points"])
    context = _directory() | dict(data.get("context") or {})
    context["timeline"] = {"step_seconds": step, "points": points}
    rejected: list[RejectedRecord] = []

    def load(kind: str, raws: Iterable[Any], build: Callable[[int, Any], Any]) -> list[Any]:
        out = []
        for position, raw in enumerate(raws):
            try:
                out.append(build(len(out) + 1, raw))
            except (KeyError, TypeError, ValueError, AttributeError) as problem:
                rejected.append(RejectedRecord(kind, position, f"{type(problem).__name__}: {problem}", raw))
        return out

    otlp = data.get("otlp") or {}
    evidence = EvidenceBundle(
        run_id,
        counters=load("counters", data.get("counters") or [], _counter),
        spans=load("spans", _scoped(otlp.get("traces"), "resourceSpans", "scopeSpans", "spans"), _span),
        logs=load("logs", _scoped(otlp.get("logs"), "resourceLogs", "scopeLogs", "logRecords"), _log),
        changes=load("change_events", data.get("change_events") or [], _change),
    )
    run = Run(
        run_id=run_id,
        scenario=str(data.get("scenario", "")),
        title=str(data.get("title", "")),
        reading=Reading.CORRECTED,
        source_file=Path(path).name,
        window_start=start,
        window_end=start + timedelta(seconds=step * points),
        requests_per_second=None,
        context=context,
    )
    return LoadedRun(run, [], evidence, rejected, {"notes": data.get("notes")})


def _directory() -> dict[str, Any]:
    root = fixtures_dir()
    try:
        first = json.loads((root / "index.json").read_text(encoding="utf-8"))["scenarios"][0]["file"]
        context = json.loads((root / "corrected" / first).read_text(encoding="utf-8"))["context"]
    except (OSError, ValueError, KeyError, IndexError):
        return {}
    return {key: context[key] for key in _DIRECTORY_KEYS if key in context}


def _value(raw: Any) -> Any:
    if not isinstance(raw, dict):
        return raw
    return next((raw[k] for k in ("stringValue", "intValue", "doubleValue", "boolValue") if k in raw), None)


def _attributes(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    return normalise_attributes({a["key"]: _value(a.get("value", {})) for a in items or [] if "key" in a})


def _scoped(section: Any, resources: str, scopes: str, records: str) -> Iterable[tuple[str, dict[str, Any]]]:
    """Every OTLP record with the service name of the resource it sits under."""
    for resource in (section or {}).get(resources, []):
        service = _attributes(resource.get("resource", {}).get("attributes")).get("service.name", "unknown")
        for scope in resource.get(scopes, []):
            for record in scope.get(records, []):
                yield service, record


def _nanos(value: Any) -> datetime | None:
    return None if value is None else datetime.fromtimestamp(int(value) / 1e9, tz=timezone.utc)


def _counter(number: int, raw: dict[str, Any]) -> CounterSeries:
    values = raw["values"]
    if not isinstance(values, list) or not all(v is None or isinstance(v, (int, float)) for v in values):
        raise ValueError("values is not a list of numbers and nulls")
    return CounterSeries(
        f"CTR-{number:03d}", raw["name"], dict(raw.get("labels") or {}), raw.get("type", "counter"), list(values)
    )


def _span(number: int, item: tuple[str, dict[str, Any]]) -> TraceSpan:
    service, raw = item
    attributes = _attributes(raw.get("attributes"))
    start, end = _nanos(raw.get("startTimeUnixNano")), _nanos(raw.get("endTimeUnixNano"))
    if start is not None:
        attributes["start_time"] = start.isoformat()
    if start is not None and end is not None:
        attributes["duration_ms"] = (end - start).total_seconds() * 1000
    attributes.setdefault("name", raw.get("name"))
    return TraceSpan(
        f"SPAN-{number:03d}", raw.get("traceId", ""), raw.get("spanId", ""), raw.get("parentSpanId") or None, service,
        _SPAN_KINDS.get(raw.get("kind"), str(raw.get("kind"))),
        _STATUS.get((raw.get("status") or {}).get("code", 0), "UNSET"), attributes,
    )


def _log(number: int, item: tuple[str, dict[str, Any]]) -> LogLine:
    service, raw = item
    attributes = _attributes(raw.get("attributes"))
    return LogLine(
        f"LOG-{number:03d}", _nanos(raw.get("timeUnixNano")), attributes.get("service.name", service),
        str(raw.get("severityText", "")).lower(), str(_value(raw.get("body"))), raw.get("traceId") or None,
        attributes.get("response_flags"), attributes.get("upstream_cluster"),
    )


def _change(number: int, raw: dict[str, Any]) -> ChangeEvent:
    return ChangeEvent(
        f"CHG-{number:03d}", ChangeSource(raw["source"]), parse_time(raw["at"]),
        {key: value for key, value in raw.items() if key not in ("source", "at")},
    )
