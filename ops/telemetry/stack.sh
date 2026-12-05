#!/bin/bash
# The live telemetry stack (R7, R9) without Docker: OpenTelemetry Collector, Prometheus, Loki, Tempo.
# Owner: Muhon. The four programs are the organisers' pinned versions, unpacked into .stack/bin.
#
#   bash ops/telemetry/stack.sh up          start the four programs (logs in .stack/logs)
#   bash ops/telemetry/stack.sh load I      wipe the stored data, backfill I's 72-hour counters into
#                                           Prometheus, then send I's traces and logs through the Collector
#   bash ops/telemetry/stack.sh status      which programs answer
#   bash ops/telemetry/stack.sh down        stop them
#
# The stack holds one estate, like a real one: `load` replaces whatever was there before.
# Feeding uses the organisers' own tools/replay_otlp.py and tools/counters_to_openmetrics.py, unchanged.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/ops/telemetry"
STACK="$ROOT/.stack"
BIN="$STACK/bin"
export STACK_DATA="$STACK/data"
LOGS="$STACK/logs"
RUN="$STACK/run"
FIXTURES="${CHA_BAGAN_FIXTURES:-$ROOT/fixtures}"
mkdir -p "$STACK_DATA" "$LOGS" "$RUN"

need() { [ -x "$BIN/$1" ] || { echo "missing $BIN/$1: unpack the release files into .stack/bin (see ops/telemetry/README.md)"; exit 1; }; }

start() {  # name, then the command
  local name=$1; shift
  if [ -f "$RUN/$name.pid" ] && kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then echo "$name already running"; return; fi
  nohup "$@" >"$LOGS/$name.log" 2>&1 &
  echo $! >"$RUN/$name.pid"
  echo "$name started (pid $!)"
}

stop() {
  local name=$1
  if [ -f "$RUN/$name.pid" ]; then
    local pid; pid=$(cat "$RUN/$name.pid")
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid"
      for _ in $(seq 1 50); do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done
    fi
    rm -f "$RUN/$name.pid"
    echo "$name stopped"
  fi
}

wait_for() {  # name, url
  for _ in $(seq 1 60); do
    if curl -fs -o /dev/null "$2"; then echo "$1 ready"; return 0; fi
    sleep 1
  done
  echo "$1 did not become ready, see $LOGS/$1.log"; return 1
}

up() {
  for b in prometheus loki tempo otelcol-contrib; do need $b; done
  start loki "$BIN/loki" -config.file="$HERE/loki.yaml" -config.expand-env=true
  start tempo "$BIN/tempo" -config.file="$HERE/tempo.yaml" -config.expand-env=true
  start prometheus "$BIN/prometheus" --config.file="$HERE/prometheus.yml" \
    --storage.tsdb.path="$STACK_DATA/prometheus" --storage.tsdb.retention.time=15d \
    --web.enable-remote-write-receiver --web.listen-address=127.0.0.1:9090
  wait_for loki http://127.0.0.1:3100/ready
  wait_for tempo http://127.0.0.1:3200/ready
  wait_for prometheus http://127.0.0.1:9090/-/ready
  start collector "$BIN/otelcol-contrib" --config="$HERE/otel-collector.yaml"
  for _ in $(seq 1 30); do nc -z 127.0.0.1 4318 2>/dev/null && { echo "collector ready"; return 0; }; sleep 1; done
  echo "collector did not open port 4318, see $LOGS/collector.log"; return 1
}

down() { for name in collector prometheus tempo loki; do stop $name; done; }

status() {
  for pair in "prometheus http://127.0.0.1:9090/-/ready" "loki http://127.0.0.1:3100/ready" "tempo http://127.0.0.1:3200/ready"; do
    set -- $pair
    if curl -fs -o /dev/null "$2"; then echo "$1: up"; else echo "$1: down"; fi
  done
  if nc -z 127.0.0.1 4318 2>/dev/null; then echo "collector: up"; else echo "collector: down"; fi
}

tool() {  # run one of the organisers' tools with its fixture folder pointed at the set in use
  uv run --project "$ROOT" python - "$@" <<PY
import importlib.util, sys
from pathlib import Path
name = sys.argv[1]
spec = importlib.util.spec_from_file_location(name, "$ROOT/vendor/pset/tools/" + name + ".py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.FIXTURES = Path("$FIXTURES") / "advanced"
sys.argv = [name] + sys.argv[2:]
module.main()
PY
}

load() {
  local scenario=${1:?give a scenario, for example: load I}
  need promtool
  down
  rm -f "$STACK/estate"  # a half-loaded stack names no estate
  rm -rf "$STACK_DATA/prometheus" "$STACK_DATA/loki" "$STACK_DATA/tempo"
  mkdir -p "$STACK_DATA/prometheus"
  echo "backfilling the 72-hour counters of $scenario into Prometheus"
  tool counters_to_openmetrics "$scenario" >"$STACK/counters.om"
  "$BIN/promtool" tsdb create-blocks-from openmetrics "$STACK/counters.om" "$STACK_DATA/prometheus" >"$LOGS/promtool.log" 2>&1 \
    || { echo "promtool failed, see $LOGS/promtool.log"; exit 1; }
  up
  echo "sending the traces and logs of $scenario through the Collector"
  tool replay_otlp "$scenario"
  echo "waiting 15 s for the Collector's tail sampler to decide and send"
  sleep 15
  # Loki and Tempo serve days-old data from their stores, not from what is still in memory, so write it out
  curl -fs -X POST -o /dev/null http://127.0.0.1:3100/flush
  curl -fs -X POST -o /dev/null http://127.0.0.1:3200/flush
  echo "waiting 20 s for Loki and Tempo to write their blocks and index"
  sleep 20
  # the recorded estate now in the stack: a watcher's live run takes its change log from it (app/live_runs.py)
  echo "$scenario" >"$STACK/estate"
  echo "loaded $scenario"
}

case "${1:-}" in
  up) up ;;
  down) down ;;
  status) status ;;
  load) load "${2:-}" ;;
  *) sed -n '2,13p' "$0"; exit 2 ;;
esac
