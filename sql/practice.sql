-- Phase 1.7: 10 practice queries.
-- Run with: docker compose exec -T db psql -U bixi < sql/practice.sql
--
-- Times are stored in UTC. AT TIME ZONE 'America/Montreal' gives the local time a rider would see.
-- Average durations leave out trips under 1 minute or over 24 hours (false starts and lost bikes).

\timing on
SET work_mem = '256MB';  -- lets the big sorts run in memory instead of on disk

\echo Q1. Trips per month, with the total on the last line.
-- ROLLUP adds one extra row that sums all the groups.
SELECT to_char(started_at AT TIME ZONE 'America/Montreal', 'YYYY-MM') AS month,
       count(*) AS trips
FROM trips
GROUP BY ROLLUP (1)
ORDER BY 1 NULLS LAST;

\echo Q2. The 10 busiest start stations.
SELECT start_station, count(*) AS departures
FROM trips
GROUP BY start_station
ORDER BY departures DESC
LIMIT 10;

\echo Q3. Average trip duration by hour of day.
SELECT extract(hour FROM started_at AT TIME ZONE 'America/Montreal')::int AS hour,
       round(avg(extract(epoch FROM ended_at - started_at)) / 60, 1) AS avg_minutes
FROM trips
WHERE ended_at - started_at BETWEEN interval '1 minute' AND interval '24 hours'
GROUP BY 1
ORDER BY 1;

\echo Q4. Average trips per hour, weekdays against weekends.
-- Divide by the number of days of each kind, because there are more weekdays than weekend days.
WITH local AS (
  SELECT started_at AT TIME ZONE 'America/Montreal' AS t FROM trips
), hourly AS (
  SELECT t::date AS day, extract(hour FROM t)::int AS hour, count(*) AS trips
  FROM local
  GROUP BY 1, 2
), days AS (
  SELECT count(DISTINCT day) FILTER (WHERE extract(isodow FROM day) < 6) AS weekdays,
         count(DISTINCT day) FILTER (WHERE extract(isodow FROM day) >= 6) AS weekend_days
  FROM hourly
)
SELECT hour,
       round(coalesce(sum(trips) FILTER (WHERE extract(isodow FROM day) < 6), 0) / max(weekdays)) AS weekday,
       round(coalesce(sum(trips) FILTER (WHERE extract(isodow FROM day) >= 6), 0) / max(weekend_days)) AS weekend
FROM hourly CROSS JOIN days
GROUP BY hour
ORDER BY hour;

\echo Q5. JOIN: departures with station coordinates.
-- station_map turns the trip file's station name into a live station id. LEFT JOIN keeps unmatched trips.
SELECT t.started_at, t.start_station, s.station_id, s.lat, s.lon
FROM trips t
LEFT JOIN station_map m ON m.trip_name = t.start_station
LEFT JOIN stations s USING (station_id)
ORDER BY t.started_at
LIMIT 10;

\echo Q6. Net flow per station per hour of day: the 10 strongest drains and fills.
-- Each trip is -1 bike where it starts and +1 where it ends. Negative means the station empties.
WITH moves AS (
  SELECT start_station AS station, started_at AS at, -1 AS bikes FROM trips WHERE start_station IS NOT NULL
  UNION ALL
  SELECT end_station, ended_at, 1 FROM trips WHERE end_station IS NOT NULL
), flow AS (
  SELECT station, extract(hour FROM at AT TIME ZONE 'America/Montreal')::int AS hour, sum(bikes) AS net
  FROM moves
  GROUP BY 1, 2
)
(SELECT * FROM flow ORDER BY net LIMIT 5)
UNION ALL
(SELECT * FROM flow ORDER BY net DESC LIMIT 5)
ORDER BY net;

\echo Q7. Window function: the top 3 stations in each month.
WITH monthly AS (
  SELECT date_trunc('month', started_at AT TIME ZONE 'America/Montreal')::date AS month,
         start_station,
         count(*) AS departures
  FROM trips
  GROUP BY 1, 2
), ranked AS (
  SELECT *, rank() OVER (PARTITION BY month ORDER BY departures DESC) AS place
  FROM monthly
)
SELECT * FROM ranked WHERE place <= 3 ORDER BY month, place;

\echo Q8. LAG: change in bikes since the last report.
SELECT station_id, reported_at, bikes_available,
       bikes_available - lag(bikes_available) OVER (PARTITION BY station_id ORDER BY reported_at) AS change
FROM station_status
WHERE station_id = '3'
ORDER BY reported_at DESC
LIMIT 10;

\echo Q9. Gaps and islands: the 10 stations that spent the most time empty.
-- 1. Mark each report where "empty" differs from the report before it. That starts a new island.
-- 2. A running total of the marks numbers the islands.
-- 3. An empty island lasts until the first report of the next island.
WITH marked AS (
  SELECT station_id, reported_at, bikes_available = 0 AS is_empty,
         (bikes_available = 0) IS DISTINCT FROM
           lag(bikes_available = 0) OVER (PARTITION BY station_id ORDER BY reported_at) AS starts_island
  FROM station_status
  WHERE reported_at >= '2026-10-08'
), numbered AS (
  SELECT *, count(*) FILTER (WHERE starts_island) OVER (PARTITION BY station_id ORDER BY reported_at) AS island
  FROM marked
), islands AS (
  SELECT station_id, is_empty, min(reported_at) AS began
  FROM numbered
  GROUP BY station_id, island, is_empty
), lasting AS (
  SELECT *, lead(began) OVER (PARTITION BY station_id ORDER BY began) AS ended
  FROM islands
)
SELECT s.name,
       count(*) AS times_empty,
       round(sum(extract(epoch FROM ended - began)) / 3600, 1) AS hours_empty,
       round(max(extract(epoch FROM ended - began)) / 3600, 1) AS longest_hours
FROM lasting JOIN stations s USING (station_id)
WHERE is_empty AND ended IS NOT NULL
GROUP BY s.station_id
ORDER BY hours_empty DESC
LIMIT 10;

\echo Q10. EXPLAIN ANALYZE: count one day of trips. See the README for the times without an index.
EXPLAIN ANALYZE
SELECT count(*) FROM trips WHERE started_at >= '2025-07-15' AND started_at < '2025-07-16';
