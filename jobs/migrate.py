"""Create any tables that are missing. Safe to run on every start.

Run:  python -m jobs.migrate
"""

from __future__ import annotations

import pathlib

from ingest.db import connect

SQL = pathlib.Path("sql")


def main() -> None:
    files = sorted(SQL.glob("[0-9]*.sql"))
    with connect() as conn:
        for path in files:
            conn.execute(path.read_text())
    print(f"applied {', '.join(p.name for p in files)}")


if __name__ == "__main__":
    main()
