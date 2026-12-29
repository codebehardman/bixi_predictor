"""Phase 4.1: predict every open station whenever a new snapshot arrives.

Run:  python -m api.predict           (keeps running)
      python -m api.predict --once    (one round, then stop)

It reads the files that collector.poll writes, so the collector must run on the same machine.
Features come from features.build.add_features, the same code that built the training data.
Each round is stored in the predictions table, which the API reads.
"""

from __future__ import annotations

import argparse
import json
import logging
import time

import lightgbm as lgb
import pandas as pd

from features.build import FEATURES, TARGETS, add_features
from features.dataset import load_context
from features.grid import SNAPSHOTS, STEP_S, read_slot
from ingest import load_stations, load_weather
from ingest.clean import MONTREAL_TZ
from ingest.db import connect
from models import live

INFO_DIR = SNAPSHOTS.parent / "station_info"
HISTORY_STEPS = 6  # the longest trend looks back 60 minutes
CHECK_S = 10
HOUR_S = 3600
MAX_AGE_S = 600  # an older snapshot no longer describes "now"
INSERT = """
INSERT INTO predictions
  (station_id, predicted_at, bikes, ebikes, docks, empty_prob, full_prob, model_version)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT DO NOTHING
"""

REGISTER = """
INSERT INTO model_versions (version, info) VALUES (%s, %s)
ON CONFLICT (version) DO UPDATE SET info = EXCLUDED.info
"""

log = logging.getLogger("predict")


def recent_slots(times: list[int], now_s: int) -> dict[int, int]:
    """Map now, and each 10 minutes before it for an hour, to the newest snapshot known at that time."""
    slots = {}
    for k in range(HISTORY_STEPS + 1):
        at = now_s - k * STEP_S
        known = [t for t in times if at - STEP_S < t <= at]
        if known:
            slots[at] = max(known)
    return slots


def refresh_due(refreshed_s: float, now_s: float) -> bool:
    """True once a new hour begins, because the weather is stored by the hour."""
    return now_s // HOUR_S != refreshed_s // HOUR_S


def refresh_context():
    """Bring weather and station details up to date, then load what the features need."""
    try:
        load_weather.load()
    except Exception:
        log.exception("weather update failed; using what the database has")
    load_stations.load_dir(INFO_DIR)
    now = pd.Timestamp.now(MONTREAL_TZ)
    # Two hours ahead, so the usual flow of a new month is ready before the month begins.
    return load_context(months=sorted({now.month, (now + pd.Timedelta(hours=2)).month}))


def load_model() -> tuple[str, dict[str, lgb.Booster]]:
    """Load the live model, and record its warning levels so its predictions can be scored later."""
    info = live.load_info()
    boosters = live.load_boosters(info["version"])
    with connect() as conn:
        conn.execute(REGISTER, (info["version"], json.dumps(info)))
    log.info("using model %s", info["version"])
    return info["version"], boosters


def predict(grid: pd.DataFrame, context: tuple, boosters: dict[str, lgb.Booster]) -> pd.DataFrame:
    """Predict the newest time in the grid. The earlier rows are only used for the trends."""
    rows = add_features(grid, *context)
    rows = rows[rows["at"] == grid["at"].max()].copy()
    for target in TARGETS:
        rows[target] = boosters[target].predict(rows[FEATURES])
    return rows


def store(rows: pd.DataFrame, version: str) -> None:
    values = [
        (r.station_id, r.at.to_pydatetime(), int(r.bikes), int(r.ebikes), int(r.docks), r.empty_in_30, r.full_in_30)
        + (version,)
        for r in rows.itertuples()
    ]
    with connect() as conn, conn.cursor() as cur:
        cur.executemany(INSERT, values)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    once = parser.parse_args().once
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    context, refreshed, last = None, 0.0, None
    model_changed = folder_changed = None
    while True:
        try:
            if (changed := live.INFO.stat().st_mtime_ns) != model_changed:  # retraining replaced the model
                version, boosters = load_model()
                model_changed = changed
            if refresh_due(refreshed, time.time()):
                context, refreshed = refresh_context(), time.time()
            if (changed := SNAPSHOTS.stat().st_mtime_ns) != folder_changed:  # listing the whole folder is slow
                times = [int(p.name.split(".")[0]) for p in SNAPSHOTS.glob("*.json.gz")]
                folder_changed = changed
            newest = max(times, default=0)
            if newest != last and time.time() - newest <= MAX_AGE_S:
                started = time.perf_counter()
                slots = recent_slots(times, newest)
                rows = predict(pd.concat(map(read_slot, slots.items())), context, boosters)
                store(rows, version)
                last = newest
                took = time.perf_counter() - started
                log.info("%d stations, %d of 7 history points, %.2f s", len(rows), len(slots), took)
        except Exception:
            log.exception("prediction round failed; trying again")
        if once:
            return
        time.sleep(CHECK_S)


if __name__ == "__main__":
    main()
