"""Phase 5.1: export the benchmark data once from the real database, which is only read.

Run:  python -m bench.data

Every database loads these same files. They are written in advance, so load times do not
include the cost of building them.
"""

from __future__ import annotations

import pathlib
from datetime import datetime

from ingest.db import connect

FOLDER = pathlib.Path("data/bench")
STATUS = FOLDER / "status.csv"
STATUS_1M = FOLDER / "status_1m.csv"
TRIPS = FOLDER / "trips.csv"
LINES = FOLDER / "status.lp"
LINES_1M = FOLDER / "status_1m.lp"
MILLION = 1_000_000

# In table order, which is close to the order the reports arrived in.
STATUS_SQL = """
COPY (SELECT station_id, to_char(reported_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
             bikes_available, coalesce(ebikes_available, 0), docks_available
      FROM station_status) TO STDOUT (FORMAT csv)
"""
TRIPS_SQL = """
COPY (SELECT start_station, started_at FROM trips
      WHERE started_at >= '2025-06-01' AND started_at < '2025-09-01') TO STDOUT (FORMAT csv)
"""


def export(conn, sql: str, path: pathlib.Path) -> None:
    with conn.cursor().copy(sql) as copy, path.open("wb") as f:
        for block in copy:
            f.write(block)


def write_extras() -> int:
    """Write InfluxDB's line format, and the first million rows of each file. Return the row count."""
    rows = 0
    with STATUS.open() as src, STATUS_1M.open("w") as csv_1m, LINES.open("w") as lp, LINES_1M.open("w") as lp_1m:
        for line in src:
            station, at, bikes, ebikes, docks = line.rstrip("\n").split(",")
            seconds = int(datetime.fromisoformat(at).timestamp())
            point = f"status,station={station} bikes={bikes}i,ebikes={ebikes}i,docks={docks}i {seconds}\n"
            lp.write(point)
            if rows < MILLION:
                csv_1m.write(line)
                lp_1m.write(point)
            rows += 1
    return rows


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    for old in FOLDER.glob("answer_*.json"):  # bench/run.py saves these, and new data makes them wrong
        old.unlink()
    with connect() as conn:
        export(conn, STATUS_SQL, STATUS)
        export(conn, TRIPS_SQL, TRIPS)
    print(f"{write_extras():,} station reports")


if __name__ == "__main__":
    main()
