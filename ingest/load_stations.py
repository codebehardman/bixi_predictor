"""Phase 1.6: load station names, locations and capacities into the stations table.

Run:  python -m ingest.load_stations [--dir data/station_info]

Reads every daily station_information file, oldest first, so the newest details win.
Stations that leave the feed (for example in winter) keep their last known details.
"""

from __future__ import annotations

import argparse
import gzip
import json
import pathlib

from ingest.db import connect

UPSERT = """
INSERT INTO stations (station_id, name, lat, lon, capacity)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (station_id) DO UPDATE
SET name = EXCLUDED.name, lat = EXCLUDED.lat, lon = EXCLUDED.lon, capacity = EXCLUDED.capacity
"""


def read_stations(info_dir: pathlib.Path) -> dict[str, tuple]:
    """Return {station_id: row} with the newest details of each station."""
    latest: dict[str, tuple] = {}
    for path in sorted(info_dir.glob("*.json.gz")):  # named YYYY-MM-DD, so sorted means oldest first
        with gzip.open(path, "rt") as f:
            for s in json.load(f)["data"]["stations"]:
                if s["lat"] == 0 or s["lon"] == 0:
                    continue  # BIXI test entry, not a real place
                latest[s["station_id"]] = (s["station_id"], s["name"], s["lat"], s["lon"], s.get("capacity"))
    return latest


def load_dir(info_dir: pathlib.Path) -> int:
    """Load all station files. Return the number of distinct stations seen."""
    stations = read_stations(info_dir)
    with connect() as conn, conn.cursor() as cur:
        cur.executemany(UPSERT, list(stations.values()))
    return len(stations)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/station_info", type=pathlib.Path)
    args = ap.parse_args()
    print(f"stations: {load_dir(args.dir)}")


if __name__ == "__main__":
    main()
