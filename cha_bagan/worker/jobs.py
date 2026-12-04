"""Take one queued job and run it. Owner: Tomal."""

from __future__ import annotations

import logging

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.commands import execute
from cha_bagan.app.pipeline import analyse_run
from cha_bagan.app.settings import slo_config

log = logging.getLogger("cha_bagan.worker")


def process_next_action(store: Store) -> bool:
    """True when a queued action was handled. It stays queued until its effect is committed."""
    item = store.next_in_outbox()
    if item is None:
        return False
    execute(store, item)
    return True


def process_next_job(store: Store) -> bool:
    """True when a job was taken, whether it succeeded or failed."""
    job = store.claim_job()
    if job is None:
        return False
    try:
        if job.kind != "analysis":
            raise ValueError(f"unknown job kind {job.kind!r}")
        result = analyse_run(store, job.run_id, slo_config(store))
    except Exception as exc:  # one bad job must not stop the worker
        log.exception("job %s (%s %s) failed", job.id, job.kind, job.run_id)
        store.finish_job(job.id, error=f"{type(exc).__name__}: {exc}")
    else:
        store.finish_job(job.id, note=result.reason or None)
        log.info("job %s: %s -> %s", job.id, job.run_id, result.incident_ids or result.reason)
    return True
