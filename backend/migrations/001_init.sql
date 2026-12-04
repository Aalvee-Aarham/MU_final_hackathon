-- plan.md §6. Owned by the integrator (stream 3). Apply: psql "$DATABASE_URL" -f backend/migrations/001_init.sql
CREATE TABLE IF NOT EXISTS events (
  global_seq     BIGSERIAL PRIMARY KEY,
  stream_id      TEXT NOT NULL,
  version        INT  NOT NULL,
  event_id       UUID NOT NULL UNIQUE,
  type           TEXT NOT NULL,
  actor          TEXT NOT NULL,
  occurred_at    TIMESTAMPTZ NOT NULL,
  recorded_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  payload        JSONB NOT NULL,
  schema_version INT NOT NULL DEFAULT 1,
  causation_id   UUID,
  correlation_id UUID,
  UNIQUE (stream_id, version)
);
CREATE TABLE IF NOT EXISTS outbox (
  id           BIGSERIAL PRIMARY KEY,
  event_id     UUID NOT NULL REFERENCES events(event_id),
  kind         TEXT NOT NULL,
  payload      JSONB NOT NULL,
  status       TEXT NOT NULL DEFAULT 'pending',
  attempts     INT NOT NULL DEFAULT 0,
  lease_owner  TEXT,
  lease_until  TIMESTAMPTZ,
  available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  receipt      JSONB
);
CREATE INDEX IF NOT EXISTS outbox_ready ON outbox (status, available_at);
CREATE TABLE IF NOT EXISTS idempotency (
  scope TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL,
  result JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (scope, key)
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, source TEXT, reading TEXT, seed INT, fixture_sha256 TEXT,
  time_offsets JSONB, started_at TIMESTAMPTZ, status TEXT
);
CREATE TABLE IF NOT EXISTS request_rows (
  run_id TEXT, row_no INT, ts TIMESTAMPTZ, route TEXT, service TEXT, outcome TEXT,
  attempt INT, is_canary BOOL, mesh_rejected BOOL, latency_ms INT,
  PRIMARY KEY (run_id, row_no)
);
CREATE TABLE IF NOT EXISTS observations (
  id TEXT PRIMARY KEY, run_id TEXT, kind TEXT, source TEXT, fingerprint TEXT,
  observed_at TIMESTAMPTZ, normalized JSONB, raw JSONB, provenance TEXT,
  UNIQUE (run_id, kind, fingerprint)
);
CREATE TABLE IF NOT EXISTS counter_points (
  run_id TEXT, series_id TEXT, i INT, ts TIMESTAMPTZ, value DOUBLE PRECISION NULL,
  PRIMARY KEY (run_id, series_id, i)
);
CREATE TABLE IF NOT EXISTS incident_view (
  incident_id TEXT PRIMARY KEY, status TEXT, severity TEXT, doc JSONB NOT NULL, last_seq BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS config_versions (
  id SERIAL PRIMARY KEY, kind TEXT, body JSONB, created_by TEXT, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS corrections (
  id TEXT PRIMARY KEY, key JSONB NOT NULL, incident_id TEXT, before JSONB, after JSONB,
  rationale TEXT, actor TEXT, created_at TIMESTAMPTZ, version INT, active BOOL
);
CREATE TABLE IF NOT EXISTS alerts (
  id BIGSERIAL PRIMARY KEY, name TEXT, state TEXT, fired_at TIMESTAMPTZ, cleared_at TIMESTAMPTZ, evidence JSONB
);
CREATE TABLE IF NOT EXISTS control (key TEXT PRIMARY KEY, value JSONB, version INT);
CREATE TABLE IF NOT EXISTS heartbeats (component TEXT PRIMARY KEY, instance TEXT, beat_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS action_quota (hour_bucket TIMESTAMPTZ PRIMARY KEY, executed INT NOT NULL DEFAULT 0);
