-- Phase 3: usual trips per station, by month, weekend or not, and 10-minute slot of the local day.
-- Built from past seasons only (2023 to 2025), so it says nothing about the days the model is tested on.
-- Each matched end of a trip counts by itself. Rebuild it after you load another season:
--   docker compose exec -T db psql -U bixi < sql/flow.sql

SET work_mem = '256MB';

CREATE TEMP TABLE moves AS
WITH ends AS (
  SELECT start_station AS trip_name, started_at AT TIME ZONE 'America/Montreal' AS local, 1 AS departed
  FROM trips WHERE started_at < '2026-01-01'
  UNION ALL
  SELECT end_station, ended_at AT TIME ZONE 'America/Montreal', 0
  FROM trips WHERE ended_at < '2026-01-01'
)
SELECT m.station_id,
       local::date AS day,
       (extract(hour FROM local) * 6 + floor(extract(minute FROM local) / 10))::smallint AS slot,
       sum(departed)::int AS departures,
       sum(1 - departed)::int AS arrivals
FROM ends JOIN station_map m USING (trip_name)
WHERE m.station_id IS NOT NULL
GROUP BY 1, 2, 3;

ANALYZE moves;

BEGIN;
DROP TABLE IF EXISTS station_flow;
CREATE TABLE station_flow AS
WITH active AS (  -- days on which the station was used at all
  SELECT station_id, extract(month FROM day)::smallint AS month, extract(isodow FROM day) >= 6 AS weekend,
         count(DISTINCT day) AS days
  FROM moves GROUP BY 1, 2, 3
), totals AS (
  SELECT station_id, extract(month FROM day)::smallint AS month, extract(isodow FROM day) >= 6 AS weekend, slot,
         sum(departures) AS departures, sum(arrivals) AS arrivals
  FROM moves GROUP BY 1, 2, 3, 4
)
SELECT station_id, month, weekend, slot,
       (departures::real / days)::real AS departures,
       (arrivals::real / days)::real AS arrivals
FROM totals JOIN active USING (station_id, month, weekend);
ALTER TABLE station_flow ADD PRIMARY KEY (station_id, month, weekend, slot);
COMMIT;

SELECT count(*) AS cells, count(DISTINCT station_id) AS stations, count(DISTINCT month) AS months FROM station_flow;
