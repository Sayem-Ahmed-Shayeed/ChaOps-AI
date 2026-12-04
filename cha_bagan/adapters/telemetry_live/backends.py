"""Clients for the three live backends (R7, R9). Owner: Muhon.

- Prometheus (PromQL): the 72-hour counters, read back as raw samples on the run's 1-minute grid.
- Loki (LogQL): log lines with their trace ids, from the OTLP logs the Collector forwarded.
- Tempo (TraceQL and trace by id): spans, from the OTLP traces the Collector kept.

Every reply is turned into the same records the file loader makes (adapters/fixtures/part2.py), with
the loader's own converters, so the Brain sees one shape whatever the source. Standard library only.

What is not in a backend is "not collected", never zero: a scrape gap stays None, a trace the
Collector's tail sampler dropped is simply absent.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from cha_bagan.adapters.fixtures.part2 import _log, _span
from cha_bagan.core.models import CounterSeries, LogLine, TraceSpan

TIMEOUT_S = 10.0
LOKI_PAGE = 5000

# Loki adds these to every OTLP line as structured metadata; the rest are the record's own attributes
_LOKI_OWN = frozenset({"detected_level", "scope_name", "severity_text", "severity_number", "trace_id", "span_id",
                       "flags", "observed_timestamp"})
_SPAN_KINDS = {"SPAN_KIND_UNSPECIFIED": 0, "SPAN_KIND_INTERNAL": 1, "SPAN_KIND_SERVER": 2, "SPAN_KIND_CLIENT": 3,
               "SPAN_KIND_PRODUCER": 4, "SPAN_KIND_CONSUMER": 5}
_STATUS = {"STATUS_CODE_UNSET": 0, "STATUS_CODE_OK": 1, "STATUS_CODE_ERROR": 2}
_COUNTER_SUFFIXES = ("_total", "_count", "_bucket", "_sum")


class TelemetryUnavailable(RuntimeError):
    """A backend did not answer, or answered with an error."""

    def __init__(self, source: str, reason: str) -> None:
        super().__init__(f"{source}: {reason}")
        self.source = source
        self.reason = reason


def get_json(source: str, base: str, path: str, params: Mapping[str, Any] | None = None,
             headers: Mapping[str, str] | None = None, *, missing_ok: bool = False) -> Any:
    url = base.rstrip("/") + path + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(url, headers={"Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:
            return json.loads(reply.read())
    except urllib.error.HTTPError as problem:
        if missing_ok and problem.code == 404:
            return None
        detail = problem.read()[:200].decode("utf-8", "replace")
        raise TelemetryUnavailable(source, f"HTTP {problem.code} on {path}: {detail}") from problem
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as problem:
        raise TelemetryUnavailable(source, f"{type(problem).__name__}: {problem}") from problem


def _ns(moment: datetime) -> int:
    return int(moment.timestamp()) * 1_000_000_000


def _number(text: str) -> float | int:
    value = float(text)
    return int(value) if value.is_integer() else value


def counter_type(name: str, catalogue: Mapping[str, str]) -> str:
    """Prometheus keeps no metric type for backfilled blocks. Use the metric catalogue, then the naming rule."""
    if name in catalogue:
        return catalogue[name]
    return "counter" if name.endswith(_COUNTER_SUFFIXES) else "gauge"


class Prometheus:
    def __init__(self, base: str) -> None:
        self.base = base

    def ready(self) -> bool:
        try:
            get_json("prometheus", self.base, "/api/v1/status/buildinfo")
            return True
        except TelemetryUnavailable:
            return False

    def counters(self, start: datetime, step_s: int, points: int,
                 catalogue: Mapping[str, str] | None = None) -> list[CounterSeries]:
        """Every backfilled series on the run's grid. Series with a job label are scraped, not the estate's."""
        last = int(start.timestamp()) + (points - 1) * step_s
        query = f'{{__name__=~".+", job=""}}[{points * step_s}s]'  # raw samples, no lookback filling the gaps
        reply = get_json("prometheus", self.base, "/api/v1/query", {"query": query, "time": last})
        if reply.get("status") != "success":
            raise TelemetryUnavailable("prometheus", str(reply.get("error", reply))[:200])
        first = int(start.timestamp())
        out: list[CounterSeries] = []
        rows = sorted(reply["data"]["result"], key=lambda r: (r["metric"].get("__name__", ""), sorted(r["metric"].items())))
        for row in rows:
            labels = dict(row["metric"])
            name = labels.pop("__name__")
            values: list[float | None] = [None] * points
            for at, text in row.get("values", []):
                index, rest = divmod(round(float(at)) - first, step_s)
                if rest == 0 and 0 <= index < points:
                    values[index] = _number(text)
            out.append(CounterSeries(f"CTR-{len(out) + 1:03d}", name, labels,
                                     counter_type(name, catalogue or {}), values))
        return out


class Loki:
    def __init__(self, base: str) -> None:
        self.base = base

    def ready(self) -> bool:
        try:
            get_json("loki", self.base, "/loki/api/v1/labels")
            return True
        except TelemetryUnavailable:
            return False

    def lines(self, start: datetime, end: datetime) -> list[LogLine]:
        found: list[tuple[int, str, dict[str, Any]]] = []
        cursor, stop = _ns(start), _ns(end)
        while cursor < stop:
            reply = get_json(
                "loki", self.base, "/loki/api/v1/query_range",
                {"query": '{service_name=~".+"}', "start": cursor, "end": stop, "limit": LOKI_PAGE,
                 "direction": "forward"},
                {"X-Loki-Response-Encoding-Flags": "categorize-labels"},
            )
            page = [
                (int(value[0]), stream["stream"].get("service_name", "unknown"), _otlp_log(value))
                for stream in reply["data"]["result"] for value in stream["values"]
            ]
            found += page
            if len(page) < LOKI_PAGE:
                break
            cursor = max(ns for ns, _, _ in page) + 1
        found.sort(key=lambda item: (item[0], item[1], str(item[2]["body"])))
        return [_log(number, (service, raw)) for number, (_, service, raw) in enumerate(found, start=1)]


def _otlp_log(value: list[Any]) -> dict[str, Any]:
    """A Loki entry back in the OTLP shape the file loader reads."""
    meta = (value[2] if len(value) > 2 else {}).get("structuredMetadata", {})
    return {
        "timeUnixNano": value[0],
        "severityText": meta.get("severity_text", ""),
        "body": {"stringValue": value[1]},
        "traceId": meta.get("trace_id", ""),
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in sorted(meta.items()) if k not in _LOKI_OWN],
    }


class Tempo:
    def __init__(self, base: str) -> None:
        self.base = base

    def ready(self) -> bool:
        try:
            get_json("tempo", self.base, "/api/status/buildinfo")
            return True
        except TelemetryUnavailable:
            return False

    def trace(self, trace_id: str) -> list[TraceSpan]:
        """The spans of one trace, or [] when Tempo has none (never collected, or dropped by sampling)."""
        return [_span(n, item) for n, item in enumerate(self._trace_items(trace_id), start=1)]

    def spans(self, start: datetime, end: datetime) -> list[TraceSpan]:
        """Every span of every trace that started in the window."""
        reply = get_json("tempo", self.base, "/api/search",
                         {"q": "{}", "start": int(start.timestamp()), "end": int(end.timestamp()), "limit": 10000})
        found = sorted(reply.get("traces") or [], key=lambda t: (int(t.get("startTimeUnixNano", 0)), t["traceID"]))
        items = [item for t in found for item in self._trace_items(t["traceID"])]
        return [_span(n, item) for n, item in enumerate(items, start=1)]

    def _trace_items(self, trace_id: str) -> list[tuple[str, dict[str, Any]]]:
        reply = get_json("tempo", self.base, f"/api/v2/traces/{trace_id}", missing_ok=True)
        if not reply:
            return []
        items: list[tuple[str, dict[str, Any]]] = []
        for resource in (reply.get("trace") or {}).get("resourceSpans", []):
            attributes = {a["key"]: a.get("value", {}) for a in resource.get("resource", {}).get("attributes", [])}
            service = attributes.get("service.name", {}).get("stringValue", "unknown")
            for scope in resource.get("scopeSpans", []):
                items += [(service, _otlp_span(span)) for span in scope.get("spans", [])]
        items.sort(key=lambda item: (int(item[1].get("startTimeUnixNano", 0)), item[1]["spanId"]))
        return items


def _hex(value: str | None) -> str:
    """Tempo's JSON carries ids as base64 bytes; the files carry hex."""
    return base64.b64decode(value).hex() if value else ""


def _otlp_span(span: dict[str, Any]) -> dict[str, Any]:
    status = span.get("status") or {}
    return {
        **span,
        "traceId": _hex(span.get("traceId")),
        "spanId": _hex(span.get("spanId")),
        "parentSpanId": _hex(span.get("parentSpanId")),
        "kind": _SPAN_KINDS.get(span.get("kind"), span.get("kind")),
        "status": {"code": _STATUS.get(status.get("code"), status.get("code", 0))},
    }
