"""Take one queued job and run it. Owner: Tomal."""

from __future__ import annotations

import logging
import sqlite3

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.commands import execute, fail_action
from cha_bagan.app.company_pr import propose_fix
from cha_bagan.app.pipeline import analyse_run
from cha_bagan.app.publishing import publish_fix
from cha_bagan.app.settings import slo_config

log = logging.getLogger("cha_bagan.worker")


def process_next_action(store: Store, *, publish: bool = False) -> bool:
    """True when a queued action was handled. It stays queued until its effect is committed.

    `publish`: also push the fix to GitHub afterwards, and propose it to the company's config repository
    when config/gitops.yaml sets a remote. Only the worker's own loop asks for it, so the
    scorecard, Judge mode and the tests, which run actions through here too, never publish anything.
    """
    item = store.next_in_outbox()
    if item is None:
        return False
    try:
        execute(store, item)
    except sqlite3.OperationalError:  # busy or unreachable: it stays queued and is tried again
        log.warning("action %s stays queued: the database did not answer", item["id"], exc_info=True)
        return False
    except Exception as exc:  # anything else would fail the same way every time
        log.exception("action %s (%s) failed", item["id"], item["action_id"])
        fail_action(store, item, f"{type(exc).__name__}: {exc}")
        return True
    if not publish:
        return True
    try:
        publish_fix(store, item)  # GitHub, after the fix is committed. It never undoes the fix
    except Exception:
        log.exception("action %s: publishing to GitHub failed", item["id"])
    try:
        propose_fix(store, item)  # the company's config repository, only when config/gitops.yaml sets a remote
    except Exception:
        log.exception("action %s: proposing the fix to the company's repository failed", item["id"])
    return True


def run_once(store: Store) -> bool:
    """One pass of the worker. False when there was nothing to do or the pass failed."""
    try:
        acted = process_next_action(store, publish=True)
        return process_next_job(store) or acted
    except Exception:  # the worker outlives any one failure
        log.exception("worker pass failed")
        return False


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
