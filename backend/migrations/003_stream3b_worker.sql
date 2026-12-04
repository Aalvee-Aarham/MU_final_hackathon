-- Stream 3B (worker, alerts, notify). Additive only; applied by `uv run python -m ops.entrypoints.cli migrate`.
-- Local notification inbox (adapters/notify): publish is idempotent on its key, so a retried worker step or a second
-- API watchdog never notifies twice.
CREATE TABLE IF NOT EXISTS notifications (
  key        TEXT PRIMARY KEY,
  channel    TEXT NOT NULL,
  payload    JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL
);
-- At most one firing row per alert name: two API watchdogs racing to fire the dead-man alert insert one row.
CREATE UNIQUE INDEX IF NOT EXISTS alerts_one_firing ON alerts (name) WHERE state = 'firing';
CREATE INDEX IF NOT EXISTS alerts_recent ON alerts (id DESC);
