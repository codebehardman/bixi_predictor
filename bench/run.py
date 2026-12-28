"""Phase 5.2: compare Postgres, TimescaleDB, InfluxDB and Redis on the same data and questions.

Run:  python -m bench.data      (once)
      python -m bench.run       (all four, or name some: python -m bench.run redis influx)

Q1  latest report of every station
Q2  one station's reports for one day
Q3  average bikes per station and hour, for 7 days
Q4  the 10 busiest start stations of one month
Q5  time to load 1 million station reports

Each database runs alone, in a new container with the same CPU and memory limits. Before timing,
the answers to Q1, Q2 and Q3 are compared across databases, and the run stops if they differ.
Each query runs 3 times to warm up and then 20 times. The time ends when the last byte of the
answer arrives. Turning bytes into Python objects is not counted, except for Redis, whose
client always does it.
"""

from __future__ import annotations

import argparse
import csv
import functools
import io
import json
import pathlib
import subprocess
import time
from collections.abc import Callable
from datetime import datetime

import numpy as np
import psycopg
import redis
import requests

from bench.data import LINES, LINES_1M, STATUS, STATUS_1M, TRIPS

RESULTS = pathlib.Path("bench/results")
COMPOSE = ["docker", "compose", "-f", "docker-compose.bench.yml"]
WARM_UP, RUNS, LOAD_RUNS = 3, 20, 3
STATION = "934"  # the station with the most reports on DAY
DAY = ("2026-10-21T04:00:00Z", "2026-10-22T04:00:00Z")  # one day in Montreal
WEEK = ("2026-10-19T04:00:00Z", "2026-10-26T04:00:00Z")
MONTH = ("2025-07-01T04:00:00Z", "2025-08-01T04:00:00Z")

results: list[dict] = []


# ---------- measuring ----------


def record(database: str, setup: str, test: str, unit: str, values: list[float]) -> None:
    p50, p95 = np.percentile(values, [50, 95])
    row = {"database": database, "setup": setup, "test": test, "unit": unit}
    results.append(row | {"median": round(p50, 3), "p95": round(p95, 3), "runs": len(values)})
    print(f"{database:12} {setup:22} {test:20} {p50:10.2f} {p95:10.2f} {unit}", flush=True)


def time_query(database: str, setup: str, test: str, run: Callable) -> None:
    for _ in range(WARM_UP):
        run()
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        run()
        times.append((time.perf_counter() - start) * 1000)
    record(database, setup, test, "ms", times)


def time_load(database: str, setup: str, prepare: Callable, load: Callable) -> None:
    times = []
    for _ in range(LOAD_RUNS):
        prepare()
        start = time.perf_counter()
        load()
        times.append(time.perf_counter() - start)
    record(database, setup, "Q5", "s", times)


def check(database: str, test: str, answer: list[tuple]) -> None:
    """Compare an answer with the one the first database gave, which is kept on disk between runs."""
    path = STATUS.parent / f"answer_{test}.json"
    mine = [list(r) for r in sorted(answer)]
    if not path.exists():
        path.write_text(json.dumps(mine))
    if mine != json.loads(path.read_text()):
        raise SystemExit(f"{database} gives a different answer to {test} ({len(mine)} rows)")
    print(f"{database:12} {test} answer matches: {len(mine):,} rows", flush=True)


