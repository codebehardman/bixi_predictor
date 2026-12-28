"""Phase 2.2: load hourly Montreal weather from Open-Meteo into weather_hourly.

Run:  python -m ingest.load_weather

The first run fetches everything since START, and so does a run after START is made earlier.
Other runs fetch from OVERLAP_DAYS before the newest hour, because Open-Meteo corrects its
most recent values.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import requests

from ingest.db import connect

URL = "https://archive-api.open-meteo.com/v1/archive"
MONTREAL = {"latitude": 45.5019, "longitude": -73.5674}
FIELDS = ["temperature_2m", "precipitation", "wind_speed_10m"]  # C, mm, km/h
START = date(2023, 1, 1)  # the trip history begins in April 2023
OVERLAP_DAYS = 7

UPSERT = """
INSERT INTO weather_hourly (observed_at, temp_c, precip_mm, wind_kmh)
VALUES (%s, %s, %s, %s)
ON CONFLICT (observed_at) DO UPDATE
SET temp_c = EXCLUDED.temp_c, precip_mm = EXCLUDED.precip_mm, wind_kmh = EXCLUDED.wind_kmh
"""


def weather_rows(payload: dict, now: datetime) -> list[tuple]:
    """Turn an Open-Meteo reply into table rows. Skip empty hours and hours still in the future."""
    hourly = payload["hourly"]
    rows = []
    for time, *values in zip(hourly["time"], *(hourly[f] for f in FIELDS), strict=True):
        observed_at = datetime.fromisoformat(time).replace(tzinfo=UTC)
        if observed_at <= now and None not in values:
            rows.append((observed_at, *values))
    return rows


def load() -> int:
    """Fetch and store new hours. Return the number of hours added."""
    now = datetime.now(UTC)
    with connect() as conn:
        oldest, newest, before = conn.execute(
            "SELECT min(observed_at), max(observed_at), count(*) FROM weather_hourly"
        ).fetchone()
        start = START
        if newest and oldest.date() <= START:
            start = max(START, (newest - timedelta(days=OVERLAP_DAYS)).date())
        params = MONTREAL | {
            "start_date": start.isoformat(),
            "end_date": now.date().isoformat(),
            "hourly": ",".join(FIELDS),
            "timezone": "UTC",
        }
        resp = requests.get(URL, params=params, timeout=60)
        resp.raise_for_status()
        with conn.cursor() as cur:
            cur.executemany(UPSERT, weather_rows(resp.json(), now))
        after = conn.execute("SELECT count(*) FROM weather_hourly").fetchone()[0]
    return after - before


if __name__ == "__main__":
    print(f"weather hours added: {load():,}")
