from datetime import UTC, datetime, timedelta

import pytest
import redis
from fastapi.testclient import TestClient

from api import main, store
from api.predict import recent_slots, refresh_due

INFO = {"targets": {"empty_in_30": {"warn_at": 0.15}, "full_in_30": {"warn_at": 0.20}}, "version": "test"}


class FakeCache:
    def __init__(self):
        self.data, self.expiry = {}, None

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex):
        self.data[key], self.expiry = value, ex

    def ping(self):
        return True


class BrokenCache:
    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise redis.ConnectionError

        return fail


def row(**change):
    now = {"bikes": 5, "ebikes": 1, "docks": 5, "empty_in_30": 0.01, "full_in_30": 0.01}
    return now | change


@pytest.fixture
def api(monkeypatch):
    """The API with a fake database and cache. The tests need neither running."""
    at = datetime.now(UTC)
    place = {"id": "a", "name": "Métro Mont-Royal", "lat": 45.5, "lon": -73.6}
    latest = [place | row(empty_in_30=0.5) | {"predicted_at": at, "model_version": "test"}]
    monkeypatch.setattr(main, "cache", FakeCache())
    monkeypatch.setattr(main, "CACHE_SECONDS", 60)
    monkeypatch.setattr(main, "model_info", lambda: INFO)
    monkeypatch.setattr(store, "latest_predictions", lambda: latest)
    monkeypatch.setattr(store, "station", lambda i: place | {"capacity": 10} if i == "a" else None)
    monkeypatch.setattr(store, "history", lambda i, hours: [row() | {"at": at}])
    monkeypatch.setattr(store, "last_prediction_at", lambda: at)
    monkeypatch.setattr(store, "recent_scores", lambda: [])
    return TestClient(main.app)  # without "with", so the real connection pool stays closed


def test_stations_are_cached_for_a_minute(api, monkeypatch):
    first = api.get("/stations")
    assert first.headers["x-cache"] == "miss"
    assert (
        first.json()["stations"][0] | {"status": "soon_empty", "name": "Métro Mont-Royal"}
        == (first.json()["stations"][0])
    )
    monkeypatch.setattr(store, "latest_predictions", lambda: pytest.fail("should come from the cache"))
    second = api.get("/stations")
    assert second.headers["x-cache"] == "hit"
    assert second.content == first.content
    assert main.cache.expiry == 60


def test_stations_and_health_work_when_the_cache_is_down(api, monkeypatch):
    monkeypatch.setattr(main, "cache", BrokenCache())
    assert len(api.get("/stations").json()["stations"]) == 1
    health = api.get("/health")
    assert (health.status_code, health.json()["cache"]) == (200, "down")


def test_stations_before_the_first_prediction(api, monkeypatch):
    monkeypatch.setattr(store, "latest_predictions", lambda: [])
    assert api.get("/stations").json() == {"predicted_at": None, "model_version": None, "stations": []}


def test_one_station(api):
    body = api.get("/stations/a").json()
    assert (body["now"]["status"], len(body["history"])) == ("ok", 1)
    assert api.get("/stations/nowhere").status_code == 404
    assert api.get("/stations/a?hours=1000").status_code == 422


def test_a_station_out_of_the_feed_has_no_current_state(api, monkeypatch):
    monkeypatch.setattr(store, "history", lambda i, hours: [row() | {"at": datetime.now(UTC) - timedelta(minutes=30)}])
    assert api.get("/stations/a").json()["now"] is None


def test_model(api):
    assert api.get("/model").json() == INFO | {"live_scores": []}


def test_health_fails_when_predictions_stop(api, monkeypatch):
    assert api.get("/health").status_code == 200
    monkeypatch.setattr(store, "last_prediction_at", lambda: datetime.now(UTC) - timedelta(minutes=11))
    assert api.get("/health").status_code == 503


def test_health_fails_when_the_database_is_down(api, monkeypatch):
    def down():
        raise ConnectionError

    monkeypatch.setattr(store, "last_prediction_at", down)
    health = api.get("/health")
    assert (health.status_code, health.json()["database"]) == (503, "down")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, "ok"),
        ({"bikes": 0, "empty_in_30": 0.9}, "empty"),
        ({"docks": 0}, "full"),
        ({"empty_in_30": 0.15}, "soon_empty"),
        ({"empty_in_30": 0.14, "full_in_30": 0.19}, "ok"),
        ({"empty_in_30": 0.21, "full_in_30": 0.22}, "soon_empty"),  # further above its own level
    ],
)
def test_status(change, expected):
    assert main.status(row(**change), 0.15, 0.20) == expected


def test_weather_is_refreshed_when_a_new_hour_begins():
    assert refresh_due(0, 7205)  # first round
    assert not refresh_due(7205, 10799)
    assert refresh_due(10799, 10800)


def test_recent_slots_skip_gaps_and_never_use_later_snapshots():
    now = 100_000
    assert recent_slots([now - 1300, now - 700, now - 601, now - 100, now], now) == {
        now: now,
        now - 600: now - 601,
        now - 1200: now - 1300,
    }
