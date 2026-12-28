-- Phase 1.4: schema. Starting point from the guide.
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
  start_station  TEXT,  -- a few trips have no start or no end station
  end_station    TEXT,
  started_at     TIMESTAMPTZ NOT NULL,
  ended_at       TIMESTAMPTZ
);

ALTER TABLE trips ALTER COLUMN start_station DROP NOT NULL;  -- for databases made before this was allowed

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

-- Phase 1.8: makes queries that filter trips by time fast. See the README for the measured effect.
CREATE INDEX IF NOT EXISTS trips_started_at_idx ON trips (started_at);

-- Every trip, with the live station id of each end and a mark that says what the model can use.
-- Nothing is deleted: trips with no matching station stay in the table, marked 'none'.
-- A trip with one matched end still counts, because it changes the number of bikes at that station.
CREATE OR REPLACE VIEW trips_marked AS
SELECT t.*,
       s.station_id AS start_station_id,
       e.station_id AS end_station_id,
       CASE
         WHEN s.station_id IS NOT NULL AND e.station_id IS NOT NULL THEN 'both'
         WHEN s.station_id IS NOT NULL THEN 'start only'
         WHEN e.station_id IS NOT NULL THEN 'end only'
         ELSE 'none'
       END AS model_use
FROM trips t
LEFT JOIN station_map s ON s.trip_name = t.start_station
LEFT JOIN station_map e ON e.trip_name = t.end_station;
