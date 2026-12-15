"""Phase 1.5: load one season of trip CSVs into the trips table.

Run:  python -m ingest.load_trips path/to/season/*.csv

TODO(you):
  1. Read each CSV with pandas, inspect columns first (formats changed between years).
  2. clean_trips() it (ingest/clean.py).
  3. Bulk load with COPY (psycopg cur.copy(...) + cp.write_row(row)), not row-by-row INSERT.
  4. Benchmark: time COPY vs row-by-row INSERT on 100,000 rows and write the numbers in the README.
"""

from __future__ import annotations

import sys


def main(paths: list[str]) -> None:
    raise NotImplementedError("Phase 1.5: write the trip loader")  # TODO(you)


if __name__ == "__main__":
    main(sys.argv[1:])
