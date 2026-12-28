"""Phase 2.1: load gzip snapshots into station_status, idempotently.

Run:  python -m ingest.load_snapshots [--dir data/snapshots]

Already-loaded files are skipped via the loaded_files table, and rows use
ON CONFLICT DO NOTHING, so running it twice adds zero rows.

A station that has not changed repeats the same last_reported in many snapshots,
so most rows are duplicates and only the first copy is kept.
"""

from __future__ import annotations

import argparse
import gzip
import json
import pathlib

import psycopg

from ingest.clean import snapshot_rows
from ingest.db import connect

BATCH_FILES = 500
COLUMNS = "station_id, reported_at, bikes_available, ebikes_available, docks_available, is_renting"


def load_batch(conn: psycopg.Connection, paths: list[pathlib.Path]) -> int:
    """Load some files in one transaction. Return the number of new rows."""
    rows: dict[tuple, tuple] = {}  # (station_id, reported_at) -> row, drops repeats before they reach the database
    counts = []
    for path in paths:
        with gzip.open(path, "rt") as f:
            file_rows = snapshot_rows(json.load(f))
        for row in file_rows:
            rows.setdefault(row[:2], row)
        counts.append((path.name, len(file_rows)))

    # The rows and their loaded_files records commit together, or not at all.
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE incoming (LIKE station_status) ON COMMIT DROP")
        with cur.copy(f"COPY incoming ({COLUMNS}) FROM STDIN") as copy:
            for row in rows.values():
                copy.write_row(row)
        cur.execute(f"INSERT INTO station_status ({COLUMNS}) SELECT {COLUMNS} FROM incoming ON CONFLICT DO NOTHING")
        added = cur.rowcount
        cur.executemany("INSERT INTO loaded_files (file_name, row_count) VALUES (%s, %s)", counts)
    return added


def load_dir(snap_dir: pathlib.Path) -> int:
    """Load every file not loaded before. Return the number of new rows."""
    total = 0
    with connect() as conn:
        conn.autocommit = True  # so each batch commits by itself, and a stopped run keeps its progress
        done = {r[0] for r in conn.execute("SELECT file_name FROM loaded_files")}
        todo = [p for p in sorted(snap_dir.glob("*.json.gz")) if p.name not in done]
        for i in range(0, len(todo), BATCH_FILES):
            batch = todo[i : i + BATCH_FILES]
            total += load_batch(conn, batch)
            print(f"{i + len(batch)}/{len(todo)} files, {total:,} new rows", flush=True)
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/snapshots", type=pathlib.Path)
    args = ap.parse_args()
    print(f"new rows: {load_dir(args.dir):,}")


if __name__ == "__main__":
    main()
