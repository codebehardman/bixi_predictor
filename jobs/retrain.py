"""Phase 6: train a new model on recent weeks, and use it only if it beats the current one.

Run:  python -m jobs.retrain [--dry-run]

Of the last 10 weeks, the first 8 train the new model, the 9th chooses its size and warning levels,
and the 10th tests both models. The new one takes over if its PR-AUC, averaged over the two targets,
is higher. The model that was tested is the one that serves.
"""

from __future__ import annotations

import argparse
import gc

import numpy as np
import pandas as pd

from features.build import FEATURES, HORIZON_STEPS, STEP, TARGETS, add_features, add_labels
from features.dataset import HISTORY, load_context
from features.grid import SNAPSHOTS, build_grid
from ingest.clean import MONTREAL_TZ
from models import live
from models.evaluate import best_threshold, scores
from models.train import NOW_COLUMN, boosted

WEEK = pd.Timedelta(days=7)
WEEKS = 10


def examples(grid: pd.DataFrame, context: tuple) -> pd.DataFrame:
    """Features and labels for every half hour, built a week at a time to save memory."""
    parts = []
    for start in pd.date_range(grid["at"].min(), grid["at"].max(), freq=WEEK):
        end = start + WEEK
        near = grid[(grid["at"] >= start - HISTORY) & (grid["at"] < end + HORIZON_STEPS * STEP)]
        rows = add_labels(add_features(near, *context))
        keep = (rows["at"] >= start) & (rows["at"] < end) & (rows["at"].dt.minute % 30 == 0)
        parts.append(rows.loc[keep, ["at", *FEATURES, *TARGETS]])
    return pd.concat(parts, ignore_index=True)


def test_scores(rows: pd.DataFrame, target: str, prob: np.ndarray, warn_at: float) -> dict:
    truth, changing = rows[target].to_numpy(), rows[NOW_COLUMN[target]].to_numpy() > 0
    return {
        "all": scores(truth, prob, warn_at),
        "transitions": scores(truth[changing], prob[changing], warn_at),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="compare the models, but change nothing")
    dry_run = parser.parse_args().dry_run

    now = pd.Timestamp.now("UTC").floor("h")
    test_from, valid_from, train_from = now - WEEK, now - 2 * WEEK, now - WEEKS * WEEK
    current = live.load_info()
    if pd.Timestamp(current["trained_on"]["last"]) > test_from:
        print("The current model has already seen part of the last week, so a fair test is not possible yet.")
        if not dry_run:
            return

    first = min((int(p.name.split(".")[0]) for p in SNAPSHOTS.glob("*.json.gz")), default=now.timestamp())
    if first > (valid_from - WEEK).timestamp():
        print("At least 3 weeks of snapshots are needed, so there is nothing to train on yet.")
        return

    grid = build_grid(since=train_from)
    months = sorted(set(grid["at"].dt.tz_convert(MONTREAL_TZ).dt.month))
    data = examples(grid, load_context(months=months))
    del grid
    gc.collect()
    gap = HORIZON_STEPS * STEP  # labels must not reach into the next part
    train = data[data["at"] < valid_from - gap]
    valid = data[(data["at"] >= valid_from) & (data["at"] < test_from - gap)]
    test = data[data["at"] >= test_from]
    print(f"rows: {len(train):,} to train, {len(valid):,} to choose settings, {len(test):,} to test")
    if train.empty or valid.empty or test.empty:
        raise SystemExit("not enough data")

    info = {
        "version": f"{now:%Y-%m-%d}",
        "trained_on": {"first": train["at"].min().isoformat(), "last": valid["at"].max().isoformat()}
        | {"rows": len(train)},
        "targets": {},
    }
    old_boosters, boosters, old_auc, new_auc = live.load_boosters(current["version"]), {}, [], []
    for target in TARGETS:
        if not all(part[target].any() for part in (train, valid, test)):
            raise SystemExit(f"{target} never happened in one of the parts, so it cannot be learned or tested")
        boosters[target] = booster = boosted(train, valid, target)
        changing = valid[NOW_COLUMN[target]] > 0
        valid_prob = booster.predict(valid.loc[changing, FEATURES])
        warn_at = best_threshold(valid.loc[changing, target].to_numpy(), valid_prob)
        new = test_scores(test, target, booster.predict(test[FEATURES]), warn_at)
        old = test_scores(test, target, old_boosters[target].predict(test[FEATURES]), warn_at)
        old_auc.append(old["all"]["pr_auc"])
        new_auc.append(new["all"]["pr_auc"])
        days = [str(test_from.date()), str(now.date())]
        info["targets"][target] = {"trees": booster.best_iteration, "warn_at": warn_at}
        info["targets"][target]["earlier_test"] = {"days": days} | new
        print(f"{target}: PR-AUC {old['all']['pr_auc']:.3f} now, {new['all']['pr_auc']:.3f} new")

    if np.mean(new_auc) <= np.mean(old_auc):
        print("The current model is better, so it stays.")
    elif dry_run:
        print("The new model is better. Nothing was changed.")
    else:
        live.save(info, boosters)
        print(f"The new model is better. Version {info['version']} takes over.")


if __name__ == "__main__":
    main()
