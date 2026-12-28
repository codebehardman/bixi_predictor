"""Phase 1.5 benchmark: three ways to load the same 100,000 trips into Postgres.

Run:  python -m bench.copy_vs_insert data/trips/2025.zip

Each method fills an empty temporary table, and the median time is reported.
The fast methods run three times. One-by-one runs once, because it takes about a minute.
"""

from __future__ import annotations

import statistics
import sys
import time

import pandas as pd

from ingest.clean import clean_trips
from ingest.db import connect

ROWS = 100_000
COLUMNS = "start_station, end_station, started_at, ended_at"
INSERT = f"INSERT INTO bench_trips ({COLUMNS}) VALUES (%s, %s, %s, %s)"


def one_by_one(cur, rows):
    for row in rows:
        cur.execute(INSERT, row)


def executemany(cur, rows):
    cur.executemany(INSERT, rows)


def copy(cur, rows):
    with cur.copy(f"COPY bench_trips ({COLUMNS}) FROM STDIN") as cp:
        for row in rows:
            cp.write_row(row)


def main(path: str) -> None:
    trips = clean_trips(pd.read_csv(path, nrows=ROWS)).astype(object)
    rows = list(trips.where(trips.notna(), None).itertuples(index=False, name=None))
    with connect() as conn, conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE bench_trips (LIKE trips INCLUDING DEFAULTS INCLUDING INDEXES)")
        for method, runs in ((one_by_one, 1), (executemany, 3), (copy, 3)):
            times = []
            for _ in range(runs):
                cur.execute("TRUNCATE bench_trips")
                start = time.perf_counter()
                method(cur, rows)
                times.append(time.perf_counter() - start)
                assert cur.execute("SELECT count(*) FROM bench_trips").fetchone()[0] == len(rows)
            mid = statistics.median(times)
            print(f"{method.__name__:12} {mid:7.2f} s  {len(rows) / mid:>9,.0f} rows/s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
