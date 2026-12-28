-- Phase 4: every prediction the live service makes, kept so it can be scored once the 30 minutes have passed.
-- For a database made before this file existed:
--   docker compose exec -T db psql -U bixi < sql/002_predictions.sql

CREATE TABLE IF NOT EXISTS predictions (
  station_id     TEXT NOT NULL,
  predicted_at   TIMESTAMPTZ NOT NULL,  -- time of the snapshot the prediction is based on
  bikes          SMALLINT NOT NULL,
  ebikes         SMALLINT NOT NULL,
  docks          SMALLINT NOT NULL,
  empty_prob     REAL NOT NULL,
  full_prob      REAL NOT NULL,
  model_version  TEXT NOT NULL,
  PRIMARY KEY (station_id, predicted_at)
);

CREATE INDEX IF NOT EXISTS predictions_predicted_at_idx ON predictions (predicted_at);
