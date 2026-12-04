"""A minimal reader for the Part II files, used by the brain's tests and the scorecard. Owner: Araf.

Stopgap until Tomal's `load_part2` (cha_bagan/adapters/fixtures/part2.py) lands: it builds the same
shared records (CounterSeries, TraceSpan, LogLine, ChangeEvent) with the IDs PLAN.md section 6.1
asks for (CTR-001, SPAN-001, LOG-001, CHG-001), using Tomal's normalisers. When `load_part2`
works, `read_part2` should call it and keep only the timeline.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from cha_bagan.adapters.fixtures.normalise import normalise_attributes, parse_time
from cha_bagan.core.attribution72h import Timeline
from cha_bagan.core.models import ChangeEvent, ChangeSource, CounterSeries, EvidenceBundle, LogLine, TraceSpan
from cha_bagan.paths import fixtures_dir

_SPAN_KINDS = {0: "UNSPECIFIED", 1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}
_STATUS = {0: "UNSET", 1: "OK", 2: "ERROR"}


@dataclass
class Part2Run:
    title: str
    timeline: Timeline
    context: dict[str, Any]
    evidence: EvidenceBundle


def _value(raw: dict[str, Any]) -> Any:
    for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if key in raw:
            return raw[key]
    return None


def _attributes(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    return normalise_attributes({a["key"]: _value(a.get("value", {})) for a in items or [] if "key" in a})


def _nanos(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value) / 1e9, tz=timezone.utc)
    except (TypeError, ValueError):
        return None


def read_part2(path: Path | str, run_id: str) -> Part2Run:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    window = data["window"]
    timeline = Timeline(parse_time(window["start"]), int(window.get("step_seconds", 60)), int(window["points"]))

    counters = [
        CounterSeries(f"CTR-{i:03d}", c["name"], dict(c.get("labels") or {}), c.get("type", "counter"), list(c["values"]))
        for i, c in enumerate(data.get("counters", []), start=1)
    ]

    spans: list[TraceSpan] = []
    for resource in data.get("otlp", {}).get("traces", {}).get("resourceSpans", []):
        service = _attributes(resource.get("resource", {}).get("attributes")).get("service.name", "unknown")
        for scope in resource.get("scopeSpans", []):
            for raw in scope.get("spans", []):
                attrs = _attributes(raw.get("attributes"))
                start, end = _nanos(raw.get("startTimeUnixNano")), _nanos(raw.get("endTimeUnixNano"))
                if start is not None:
                    attrs["start_time"] = start.isoformat()
                if start is not None and end is not None:
                    attrs["duration_ms"] = (end - start).total_seconds() * 1000
                attrs.setdefault("name", raw.get("name"))
                spans.append(TraceSpan(
                    f"SPAN-{len(spans) + 1:03d}", raw.get("traceId", ""), raw.get("spanId", ""),
                    raw.get("parentSpanId") or None, service, _SPAN_KINDS.get(raw.get("kind"), str(raw.get("kind"))),
                    _STATUS.get(raw.get("status", {}).get("code", 0), "UNSET"), attrs,
                ))

    logs: list[LogLine] = []
    for resource in data.get("otlp", {}).get("logs", {}).get("resourceLogs", []):
        service = _attributes(resource.get("resource", {}).get("attributes")).get("service.name", "unknown")
        for scope in resource.get("scopeLogs", []):
            for raw in scope.get("logRecords", []):
                attrs = _attributes(raw.get("attributes"))
                body = raw.get("body", {})
                message = str(_value(body) if isinstance(body, dict) else body)
                logs.append(LogLine(
                    f"LOG-{len(logs) + 1:03d}", _nanos(raw.get("timeUnixNano")), attrs.get("service.name", service),
                    str(raw.get("severityText", "")).lower(), message, raw.get("traceId") or None,
                    attrs.get("response_flags"), attrs.get("upstream_cluster"),
                ))

    changes = [
        ChangeEvent(f"CHG-{i:03d}", ChangeSource(e["source"]), parse_time(e["at"]),
                    {k: v for k, v in e.items() if k not in ("source", "at")})
        for i, e in enumerate(data.get("change_events", []), start=1)
    ]
    evidence = EvidenceBundle(run_id, logs=logs, spans=spans, changes=changes, counters=counters)
    return Part2Run(data.get("title", ""), timeline, dict(data.get("context") or {}), evidence)


@lru_cache(maxsize=None)
def read_scenario(name: str) -> Part2Run:
    """`name` is a file stem under fixtures/advanced (scenario-I) or variants/<stem>."""
    return read_part2(fixtures_dir() / "advanced" / f"{name}.json", f"RUN-{name}")
