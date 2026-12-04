"""The SQLite store (PLAN.md sections 6.1, 6.8, 9.3, 12.1 and 12.9)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from cha_bagan.adapters.fixtures.part1 import load_part1
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.paths import fixtures_dir

NOW = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "platform.db"


@pytest.fixture
def store(db):
    return Store(db)


def _loaded(letter: str = "A"):
    return load_part1(fixtures_dir() / "corrected" / f"scenario-{letter}.compact.json", run_id="")


def _event(entity_id: str, incident_id: str | None = None) -> HistoryEvent:
    return HistoryEvent(
        event_type=EventType.INCIDENT_DETECTED,
        entity_type="incident",
        entity_id=entity_id,
        incident_id=incident_id,
        actor="auto-agent",
        role="auto_agent",
        at=NOW,
        note="seen",
        after={"status": "DETECTED"},
    )


def test_a_saved_run_reads_back_identically_after_a_restart(db):
    loaded = _loaded()
    run_id = Store(db).save_run(loaded)

    reopened = Store(db)  # a restart loses nothing

    run = reopened.get_run(run_id)
    assert (run.run_id, run.title, run.reading) == (run_id, loaded.run.title, loaded.run.reading)
    assert (run.window_start, run.window_end) == (loaded.run.window_start, loaded.run.window_end)
    assert run.context == loaded.run.context
    assert reopened.requests(run_id) == loaded.requests
    assert list(reopened.series(run_id)) == loaded.evidence.metrics
    assert list(reopened.logs(run_id, limit=1000)) == loaded.evidence.logs
    assert list(reopened.revisions(run_id)) == loaded.evidence.revisions
    assert reopened.spans(run_id) == loaded.evidence.spans


def test_loading_the_same_file_twice_makes_two_separate_runs(store):
    first = store.save_run(_loaded())
    second = store.save_run(_loaded())

    assert first != second
    assert len(store.requests(first)) == 30000
    assert len(store.requests(second)) == 30000
    assert [run.run_id for run in store.runs()] == [first, second]


def test_an_unknown_run_is_none_and_never_another_run(store):
    store.save_run(_loaded())
    assert store.get_run("RUN-9999") is None


def test_record_counts_and_rejected_records_are_kept(store):
    loaded = _loaded()
    run_id = store.save_run(loaded)

    counts = store.counts(run_id)

    assert counts["requests"] == 30000
    assert counts["metrics"] == len(loaded.evidence.metrics)
    assert counts["rejected"] == len(loaded.rejected)


def test_queries_filter_by_name_label_service_and_path(store):
    loaded = _loaded()
    run_id = store.save_run(loaded)
    metric = loaded.evidence.metrics[0]
    log = loaded.evidence.logs[0]
    span = loaded.evidence.spans[0]
    revision = loaded.evidence.revisions[0]

    assert metric in store.series(run_id, name=metric.name, labels=metric.labels)
    assert list(store.series(run_id, name="not_collected")) == []
    assert all(line.service == log.service for line in store.logs(run_id, service=log.service))
    assert span in store.trace(run_id, span.trace_id)
    assert revision in store.revisions(run_id, path=revision.path)


def test_history_is_ordered_and_found_by_entity_and_incident(store):
    first = store.append(_event("INC-0001", "INC-0001"))
    second = store.append(_event("ACT-0001", "INC-0001"))

    assert first.seq < second.seq
    assert [e.entity_id for e in store.history("ACT-0001")] == ["ACT-0001"]
    assert [e.seq for e in store.incident_events("INC-0001")] == [first.seq, second.seq]
    assert store.history("INC-0001")[0] == first


@pytest.mark.parametrize("statement", ["UPDATE events SET note = 'x'", "DELETE FROM events"])
def test_history_cannot_be_changed(store, db, statement):
    store.append(_event("INC-0001"))

    with sqlite3.connect(db) as raw, pytest.raises(sqlite3.IntegrityError):
        raw.execute(statement)


def test_a_failed_transaction_leaves_nothing_behind(store):
    with pytest.raises(RuntimeError), store.transaction() as tx:
        store.append(_event("INC-0001"), tx=tx)
        store.enqueue_job("analysis", "RUN-0001", at=NOW, tx=tx)
        raise RuntimeError("crash before commit")

    assert store.history("INC-0001") == []
    assert store.claim_job() is None


def test_a_job_is_handed_to_one_worker_only(store, db):
    job_id = store.enqueue_job("analysis", "RUN-0001", at=NOW)

    claimed = store.claim_job()

    assert (claimed.id, claimed.kind, claimed.run_id) == (job_id, "analysis", "RUN-0001")
    assert Store(db).claim_job() is None
    assert store.job_status("RUN-0001") == "running"
    store.finish_job(job_id)
    assert store.job_status("RUN-0001") == "done"


def test_interrupted_jobs_are_queued_again(store):
    job_id = store.enqueue_job("analysis", "RUN-0001", at=NOW)
    store.claim_job()  # the worker dies here

    store.requeue_running_jobs()

    assert store.claim_job().id == job_id
