# BIXI Station Predictor

Predicts whether each BIXI Montréal station will be **empty** (no bikes) or **full** (no docks)
30 minutes from now, served through an API and a live map.

> Work in progress. Status: the pipeline, model, API and live map work on one machine. It is not deployed yet.

## Layout

```
collector/  GBFS poller (poll.py) and health check (health.py)
ingest/     trip, snapshot and weather loaders; shared cleaning in clean.py
sql/        schema (001_schema.sql, auto-applied on first `docker compose up`), practice queries, quality checks, usual flow (flow.sql) and stored predictions
features/   feature building, shared by training and serving
models/     training and evaluation
api/        live predictor (predict.py) and FastAPI service (main.py)
dashboard/  React + Leaflet map
bench/      loading and API benchmarks; database benchmark to come  (Phase 5)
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

To rebuild the model and its results (about 15 minutes on an Apple M1):

```bash
docker compose exec -T db psql -U bixi < sql/flow.sql   # usual trips per station, from past seasons
python -m features.grid                # station states every 10 minutes
python -m features.dataset             # features and labels
python -m models.train autumn
python -m models.train all
python -m models.plot
```

## Run the live map

First build the model as above, then train the live version on all the data with `python -m models.train live`.
Then start the database and cache, build the page, and run three programs, each in its own terminal:

```bash
docker compose up -d db redis
docker compose exec -T db psql -U bixi < sql/002_predictions.sql   # once
(cd dashboard && npm install && npm run build)

python -m collector.poll        # saves a snapshot every 2 minutes
python -m api.predict           # predicts every station when a snapshot arrives
uvicorn api.main:app            # http://localhost:8000
```

The first hour of predictions has no full trend history, unless `data/snapshots/` already holds the last hour.

| Address | Returns |
| --- | --- |
| `/` | the map |
| `/stations` | every open station with its chance of being empty or full in 30 minutes |
| `/stations/{id}` | one station and its last 3 hours (`?hours=` up to 24) |
| `/model` | what the live model was trained on, its warning levels and its test scores |
| `/health` | 200 if the newest prediction is under 10 minutes old, otherwise 503 |
| `/docs` | generated API documentation |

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

### Predicting empty and full stations

For each station, every 10 minutes: will it be empty, or full, in 30 minutes? The model is LightGBM.
It sees the current bikes and docks, the change over the last 10, 30 and 60 minutes, the time, holidays,
the weather, the location, and the usual departures and arrivals from the 2023 to 2025 trips.

It is tested on later days than it was trained on, in two separate runs. BIXI closes most stations in
mid-November, so one test alone would describe only one kind of season.

| Run | Trained on | Tested on | Stations in the test |
| --- | --- | --- | --- |
| Autumn | 9 Oct to 4 Nov | 10 to 15 Nov | 1,085 |
| Winter | 9 Oct to 3 Dec | 16 to 27 Dec | 262 |

The days between training and testing were used to choose the number of trees and the thresholds.

**All cases.** PR-AUC, where higher is better:

| | Empty, autumn | Empty, winter | Full, autumn | Full, winter |
| --- | --- | --- | --- | --- |
| Same as now | 0.611 | 0.689 | 0.387 | 0.501 |
| Usual rate for that station and hour | 0.251 | 0.163 | 0.118 | 0.016 |
| Logistic regression | 0.721 | 0.792 | 0.534 | 0.621 |
| **LightGBM** | **0.850** | **0.871** | **0.673** | **0.723** |

**Stations about to change.** These have bikes now and are empty in 30 minutes, or have docks now and are
full in 30 minutes. "Same as now" misses all of them.

| LightGBM | Precision | Recall | PR-AUC | How often it happens |
| --- | --- | --- | --- | --- |
| Empty, autumn | 27% | 49% | 0.272 | 2.5% |
| Empty, winter | 20% | 62% | 0.237 | 1.5% |
| Full, autumn | 22% | 51% | 0.239 | 0.3% |
| Full, winter | 18% | 41% | 0.173 | 0.1% |

So in autumn the model catches about half of the stations about to run out, and about 1 warning in 4 is right.
Warning at random would be right 1 time in 40.

![Calibration: the chance the model gave against how often it happened](models/results/calibration.png)

Limits to know about:

- **"Same as now" is hard to beat with a single yes or no.** Its F1 for empty stations is 0.822 in winter, against
  0.820 for LightGBM (0.767 against 0.772 in autumn), because most empty stations stay empty. The model earns its place by giving useful
  probabilities and by catching changes.
- The model gives chances that are somewhat too high for full stations, and for empty stations in winter.
- The tests cover 6 days in autumn and 12 in winter. No spring or summer data exists yet.
- 25 stations in Sherbrooke are left out, because the weather used is Montréal's.

All scores are in `models/results/`.

### Redis cache on `/stations`

| | p50 | p95 | Requests per second |
| --- | --- | --- | --- |
| No cache, 1 client | 8.3 ms | 11.0 ms | 116 |
| Redis, 1 client | 1.9 ms | 4.0 ms | 444 |
| No cache, 8 clients | 38.5 ms | 55.9 ms | 205 |
| Redis, 8 clients | 5.0 ms | 10.7 ms | 1,358 |

Median of 3 runs of 1,000 requests, on an Apple M1 with 262 stations in the reply (54 KB). The clients ran on
the same machine, so there is no network time. Run it with `python -m bench.api_latency`.

## Data quality

Run the checks with `docker compose exec -T db psql -U bixi < sql/quality.sql`. Results on 2026-12-28:

- **Snapshots:** 58,000 files since 2026-10-08. The longest gap is 40 minutes, on the first evening. Every later gap is under 6 minutes.
- **Trips:** 39,315,529 from 2023 to 2025. 191,741 have no end station, 610,833 last under 1 minute, 11,527 last over 24 hours, and 147 are exact copies.
- **Station matching:** 83% of trip ends match a station in the live feed, by exact name or within 50 m. The rest use stations that have moved or closed.
- **Unused trips are kept, not deleted.** The view `trips_marked` labels every trip: `both` ends usable by the model, `start only`, `end only`, or `none` (3.6% of trips).
- **Station reports:** 5.4 million. About 1% show more bikes and docks than the listed capacity.
- **Weather:** no missing hours since 2023-01-01.

_Still to come: the database benchmark._
