"""Phase 2.1: load gzip snapshots into station_status, idempotently.

Run:  python -m ingest.load_snapshots [--dir data/snapshots]
Already-loaded files are skipped via the loaded_files table; rows use
ON CONFLICT DO NOTHING, so running it twice adds zero rows.
"""

from __future__ import annotations

import argparse
import gzip
import json
import pathlib

from ingest.clean import snapshot_rows
from ingest.db import connect

INSERT = """
INSERT INTO station_status
  (station_id, reported_at, bikes_available, ebikes_available, docks_available, is_renting)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT DO NOTHING
"""


def load_dir(snap_dir: pathlib.Path) -> int:
    files = sorted(snap_dir.glob("*.json.gz"))
    total = 0
    with connect() as conn:
        done = {r[0] for r in conn.execute("SELECT file_name FROM loaded_files")}
        for path in files:
            if path.name in done:
                continue
            with gzip.open(path, "rt") as f:
                rows = snapshot_rows(json.load(f))
            with conn.transaction():  # file + its bookkeeping row commit together
                with conn.cursor() as cur:
                    cur.executemany(INSERT, rows)
                conn.execute("INSERT INTO loaded_files (file_name, row_count) VALUES (%s, %s)", (path.name, len(rows)))
            total += len(rows)
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/snapshots", type=pathlib.Path)
    args = ap.parse_args()
    print(f"rows attempted: {load_dir(args.dir)}")


if __name__ == "__main__":
    main()
