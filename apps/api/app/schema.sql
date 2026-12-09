BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS incidents (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    service TEXT NOT NULL,
    description TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL,
    impact_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    resolved_at TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    scenario_slug TEXT,
    scenario_step INTEGER,
    scenario_started_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT
);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    public_ref TEXT NOT NULL,
    type TEXT NOT NULL,
    service TEXT NOT NULL,
    source TEXT NOT NULL,
    summary TEXT NOT NULL,
    content TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    supersedes_id TEXT,
    released_step INTEGER,
    UNIQUE (incident_id, public_ref),
    UNIQUE (incident_id, id),
    FOREIGN KEY (incident_id, supersedes_id) REFERENCES evidence(incident_id, id)
);
CREATE INDEX IF NOT EXISTS evidence_by_occurrence
    ON evidence(incident_id, occurred_at, recorded_at, public_ref);

CREATE TABLE IF NOT EXISTS timeline (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    type TEXT NOT NULL,
    actor TEXT NOT NULL,
    source TEXT NOT NULL,
    description TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    evidence_id TEXT,
    FOREIGN KEY (incident_id, evidence_id) REFERENCES evidence(incident_id, id)
);
CREATE INDEX IF NOT EXISTS timeline_by_occurrence ON timeline(incident_id, occurred_at, recorded_at);

CREATE TABLE IF NOT EXISTS audit (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    actor TEXT NOT NULL,
    event_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    reason TEXT,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_by_incident ON audit(incident_id, occurred_at, id);

CREATE TABLE IF NOT EXISTS snapshots (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    incident_version INTEGER NOT NULL,
    canonical_json TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (incident_id, id)
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    snapshot_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'queued', 'running', 'completed', 'partial', 'failed', 'cancelled',
        'interrupted', 'budget_exceeded'
    )),
    kind TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    idempotency_key TEXT,
    request_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    lease_until TEXT,
    active_role TEXT,
    error_code TEXT,
    UNIQUE (incident_id, idempotency_key),
    FOREIGN KEY (incident_id, snapshot_id) REFERENCES snapshots(incident_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run_per_incident
    ON runs(incident_id) WHERE status IN ('queued', 'running');
CREATE UNIQUE INDEX IF NOT EXISTS one_running_job ON runs((1)) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS runs_by_incident ON runs(incident_id, created_at DESC, id);

CREATE TABLE IF NOT EXISTS agent_results (
    run_id TEXT NOT NULL REFERENCES runs(id),
    role TEXT NOT NULL,
    status TEXT NOT NULL,
    output_json TEXT,
    duration_ms INTEGER NOT NULL,
    error_code TEXT,
    PRIMARY KEY (run_id, role)
);

CREATE TABLE IF NOT EXISTS tool_events (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id),
    role TEXT NOT NULL,
    name TEXT NOT NULL,
    args_json TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT,
    duration_ms INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tool_events_by_run ON tool_events(run_id, number);

PRAGMA user_version=1;
COMMIT;
