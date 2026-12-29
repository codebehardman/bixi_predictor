# BIXI Station Predictor

Predicts whether each BIXI Montréal station will be **empty** (no bikes) or **full** (no docks)
30 minutes from now, served through an API and a live map.

> The live map runs in your browser: **https://codebehardman.github.io/bixi_predictor/**

## Layout

```
collector/  GBFS poller (poll.py) and health check (health.py)
ingest/     trip, snapshot and weather loaders; shared cleaning in clean.py
sql/        schema (001_schema.sql, auto-applied on first `docker compose up`), practice queries, quality checks, usual flow (flow.sql) and stored predictions
features/   feature building, shared by training and serving
models/     training and evaluation
api/        live predictor (predict.py) and FastAPI service (main.py)
dashboard/  React + Leaflet map; src/browser/ runs the model in the page, for the version without a server
bench/      benchmarks: databases (run.py), loading and API
jobs/       scheduled work: hourly update, daily scores, weekly retraining (Phase 6)
docs/       how to put it on a server (deploy.md)
tests/
```

## Run it on your computer

You need Python 3.12 or newer (tested with 3.14), Node.js, and Docker Desktop, which must be running. Everything together takes about
2 GB of disk space.

```bash
git clone https://github.com/codebehardman/bixi_predictor.git && cd bixi_predictor
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python -m jobs.local            # http://localhost:8000, Ctrl-C stops it
```

The first start downloads the trained model (21 MB) and builds the page. Then four programs run: `collector.poll` (saves
a snapshot every 2 minutes), `api.predict` (predicts every station when a snapshot arrives), `jobs.schedule` (updates the
data, scores old predictions, retrains) and the API. On the map you can search for a station, and names appear when you
zoom in. The first hour of predictions has no full trend history.

To remove it, run `docker compose down -v`, which also deletes its database, and then delete the folder.

| Address | Returns |
| --- | --- |
| `/` | the map |
| `/stations` | every open station with its chance of being empty or full in 30 minutes |
| `/stations/{id}` | one station and its last 3 hours (`?hours=` up to 24) |
| `/model` | what the live model was trained on, its warning levels and its test scores |
| `/health` | 200 if the newest prediction is under 10 minutes old, otherwise 503 |
| `/docs` | generated API documentation |

## Rebuild the model

