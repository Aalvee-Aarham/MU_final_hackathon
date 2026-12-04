-- Stream 3A (durable core). Additive only: 001 is never edited once applied. Apply in order with
--   uv run python -m ops.entrypoints.cli migrate        (reads DATABASE_URL)
CREATE TABLE IF NOT EXISTS schema_migrations (
  version    TEXT PRIMARY KEY,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- The demo role that issued each event (D21); the actor id alone does not say whether a human or the agent acted.
ALTER TABLE events ADD COLUMN IF NOT EXISTS actor_role TEXT;
CREATE INDEX IF NOT EXISTS events_type ON events (type);
CREATE INDEX IF NOT EXISTS outbox_lease ON outbox (status, lease_until);
CREATE INDEX IF NOT EXISTS incident_view_status ON incident_view (status);
