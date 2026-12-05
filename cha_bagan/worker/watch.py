"""One sweep of the watcher, for a system cron line (PLAN.md section 9.3, watcher). Owner: Tomal.

Run with:  python -m cha_bagan.worker.watch --once     (make watch-once)

It does the same as the worker's own heartbeat thread, once, and then exits. It does nothing when
Settings says watch_mode is off, and it respects watch_interval_seconds. See docs/watcher.md for why the
worker's own loop is the default.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from cha_bagan.adapters.config_files import database_path
from cha_bagan.adapters.telemetry_live import LiveTelemetryStore
from cha_bagan.app import watch

log = logging.getLogger("cha_bagan.watch")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="One watcher sweep, then exit.")
    parser.add_argument("--once", action="store_true", help="run one sweep and exit (the cron form)")
    args = parser.parse_args(argv)
    if not args.once:
        parser.error("use --once; the long-running watcher is the worker (make worker)")
    logging.basicConfig(level=logging.INFO, format="watch: %(message)s")
    store = LiveTelemetryStore(database_path())
    try:
        result = watch.maybe_sweep(store)
    except Exception:  # a failed sweep is logged and the cron line exits non-zero
        log.exception("watch sweep failed")
        return 1
    if result is None:
        print("watch: nothing to do (watch_mode is off, or telemetry is not live)", flush=True)
    else:
        print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
