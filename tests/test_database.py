"""Tests of the SQL against a real, empty Postgres. Skipped unless TEST_DATABASE_URL is set:

docker compose exec db createdb -U bixi bixi_test
TEST_DATABASE_URL=postgresql://bixi:bixi_dev@localhost:5432/bixi_test pytest tests/test_database.py

They change the tables they find, so never point them at the real database.
"""

import json
import os

import pandas as pd
import pytest

from api import predict, store
from ingest.db import connect
from jobs import migrate, score

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")
NOW = pd.Timestamp.now("UTC").floor("min")


@pytest.fixture
def database(monkeypatch):
    if "test" not in URL.rsplit("/", 1)[-1]:
        pytest.fail("the database name must contain 'test'")
    monkeypatch.setenv("DATABASE_URL", URL)
    migrate.main()
    migrate.main()  # a second time must change nothing
    with connect() as conn:
        conn.execute("TRUNCATE predictions, stations, model_versions, live_scores CASCADE")
        conn.execute("INSERT INTO stations VALUES ('a', 'Berri', 45.5, -73.6, 10), ('b', 'Closed', 45.5, -73.6, 10)")
        info = {"targets": {"empty_in_30": {"warn_at": 0.3}, "full_in_30": {"warn_at": 0.3}}}
        conn.execute("INSERT INTO model_versions (version, info) VALUES ('v1', %s)", (json.dumps(info),))


def store_rows(start, bikes):
    """Predictions for station a every 10 minutes."""
    rows = pd.DataFrame({"at": pd.date_range(start, periods=len(bikes), freq="10min"), "bikes": bikes})
    rows = rows.assign(station_id="a", ebikes=0, docks=10 - rows["bikes"], empty_in_30=0.5, full_in_30=0.01)
    predict.store(rows, "v1")


def test_api_queries(database, monkeypatch):
    pool = store.ConnectionPool(URL, min_size=1, open=True)
    monkeypatch.setattr(store, "pool", pool)
    try:
        store_rows(NOW - pd.Timedelta(minutes=20), [4, 3, 2])
        latest = store.latest_predictions()
        assert [(r["id"], r["name"], r["bikes"]) for r in latest] == [("a", "Berri", 2)]
        assert [r["bikes"] for r in store.history("a", 1)] == [4, 3, 2]
        assert store.station("nowhere") is None
        assert store.last_prediction_at() == NOW
        assert store.recent_scores() == []
    finally:
        pool.close()


def test_finished_days_are_scored_once_and_old_predictions_deleted(database):
    noon = pd.Timestamp.now("America/Montreal").normalize() - pd.Timedelta(hours=60)  # noon, 3 days ago
    store_rows(noon.tz_convert("UTC"), [2, 2, 2, 0, 0, 0])
    store_rows(NOW, [5])  # today is not finished
    store_rows(NOW - pd.Timedelta(days=40), [5])
    score.main()
    with connect() as conn:
        rows = conn.execute(
            "SELECT day, predictions, changes, warnings, warnings_right FROM live_scores WHERE target = 'empty_in_30'"
        ).fetchall()
        kept = conn.execute("SELECT count(*) FROM predictions").fetchone()[0]
    assert rows == [(noon.date(), 3, 3, 3, 3)]
    assert kept == 7
    score.main()
