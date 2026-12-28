import pandas as pd

from ingest.load_trips import station_counts, usual_locations


def test_usual_location_is_the_one_with_most_trips():
    raw = pd.DataFrame(
        {
            "STARTSTATIONNAME": ["A", "A", "A"],
            "STARTSTATIONLATITUDE": [45.1, 45.2, 45.2],
            "STARTSTATIONLONGITUDE": [-73.1, -73.2, -73.2],
            "ENDSTATIONNAME": ["B", None, "B"],
            "ENDSTATIONLATITUDE": [45.5, None, 45.5],
            "ENDSTATIONLONGITUDE": [-73.5, None, -73.5],
        }
    )
    places = usual_locations([station_counts(raw), station_counts(raw)]).set_index("name")
    assert places.loc["A", ["lat", "lon", "n"]].tolist() == [45.2, -73.2, 4]
    assert places.loc["B", "n"] == 4
    assert len(places) == 2
