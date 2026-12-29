"""Write the live model in a small form that a web page can run, for the version without a server.

Run:  python -m models.export_web      (after training a new live model)

Writes dashboard/public/model/:
  info.json             version, warning levels, feature names, Quebec holidays, stations with a usual flow
  <target>.bin.gz       the trees (layout in dashboard/src/browser/model.js)
  flow-<month>.bin.gz   usual departures and arrivals in the next 30 minutes
It also writes dashboard/test/parity.json: real feed data and the answers Python gives for it. The
JavaScript copy of the features is tested against these answers.
"""

from __future__ import annotations

import gzip
import json
import pathlib

import holidays
import lightgbm as lgb
import numpy as np
import pandas as pd

from api.predict import predict, recent_slots
from features.build import DOWNTOWN, FEATURES, MAX_KM, TARGETS, UsualFlow
from features.dataset import load_context
from features.grid import SNAPSHOTS, read_slot
from models import live

OUT = pathlib.Path("dashboard/public/model")
PARITY = pathlib.Path("dashboard/test/parity.json")
HOLIDAY_YEARS = 5
PARITY_TIMES = ["2026-10-17 21:30", "2026-11-03 13:10", "2026-12-23 22:40"]  # weekend, winter time, few stations
PARITY_STATIONS = 40
GAP_S = (1200, 2400)  # snapshots this long before each example are left out, as when a page has just opened


def pack_trees(booster: lgb.Booster) -> bytes:
    """Flatten every tree into arrays. Children and leaves are numbered inside their own tree."""
    names = ("num_leaves", "threshold", "leaf_value", "left_child", "right_child", "split_feature", "decision_type")
    found = {name: [] for name in names}
    for line in booster.model_to_string().split("\nTree=", 1)[1].splitlines():
        name, _, values = line.partition("=")
        if name in found:
            found[name].append(np.array(values.split(), dtype=float))
        elif line == "end of trees":
            break
    arrays = {name: np.concatenate(parts) for name, parts in found.items()}
    # Features are float32. Rounding a threshold down to float32 keeps every "feature <= threshold" the same.
    threshold = arrays["threshold"].astype("<f4")
    above = threshold > arrays["threshold"]
    threshold[above] = np.nextafter(threshold[above], np.float32(-np.inf))
    return b"".join(
        a.tobytes()
        for a in (
            arrays["num_leaves"].astype("<i4"),
            threshold,
            arrays["leaf_value"].astype("<f4"),
            arrays["left_child"].astype("<i2"),
            arrays["right_child"].astype("<i2"),
            arrays["split_feature"].astype("u1"),
            arrays["decision_type"].astype("u1"),
        )
    )


def pack_flow(flow: UsualFlow, month: int) -> bytes:
    """float32 [departures or arrivals][station][weekday or weekend][slot] for one month (1 to 12)."""
    both = [flow.next_30[name][:, month - 1] for name in ("departures", "arrivals")]
    return np.stack(both).astype("<f4").tobytes()


def write_gzip(path: pathlib.Path, content: bytes) -> None:
    path.write_bytes(gzip.compress(content, mtime=0))  # no time inside, so the same content is the same file


def parity_case(at: str, times: list[int], context: tuple, boosters: dict[str, lgb.Booster]) -> dict:
    """The feed as it was at one time, cut to a few stations, and what Python predicts from it."""
    wanted = pd.Timestamp(at, tz="UTC").timestamp()
    newest = max(t for t in times if t <= wanted)
    slots = recent_slots([t for t in times if not GAP_S[0] < newest - t < GAP_S[1]], newest)
    rows = predict(pd.concat(map(read_slot, slots.items())), context, boosters)
    rows = rows.sample(min(PARITY_STATIONS, len(rows)), random_state=0).sort_values("station_id")
    keep = set(rows["station_id"])

    feeds = []
    for snapshot in sorted(set(slots.values())):
        with gzip.open(SNAPSHOTS / f"{snapshot}.json.gz") as f:
            feed = json.load(f)
        # The unusable stations stay in, because the page must leave them out itself.
        shut = [s["station_id"] for s in feed["data"]["stations"] if not s["is_renting"]][:5]
        feed["data"]["stations"] = [s for s in feed["data"]["stations"] if s["station_id"] in keep.union(shut)]
        feeds.append(feed)
    stations, weather, _ = context
    hour = weather[weather["observed_at"] == pd.Timestamp(newest, unit="s", tz="UTC").floor("h")].iloc[0]
    return {
        "feeds": feeds,
        "stations": stations[stations["station_id"].isin(keep)].to_dict("records"),
        "weather": [float(hour[c]) for c in ("temp_c", "precip_mm", "wind_kmh")],
        "expected": {
            r["station_id"]: {
                "features": [None if np.isnan(r[f]) else float(r[f]) for f in FEATURES],
                "chances": [r[t] for t in TARGETS],
            }
            for r in rows.to_dict("records")
        },
    }


def main() -> None:
    info = live.load_info()
    boosters = live.load_boosters(info["version"])
    context = load_context()
    flow = context[2]
    OUT.mkdir(parents=True, exist_ok=True)

    for target, booster in boosters.items():
        write_gzip(OUT / f"{target}.bin.gz", pack_trees(booster))
    for month in range(1, 13):
        write_gzip(OUT / f"flow-{month}.bin.gz", pack_flow(flow, month))
    first_year = pd.Timestamp(info["trained_on"]["last"]).year
    quebec = holidays.country_holidays("CA", subdiv="QC", years=range(first_year - 1, first_year + HOLIDAY_YEARS))
    page_info = {
        "version": info["version"],
        "features": FEATURES,
        "warn_at": {t: info["targets"][t]["warn_at"] for t in TARGETS},
        "downtown": DOWNTOWN,
        "max_km": MAX_KM,
        "holidays": sorted(day.isoformat() for day in quebec),
        "flow_stations": list(flow.stations),
    }
    (OUT / "info.json").write_text(json.dumps(page_info) + "\n")

    times = [int(p.name.split(".")[0]) for p in SNAPSHOTS.glob("*.json.gz")]
    cases = [parity_case(at, times, context, boosters) for at in PARITY_TIMES]
    PARITY.write_text(json.dumps(cases) + "\n")
    size = sum(p.stat().st_size for p in OUT.iterdir())
    print(f"{OUT}: {size / 1e6:.1f} MB, {sum(len(c['expected']) for c in cases)} examples for the test")


if __name__ == "__main__":
    main()
