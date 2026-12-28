"""Phase 1.5 and 1.6: load one season of trips, and link its station names to station ids.

Run:  python -m ingest.load_trips data/trips/2025.zip

Reads a CSV, or a zip holding one CSV, without unpacking it to disk.
The whole file loads in one transaction and is recorded in loaded_files, so a stopped
run leaves nothing behind and a second run adds nothing.
"""

from __future__ import annotations

import io
import pathlib
import sys

import pandas as pd
import psycopg

from ingest.clean import clean_trips, match_station
from ingest.db import connect

CHUNK_ROWS = 500_000
COPY_SQL = "COPY trips (start_station, end_station, started_at, ended_at) FROM STDIN WITH (FORMAT csv)"
MAP_SQL = """
INSERT INTO station_map (trip_name, station_id) VALUES (%s, %s)
ON CONFLICT (trip_name) DO UPDATE SET station_id = EXCLUDED.station_id
WHERE station_map.station_id IS NULL
"""  # keep an existing match, so loading an older season cannot undo it


def station_counts(raw: pd.DataFrame) -> pd.Series:
    """Count the trip ends at each (name, lat, lon) in a raw chunk."""
    ends = [
        raw[[f"{end}STATIONNAME", f"{end}STATIONLATITUDE", f"{end}STATIONLONGITUDE"]].set_axis(
            ["name", "lat", "lon"], axis=1
        )
        for end in ("START", "END")
    ]
    return pd.concat(ends).dropna().value_counts()


def usual_locations(counts: list[pd.Series]) -> pd.DataFrame:
    """One row per name: the location with the most trips, because some stations move during a season."""
    total = pd.concat(counts).groupby(level=["name", "lat", "lon"]).sum().rename("n").reset_index()
    return total.sort_values("n", ascending=False).drop_duplicates("name")


def map_stations(conn: psycopg.Connection, places: pd.DataFrame) -> None:
    rows = conn.execute("SELECT station_id, name, lat, lon FROM stations").fetchall()
    stations = pd.DataFrame(rows, columns=["station_id", "name", "lat", "lon"])
    # Sorted by name, so two seasons can load at the same time without a deadlock.
    links = [
        (p.name, match_station(p.name, p.lat, p.lon, stations))
        for p in places.sort_values("name").itertuples(index=False)
    ]
    with conn.cursor() as cur:
        cur.executemany(MAP_SQL, links)
    print(f"station names matched: {sum(sid is not None for _, sid in links)} of {len(links)}")


def load_file(path: pathlib.Path) -> int:
    """Load one season file. Return the number of trips added."""
    with connect() as conn:
        if conn.execute("SELECT 1 FROM loaded_files WHERE file_name = %s", (path.name,)).fetchone():
            print(f"{path.name} is already loaded")
            return 0
        if not conn.execute("SELECT 1 FROM stations LIMIT 1").fetchone():
            raise SystemExit("The stations table is empty. Run python -m ingest.load_stations first.")
        read = loaded = 0
        counts = []
        with conn.cursor() as cur, cur.copy(COPY_SQL) as copy:
            for raw in pd.read_csv(path, chunksize=CHUNK_ROWS):
                trips = clean_trips(raw)
                buf = io.StringIO()
                trips.to_csv(buf, header=False, index=False)
                copy.write(buf.getvalue())
                counts.append(station_counts(raw))
                read += len(raw)
                loaded += len(trips)
                print(f"{loaded:,} trips", flush=True)
        map_stations(conn, usual_locations(counts))
        conn.execute("INSERT INTO loaded_files (file_name, row_count) VALUES (%s, %s)", (path.name, loaded))
    print(f"{path.name}: read {read:,} rows, dropped {read - loaded:,} with no start time")
    return loaded


def main(paths: list[str]) -> None:
    for path in paths:
        print(f"trips added: {load_file(pathlib.Path(path)):,}")


if __name__ == "__main__":
    main(sys.argv[1:])
