# ADR 4: An append-only event history and an outbox on SQLite

- Status: accepted
- Owner: Tomal
- Date: 4 December 2026

## Context

The statement requires an audit trail, exactly-once actions, a state that survives a restart, and two API copies behind a load balancer. The demo runs on one laptop.

## Decision

One SQLite file in WAL mode is shared by both API copies and the worker. `events` is append-only and nothing in it is updated or deleted. State tables are projections written in the same transaction, and a test rebuilds them from the events. An action is written together with an outbox row and the worker runs it, so no fix runs inside an API request. A unique index on the idempotency key makes a replay return the original outcome.

## Consequences

To be completed: what happened when we killed the worker and one API copy mid-incident.
