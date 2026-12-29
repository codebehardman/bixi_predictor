"""Phase 3.1: turn the raw snapshots into a regular 10-minute grid of station states.

Run:  python -m features.grid      (writes data/model/grid.parquet)

Each grid time takes the newest snapshot from the 10 minutes before it, which is what a live
service would know at that moment. The snapshots are used instead of the station_status table
because they also show which stations were listed. A quiet station may send no report for hours
but is still open, while a station closed for winter disappears from the list.
"""

from __future__ import annotations

import gzip
import json
import os
import pathlib
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from ingest.clean import MIN_REPORTED_S

SNAPSHOTS = pathlib.Path("data/snapshots")
GRID = pathlib.Path("data/model/grid.parquet")
STEP_S = 600
COLUMNS = ["station_id", "bikes", "ebikes", "docks", "report_age_min"]


def pick_snapshots(times: list[int]) -> dict[int, int]:
    """Map each grid time to the newest snapshot time at or before it, less than one step old."""
    picked = {}
    for t in sorted(times):
        picked[-(-t // STEP_S) * STEP_S] = t  # round up to the next grid time; later snapshots win
    return picked


def usable_stations(payload: dict, grid_s: int) -> list[tuple]:
    """States of the stations a rider can use. Closed, silent and zero-capacity stations are left out."""
    return [
        (
            s["station_id"],
            s["num_bikes_available"],
            s["num_ebikes_available"],
            s["num_docks_available"],
            (grid_s - s["last_reported"]) / 60,
        )
        for s in payload["data"]["stations"]
        if s["is_installed"]
        and s["is_renting"]
        and s["is_returning"]
        and s["last_reported"] >= MIN_REPORTED_S
        and s["num_bikes_available"] + s["num_docks_available"] > 0
    ]


def read_slot(item: tuple[int, int]) -> pd.DataFrame:
    grid_s, snapshot_s = item
    with gzip.open(SNAPSHOTS / f"{snapshot_s}.json.gz") as f:
        frame = pd.DataFrame(usable_stations(json.load(f), grid_s), columns=COLUMNS)
    frame.insert(0, "at", pd.Timestamp(grid_s, unit="s", tz="UTC"))
    return frame.astype({"bikes": "int16", "ebikes": "int16", "docks": "int16", "report_age_min": "float32"})


def build_grid(since: pd.Timestamp | None = None) -> pd.DataFrame:
    first = since.timestamp() if since is not None else 0
    times = [int(p.name.split(".")[0]) for p in SNAPSHOTS.glob("*.json.gz")]
    slots = pick_snapshots([t for t in times if t >= first])
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        return pd.concat(pool.map(read_slot, slots.items(), chunksize=100), ignore_index=True)


def main() -> None:
    grid = build_grid()
    GRID.parent.mkdir(parents=True, exist_ok=True)
    grid.to_parquet(GRID)
    print(f"{len(grid):,} rows, {grid['at'].nunique():,} grid times, {grid['station_id'].nunique():,} stations")


if __name__ == "__main__":
    main()