The snapshots since October 2026 cannot be downloaded from BIXI, so they are kept in this repository's
[releases](https://github.com/codebehardman/bixi_predictor/releases) (660 MB). The trip files are on BIXI's
[open data page](https://bixi.com/en/open-data). This needs about 12 GB of disk space.

```bash
mkdir -p data && curl -L https://github.com/codebehardman/bixi_predictor/releases/download/data-2026-12-28/snapshots-2026-12-28.tar | tar -x -C data
docker compose up -d --wait db
python -m ingest.run                   # stations, snapshots and weather (safe to repeat)
python -m ingest.load_trips data/trips/2023.zip data/trips/2024.zip data/trips/2025.zip
docker compose exec -T db psql -U bixi < sql/flow.sql   # usual trips per station, from past seasons
python -m features.grid                # station states every 10 minutes
python -m features.dataset             # features and labels
python -m models.train autumn
python -m models.train all
python -m models.plot
python -m models.train live            # the model that serves, trained on all the data
pytest && ruff check .
```

The steps from `flow.sql` on take about 15 minutes on an Apple M1. Do not run `flow.sql` without the trips: it replaces the
usual trips with an empty table.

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

## The public map, without a server

The same map can run as a plain web page on GitHub Pages, which is free. The page reads the live BIXI and weather feeds,
builds the features and runs the LightGBM model in the visitor's browser. The first visit downloads 0.9 MB in winter and
about 1.6 MB in summer.

- **It gives the same answers as Python.** `models/export_web.py` writes 120 real examples with Python's features and
  chances, and `npm test` fails if the JavaScript differs.
- **It starts without the last hour.** The page does not know the past bike counts until it has been open for a while.
  Without them the scores fall a little:

| PR-AUC, all cases | Empty, autumn | Empty, winter | Full, autumn | Full, winter |
| --- | --- | --- | --- | --- |
| With the last hour | 0.850 | 0.871 | 0.673 | 0.723 |
| Without it | 0.845 | 0.868 | 0.669 | 0.705 |

- **Its model does not retrain by itself.** After training a new live model, run `python -m models.export_web` and commit
  `dashboard/public/model/` and `dashboard/test/parity.json`.

To try it: `cd dashboard && npm run build:pages && npx vite preview --mode pages`. A push to `main` publishes it, once
the repository settings have **Pages, Source, GitHub Actions**.

## On a server

`docker-compose.prod.yml` runs the whole service on one machine. [docs/deploy.md](docs/deploy.md) has the steps.

| Program | What it does |
| --- | --- |
| collector, predictor, api | the same three programs as above |
| scheduler | every hour, loads new data and scores finished days; every week, retrains |
| backup | saves the database every day and keeps 7 days |
| caddy | HTTPS, and the only part that can be reached from outside |

- **Scores from real use:** each day's predictions are compared with what happened 30 minutes later. `/model` shows the
  last 14 days. Single predictions are deleted after 30 days, and the scores are kept.
- **Retraining:** a new model learns from recent weeks and is tested against the current one on the newest week, which
  neither has seen. It takes over only if its average PR-AUC is higher.
- **Every push** runs the tests, including the SQL against a real Postgres. A push to `main` also publishes the
  public map and the image, and updates the server if there is one.

### Redis cache on `/stations`

| | p50 | p95 | Requests per second |
| --- | --- | --- | --- |
| No cache, 1 client | 8.3 ms | 11.0 ms | 116 |
| Redis, 1 client | 1.9 ms | 4.0 ms | 444 |
| No cache, 8 clients | 38.5 ms | 55.9 ms | 205 |
| Redis, 8 clients | 5.0 ms | 10.7 ms | 1,358 |

Median of 3 runs of 1,000 requests, on an Apple M1 with 262 stations in the reply (54 KB). The clients ran on
the same machine, so there is no network time. Run it with `python -m bench.api_latency`.

### Which database?

Four databases, the same 5.4 million station reports and 6.8 million trips, the same questions:

- **Q1:** the latest report of every station
- **Q2:** one station's reports for one day
- **Q3:** average bikes per station and hour, for 7 days (166,397 rows)
- **Q4:** the 10 busiest start stations of one month
- **Load:** 1 million station reports

| | Q1 | Q2 | Q3 | Q4 | Load | Size of reports |
| --- | --- | --- | --- | --- | --- | --- |
| Postgres, no index | 6,999 ms | 114 ms | 957 ms | 307 ms | **0.9 s** | 328 MB |
| Postgres, BRIN index | 7,245 ms | 16 ms | 505 ms | 308 ms | | 328 MB |
| Postgres, B-tree index | **8.4 ms** | 2.1 ms | 1,193 ms | 325 ms | 3.5 s | 499 MB |
| Postgres, materialized view | | | **211 ms** | | | + 72 MB |
| TimescaleDB, hypertable | 17 ms | 1.8 ms | 807 ms | **160 ms** | 3.3 s | 568 MB |
| TimescaleDB, continuous aggregate | | | 255 ms | | | + 136 MB |
| TimescaleDB, compressed | 20 ms | **1.6 ms** | 480 ms | 169 ms | | **39 MB** |
| InfluxDB 2.7 | 134 ms | 10 ms | 405 ms | | 4.6 s | 85 MB |
| Redis, one hash per station | 15 ms | | | | | |

![Median time of each query in each database](bench/results/queries.png)

**The choice: Postgres with a B-tree index.** It answers the two questions the live service asks, Q1 and Q2, in under
10 ms, and it also holds the trips, stations and predictions.

- **TimescaleDB is the next step if the data outgrows the disk.** Compression makes the reports 13 times smaller than
  in indexed Postgres, with similar speed. It is a Postgres extension, so most of the code would stay the same.
- **A materialized view and a continuous aggregate read at about the same speed, but update differently.** Postgres builds
  the whole view again (6.5 s). TimescaleDB rebuilds only the hours that changed (0.02 s for one hour).
- **InfluxDB** stores reports compactly, but it was slower on Q1 and Q2, and the trips would need a second database.
- **Redis** is a cache here, not a store. Reading 1,126 hashes was no faster than indexed Postgres, partly because its
  client turns every reply into Python objects. Storing one finished reply works better: see the cache results above.
- **An index only helps the right question.** Q3 reads a whole week and Q4 a third of the trips, so Postgres scans the
  table with or without the B-tree.

How it was measured: each database ran alone in a new Docker container with 4 CPUs and 1 GB of memory, on an Apple M1
with 8 GB. Postgres and TimescaleDB had the same settings. Times are the median of 20 runs after 3 warm-up runs
(3 runs for loading), up to the last byte of the answer. The answers were compared, and all databases agreed.

Limits: treat differences under about 25% as noise, because the same Postgres plan varied that much between runs. Q1 uses
a different query with the B-tree (one lookup per station) than without it (a full scan). All the data fits in or near
memory, there was one client at a time, and InfluxDB 3 was not tested.

To run it again (about 15 minutes, and 1 GB of disk in `data/bench/`):

```bash
python -m bench.data && python -m bench.run && python -m bench.plot
```

The 95th percentiles are in `bench/results/results.csv`.

## Data quality

Run the checks with `docker compose exec -T db psql -U bixi < sql/quality.sql`. Results on 2026-12-28:

- **Snapshots:** 58,000 files since 2026-10-08. The longest gap is 40 minutes, on the first evening. Every later gap is under 6 minutes.
- **Trips:** 39,315,529 from 2023 to 2025. 191,741 have no end station, 610,833 last under 1 minute, 11,527 last over 24 hours, and 147 are exact copies.
- **Station matching:** 83% of trip ends match a station in the live feed, by exact name or within 50 m. The rest use stations that have moved or closed.
- **Unused trips are kept, not deleted.** The view `trips_marked` labels every trip: `both` ends usable by the model, `start only`, `end only`, or `none` (3.6% of trips).
- **Station reports:** 5.4 million. About 1% show more bikes and docks than the listed capacity.
- **Weather:** no missing hours since 2023-01-01.
