"""Phase 3.2: features and labels. Training and the live service both call add_features.

Every feature at time t uses only what was known at t. The labels look 30 minutes ahead.
"""

from __future__ import annotations

import holidays
import numpy as np
import pandas as pd

from ingest.clean import MONTREAL_TZ

STEP = pd.Timedelta(minutes=10)
TRENDS = {10: 1, 30: 3, 60: 6}  # minutes back -> grid steps back
HORIZON_STEPS = 3
SLOTS_PER_DAY = 144
MAX_KM = 50  # leaves out the Sherbrooke stations, about 130 km from the Montreal weather point
DOWNTOWN = (45.5019, -73.5674)

FEATURES = [
    "bikes", "ebikes", "docks", "bike_share", "report_age_min",
    "bikes_change_10", "bikes_change_30", "bikes_change_60",
    "hour_sin", "hour_cos", "weekday", "is_weekend", "is_holiday",
    "temp_c", "precip_mm", "wind_kmh",
    "usual_departures_30", "usual_arrivals_30", "usual_net_30",
    "lat", "lon",
]  # fmt: skip
TARGETS = ["empty_in_30", "full_in_30"]


def montreal_stations(stations: pd.DataFrame) -> pd.DataFrame:
    """Keep the stations near Montreal."""
    north_km = (stations["lat"] - DOWNTOWN[0]) * 111.2
    east_km = (stations["lon"] - DOWNTOWN[1]) * 111.2 * np.cos(np.radians(DOWNTOWN[0]))
    return stations[np.hypot(north_km, east_km) <= MAX_KM]


class UsualFlow:
    """Usual departures and arrivals in the next 30 minutes, from the station_flow table."""

    def __init__(self, flow: pd.DataFrame):
        self.stations = pd.Index(sorted(flow["station_id"].unique()))
        s, m = self.stations.get_indexer(flow["station_id"]), flow["month"].to_numpy(dtype=int) - 1
        w, slot = flow["weekend"].to_numpy(dtype=int), flow["slot"].to_numpy(dtype=int)
        seen = np.zeros((len(self.stations), 12, 2), dtype=bool)
        seen[s, m, w] = True
        self.next_30 = {}
        for name in ("departures", "arrivals"):
            usual = np.zeros((len(self.stations), 12, 2, SLOTS_PER_DAY), dtype="float32")
            usual[s, m, w, slot] = flow[name]
            usual[~seen] = np.nan  # no trips at all that month: unknown, not zero
            self.next_30[name] = sum(np.roll(usual, -k, axis=3) for k in range(HORIZON_STEPS))

    def lookup(self, name: str, station_id: pd.Series, local: pd.Series) -> np.ndarray:
        if self.stations.empty:  # a server without the station_flow table: unknown for every station
            return np.full(len(station_id), np.nan, dtype="float32")
        s = self.stations.get_indexer(station_id)
        slot = local.dt.hour * 6 + local.dt.minute // 10
        values = self.next_30[name][s, local.dt.month - 1, (local.dt.weekday >= 5).astype(int), slot]
        return np.where(s >= 0, values, np.nan).astype("float32")


def add_features(grid: pd.DataFrame, stations: pd.DataFrame, weather: pd.DataFrame, flow: UsualFlow) -> pd.DataFrame:
    """Add the FEATURES columns to grid rows (at, station_id, bikes, ebikes, docks, report_age_min).

    Trends need the hour of rows before each time. If those rows are missing, the trend is NaN.
    """
    df = grid.merge(montreal_stations(stations)[["station_id", "lat", "lon"]], on="station_id")
    df["bike_share"] = df["bikes"] / (df["bikes"] + df["docks"])

    bikes = _wide(df, "bikes")
    row, col = bikes.index.get_indexer(df["at"]), bikes.columns.get_indexer(df["station_id"])
    for minutes, steps in TRENDS.items():
        df[f"bikes_change_{minutes}"] = (bikes - bikes.shift(steps)).to_numpy()[row, col]

    local = df["at"].dt.tz_convert(MONTREAL_TZ)
    angle = 2 * np.pi * (local.dt.hour + local.dt.minute / 60) / 24
    df["hour_sin"], df["hour_cos"] = np.sin(angle), np.cos(angle)
    df["weekday"] = local.dt.weekday
    df["is_weekend"] = df["weekday"] >= 5
    quebec = holidays.country_holidays("CA", subdiv="QC", years=range(local.dt.year.min(), local.dt.year.max() + 1))
    day = local.dt.tz_localize(None).dt.normalize()
    df["is_holiday"] = day.isin(pd.to_datetime(list(quebec)))

    hourly = weather.set_index("observed_at")[["temp_c", "precip_mm", "wind_kmh"]]
    df[list(hourly)] = hourly.reindex(df["at"].dt.floor("h")).to_numpy()

    df["usual_departures_30"] = flow.lookup("departures", df["station_id"], local)
    df["usual_arrivals_30"] = flow.lookup("arrivals", df["station_id"], local)
    df["usual_net_30"] = df["usual_arrivals_30"] - df["usual_departures_30"]
    return df.astype(dict.fromkeys(FEATURES, "float32"))


def add_labels(df: pd.DataFrame) -> pd.DataFrame:
    """Add empty_in_30 and full_in_30. Rows with no usable state 30 minutes later are dropped."""
    out = df.copy()
    for target, column in zip(TARGETS, ("bikes", "docks"), strict=True):
        wide = _wide(df, column)
        later = wide.shift(-HORIZON_STEPS).to_numpy()
        row, col = wide.index.get_indexer(df["at"]), wide.columns.get_indexer(df["station_id"])
        out[target] = later[row, col]
    out = out.dropna(subset=TARGETS)
    return out.assign(**{t: out[t] == 0 for t in TARGETS})


def _wide(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """One row per grid time (with no times missing) and one column per station."""
    wide = df.pivot(index="at", columns="station_id", values=column).astype("float32")
    return wide.reindex(pd.date_range(wide.index[0], wide.index[-1], freq=STEP))
