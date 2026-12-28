-- Phase 2.4: data quality checks.
-- Run with: docker compose exec -T db psql -U bixi < sql/quality.sql

SET work_mem = '256MB';

\echo Trips: missing ends and odd durations.
SELECT count(*) AS trips,
       count(*) FILTER (WHERE end_station IS NULL) AS no_end_station,
       count(*) FILTER (WHERE ended_at <= started_at) AS zero_or_negative,
       count(*) FILTER (WHERE ended_at - started_at < interval '1 minute') AS under_1_min,
       count(*) FILTER (WHERE ended_at - started_at > interval '24 hours') AS over_24_h
FROM trips;

\echo Trips: exact duplicates.
-- Copies share a start time, so find repeated start times first. A temporary table with ANALYZE
-- tells Postgres how many there are, and without that it picks a very slow plan.
CREATE TEMP TABLE repeated AS SELECT started_at FROM trips GROUP BY started_at HAVING count(*) > 1;
ANALYZE repeated;
SELECT coalesce(sum(n - 1), 0) AS extra_copies
FROM (
  SELECT count(*) AS n
  FROM trips JOIN repeated USING (started_at)
  GROUP BY started_at, start_station, end_station, ended_at
  HAVING count(*) > 1
) d;

\echo Trips: share of starts and ends that match a live station.
WITH ends AS (
  SELECT 'start' AS side, start_station AS name, count(*) AS n FROM trips GROUP BY 2
  UNION ALL
  SELECT 'end', end_station, count(*) FROM trips WHERE end_station IS NOT NULL GROUP BY 2
)
SELECT side, sum(n) AS total, coalesce(sum(n) FILTER (WHERE m.station_id IS NULL), 0) AS unmatched,
       round(100 * sum(n) FILTER (WHERE m.station_id IS NOT NULL) / sum(n), 1) AS pct_matched
FROM ends LEFT JOIN station_map m ON m.trip_name = ends.name
GROUP BY side
ORDER BY side DESC;

\echo Trips: how many the model can use, by year.
SELECT extract(year FROM started_at AT TIME ZONE 'America/Montreal')::int AS year, model_use, count(*) AS trips,
       round(100 * count(*) / sum(count(*)) OVER (PARTITION BY extract(year FROM started_at AT TIME ZONE 'America/Montreal')::int), 1) AS pct
FROM trips_marked
GROUP BY 1, 2
ORDER BY 1, 3 DESC;

\echo Stations: missing capacity, and ids in the live feed with no details.
SELECT count(*) AS stations,
       count(*) FILTER (WHERE coalesce(capacity, 0) = 0) AS no_capacity,
       (SELECT count(*) FROM (SELECT DISTINCT station_id FROM station_status
                              EXCEPT SELECT station_id FROM stations) x) AS ids_without_details
FROM stations;

\echo Snapshots: the longest gaps between files. The file name is the feed time in epoch seconds.
WITH files AS (
  SELECT to_timestamp(split_part(file_name, '.', 1)::bigint) AS at
  FROM loaded_files
  WHERE file_name LIKE '%.json.gz'
), gaps AS (
  SELECT at, lead(at) OVER (ORDER BY at) - at AS gap FROM files
)
SELECT at AS gap_starts, gap FROM gaps ORDER BY gap DESC NULLS LAST LIMIT 5;

\echo Snapshots: impossible counts. Duplicates cannot occur, because of the primary key.
SELECT count(*) AS reports,
       count(*) FILTER (WHERE bikes_available < 0 OR docks_available < 0) AS negative,
       count(*) FILTER (WHERE bikes_available + docks_available > capacity) AS above_capacity,
       count(*) FILTER (WHERE NOT is_renting) AS not_renting
FROM station_status LEFT JOIN stations USING (station_id);

\echo Weather: hours missing between the first and the last.
SELECT count(*) AS hours, min(observed_at) AS first, max(observed_at) AS last,
       extract(epoch FROM max(observed_at) - min(observed_at)) / 3600 + 1 - count(*) AS missing
FROM weather_hourly;
