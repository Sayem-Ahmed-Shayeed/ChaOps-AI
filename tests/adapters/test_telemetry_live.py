"""Live telemetry adapter (R7, R9) against a fake Prometheus, Loki and Tempo. Owner: Muhon.

The fake backends answer from scenario I's recorded file, in each backend's own reply format
(PromQL matrix, Loki streams with structured metadata, Tempo JSON with base64 ids), so these tests
run without the real stack. The real stack is checked by hand with ops/telemetry/stack.sh.
"""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from cha_bagan.adapters.fixtures.part2 import load_part2
from cha_bagan.adapters.telemetry_live import LiveTelemetryStore, TelemetryUnavailable, backends
from cha_bagan.adapters.telemetry_live.backends import Prometheus
from cha_bagan.paths import fixtures_dir

SCENARIO = fixtures_dir() / "advanced" / "scenario-I.json"
KINDS = {2: "SPAN_KIND_SERVER", 3: "SPAN_KIND_CLIENT", 1: "SPAN_KIND_INTERNAL"}
STATUS = {0: "STATUS_CODE_UNSET", 1: "STATUS_CODE_OK", 2: "STATUS_CODE_ERROR"}


def _b64(hex_id: str) -> str:
    return base64.b64encode(bytes.fromhex(hex_id)).decode() if hex_id else ""


