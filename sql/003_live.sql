-- Phase 6: what the server needs to run by itself.

-- Every model that has served predictions, with its warning levels and test scores.
CREATE TABLE IF NOT EXISTS model_versions (
  version     TEXT PRIMARY KEY,
  info        JSONB NOT NULL,
  started_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- How each day's stored predictions turned out. Counts, so that days can be added together.
CREATE TABLE IF NOT EXISTS live_scores (
  day                DATE NOT NULL,          -- in Montreal
  target             TEXT NOT NULL,          -- empty_in_30 or full_in_30
  model_version      TEXT NOT NULL,
  predictions        INTEGER NOT NULL,       -- with a known outcome
  happened           INTEGER NOT NULL,
  pr_auc             REAL,                   -- NULL if it never happened that day
  pr_auc_same_as_now REAL,
  brier              REAL NOT NULL,
  changes            INTEGER NOT NULL,       -- not empty (or full) then, but 30 minutes later
  warnings           INTEGER NOT NULL,
  warnings_right     INTEGER NOT NULL,       -- changes that were warned about
  PRIMARY KEY (day, target, model_version)
);

-- The last run of each scheduled job.
CREATE TABLE IF NOT EXISTS job_runs (
  job          TEXT PRIMARY KEY,
  finished_at  TIMESTAMPTZ NOT NULL,
  ok           BOOLEAN NOT NULL,
  seconds      REAL NOT NULL
);

-- Filled by sql/flow.sql where the trips are loaded, or copied from there to a server without them.
CREATE TABLE IF NOT EXISTS station_flow (
  station_id  TEXT NOT NULL,
  month       SMALLINT NOT NULL,
  weekend     BOOLEAN NOT NULL,
  slot        SMALLINT NOT NULL,
  departures  REAL,
  arrivals    REAL,
  PRIMARY KEY (station_id, month, weekend, slot)
);
