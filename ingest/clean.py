"""Cleaning functions shared by all loaders. Tests: tests/test_clean.py.

These are yours to write (Phase 1.5 / 2.3 / 2.6). Each one has a test waiting for it;
the tests are marked xfail until you implement the function, then they must pass.
"""

from __future__ import annotations

import math

import pandas as pd

MONTREAL_TZ = "America/Montreal"


def to_utc(series: pd.Series) -> pd.Series:
    """Convert a trip-file timestamp column to tz-aware UTC.

    Must handle both formats BIXI has used:
      - epoch milliseconds (int), e.g. 1717200000000
      - naive local strings, e.g. "2023-06-01 08:15:00" (these are Montreal local time)
    Unparseable values become NaT. Watch the DST change in early November.
    """
    raise NotImplementedError  # TODO(you)


def clean_trips(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn one raw season CSV into columns: start_station, end_station, started_at, ended_at.

    Rename the year-specific columns, convert times with to_utc, drop rows with no start time.
    Return exactly those four columns, in that order.
    """
    raise NotImplementedError  # TODO(you)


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
    """
    raise NotImplementedError  # TODO(you)


def snapshot_rows(payload: dict) -> list[tuple]:
    """Flatten one station_status snapshot into rows for the station_status table:
    (station_id, reported_at[datetime UTC], bikes_available, ebikes_available,
     docks_available, is_renting[bool]).

    Use each station's last_reported (not the file's last_updated) as reported_at.
    """
    raise NotImplementedError  # TODO(you)
