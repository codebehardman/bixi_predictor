-- Phase 1.4: schema. Starting point from the guide.
-- TODO(you): for every column, write a one-line comment saying why it has that type.
-- Times are TIMESTAMPTZ and stored in UTC; Montreal local time is only for display/features.

CREATE TABLE IF NOT EXISTS stations (
  station_id  TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  lat         DOUBLE PRECISION NOT NULL,
  lon         DOUBLE PRECISION NOT NULL,
  capacity    INTEGER
);

CREATE TABLE IF NOT EXISTS trips (
  trip_id        BIGSERIAL PRIMARY KEY,
  start_station  TEXT NOT NULL,
  end_station    TEXT,
  started_at     TIMESTAMPTZ NOT NULL,
  ended_at       TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS station_status (
  station_id        TEXT NOT NULL,
  reported_at       TIMESTAMPTZ NOT NULL,
  bikes_available   INTEGER NOT NULL,
  ebikes_available  INTEGER,
  docks_available   INTEGER NOT NULL,
  is_renting        BOOLEAN,
  PRIMARY KEY (station_id, reported_at)
);

CREATE TABLE IF NOT EXISTS weather_hourly (
  observed_at  TIMESTAMPTZ PRIMARY KEY,
  temp_c       REAL,
  precip_mm    REAL,
  wind_kmh     REAL
);

-- Phase 2.1: which snapshot files are already loaded (makes the loader idempotent).
CREATE TABLE IF NOT EXISTS loaded_files (
  file_name  TEXT PRIMARY KEY,
  loaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  row_count  INTEGER NOT NULL
);

-- Phase 1.6: trip files name stations, the live feed numbers them. This links the two.
-- station_id is NULL when nothing matches, so unmatched trips can be counted instead of vanishing.
CREATE TABLE IF NOT EXISTS station_map (
  trip_name   TEXT PRIMARY KEY,
  station_id  TEXT REFERENCES stations (station_id)
);

-- TODO(you, Phase 1.8): add the started_at index only AFTER recording the "before" EXPLAIN ANALYZE.
