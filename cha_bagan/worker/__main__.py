"""Run with:  make worker   (python -m cha_bagan.worker)

What it does (PLAN.md section 9.3):
- Polls the `jobs` table (analysis) and the `outbox` table (approved actions: each is run, then its
  recovery is verified). Phone notifications are not built, so nothing else goes through the outbox.
- Writes a heartbeat every 2 s. GET /api/ready and the dead-man's switch read it.
- An interrupted action is retried without a second effect (idempotency key).
- Runs the safety gates again right before an action executes.
- If this process is stopped, the API stays up and queued work resumes when it returns.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import UTC, datetime

from cha_bagan.adapters.config_files import database_path
from cha_bagan.adapters.resilience import breaker_for
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.adapters.telemetry_live import LiveTelemetryStore
from cha_bagan.app import alerts, watch
from cha_bagan.app.live_state import HEARTBEAT_KEY, LLM_BREAKER_KEY

from .jobs import run_once

POLL_SECONDS = 1
HEARTBEAT_SECONDS = 2
ALERT_EVERY_BEATS = 3  # the alerts are checked every 6 s here, and on every API read of them

log = logging.getLogger("cha_bagan.worker")


def beat(store: Store) -> None:
    """One heartbeat: this worker is alive. Separate from the job loop, so a 40 s AI job does not look like a stop."""
    store.put_state(HEARTBEAT_KEY, {"pid": os.getpid()}, datetime.now(UTC))


def _heartbeat_forever(store: Store, stop: threading.Event) -> None:
    beats = 0
    while not stop.wait(HEARTBEAT_SECONDS):
        beats += 1
        try:
            beat(store)
            if beats % ALERT_EVERY_BEATS == 0:
                alerts.evaluate(store)
        except Exception:  # a busy or missing database: the next beat tries again
            log.warning("heartbeat or alert check not written", exc_info=True)
        try:
            watch.maybe_sweep(store)  # the watcher: does nothing unless Settings has watch_mode on
        except Exception:  # a failed sweep is retried at the next interval
            log.warning("watch sweep failed", exc_info=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="worker: %(message)s")
    store = LiveTelemetryStore(database_path())  # telemetry: fixture or live
    store.requeue_running_jobs()  # whatever was running when we last stopped
    beat(store)
    store.put_state(LLM_BREAKER_KEY, breaker_for("llm").snapshot(), datetime.now(UTC))
    stop = threading.Event()
    threading.Thread(target=_heartbeat_forever, args=(store, stop), name="heartbeat", daemon=True).start()
    print("worker: started. Analysis jobs and approved actions.", flush=True)
    try:
        while True:
            if not run_once(store):
                time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        stop.set()
        print("worker: stopped", flush=True)


if __name__ == "__main__":
    main()
