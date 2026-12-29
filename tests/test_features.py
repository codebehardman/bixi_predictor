import numpy as np
import pandas as pd
import pytest

from features.build import FEATURES, STEP, UsualFlow, add_features, add_labels
from features.grid import pick_snapshots, usable_stations

START = pd.Timestamp("2026-10-09 12:00", tz="UTC")  # 08:00 in Montreal, a Friday
STATIONS = pd.DataFrame({"station_id": ["a", "far"], "lat": [45.52, 45.40], "lon": [-73.58, -71.89]})
WEATHER = pd.DataFrame(
    {
        "observed_at": pd.date_range(START, periods=5, freq="h"),
        "temp_c": [1.0, 2.0, 3.0, 4.0, 5.0],
        "precip_mm": 0.0,
        "wind_kmh": 9.0,
    }
)
FLOW = UsualFlow(
    pd.DataFrame(
        {
            "station_id": "a",
            "month": 10,
            "weekend": False,
            "slot": [48, 49, 50, 51],  # 08:00, 08:10, 08:20, 08:30
            "departures": [1.0, 2.0, 3.0, 100.0],
            "arrivals": [0.5, 0.5, 0.5, 100.0],
        }
    )
)


def make_grid(bikes, station="a"):
    bikes = np.asarray(bikes)
    return pd.DataFrame(
        {
            "at": START + STEP * np.arange(len(bikes)),
            "station_id": station,
            "bikes": bikes,
            "ebikes": 0,
            "docks": 10 - bikes,
            "report_age_min": 1.0,
        }
    )


def features(grid):
    return add_features(grid, STATIONS, WEATHER, FLOW).set_index("at")


def test_trends_flow_and_time():
    first, *_, last = features(make_grid([9, 8, 7, 6, 5, 4, 3])).itertuples()
    assert (last.bikes_change_10, last.bikes_change_30, last.bikes_change_60) == (-1, -3, -6)
    assert np.isnan(first.bikes_change_10)
    assert (first.usual_departures_30, first.usual_arrivals_30, first.usual_net_30) == (6.0, 1.5, -4.5)
    assert (first.weekday, first.is_weekend, first.is_holiday) == (4, 0, 0)
    assert (first.temp_c, last.temp_c) == (1.0, 2.0)


def test_missing_flow_is_unknown_not_an_error():
    empty = pd.DataFrame(columns=["station_id", "month", "weekend", "slot", "departures", "arrivals"])
    df = add_features(make_grid([5, 4]), STATIONS, WEATHER, UsualFlow(empty))
    assert df["usual_net_30"].isna().all()


def test_thanksgiving_is_a_holiday():
    grid = make_grid([5]).assign(at=pd.Timestamp("2026-10-12 12:00", tz="UTC"))
    assert features(grid)["is_holiday"].item() == 1


def test_changing_the_future_does_not_change_features():
    grid = make_grid(np.arange(14) % 10)
    changed = make_grid([*(np.arange(7) % 10), *[0] * 7])
    pd.testing.assert_frame_equal(features(grid)[FEATURES][:7], features(changed)[FEATURES][:7])


def test_one_hour_of_history_gives_the_same_features():
    """The live service only has the last hour; training has everything."""
    grid = make_grid(np.arange(20) % 10)
    pd.testing.assert_frame_equal(features(grid)[FEATURES].tail(1), features(grid.tail(7))[FEATURES].tail(1))


def test_labels_look_exactly_30_minutes_ahead():
    labelled = add_labels(add_features(make_grid([5, 5, 5, 0, 10, 5]), STATIONS, WEATHER, FLOW))
    assert labelled["empty_in_30"].tolist() == [True, False, False]
    assert labelled["full_in_30"].tolist() == [False, True, False]


def test_a_gap_is_not_bridged():
    grid = make_grid([5, 4, 3, 2, 1, 0]).drop(index=[3])
    df = features(grid)
    assert np.isnan(df["bikes_change_10"].iloc[3])
    assert df["bikes_change_30"].iloc[3] == -3
    labelled = add_labels(add_features(grid, STATIONS, WEATHER, FLOW))
    assert labelled["at"].tolist() == [START + STEP, START + 2 * STEP]


def test_stations_far_from_montreal_are_left_out():
    both = pd.concat([make_grid([5]), make_grid([5], station="far")])
    assert add_features(both, STATIONS, WEATHER, FLOW)["station_id"].tolist() == ["a"]


def test_grid_time_uses_newest_earlier_snapshot():
    assert pick_snapshots([1150, 1190, 1200, 1201, 3000]) == {1200: 1200, 1800: 1201, 3000: 3000}


@pytest.mark.parametrize(
    "change",
    [
        {"is_installed": 0},
        {"is_renting": 0},
        {"last_reported": 86400},
        {"num_bikes_available": 0, "num_docks_available": 0},
    ],
)
def test_unusable_stations_are_skipped(change):
    station = {
        "station_id": "a",
        "num_bikes_available": 3,
        "num_ebikes_available": 1,
        "num_docks_available": 7,
        "is_installed": 1,
        "is_renting": 1,
        "is_returning": 1,
        "last_reported": 1_790_000_000,
    }
    grid_s = 1_790_000_300
    assert usable_stations({"data": {"stations": [station]}}, grid_s) == [("a", 3, 1, 7, 5.0)]
    assert usable_stations({"data": {"stations": [station | change]}}, grid_s) == []
