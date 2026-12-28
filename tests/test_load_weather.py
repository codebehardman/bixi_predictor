from datetime import UTC, datetime

from ingest.load_weather import weather_rows


def test_skips_future_and_empty_hours():
    payload = {
        "hourly": {
            "time": ["2026-12-28T10:00", "2026-12-28T11:00", "2026-12-28T12:00"],
            "temperature_2m": [1.5, None, 3.0],
            "precipitation": [0.0, 0.0, 0.0],
            "wind_speed_10m": [9.0, 9.0, 9.0],
        }
    }
    now = datetime(2026, 12, 28, 11, 30, tzinfo=UTC)
    assert weather_rows(payload, now) == [(datetime(2026, 12, 28, 10, tzinfo=UTC), 1.5, 0.0, 9.0)]
