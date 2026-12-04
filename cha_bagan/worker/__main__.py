"""Run with:  make worker   (python -m cha_bagan.worker)

Runs analysis jobs today. TODO(Tomal), rules from PLAN.md section 9.3:
- Poll the `jobs` table (analysis, verification) and the `outbox` table (actions, notifications).
- Write a heartbeat every few seconds. GET /api/ready and the dead-man's switch read it.
- An interrupted action is retried without a second effect (idempotency key).
- Run the safety gates again right before an action executes.
- If this process is stopped, the API stays up and queued work resumes when it returns.
"""
from __future__ import annotations

import logging
import time

from cha_bagan.adapters.config_files import database_path
from cha_bagan.adapters.store.sqlite import Store

from .jobs import process_next_action, process_next_job

POLL_SECONDS = 1


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="worker: %(message)s")
    store = Store(database_path())
    store.requeue_running_jobs()  # whatever was running when we last stopped
    print("worker: started. Analysis jobs and approved actions.", flush=True)
    try:
        while True:
            busy = process_next_action(store)
            if not process_next_job(store) and not busy:
                time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("worker: stopped", flush=True)


if __name__ == "__main__":
    main()
