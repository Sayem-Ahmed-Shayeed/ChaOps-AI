-- Tables for what exists today. Incidents, plans, actions, outbox and the rest are added
-- together with the code that writes them.

CREATE TABLE IF NOT EXISTS sequences (name TEXT PRIMARY KEY, value INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, data TEXT NOT NULL, extras TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS requests (
    run_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    id TEXT NOT NULL,
    ts TEXT NOT NULL,
    route TEXT NOT NULL,
    service TEXT NOT NULL,
    outcome TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    is_canary INTEGER NOT NULL,
    mesh_rejected INTEGER NOT NULL,
    latency_ms REAL,
    phase TEXT NOT NULL,
    PRIMARY KEY (run_id, position)
);

-- Metrics, logs, spans, revisions, changes and counters. IDs repeat across runs.
CREATE TABLE IF NOT EXISTS records (
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    position INTEGER NOT NULL,
    id TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (run_id, kind, position)
);

CREATE TABLE IF NOT EXISTS rejected_records (
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    position INTEGER NOT NULL,
    reason TEXT NOT NULL,
    raw TEXT NOT NULL
);

-- Append-only history. The triggers refuse any change.
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    incident_id TEXT,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    at TEXT NOT NULL,
    note TEXT NOT NULL,
    before TEXT NOT NULL,
    after TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_entity ON events (entity_id);
CREATE INDEX IF NOT EXISTS events_by_incident ON events (incident_id);

CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;

CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    error TEXT,
    note TEXT  -- why the analysis ended without an incident
);

-- The incident as the API returns it, plus the columns we filter on.
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    severity TEXT NOT NULL,
    service TEXT NOT NULL,
    version INTEGER NOT NULL,
    data TEXT NOT NULL
);

-- Values changed through the API. They win over the config files.
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Actions waiting for the worker. The unique key is the idempotency guarantee, shared by every API copy.
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT NOT NULL UNIQUE,
    body_hash TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    action_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
);

-- Live facts the worker shares with every API copy: its heartbeat and the AI breaker. One row per key.
CREATE TABLE IF NOT EXISTS platform_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, at TEXT NOT NULL);

-- Every firing and clearing of the platform's own alerts (R13), oldest first.
CREATE TABLE IF NOT EXISTS alert_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert TEXT NOT NULL,
    state TEXT NOT NULL,  -- firing or cleared
    at TEXT NOT NULL,
    detail TEXT NOT NULL
);

-- Messages for a person: the on-call phone and the web inbox (signature move 8). The notifier writes one
-- when an event needs a human, in the same transaction as the event (outbox), so none is lost or doubled.
CREATE TABLE IF NOT EXISTS notifications (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_seq INTEGER UNIQUE,
    incident_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    data TEXT NOT NULL,
    at TEXT NOT NULL,
    reply TEXT
);
