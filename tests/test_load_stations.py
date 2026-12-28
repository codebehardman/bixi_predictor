from collector.poll import write_gzip_json
from ingest.load_stations import read_stations


def station(station_id, name, lat=45.5, lon=-73.5):
    return {"station_id": station_id, "name": name, "lat": lat, "lon": lon, "capacity": 19}


def test_newest_details_win_and_missing_stations_are_kept(tmp_path):
    write_gzip_json(
        tmp_path / "2026-11-06.json.gz", {"data": {"stations": [station("1", "old"), station("2", "summer")]}}
    )
    write_gzip_json(tmp_path / "2026-12-28.json.gz", {"data": {"stations": [station("1", "new")]}})
    out = read_stations(tmp_path)
    assert out["1"][1] == "new"
    assert out["2"][1] == "summer"


def test_entry_without_a_location_is_skipped(tmp_path):
    write_gzip_json(tmp_path / "2026-11-06.json.gz", {"data": {"stations": [station("1", "6404", 0.0, 0.0)]}})
    assert read_stations(tmp_path) == {}
