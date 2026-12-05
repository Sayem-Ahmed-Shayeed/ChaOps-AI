"""The SQLite store (PLAN.md sections 6.8 and 9.3). Owner: Tomal.

One file shared by both API copies and the worker. Each call opens its own connection, so the
store is safe to use from any thread or process. Writes use BEGIN IMMEDIATE.

To make a state change and its events atomic, open `transaction()` and pass `tx` to each call.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any

from cha_bagan.adapters import notifier
from cha_bagan.adapters.fixtures.part1 import LoadedRun
from cha_bagan.adapters.notifier import on_event as notify_on_event
from cha_bagan.core.events import EventType, HistoryEvent
from cha_bagan.core.models import (
    ChangeEvent,
    ChangeSource,
    ConfigRevision,
    CounterSeries,
    EvidenceBundle,
    IncidentDetail,
    LogLine,
    MetricSeries,
    Outcome,
    Reading,
    RequestObservation,
    Run,
    TraceSpan,
    to_jsonable,
)

_SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
_TIME_FIELDS = frozenset({"ts", "window_start", "window_end", "committed_at", "merged_at", "synced_at", "at"})
# record kind -> (class, name used in counts)
_RECORDS: dict[str, type] = {
    "metrics": MetricSeries,
    "logs": LogLine,
    "spans": TraceSpan,
    "revisions": ConfigRevision,
    "changes": ChangeEvent,
    "counters": CounterSeries,
}


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    run_id: str


def _dumps(value: Any) -> str:
    return json.dumps(to_jsonable(value), ensure_ascii=False)


def _time(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


def _record(cls: type, data: str) -> Any:
    values = json.loads(data)
    for field in fields(cls):
        if field.name in _TIME_FIELDS:
            values[field.name] = _time(values[field.name])
    if cls is ChangeEvent:
        values["source"] = ChangeSource(values["source"])
    return cls(**values)


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The notifier subscribes to every event (Observer). Its rows commit or roll back with the event.
        self.subscribers: list[Callable[[HistoryEvent, sqlite3.Connection], None]] = [notify_on_event]
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """All or nothing. Takes the write lock at once, so two writers never interleave."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    @contextmanager
    def _write(self, tx: sqlite3.Connection | None) -> Iterator[sqlite3.Connection]:
        if tx is not None:
            yield tx
        else:
            with self.transaction() as db:
                yield db

    def _rows(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._connect() as db:
            return db.execute(sql, params).fetchall()

    def ping(self) -> bool:
        try:
            self._rows("SELECT 1 FROM runs LIMIT 1")
        except sqlite3.Error:
            return False
        return True

    def next_id(self, prefix: str, tx: sqlite3.Connection) -> str:
        """RUN-0001, INC-0001 and so on. Taken inside the caller's transaction."""
        value = tx.execute(
            "INSERT INTO sequences (name, value) VALUES (?, 1) "
            "ON CONFLICT (name) DO UPDATE SET value = value + 1 RETURNING value",
            (prefix,),
        ).fetchone()[0]
        return f"{prefix}-{value:04d}"

    # ------------------------------------------------------------------- runs and their records

    def save_run(self, loaded: LoadedRun, tx: sqlite3.Connection | None = None) -> str:
        """Store one loaded file as a new run and return its id. Old runs are never touched."""
        with self._write(tx) as db:
            run_id = self.next_id("RUN", db)
            data = to_jsonable(loaded.run) | {"run_id": run_id}
            db.execute(
                "INSERT INTO runs (run_id, data, extras) VALUES (?, ?, ?)",
                (run_id, json.dumps(data, ensure_ascii=False), _dumps(loaded.extras)),
            )
            db.executemany(
                "INSERT INTO requests (run_id, position, id, ts, route, service, outcome, attempt_number, "
                "is_canary, mesh_rejected, latency_ms, phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    (run_id, position, r.id, r.ts.isoformat(), r.route, r.service, r.outcome.value, r.attempt_number,
                     r.is_canary, r.mesh_rejected, r.latency_ms, r.phase)
                    for position, r in enumerate(loaded.requests)
                ),
            )
            for kind in _RECORDS:
                db.executemany(
                    "INSERT INTO records (run_id, kind, position, id, data) VALUES (?, ?, ?, ?, ?)",
                    (
                        (run_id, kind, position, record.id, _dumps(record))
                        for position, record in enumerate(getattr(loaded.evidence, kind))
                    ),
                )
            db.executemany(
                "INSERT INTO rejected_records (run_id, kind, position, reason, raw) VALUES (?, ?, ?, ?, ?)",
                ((run_id, r.kind, r.position, r.reason, _dumps(r.raw)) for r in loaded.rejected),
            )
        return run_id

    @staticmethod
    def _run(data: str) -> Run:
        values = json.loads(data)
        values["reading"] = Reading(values["reading"])
        values["window_start"] = _time(values["window_start"])
        values["window_end"] = _time(values["window_end"])
        return Run(**values)

    def get_run(self, run_id: str) -> Run | None:
        rows = self._rows("SELECT data FROM runs WHERE run_id = ?", (run_id,))
        return self._run(rows[0]["data"]) if rows else None

    def runs(self) -> list[Run]:
        return [self._run(row["data"]) for row in self._rows("SELECT data FROM runs ORDER BY rowid")]

    def counts(self, run_id: str) -> dict[str, int]:
        out = dict.fromkeys(("requests", *_RECORDS, "rejected"), 0)
        out["requests"] = self._rows("SELECT COUNT(*) FROM requests WHERE run_id = ?", (run_id,))[0][0]
        out["rejected"] = self._rows("SELECT COUNT(*) FROM rejected_records WHERE run_id = ?", (run_id,))[0][0]
        for row in self._rows("SELECT kind, COUNT(*) AS n FROM records WHERE run_id = ? GROUP BY kind", (run_id,)):
            out[row["kind"]] = row["n"]
        return out

    @staticmethod
    def _request(row: sqlite3.Row) -> RequestObservation:
        return RequestObservation(
            id=row["id"],
            ts=_time(row["ts"]),
            route=row["route"],
            service=row["service"],
            outcome=Outcome(row["outcome"]),
            attempt_number=row["attempt_number"],
            is_canary=bool(row["is_canary"]),
            mesh_rejected=bool(row["mesh_rejected"]),
            latency_ms=row["latency_ms"],
            phase=row["phase"],
        )

    def requests(self, run_id: str) -> list[RequestObservation]:
        rows = self._rows("SELECT * FROM requests WHERE run_id = ? ORDER BY position", (run_id,))
        return [self._request(row) for row in rows]

    def _evidence(self, run_id: str, kind: str) -> list[Any]:
        rows = self._rows(
            "SELECT data FROM records WHERE run_id = ? AND kind = ? ORDER BY position", (run_id, kind)
        )
        return [_record(_RECORDS[kind], row["data"]) for row in rows]

    # ------------------------------------------------------------------- query ports (fixture telemetry)

    def series(
        self, run_id: str, name: str | None = None, labels: Mapping[str, str] | None = None
    ) -> list[MetricSeries]:
        wanted = (labels or {}).items()
        return [
            s for s in self._evidence(run_id, "metrics")
            if (name is None or s.name == name) and wanted <= s.labels.items()
        ]

    def counters(
        self, run_id: str, name: str | None = None, labels: Mapping[str, str] | None = None
    ) -> list[CounterSeries]:
        wanted = (labels or {}).items()
        return [
            s for s in self._evidence(run_id, "counters")
            if (name is None or s.name == name) and wanted <= s.labels.items()
        ]

    def logs(
        self,
        run_id: str,
        service: str | None = None,
        contains: str | None = None,
        trace_id: str | None = None,
        limit: int | None = 20,
    ) -> list[LogLine]:
        found = [
            line for line in self._evidence(run_id, "logs")
            if (service is None or line.service == service)
            and (contains is None or contains in line.message)
            and (trace_id is None or line.trace_id == trace_id)
        ]
        return found[:limit]

    def spans(self, run_id: str) -> list[TraceSpan]:
        return self._evidence(run_id, "spans")

    def trace(self, run_id: str, trace_id: str) -> list[TraceSpan]:
        return [span for span in self.spans(run_id) if span.trace_id == trace_id]

    def revisions(self, run_id: str, path: str | None = None) -> list[ConfigRevision]:
        return [r for r in self._evidence(run_id, "revisions") if path is None or r.path == path]

    def changes(
        self, run_id: str, since: datetime | None = None, sources: Sequence[ChangeSource] | None = None
    ) -> list[ChangeEvent]:
        return [
            c for c in self._evidence(run_id, "changes")
            if (since is None or c.at >= since) and (sources is None or c.source in sources)
        ]

    def evidence_bundle(self, run_id: str) -> EvidenceBundle:
        return EvidenceBundle(run_id=run_id, **{kind: self._evidence(run_id, kind) for kind in _RECORDS})

    # ------------------------------------------------------------------- history (AuditStore port)

    def append(self, event: HistoryEvent, tx: sqlite3.Connection | None = None) -> HistoryEvent:
        with self._write(tx) as db:
            cursor = db.execute(
                "INSERT INTO events (event_type, entity_type, entity_id, incident_id, actor, role, at, note, "
                "before, after, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (event.event_type.value, event.entity_type, event.entity_id, event.incident_id, event.actor,
                 event.role, event.at.isoformat(), event.note, _dumps(event.before), _dumps(event.after),
                 _dumps(event.data)),
            )
            event.seq = cursor.lastrowid
            for subscriber in self.subscribers:  # observers, in the event's own transaction
                subscriber(event, db)
        return event

    def _events(self, column: str, value: str) -> list[HistoryEvent]:
        # `column` is one of two fixed names below, never user input
        return [
            HistoryEvent(
                event_type=EventType(row["event_type"]),
                entity_type=row["entity_type"],
                entity_id=row["entity_id"],
                incident_id=row["incident_id"],
                actor=row["actor"],
                role=row["role"],
                at=_time(row["at"]),
                note=row["note"],
                before=json.loads(row["before"]),
                after=json.loads(row["after"]),
                data=json.loads(row["data"]),
                seq=row["seq"],
            )
            for row in self._rows(f"SELECT * FROM events WHERE {column} = ? ORDER BY seq", (value,))
        ]

    def history(self, entity_id: str) -> list[HistoryEvent]:
        return self._events("entity_id", entity_id)

    def incident_events(self, incident_id: str) -> list[HistoryEvent]:
        return self._events("incident_id", incident_id)

    # ------------------------------------------------------------------- worker jobs

    def enqueue_job(self, kind: str, run_id: str, at: datetime, tx: sqlite3.Connection | None = None) -> int:
        with self._write(tx) as db:
            return db.execute(
                "INSERT INTO jobs (kind, run_id, status, created_at) VALUES (?, ?, 'queued', ?)",
                (kind, run_id, at.isoformat()),
            ).lastrowid

    def claim_job(self) -> Job | None:
        with self.transaction() as db:
            row = db.execute(
                "UPDATE jobs SET status = 'running' WHERE id = "
                "(SELECT id FROM jobs WHERE status = 'queued' ORDER BY id LIMIT 1) RETURNING id, kind, run_id"
            ).fetchone()
        return Job(row["id"], row["kind"], row["run_id"]) if row else None

    def finish_job(self, job_id: int, error: str | None = None, note: str | None = None) -> None:
        with self.transaction() as db:
            db.execute(
                "UPDATE jobs SET status = ?, error = ?, note = ? WHERE id = ?",
                ("failed" if error else "done", error, note, job_id),
            )

    def requeue_running_jobs(self) -> None:
        """Called when the worker starts: whatever it was doing when it died is done again."""
        with self.transaction() as db:
            db.execute("UPDATE jobs SET status = 'queued' WHERE status = 'running'")

    # ------------------------------------------------------------------- live platform state

    def put_state(self, key: str, value: dict[str, Any], at: datetime) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO platform_state (key, value, at) VALUES (?, ?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value, at = excluded.at",
                (key, json.dumps(value), at.isoformat()),
            )

    def get_state(self, key: str) -> tuple[dict[str, Any], datetime] | None:
        rows = self._rows("SELECT value, at FROM platform_state WHERE key = ?", (key,))
        if not rows:
            return None
        return json.loads(rows[0]["value"]), datetime.fromisoformat(rows[0]["at"])

    def record_alert(self, alert: str, firing: bool, detail: str, at: datetime) -> bool:
        """Store a firing or a clearing when the state changed. True when it changed. One writer at a time."""
        state = "firing" if firing else "cleared"
        with self.transaction() as db:
            row = db.execute(
                "SELECT state FROM alert_history WHERE alert = ? ORDER BY id DESC LIMIT 1", (alert,)
            ).fetchone()
            if (row["state"] if row else "cleared") == state:
                return False
            db.execute(
                "INSERT INTO alert_history (alert, state, at, detail) VALUES (?, ?, ?, ?)",
                (alert, state, at.isoformat(), detail),
            )
            return True

    def alert_history(self, limit: int = 50) -> list[dict[str, Any]]:
        """Newest first."""
        rows = self._rows("SELECT alert, state, at, detail FROM alert_history ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]

    def events_since(self, event_type: str, since: datetime) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT incident_id, at, note, data FROM events WHERE event_type = ? AND at >= ? ORDER BY seq",
            (event_type, since.isoformat()),
        )
        return [{"incident_id": r["incident_id"], "at": r["at"], "note": r["note"], "data": json.loads(r["data"])} for r in rows]

    def job_summary(self) -> dict[str, dict[str, Any]]:
        """Jobs by status, with when the oldest of each was queued. Read by GET /platform."""
        rows = self._rows("SELECT status, COUNT(*) AS n, MIN(created_at) AS oldest FROM jobs GROUP BY status")
        return {row["status"]: {"count": row["n"], "oldest_queued_at": row["oldest"]} for row in rows}

    def job_status(self, run_id: str, kind: str = "analysis") -> str | None:
        rows = self._rows(
            "SELECT status FROM jobs WHERE run_id = ? AND kind = ? ORDER BY id DESC LIMIT 1", (run_id, kind)
        )
        return rows[0]["status"] if rows else None

    def job_reason(self, run_id: str, kind: str = "analysis") -> str | None:
        rows = self._rows(
            "SELECT COALESCE(error, note) FROM jobs WHERE run_id = ? AND kind = ? ORDER BY id DESC LIMIT 1",
            (run_id, kind),
        )
        return rows[0][0] if rows else None

    # ------------------------------------------------------------------- incidents (a projection of the events)

    def insert_incident(self, incident: IncidentDetail, tx: sqlite3.Connection) -> None:
        tx.execute(
            "INSERT INTO incidents (id, run_id, status, severity, service, version, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (incident.id, incident.run_id, incident.status.value, incident.severity.level.value, incident.service,
             incident.version, _dumps(incident)),
        )

    def incident(self, incident_id: str) -> dict[str, Any] | None:
        """The JSON shape of PLAN.md section 7.3."""
        rows = self._rows("SELECT data FROM incidents WHERE id = ?", (incident_id,))
        return json.loads(rows[0]["data"]) if rows else None

    def incidents(
        self, status: str | None = None, severity: str | None = None, service: str | None = None
    ) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT data FROM incidents WHERE (?1 IS NULL OR status = ?1) AND (?2 IS NULL OR severity = ?2) "
            "AND (?3 IS NULL OR service = ?3) ORDER BY rowid DESC",
            (status, severity, service),
        )
        return [json.loads(row["data"]) for row in rows]

    def incident_ids(self, run_id: str, tx: sqlite3.Connection | None = None) -> list[str]:
        sql = "SELECT id FROM incidents WHERE run_id = ? ORDER BY rowid"
        rows = tx.execute(sql, (run_id,)).fetchall() if tx else self._rows(sql, (run_id,))
        return [row["id"] for row in rows]

    def evidence(self, run_id: str, evidence_id: str) -> Any | None:
        """One record of one run by its id, or None. IDs mean nothing outside their run."""
        rows = self._rows(
            "SELECT kind, data FROM records WHERE run_id = ? AND id = ? ORDER BY position LIMIT 1",
            (run_id, evidence_id),
        )
        if rows:
            return _record(_RECORDS[rows[0]["kind"]], rows[0]["data"])
        rows = self._rows("SELECT * FROM requests WHERE run_id = ? AND id = ? LIMIT 1", (run_id, evidence_id))
        return self._request(rows[0]) if rows else None

    def update_incident(self, incident: dict[str, Any], tx: sqlite3.Connection) -> None:
        tx.execute(
            "UPDATE incidents SET status = ?, severity = ?, service = ?, version = ?, data = ? WHERE id = ?",
            (incident["status"], incident["severity"]["level"], incident["service"], incident["version"],
             json.dumps(incident, ensure_ascii=False), incident["id"]),
        )

    # ------------------------------------------------------------------- notifications (written by the notifier)

    def notifications(self, since: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as db:
            return notifier.notifications(db, since, limit)

    def notification(self, notification_id: str, tx: sqlite3.Connection | None = None) -> dict[str, Any] | None:
        if tx is not None:
            return notifier.notification(tx, notification_id)
        with self._connect() as db:
            return notifier.notification(db, notification_id)

    # ------------------------------------------------------------------- settings changed through the API

    def get_setting(self, key: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(rows[0]["value"]) if rows else None

    def put_setting(self, key: str, value: dict[str, Any], tx: sqlite3.Connection) -> None:
        tx.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    # ------------------------------------------------------------------- action outbox

    def idempotency(self, key: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM outbox WHERE idempotency_key = ?", (key,))
        return dict(rows[0]) if rows else None

    def add_to_outbox(
        self, key: str, body_hash: str, incident_id: str, plan_id: str, action_id: str, actor: str, role: str,
        tx: sqlite3.Connection,
    ) -> None:
        tx.execute(
            "INSERT INTO outbox (idempotency_key, body_hash, incident_id, plan_id, action_id, actor, role) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (key, body_hash, incident_id, plan_id, action_id, actor, role),
        )

    def agent_runs_since(self, since: datetime) -> int:
        """How many fixes the agent has started on its own since then."""
        [row] = self._rows(
            "SELECT COUNT(*) AS n FROM events WHERE event_type = 'status_changed' AND role = 'auto_agent' "
            "AND json_extract(data, '$.trigger') = 'plan_ready' AND at >= ?",
            (since.isoformat(),),
        )
        return row["n"]

    def next_in_outbox(self) -> dict[str, Any] | None:
        """The oldest pending action. It stays pending until its effect is committed."""
        rows = self._rows("SELECT * FROM outbox WHERE status = 'pending' ORDER BY id LIMIT 1")
        return dict(rows[0]) if rows else None

    def outbox_pending(self, item_id: int, tx: sqlite3.Connection) -> bool:
        return tx.execute("SELECT 1 FROM outbox WHERE id = ? AND status = 'pending'", (item_id,)).fetchone() is not None

    def finish_outbox(self, item_id: int, tx: sqlite3.Connection, status: str = "done") -> None:
        tx.execute("UPDATE outbox SET status = ? WHERE id = ?", (status, item_id))

    def cancel_outbox(self, incident_id: str, tx: sqlite3.Connection) -> list[str]:
        """Cancel what is queued for this incident and has not run. Returns those action IDs."""
        waiting = "incident_id = ? AND status = 'pending'"
        action_ids = [
            row["action_id"] for row in tx.execute(f"SELECT action_id FROM outbox WHERE {waiting}", (incident_id,))
        ]
        tx.execute(f"UPDATE outbox SET status = 'cancelled' WHERE {waiting}", (incident_id,))
        return action_ids
