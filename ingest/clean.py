"""Cleaning functions shared by all loaders. Tests: tests/test_clean.py."""

from __future__ import annotations

import math
from datetime import UTC, datetime

import numpy as np
import pandas as pd

MONTREAL_TZ = "America/Montreal"
MIN_REPORTED_S = 1_577_836_800  # 2020-01-01 UTC; the feed uses 0 and 86400 for "never reported"


def to_utc(series: pd.Series) -> pd.Series:
    """Convert a trip-file timestamp column to tz-aware UTC.

    Must handle both formats BIXI has used:
      - epoch milliseconds (int), e.g. 1717200000000
      - naive local strings, e.g. "2023-06-01 08:15:00" (these are Montreal local time)
    Unparseable values become NaT.

    Local times between 1:00 and 2:00 happen twice when the clocks go back in November.
    The file does not say which one is meant, so the first (daylight time) is assumed.
    """
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_datetime(series, unit="ms", utc=True, errors="coerce")
    local = pd.to_datetime(series, errors="coerce")
    first = np.ones(len(local), dtype=bool)
    return local.dt.tz_localize(MONTREAL_TZ, ambiguous=first, nonexistent="shift_forward").dt.tz_convert("UTC")


# Raw column name -> our column name, for each file format seen so far.
TRIP_COLUMNS = [
    {
        "STARTSTATIONNAME": "start_station",
        "ENDSTATIONNAME": "end_station",
        "STARTTIMEMS": "started_at",
        "ENDTIMEMS": "ended_at",
    },
    {
        "start_station_code": "start_station",
        "end_station_code": "end_station",
        "start_date": "started_at",
        "end_date": "ended_at",
    },
]


def clean_trips(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn one raw season CSV into columns: start_station, end_station, started_at, ended_at.

    Rename the year-specific columns, convert times with to_utc, drop rows with no start time.
    Return exactly those four columns, in that order.
    """
    names = next((m for m in TRIP_COLUMNS if m.keys() <= set(raw.columns)), None)
    if names is None:
        raise ValueError(f"unknown trip file format: {list(raw.columns)}")
    trips = raw[list(names)].rename(columns=names)
    trips["started_at"] = to_utc(trips["started_at"])
    trips["ended_at"] = to_utc(trips["ended_at"])
    return trips.dropna(subset=["started_at"])


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in metres between two points (used for nearest-station matching)."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def match_station(name: str, lat: float, lon: float, stations: pd.DataFrame, max_m: float = 50) -> str | None:
    """Map a trip-file station to a GBFS station_id.

    `stations` has columns station_id, name, lat, lon.
    Rule: exact name match first; otherwise the nearest station within max_m metres; else None.
    If several stations share the name, the nearest of them is used.
    """
    same_name = stations[stations["name"] == name]
    candidates = stations if same_name.empty else same_name
    nearest_m, station_id = min(
        (haversine_m(lat, lon, s_lat, s_lon), s_id)
        for s_id, s_lat, s_lon in zip(candidates["station_id"], candidates["lat"], candidates["lon"], strict=True)
    )
    return station_id if not same_name.empty or nearest_m <= max_m else None


def snapshot_rows(payload: dict) -> list[tuple]:
    """Flatten one station_status snapshot into rows for the station_status table:
    (station_id, reported_at[datetime UTC], bikes_available, ebikes_available,
     docks_available, is_renting[bool]).

    Use each station's last_reported (not the file's last_updated) as reported_at.
    Placeholder times (before MIN_REPORTED_S) mean "never reported", so those stations are skipped.
    """
    return [
        (
            s["station_id"],
            datetime.fromtimestamp(s["last_reported"], UTC),
            s["num_bikes_available"],
            s.get("num_ebikes_available"),
            s["num_docks_available"],
            bool(s["is_renting"]),
        )
        for s in payload["data"]["stations"]
        if s["last_reported"] >= MIN_REPORTED_S
    ]
