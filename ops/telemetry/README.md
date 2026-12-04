# Live telemetry stack (R7, R9), without Docker

Owner: Muhon. The organisers' reference stack (`vendor/pset/stack/`) runs in Docker. This laptop has no Docker, so the same programs, at the organisers' pinned versions, run as plain downloads. The configs here are theirs, with addresses changed so that everything fits on one machine.

| Program | Version | Port | Role |
|---|---|---|---|
| OpenTelemetry Collector (contrib) | 0.111.0 | 4317, 4318 | The organisers' pipeline: memory limit, resource, transform, tail sampling (every error trace kept, 10% of the rest), batch |
| Prometheus | 2.54.1 | 9090 | The 72-hour counters, backfilled with `promtool`. Also scrapes the Collector and our API's `/api/metrics` (R13) |
| Loki | 3.2.0 | 3100 | Logs from the Collector, with trace ids as structured metadata |
| Tempo | 2.6.0 | 3200 | Traces from the Collector |

## Get the programs (once)

From each project's GitHub release page, at the versions above: `prometheus-2.54.1.darwin-arm64.tar.gz`, `loki-darwin-arm64.zip`, `tempo_2.6.0_darwin_arm64.tar.gz` and `otelcol-contrib_0.111.0_darwin_arm64.tar.gz`. Check them against the published checksums, then put `prometheus`, `promtool`, `loki`, `tempo` and `otelcol-contrib` in `.stack/bin/`. The `.stack/` folder is never committed.

## Run

```bash
bash ops/telemetry/stack.sh load I     # wipe, backfill I's counters, send I's traces and logs through the Collector
bash ops/telemetry/stack.sh status
bash ops/telemetry/stack.sh down
```

Then, in the app, set Settings, Telemetry to **Live** and load scenario I. The incident's counters come from Prometheus (PromQL), its logs from Loki (LogQL) and its spans from Tempo (TraceQL search by the incident window, then each trace by id). Code: `cha_bagan/adapters/telemetry_live/`.

## What to expect

- **Counters:** identical to the recorded file, including the scrape gaps, which stay gaps (None), never zero.
- **Logs:** identical.
- **Spans:** only what the Collector kept. On I that is 5 of 12 traces: all 4 error traces, plus 1 from the 10% sample. A dropped trace is absent, never invented.
- Revisions and change events are not telemetry. They always come from the loaded files.
- Part I runs have no live feed (the organisers ship no OTLP for them), so they keep their recorded files.
- If a backend does not answer, that read uses the recorded files, and the problem is saved as platform state `telemetry_live`.

## What is simulated, or not built

- The stack holds one estate at a time, like a real one: `load` replaces what was there. All of I to Q share one 72-hour window.
- The counters are backfilled, not scraped live. Prometheus keeps no metric type for backfilled blocks, so the type (counter or gauge) comes from the run's recorded metric catalogue.
- Not built: the split tail sampler and the Collector outage faults (`vendor/pset/stack/faults/`), and Grafana.
