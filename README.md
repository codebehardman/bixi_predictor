# BIXI Station Predictor

Predicts whether each BIXI Montréal station will be **empty** (no bikes) or **full** (no docks)
30 minutes from now, served through an API and a live map.

> Work in progress. Status: the data pipeline works. The model comes next.

## Layout

```
collector/  GBFS poller (poll.py) and health check (health.py)
ingest/     trip, snapshot and weather loaders; shared cleaning in clean.py
sql/        schema (001_schema.sql, auto-applied on first `docker compose up`) and practice queries
features/   feature building, shared by training and serving   (Phase 3)
models/     training and evaluation                              (Phase 3)
api/        FastAPI service                                      (Phase 4)
dashboard/  React + Leaflet map                                  (Phase 4)
bench/      database benchmark                                   (Phase 5)
tests/
```

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env
docker compose up -d db                # Postgres 16 on localhost:5432
python -m collector.poll               # collect snapshots into data/snapshots/
python -m collector.health             # snapshots in the last 24h + longest gap
python -m ingest.run                   # load new stations, snapshots and weather (safe to repeat)
python -m ingest.load_trips data/trips/2023.zip data/trips/2024.zip data/trips/2025.zip   # from bixi.com/en/open-data
pytest && ruff check .
```

Snapshots collected elsewhere (e.g. the GCP collector) can be copied into `data/snapshots/`;
the loader skips files it has already loaded. To copy them automatically, set `BIXI_SNAPSHOT_SOURCE`
(see `.env.example`) before you run `ingest.run`.

## Data sources and credit

- Trip history and live station status (GBFS): **BIXI Montréal**, open data under Creative Commons Attribution.
  https://bixi.com/en/open-data
- Weather: [Open-Meteo](https://open-meteo.com).

## Results

### Loading 100,000 trips into Postgres

| Method | Time | Rows per second |
| --- | --- | --- |
| One `INSERT` per row | 60.83 s | 1,644 |
| `executemany` | 4.67 s | 21,410 |
| `COPY` | 0.95 s | 105,625 |

Median of 3 runs on an Apple M1 with 8 GB of memory, with Postgres 16 in Docker.
Run it with `python -m bench.copy_vs_insert data/trips/2025.zip`.

### An index on trip start time

Counting one day of trips in a table of 14.2 million (2025 only):

| | Plan | Time |
| --- | --- | --- |
| No index | Parallel sequential scan | 1,588 ms |
| B-tree index on `started_at` | Index-only scan | 14.6 ms |

Median of 4 runs. The index takes 305 MB and 8 seconds to build.

## Data quality

Run the checks with `docker compose exec -T db psql -U bixi < sql/quality.sql`. Results on 2026-12-28:

- **Snapshots:** 58,000 files since 2026-10-08. The longest gap is 40 minutes, on the first evening. Every later gap is under 6 minutes.
- **Trips:** 39,315,529 from 2023 to 2025. 191,741 have no end station, 610,833 last under 1 minute, 11,527 last over 24 hours, and 147 are exact copies.
- **Station matching:** 83% of trip ends match a station in the live feed, by exact name or within 50 m. The rest use stations that have moved or closed.
- **Unused trips are kept, not deleted.** The view `trips_marked` labels every trip: `both` ends usable by the model, `start only`, `end only`, or `none` (3.6% of trips).
- **Station reports:** 5.4 million. About 1% show more bikes and docks than the listed capacity.
- **Weather:** no missing hours since 2023-01-01.

_Still to come: model against baselines, and the database benchmark._
