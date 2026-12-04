"""SQLite store (PLAN.md sections 6.8 and 9.3). Owner: Tomal.

Done (sqlite.py, schema.sql): runs and their records, rejected records, append-only events,
analysis jobs, transactions. It implements the AuditStore port and the telemetry query ports.

TODO(Tomal), each added with the code that writes it:
- Tables: incidents (with a `version` column), plans, actions, approvals, verifications, outbox,
  idempotency keys (unique index), settings, notifications, agent_steps.
- A test that rebuilds the state tables from the events.
"""