def _replies(doc: dict, keep_trace=lambda trace_id: True) -> dict:
    start = load_part2(SCENARIO, "x").run.window_start.timestamp()
    step = doc["window"]["step_seconds"]
    matrix = [
        {"metric": {"__name__": c["name"], **c["labels"]},
         "values": [[start + i * step, str(v)] for i, v in enumerate(c["values"]) if v is not None]}
        for c in doc["counters"]
    ]
    streams = []
    for resource in doc["otlp"]["logs"]["resourceLogs"]:
        service = resource["resource"]["attributes"][0]["value"]["stringValue"]
        for scope in resource["scopeLogs"]:
            for line in scope["logRecords"]:
                meta = {"severity_text": line.get("severityText", ""), "trace_id": line.get("traceId", ""),
                        "detected_level": "error", "scope_name": "fixture"}
                meta |= {a["key"]: next(iter(a["value"].values())) for a in line.get("attributes", [])}
                streams.append({"stream": {"service_name": service},
                                "values": [[line["timeUnixNano"], line["body"]["stringValue"], {"structuredMetadata": meta}]]})
    traces: dict[str, list] = {}
    for resource in doc["otlp"]["traces"]["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            for span in scope["spans"]:
                if not keep_trace(span["traceId"]):
                    continue
                tempo_span = {**span, "traceId": _b64(span["traceId"]), "spanId": _b64(span["spanId"]),
                              "parentSpanId": _b64(span.get("parentSpanId", "")), "kind": KINDS[span["kind"]],
                              "status": {"code": STATUS[(span.get("status") or {}).get("code", 0)]}}
                traces.setdefault(span["traceId"], []).append(
                    {"resource": resource["resource"], "scopeSpans": [{"scope": scope["scope"], "spans": [tempo_span]}]})
    return {"matrix": matrix, "streams": streams, "traces": traces}


class _Fake(BaseHTTPRequestHandler):
    replies: dict = {}

    def log_message(self, *args) -> None:  # keep the test output clean
        pass

    def _send(self, body, code=200) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        r = self.replies
        if url.path == "/api/v1/query":
            assert 'job=""' in query["query"][0]  # scraped series are left out
            self._send({"status": "success", "data": {"resultType": "matrix", "result": r["matrix"]}})
        elif url.path == "/loki/api/v1/query_range":
            assert self.headers["X-Loki-Response-Encoding-Flags"] == "categorize-labels"
            self._send({"status": "success", "data": {"resultType": "streams", "result": r["streams"]}})
        elif url.path == "/api/search":
            self._send({"traces": [{"traceID": t, "startTimeUnixNano": "0"} for t in r["traces"]]})
        elif url.path.startswith("/api/v2/traces/"):
            spans = r["traces"].get(url.path.rsplit("/", 1)[1])
            self._send({"trace": {"resourceSpans": spans}} if spans else {"error": "not found"}, 200 if spans else 404)
        else:
            self._send({"status": "success"})


@pytest.fixture
def fake():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def _store(tmp_path, fake, *, live=True):
    url = f"http://127.0.0.1:{fake.server_address[1]}"
    store = LiveTelemetryStore(tmp_path / "platform.db", prometheus=url, loki=url, tempo=url)
    run_id = store.save_run(load_part2(SCENARIO, "RUN-I"))
    if live:
        with store.transaction() as tx:
            store.put_setting("settings", {"telemetry_adapter": "live"}, tx)
    return store, run_id


def _doc() -> dict:
    return json.loads(SCENARIO.read_text(encoding="utf-8"))


def test_live_counters_and_logs_equal_the_recorded_file(tmp_path, fake):
    _Fake.replies = _replies(_doc())
    store, run_id = _store(tmp_path, fake)
    recorded = load_part2(SCENARIO, run_id).evidence

    live = store.evidence_bundle(run_id)

    def key(s):
        return s.name, sorted(s.labels.items())

    assert sorted((key(s), s.type, s.values) for s in live.counters) == sorted(
        (key(s), s.type, s.values) for s in recorded.counters)
    assert any(v is None for s in live.counters for v in s.values)  # a scrape gap stays a gap, never zero

    def line(x):
        return x.ts, x.service, x.level, x.message, x.trace_id

    assert sorted(map(line, live.logs)) == sorted(map(line, recorded.logs))
    assert store.get_state("telemetry_live")[0]["source"] == "live"


def test_live_spans_are_the_recorded_spans_with_hex_ids(tmp_path, fake):
    _Fake.replies = _replies(_doc())
    store, run_id = _store(tmp_path, fake)
    recorded = load_part2(SCENARIO, run_id).evidence

    def span(s):
        return s.trace_id, s.span_id, s.parent_span_id, s.service, s.span_kind, s.status_code, sorted(
            (k, str(v)) for k, v in s.attributes.items())

    assert sorted(map(span, store.spans(run_id))) == sorted(map(span, recorded.spans))
    some = recorded.spans[0].trace_id
    assert {s.trace_id for s in store.trace(run_id, some)} == {some}


def test_a_trace_the_collector_dropped_is_absent_not_invented(tmp_path, fake):
    doc = _doc()
    errors = {sp["traceId"] for r in doc["otlp"]["traces"]["resourceSpans"] for sc in r["scopeSpans"]
              for sp in sc["spans"] if (sp.get("status") or {}).get("code") == 2}
    _Fake.replies = _replies(doc, keep_trace=lambda t: t in errors)  # what tail sampling keeps for sure
    store, run_id = _store(tmp_path, fake)

    assert {s.trace_id for s in store.spans(run_id)} == errors
    dropped = next(sp["traceId"] for r in doc["otlp"]["traces"]["resourceSpans"] for sc in r["scopeSpans"]
                   for sp in sc["spans"] if sp["traceId"] not in errors)
    assert store.trace(run_id, dropped) == []


def test_with_the_stack_down_the_recorded_files_are_used_and_the_problem_saved(tmp_path, fake):
    store, run_id = _store(tmp_path, fake)
    store.prometheus.base = store.loki.base = store.tempo.base = "http://127.0.0.1:9"  # nothing listens there

    bundle = store.evidence_bundle(run_id)

    assert len(bundle.counters) == len(load_part2(SCENARIO, run_id).evidence.counters)
    state = store.get_state("telemetry_live")[0]
    assert state["source"].startswith("fixture") and state["problem"]


def test_the_fixture_setting_never_asks_the_stack(tmp_path, fake):
    _Fake.replies = {}  # any request would fail
    store, run_id = _store(tmp_path, fake, live=False)

    assert len(store.evidence_bundle(run_id).counters) == 20
    assert store.get_state("telemetry_live") is None


def test_an_unreachable_backend_is_telemetry_unavailable():
    with pytest.raises(TelemetryUnavailable, match="prometheus"):
        Prometheus("http://127.0.0.1:9").counters(load_part2(SCENARIO, "x").run.window_start, 60, 3)


def test_a_dead_backend_is_skipped_once_its_breaker_opens_but_the_probe_still_asks(monkeypatch):
    fetched = []
    real = backends._fetch
    monkeypatch.setattr(backends, "_fetch", lambda *a, **k: fetched.append(a[2]) or real(*a, **k))
    prometheus = Prometheus("http://127.0.0.1:9")
    start = load_part2(SCENARIO, "x").run.window_start

    for _ in range(3):  # each failed read is retried once while the retry budget allows
        with pytest.raises(TelemetryUnavailable):
            prometheus.counters(start, 60, 3)
    assert len(fetched) == 6

    with pytest.raises(TelemetryUnavailable, match="circuit breaker is open"):
        prometheus.counters(start, 60, 3)
    assert len(fetched) == 6  # not asked again

    assert prometheus.ready() is False
    assert fetched[-1] == "/api/v1/status/buildinfo"
