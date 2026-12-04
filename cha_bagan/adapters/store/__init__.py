"""SQLite store: events, projections, outbox, jobs, idempotency keys (PLAN.md sections 6.8 and 9.3). Owner: Tomal.

TODO(Tomal):
- One database file, shared by both API copies and the worker: data/platform.db.
- WAL mode, busy_timeout 5000 ms, BEGIN IMMEDIATE for writes.
- `events` is append-only. Nothing is updated or deleted. State tables are projections written
  in the same transaction, and a test rebuilds them from the events.
- `outbox` rows are written in the same transaction as the state change they belong to.
- A unique index on `idempotency_key`. A `version` column on incidents for concurrent edits.
- Tables: runs, requests, metrics, logs, spans, revisions, changes, counters, rejected_records,
  incidents, plans, actions, approvals, verifications, events, outbox, jobs, settings,
  notifications, agent_steps.
- Implements the AuditStore port and the telemetry query ports for fixture data.
"""
