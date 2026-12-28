"""Tests for ingest/clean.py."""

import pathlib

import pandas as pd
import pytest

from ingest import clean

FIX = pathlib.Path(__file__).parent / "fixtures"


def test_haversine_known_distance():
    # ~1.11 km per 0.01 deg latitude
    assert clean.haversine_m(45.50, -73.57, 45.51, -73.57) == pytest.approx(1112, rel=0.01)


def test_to_utc_epoch_ms():
    out = clean.to_utc(pd.Series([1717230900000]))
    assert out.iloc[0] == pd.Timestamp("2024-06-01 08:35:00", tz="UTC")


def test_to_utc_local_string_summer_is_edt():
    out = clean.to_utc(pd.Series(["2019-06-01 08:15:00"]))
    assert out.iloc[0] == pd.Timestamp("2019-06-01 12:15:00", tz="UTC")  # EDT = UTC-4


def test_to_utc_bad_value_is_nat():
    assert pd.isna(clean.to_utc(pd.Series(["not a date"])).iloc[0])


@pytest.mark.parametrize("name", ["trips_epoch_ms.csv", "trips_local_str.csv"])
def test_clean_trips_shape(name):
    out = clean.clean_trips(pd.read_csv(FIX / name))
    assert list(out.columns) == ["start_station", "end_station", "started_at", "ended_at"]
    assert out["started_at"].notna().all()
    assert str(out["started_at"].dt.tz) == "UTC"


def test_to_utc_missing_epoch_is_nat():
    out = clean.to_utc(pd.Series([1717230900000, None]))
    assert out.notna().tolist() == [True, False]


def test_clean_trips_rejects_unknown_format():
    with pytest.raises(ValueError, match="unknown trip file format"):
        clean.clean_trips(pd.DataFrame({"a": [1]}))


STATIONS = pd.DataFrame(
    {
        "station_id": ["1", "2"],
        "name": ["Berri / de Maisonneuve", "Metcalfe"],
        "lat": [45.5153, 45.5003],
        "lon": [-73.5614, -73.5714],
    }
)


def test_match_station_exact_name():
    assert clean.match_station("Berri / de Maisonneuve", 0, 0, STATIONS) == "1"


def test_match_station_nearest_within_50m():
    assert clean.match_station("renamed", 45.5005, -73.5714, STATIONS) == "2"  # ~22 m away


def test_match_station_too_far():
    assert clean.match_station("renamed", 45.6, -73.6, STATIONS) is None


def test_snapshot_rows():
    payload = {
        "last_updated": 200,
        "data": {
            "stations": [
                {
                    "station_id": "1",
                    "num_bikes_available": 3,
                    "num_ebikes_available": 1,
                    "num_docks_available": 7,
                    "is_renting": 1,
                    "last_reported": 1791492209,
                }
            ]
        },
    }
    (row,) = clean.snapshot_rows(payload)
    assert row[0] == "1" and row[2:] == (3, 1, 7, True)
    assert row[1] == pd.Timestamp(1791492209, unit="s", tz="UTC")


@pytest.mark.parametrize("placeholder", [0, 86400])
def test_snapshot_rows_skips_station_that_never_reported(placeholder):
    station = {
        "station_id": "1",
        "num_bikes_available": 0,
        "num_docks_available": 0,
        "is_renting": 1,
        "last_reported": placeholder,
    }
    assert clean.snapshot_rows({"last_updated": 200, "data": {"stations": [station]}}) == []