def seconds(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


# ---------- Postgres and TimescaleDB ----------

TABLES = """
CREATE TABLE status (station_id TEXT NOT NULL, reported_at TIMESTAMPTZ NOT NULL,
                     bikes INTEGER NOT NULL, ebikes INTEGER, docks INTEGER NOT NULL);
CREATE TABLE trips (start_station TEXT, started_at TIMESTAMPTZ NOT NULL);
"""
Q1_SCAN = """SELECT DISTINCT ON (station_id) station_id, reported_at, bikes, docks
             FROM status ORDER BY station_id, reported_at DESC"""
# With an index on (station_id, reported_at), one short lookup per station is far quicker than a scan.
Q1_LOOKUP = """SELECT s.station_id, l.* FROM stations s CROSS JOIN LATERAL (
                 SELECT reported_at, bikes, docks FROM status
                 WHERE station_id = s.station_id ORDER BY reported_at DESC LIMIT 1) l"""
Q2 = f"""SELECT reported_at, bikes, ebikes, docks FROM status WHERE station_id = '{STATION}'
         AND reported_at >= '{DAY[0]}' AND reported_at < '{DAY[1]}' ORDER BY reported_at"""
Q3 = f"""SELECT station_id, date_trunc('hour', reported_at) AS hour, avg(bikes)::float8 AS bikes FROM status
         WHERE reported_at >= '{WEEK[0]}' AND reported_at < '{WEEK[1]}' GROUP BY 1, 2"""
Q3_STORED = f"SELECT station_id, hour, bikes FROM hourly WHERE hour >= '{WEEK[0]}' AND hour < '{WEEK[1]}'"
Q4 = f"""SELECT start_station, count(*) FROM trips WHERE started_at >= '{MONTH[0]}' AND started_at < '{MONTH[1]}'
         GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10"""


class Sql:
    def __init__(self, database: str, port: int):
        self.database = database
        self.conn = psycopg.connect(f"postgresql://bench:bench@127.0.0.1:{port}/bench", autocommit=True)

    def run(self, sql: str) -> None:
        self.conn.execute(sql)

    def raw(self, sql: str) -> bytes:
        """The answer as CSV bytes, exactly as the server sends it."""
        with self.conn.cursor().copy(f"COPY ({sql}) TO STDOUT (FORMAT csv)") as copy:
            return b"".join(copy)

    def rows(self, sql: str) -> list[list[str]]:
        return list(csv.reader(io.StringIO(self.raw(sql).decode())))

    def load(self, table: str, path: pathlib.Path) -> None:
        with self.conn.cursor().copy(f"COPY {table} FROM STDIN (FORMAT csv)") as copy, path.open("rb") as f:
            while block := f.read(1 << 20):
                copy.write(block)

    def load_all(self) -> None:
        self.load("status", STATUS)
        self.load("trips", TRIPS)
        self.run("CREATE TABLE stations AS SELECT DISTINCT station_id FROM status")
        self.run("VACUUM ANALYZE")

    def size_mb(self, sql: str) -> float:
        return float(self.conn.execute(f"SELECT {sql}").fetchone()[0]) / 1e6

    def check_all(self, setup: str, q1: str, q3: str) -> None:
        name = f"{self.database} ({setup})"
        check(name, "Q1", [(s, seconds(t), int(b), int(d)) for s, t, b, d in self.rows(q1)])
        check(name, "Q2", [(seconds(t), int(b), int(e), int(d)) for t, b, e, d in self.rows(Q2)])
        check(name, "Q3", [(s, seconds(h), round(float(b), 6)) for s, h, b in self.rows(q3)])
        check(name, "Q4", [(s, int(n)) for s, n in self.rows(Q4)])

    def time_all(self, setup: str, q1: str, q3: str) -> None:
        for test, sql in {"Q1": q1, "Q2": Q2, "Q3": q3, "Q4": Q4}.items():
            time_query(self.database, setup, test, functools.partial(self.raw, sql))


def postgres() -> None:
    db = Sql("Postgres", 5433)
    key = "ALTER TABLE status ADD PRIMARY KEY (station_id, reported_at)"

    def empty(with_key: bool) -> None:
        db.run("DROP TABLE IF EXISTS status, trips")
        db.run(TABLES)
        if with_key:
            db.run(key)

    time_load("Postgres", "no index", lambda: empty(False), lambda: db.load("status", STATUS_1M))
    time_load("Postgres", "B-tree index", lambda: empty(True), lambda: db.load("status", STATUS_1M))

    empty(False)
    db.load_all()
    db.check_all("no index", Q1_SCAN, Q3)
    db.time_all("no index", Q1_SCAN, Q3)
    table, indexes = "pg_table_size('status')", "pg_indexes_size('status')"
    record("Postgres", "no index", "reports, size", "MB", [db.size_mb(table)])

    db.run("CREATE INDEX status_brin ON status USING brin (reported_at)")
    db.run("CREATE INDEX trips_brin ON trips USING brin (started_at)")
    db.run("VACUUM ANALYZE")
    db.check_all("BRIN index", Q1_SCAN, Q3)
    db.time_all("BRIN index", Q1_SCAN, Q3)
    record("Postgres", "BRIN index", "reports, size", "MB", [db.size_mb(f"{table} + {indexes}")])
    db.run("DROP INDEX status_brin, trips_brin")

    db.run(key)
    db.run("CREATE INDEX trips_time ON trips (started_at)")
    db.run("VACUUM ANALYZE")
    db.check_all("B-tree index", Q1_LOOKUP, Q3)
    db.time_all("B-tree index", Q1_LOOKUP, Q3)
    record("Postgres", "B-tree index", "reports, size", "MB", [db.size_mb(f"{table} + {indexes}")])

    db.run("""CREATE MATERIALIZED VIEW hourly AS SELECT station_id, date_trunc('hour', reported_at) AS hour,
              avg(bikes)::float8 AS bikes FROM status GROUP BY 1, 2""")
    db.run("CREATE INDEX ON hourly (hour)")
    db.run("VACUUM ANALYZE hourly")
    db.check_all("materialized view", Q1_LOOKUP, Q3_STORED)
    time_query("Postgres", "materialized view", "Q3", lambda: db.raw(Q3_STORED))
    # The whole view is built again, however little changed.
    refresh = []
    for _ in range(LOAD_RUNS):
        start = time.perf_counter()
        db.run("REFRESH MATERIALIZED VIEW hourly")
        refresh.append(time.perf_counter() - start)
    record("Postgres", "materialized view", "refresh", "s", refresh)
    record("Postgres", "materialized view", "view, size", "MB", [db.size_mb("pg_total_relation_size('hourly')")])


def timescale() -> None:
    db = Sql("TimescaleDB", 5434)
    db.run("CREATE EXTENSION IF NOT EXISTS timescaledb")

    def empty() -> None:
        db.run("DROP TABLE IF EXISTS status, trips CASCADE")
        db.run(TABLES)
        for table, column in (("status", "reported_at"), ("trips", "started_at")):
            db.run(f"SELECT create_hypertable('{table}', by_range('{column}', INTERVAL '7 days'), "
                   f"create_default_indexes => false)")  # fmt: skip
        db.run("ALTER TABLE status ADD PRIMARY KEY (station_id, reported_at)")
        db.run("CREATE INDEX trips_time ON trips (started_at)")

    time_load("TimescaleDB", "hypertable", empty, lambda: db.load("status", STATUS_1M))

    empty()
    db.load_all()
    q3 = Q3.replace("date_trunc('hour', reported_at)", "time_bucket('1 hour', reported_at)")
    db.check_all("hypertable", Q1_LOOKUP, q3)
    db.time_all("hypertable", Q1_LOOKUP, q3)
    record("TimescaleDB", "hypertable", "reports, size", "MB", [db.size_mb("hypertable_size('status')")])

    db.run("""CREATE MATERIALIZED VIEW hourly WITH (timescaledb.continuous) AS
              SELECT station_id, time_bucket('1 hour', reported_at) AS hour, avg(bikes)::float8 AS bikes
              FROM status GROUP BY 1, 2 WITH NO DATA""")
    db.run("CALL refresh_continuous_aggregate('hourly', NULL, NULL)")
    db.run("VACUUM ANALYZE")
    db.check_all("continuous aggregate", Q1_LOOKUP, Q3_STORED)
    time_query("TimescaleDB", "continuous aggregate", "Q3", lambda: db.raw(Q3_STORED))
    # Only hours with changed data are built again. Here, one hour of reports is touched each time.
    refresh = []
    for hour in range(LOAD_RUNS):
        db.run(f"""UPDATE status SET bikes = bikes
                   WHERE reported_at >= timestamptz '2026-12-20 12:00Z' + interval '{hour} hour'
                     AND reported_at < timestamptz '2026-12-20 13:00Z' + interval '{hour} hour'""")
        start = time.perf_counter()
        db.run("CALL refresh_continuous_aggregate('hourly', NULL, NULL)")
        refresh.append(time.perf_counter() - start)
    record("TimescaleDB", "continuous aggregate", "refresh", "s", refresh)
    record("TimescaleDB", "continuous aggregate", "view, size", "MB", [db.size_mb("hypertable_size('hourly')")])
    db.run("DROP MATERIALIZED VIEW hourly")

    db.run("""ALTER TABLE status SET (timescaledb.compress, timescaledb.compress_segmentby = 'station_id',
              timescaledb.compress_orderby = 'reported_at DESC')""")
    db.run("ALTER TABLE trips SET (timescaledb.compress, timescaledb.compress_orderby = 'started_at')")
    for table in ("status", "trips"):
        db.run(f"SELECT compress_chunk(c) FROM show_chunks('{table}') c")
    db.run("VACUUM ANALYZE")
    db.check_all("compressed", Q1_LOOKUP, q3)
    db.time_all("compressed", Q1_LOOKUP, q3)
    record("TimescaleDB", "compressed", "reports, size", "MB", [db.size_mb("hypertable_size('status')")])


# ---------- InfluxDB ----------


class Influx:
    url = "http://127.0.0.1:8087"
    batch = 10_000

    def __init__(self):
        self.http = requests.Session()
        self.http.headers["Authorization"] = "Token bench-token"

    def raw(self, flux: str) -> bytes:
        reply = self.http.post(f"{self.url}/api/v2/query", params={"org": "bixi"}, data=flux.encode(),
                               headers={"Content-Type": "application/vnd.flux"})  # fmt: skip
        reply.raise_for_status()
        return reply.content

    def rows(self, flux: str) -> list[dict]:
        lines = [x for x in self.raw(flux).decode().splitlines() if x]
        if any(x.startswith(",error") or x.startswith("error") for x in lines):
            raise RuntimeError(lines[:3])
        return list(csv.DictReader(lines))

    def load(self, path: pathlib.Path) -> None:
        with path.open("rb") as f:
            while lines := b"".join(line for _, line in zip(range(self.batch), f, strict=False)):
                self.http.post(f"{self.url}/api/v2/write", params={"org": "bixi", "bucket": "bixi", "precision": "s"},
                               data=lines).raise_for_status()  # fmt: skip

    def empty(self) -> None:
        """Replace the bucket. Deleting the points instead would leave markers that slow down the next load."""
        api = f"{self.url}/api/v2"
        for bucket in self.http.get(f"{api}/buckets", params={"name": "bixi"}).json().get("buckets", []):
            self.http.delete(f"{api}/buckets/{bucket['id']}").raise_for_status()
        org = self.http.get(f"{api}/orgs", params={"org": "bixi"}).json()["orgs"][0]["id"]
        self.http.post(f"{api}/buckets", json={"name": "bixi", "orgID": org, "retentionRules": []}).raise_for_status()


def flux(start: str, stop: str, fields: list[str], rest: str, station: str | None = None) -> str:
    wanted = " or ".join(f'r._field == "{f}"' for f in fields)
    only = f'|> filter(fn: (r) => r.station == "{station}")' if station else ""
    return f'from(bucket: "bixi") |> range(start: {start}, stop: {stop}) {only} |> filter(fn: (r) => {wanted}) {rest}'


PIVOT = '|> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")'
F1 = flux("2026-01-01T00:00:00Z", "2028-01-01T00:00:00Z", ["bikes", "docks"],
          f'|> last() {PIVOT} |> keep(columns: ["station", "_time", "bikes", "docks"])')  # fmt: skip
F2 = flux(*DAY, ["bikes", "ebikes", "docks"],
          f'{PIVOT} |> keep(columns: ["_time", "bikes", "ebikes", "docks"])', STATION)  # fmt: skip
F3 = flux(*WEEK, ["bikes"],
          '|> aggregateWindow(every: 1h, fn: mean, createEmpty: false, timeSrc: "_start") '
          '|> keep(columns: ["station", "_time", "_value"])')  # fmt: skip


def influx() -> None:
    db = Influx()
    time_load("InfluxDB", "default", db.empty, lambda: db.load(LINES_1M))
    db.empty()
    db.load(LINES)
    check(
        "InfluxDB", "Q1", [(r["station"], seconds(r["_time"]), int(r["bikes"]), int(r["docks"])) for r in db.rows(F1)]
    )
    check("InfluxDB", "Q2", [(seconds(r["_time"]), int(r["bikes"]), int(r["ebikes"]), int(r["docks"]))
                             for r in db.rows(F2)])  # fmt: skip
    check("InfluxDB", "Q3", [(r["station"], seconds(r["_time"]), round(float(r["_value"]), 6)) for r in db.rows(F3)])
    # A restart moves everything from memory to compact files, as it would be after some time.
    subprocess.run([*COMPOSE, "restart", "influx"], check=True, capture_output=True)
    subprocess.run([*COMPOSE, "up", "-d", "--wait", "influx"], check=True, capture_output=True)
    for test, query in {"Q1": F1, "Q2": F2, "Q3": F3}.items():
        time_query("InfluxDB", "default", test, functools.partial(db.raw, query))
    folder = subprocess.run([*COMPOSE, "exec", "-T", "influx", "du", "-sk", "/var/lib/influxdb2/engine"],
                            check=True, capture_output=True, text=True)  # fmt: skip
    record("InfluxDB", "default", "reports, size", "MB", [int(folder.stdout.split()[0]) * 1024 / 1e6])


# ---------- Redis ----------


def redis_hashes() -> None:
    """Redis holds only the latest report of each station, so it can only answer Q1."""
    db = redis.Redis(port=6380, decode_responses=True)
    latest: dict[str, tuple] = {}
    with STATUS.open() as f:
        for station, at, bikes, _, docks in csv.reader(f):
            if station not in latest or at > latest[station][0]:  # ISO times sort as text
                latest[station] = (at, bikes, docks)
    pipe = db.pipeline(transaction=False)
    for station, (at, bikes, docks) in latest.items():
        pipe.hset(f"station:{station}", mapping={"at": at, "bikes": bikes, "docks": docks})
        pipe.sadd("stations", station)
    pipe.execute()

    def read() -> list[tuple]:
        names = list(db.smembers("stations"))
        pipe = db.pipeline(transaction=False)
        for name in names:
            pipe.hgetall(f"station:{name}")
        return list(zip(names, pipe.execute(), strict=True))

    check("Redis", "Q1", [(s, seconds(h["at"]), int(h["bikes"]), int(h["docks"])) for s, h in read()])
    time_query("Redis", "one hash per station", "Q1", read)


# ---------- running ----------

DATABASES = {"postgres": postgres, "timescale": timescale, "influx": influx, "redis": redis_hashes}


def save() -> None:
    """Replace the saved results of the databases that ran, and keep the others."""
    path = RESULTS / "results.csv"
    ran = {r["database"] for r in results}
    kept = [r for r in csv.DictReader(path.open()) if r["database"] not in ran] if path.exists() else []
    RESULTS.mkdir(exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(kept + results)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("databases", nargs="*", metavar="database", help=", ".join(DATABASES))
    for name in parser.parse_args().databases or DATABASES:
        try:
            subprocess.run([*COMPOSE, "up", "-d", "--wait", name], check=True, capture_output=True)
            DATABASES[name]()
        finally:
            subprocess.run([*COMPOSE, "down", "-v"], check=True, capture_output=True)
        save()


if __name__ == "__main__":
    main()
