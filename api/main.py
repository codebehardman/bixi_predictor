"""Phase 4.2: the public API. It only reads what api.predict has stored.

Run:  uvicorn api.main:app --port 8000
Env:  REDIS_URL            (default: redis://localhost:6379/0)
      BIXI_CACHE_SECONDS   (default: 60; 0 turns the cache off)
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import redis
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.staticfiles import StaticFiles

from api import store

MODEL_INFO = pathlib.Path("data/model/live.json")  # not models.live, which would load LightGBM here
DASHBOARD = pathlib.Path("dashboard/dist")
CACHE_KEY = "stations"
CACHE_SECONDS = int(os.environ.get("BIXI_CACHE_SECONDS", "60"))
STALE_AFTER = timedelta(minutes=10)

log = logging.getLogger("api")
cache = redis.Redis.from_url(
    os.environ.get("REDIS_URL", "redis://localhost:6379/0"), socket_timeout=0.2, socket_connect_timeout=0.2
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.pool.open()
    yield
    store.pool.close()


app = FastAPI(title="BIXI station predictor", lifespan=lifespan)


def model_info() -> dict:
    return json.loads(MODEL_INFO.read_text())  # read each time, because retraining replaces it


def status(row: dict, warn_empty: float, warn_full: float) -> str:
    """empty or full now; soon_empty or soon_full if the model's chance passes its warning level; else ok."""
    if row["bikes"] == 0:
        return "empty"
    if row["docks"] == 0:
        return "full"
    # Compare each chance with its own warning level, because the two levels differ.
    risk = {"soon_empty": row["empty_in_30"] / warn_empty, "soon_full": row["full_in_30"] / warn_full}
    worst = max(risk, key=risk.get)
    return worst if risk[worst] >= 1 else "ok"


def warning_levels() -> tuple[float, float]:
    targets = model_info()["targets"]
    return targets["empty_in_30"]["warn_at"], targets["full_in_30"]["warn_at"]


def build_stations() -> bytes:
    rows, levels = store.latest_predictions(), warning_levels()
    predicted_at = rows[0]["predicted_at"] if rows else None
    version = rows[0]["model_version"] if rows else None
    stations = [
        {k: v for k, v in r.items() if k not in ("predicted_at", "model_version")}
        | {
            "empty_in_30": round(r["empty_in_30"], 3),
            "full_in_30": round(r["full_in_30"], 3),
            "status": status(r, *levels),
        }
        for r in rows
    ]
    body = {"predicted_at": predicted_at, "model_version": version, "stations": stations}
    return json.dumps(jsonable_encoder(body), ensure_ascii=False).encode()


@app.get("/stations")
def stations() -> Response:
    """Every open station with its chances for the next 30 minutes. Cached, because everyone gets the same answer."""
    body, hit = None, "off"
    if CACHE_SECONDS:
        try:
            body = cache.get(CACHE_KEY)
            hit = "hit" if body else "miss"
        except redis.RedisError:
            log.warning("cache read failed; using the database")
    if body is None:
        body = build_stations()
        if CACHE_SECONDS:
            try:
                cache.set(CACHE_KEY, body, ex=CACHE_SECONDS)
            except redis.RedisError:
                log.warning("cache write failed")
    return Response(body, media_type="application/json", headers={"X-Cache": hit})


@app.get("/stations/{station_id}")
def station(station_id: str, hours: int = Query(3, ge=1, le=24)) -> dict:
    """One station with its recent history. `now` is null if it is not in the live feed, for example in winter."""
    found = store.station(station_id)
    if found is None:
        raise HTTPException(404, "unknown station")
    rows = store.history(station_id, hours)
    now = rows[-1] if rows and datetime.now(UTC) - rows[-1]["at"] <= STALE_AFTER else None
    return found | {"now": now and now | {"status": status(now, *warning_levels())}, "history": rows}


@app.get("/model")
def model() -> dict:
    """What the live model was trained on, how it scored in testing, and how it did on each recent day."""
    return model_info() | {"live_scores": store.recent_scores()}


@app.get("/health")
def health(response: Response) -> dict:
    """200 if fresh predictions are being served, 503 if not. A lost cache only makes the service slower."""
    try:
        last = store.last_prediction_at()
        database = "ok"
    except Exception:
        log.exception("database check failed")
        last, database = None, "down"
    try:
        cache.ping()
        cache_state = "ok"
    except redis.RedisError:
        cache_state = "down"
    fresh = last is not None and datetime.now(UTC) - last <= STALE_AFTER
    if not fresh:
        response.status_code = 503
    return {"ok": fresh, "database": database, "cache": cache_state, "last_prediction_at": last}


if DASHBOARD.is_dir():
    app.mount("/", StaticFiles(directory=DASHBOARD, html=True))
