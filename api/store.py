"""Database reads for the API."""

from __future__ import annotations

import os
from datetime import datetime

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from ingest.db import DEFAULT_URL

pool = ConnectionPool(os.environ.get("DATABASE_URL", DEFAULT_URL), min_size=1, max_size=8, open=False, timeout=5)

LATEST = """
SELECT p.station_id AS id, s.name, s.lat, s.lon, p.bikes, p.ebikes, p.docks,
       p.empty_prob AS empty_in_30, p.full_prob AS full_in_30, p.predicted_at, p.model_version
FROM predictions p JOIN stations s USING (station_id)
WHERE p.predicted_at = (SELECT max(predicted_at) FROM predictions)
ORDER BY s.name
"""
STATION = "SELECT station_id AS id, name, lat, lon, capacity FROM stations WHERE station_id = %s"
HISTORY = """
SELECT predicted_at AS at, bikes, ebikes, docks, empty_prob AS empty_in_30, full_prob AS full_in_30
FROM predictions
WHERE station_id = %s AND predicted_at > now() - make_interval(hours => %s)
ORDER BY predicted_at
"""


SCORES = """
SELECT day, target, model_version, predictions, happened, pr_auc, pr_auc_same_as_now, brier,
       changes, warnings, warnings_right
FROM live_scores WHERE day > current_date - 15 ORDER BY day DESC, target
"""


def fetch(query: str, params: tuple = ()) -> list[dict]:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(query, params).fetchall()


def latest_predictions() -> list[dict]:
    return fetch(LATEST)


def station(station_id: str) -> dict | None:
    return next(iter(fetch(STATION, (station_id,))), None)


def history(station_id: str, hours: int) -> list[dict]:
    return fetch(HISTORY, (station_id, hours))


def recent_scores() -> list[dict]:
    return fetch(SCORES)


def last_prediction_at() -> datetime | None:
    return fetch("SELECT max(predicted_at) AS at FROM predictions")[0]["at"]
