"""Phase 2.5: one command to bring the database up to date.

Run:  python -m ingest.run

If BIXI_SNAPSHOT_SOURCE is set (for example user@host:bixi_predictor/data/), new files are
copied from there into data/ first. Trip history is loaded separately, once per season.
"""

from __future__ import annotations

import os
import pathlib
import subprocess

from ingest import load_snapshots, load_stations, load_weather

DATA = pathlib.Path("data")


def main() -> None:
    source = os.environ.get("BIXI_SNAPSHOT_SOURCE")
    if source:
        subprocess.run(["rsync", "-a", "--partial", source, f"{DATA}/"], check=True)
    print(f"stations: {load_stations.load_dir(DATA / 'station_info'):,}")
    print(f"new station reports: {load_snapshots.load_dir(DATA / 'snapshots'):,}")
    print(f"weather hours added: {load_weather.load():,}")


if __name__ == "__main__":
    main()
