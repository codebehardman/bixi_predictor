# BIXI Station Predictor

Predicts whether each BIXI Montréal station will be **empty** (no bikes) or **full** (no docks)
30 minutes from now, served through an API and a live map.

> Work in progress. Status: the collector runs, and the snapshots, stations and 2025 trips are in Postgres.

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
python -m ingest.load_stations         # load station names, locations and capacities
python -m ingest.load_trips data/trips/2025.zip   # load one season of trips
python -m ingest.load_snapshots        # load snapshots into station_status (idempotent)
pytest && ruff check .
```

Snapshots collected elsewhere (e.g. the GCP collector) can be copied into `data/snapshots/`;
the loader skips files it has already loaded.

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

_Still to come: model against baselines, and the database benchmark._
