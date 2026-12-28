"""Phase 3.4: train the models and compare them with two simple baselines.

Run:  python -m models.train all        (8 October to 28 December; the test weeks are winter)
      python -m models.train autumn     (stops before the network shrinks for winter)
      python -m models.train live       (the model the API uses: every day of data, no test)

Each of the first two runs splits by time: first 70% of days to train, next 15% to choose settings, last 15% to test.
Results go to models/results/<run>.json and the models to data/model/<run>_<target>.txt.
The live run copies its number of trees and warning thresholds from the "all" run, so run that first.
"""

from __future__ import annotations

import argparse
import json
import pathlib

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from features.build import FEATURES, HORIZON_STEPS, STEP, TARGETS
from features.dataset import DATASET
from ingest.clean import MONTREAL_TZ
from models.evaluate import best_threshold, gain_interval, scores

RUNS = {"all": ("2026-10-09", "2026-12-28"), "autumn": ("2026-10-09", "2026-11-16")}  # end day not included
NOW_COLUMN = {"empty_in_30": "bikes", "full_in_30": "docks"}
RESULTS = pathlib.Path("models/results")
PARAMS = {
    "objective": "binary",
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_data_in_leaf": 500,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "num_threads": 4,
    "seed": 0,
    "verbose": -1,
}


def split_days(start: str, end: str) -> list[pd.Timestamp]:
    """The four boundaries of the 70/15/15 split, at midnight in Montreal."""
    days = pd.date_range(start, end, tz=MONTREAL_TZ)
    n = len(days) - 1
    return [days[0], days[round(n * 0.70)], days[round(n * 0.85)], days[-1]]


def load_part(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Rows from start to end. The last 30 minutes are dropped, because their labels fall in the next part."""
    last = end.tz_convert("UTC") - HORIZON_STEPS * STEP
    return pd.read_parquet(DATASET, filters=[("at", ">=", start.tz_convert("UTC")), ("at", "<", last)])


def historical_rate(train: pd.DataFrame, part: pd.DataFrame, target: str) -> np.ndarray:
    """How often this station had this label at this hour, on weekdays or weekends, in the training data."""

    def keys(df):
        return [df["station_id"], df["at"].dt.tz_convert(MONTREAL_TZ).dt.hour, df["is_weekend"]]

    rates = train[target].groupby(keys(train)).mean()
    found = rates.reindex(pd.MultiIndex.from_arrays(keys(part))).to_numpy()
    return np.where(np.isnan(found), train[target].mean(), found)


def logistic(train: pd.DataFrame, target: str):
    model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=300))
    return model.fit(train[FEATURES], train[target])


def boosted(train: pd.DataFrame, valid: pd.DataFrame, target: str) -> lgb.Booster:
    data = lgb.Dataset(train[FEATURES], train[target])
    return lgb.train(
        PARAMS,
        data,
        num_boost_round=1000,
        valid_sets=[lgb.Dataset(valid[FEATURES], valid[target], reference=data)],
        callbacks=[lgb.early_stopping(40, verbose=False)],
    )


def run(name: str) -> dict:
    a, b, c, d = split_days(*RUNS[name])
    train, valid, test = load_part(a, b), load_part(b, c), load_part(c, d)
    # Rows 10 minutes apart are nearly the same, so the models learn from one grid time in three.
    fit = train[train["at"].dt.minute % 30 == 0]
    test_day = test["at"].dt.tz_convert(MONTREAL_TZ).dt.dayofyear.to_numpy()
    out = {
        "days": {"train": [str(a.date()), str(b.date())], "valid": [str(b.date()), str(c.date())]}
        | {"test": [str(c.date()), str(d.date())]},
        "rows": {"train": len(train), "fitted": len(fit), "valid": len(valid), "test": len(test)},
        "stations": {k: int(v["station_id"].nunique()) for k, v in (("train", train), ("test", test))},
    }
    for target in TARGETS:
        logit, booster = logistic(fit, target), boosted(fit, valid, target)
        booster.save_model(DATASET.parent / f"{name}_{target}.txt", num_iteration=booster.best_iteration)
        predict = {
            "persistence": lambda df, t=target: (df[NOW_COLUMN[t]] == 0).to_numpy(dtype=float),
            "historical rate": lambda df, t=target: historical_rate(train, df, t),
            "logistic regression": lambda df, m=logit: m.predict_proba(df[FEATURES])[:, 1],
            "lightgbm": lambda df, m=booster: m.predict(df[FEATURES], num_iteration=m.best_iteration),
        }
        truth, truth_valid = test[target].to_numpy(), valid[target].to_numpy()
        # Transitions: the station is not empty (or full) now. Most of the value is in calling these
        # changes early, so they get their own threshold. One threshold for all rows is set mainly by
        # the easy cases, stations that are already empty.
        changing, changing_valid = (part[NOW_COLUMN[target]].to_numpy() > 0 for part in (test, valid))
        table, probs = {}, {}
        for model, prob_of in predict.items():
            prob, prob_valid = prob_of(test), prob_of(valid)
            probs[model] = prob
            limit = limit_changing = 0.5
            if model != "persistence":
                limit = best_threshold(truth_valid, prob_valid)
                limit_changing = best_threshold(truth_valid[changing_valid], prob_valid[changing_valid])
            table[model] = {
                "all": scores(truth, prob, limit),
                "transitions": scores(truth[changing], prob[changing], limit_changing),
            }
        gain = booster.feature_importance("gain")
        out[target] = {
            "trees": booster.best_iteration,
            "models": table,
            "lightgbm_gain_over_logistic_95": gain_interval(
                truth, probs["lightgbm"], probs["logistic regression"], test_day
            ),
            "importance": {FEATURES[i]: round(float(gain[i] / gain.sum()), 4) for i in np.argsort(-gain)},
        }
        test[f"{target}_prob"] = probs["lightgbm"].astype("float32")
    keep = ["at", "station_id", "bikes", "docks", *TARGETS, *(f"{t}_prob" for t in TARGETS)]
    test[keep].to_parquet(DATASET.parent / f"{name}_test_predictions.parquet")
    return out


def train_live() -> dict:
    """Fit on every day there is. Its scores are unknown until its stored predictions can be checked."""
    tested = json.loads((RESULTS / "all.json").read_text())
    data = pd.read_parquet(DATASET)
    first, last = data["at"].min(), data["at"].max()
    fit = data[data["at"].dt.minute % 30 == 0]
    del data
    info = {
        "version": f"{last:%Y-%m-%d}",
        "trained_on": {"first": first.isoformat(), "last": last.isoformat(), "rows": len(fit)},
        "targets": {},
    }
    for target in TARGETS:
        trees = tested[target]["trees"]
        booster = lgb.train(PARAMS, lgb.Dataset(fit[FEATURES], fit[target]), num_boost_round=trees)
        booster.save_model(DATASET.parent / f"live_{target}.txt")
        test = tested[target]["models"]["lightgbm"]
        info["targets"][target] = {
            "trees": trees,
            "warn_at": test["transitions"]["threshold"],
            "earlier_test": {"days": tested["days"]["test"], "all": test["all"], "transitions": test["transitions"]},
        }
    (DATASET.parent / "live.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", choices=[*RUNS, "live"])
    name = parser.parse_args().run
    if name == "live":
        print(json.dumps(train_live(), indent=2))
        return
    out = run(name)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(out, indent=2) + "\n")
    print(out["days"], out["rows"], out["stations"])
    for target in TARGETS:
        print(f"\n{target}: {out[target]['trees']} trees")
        flat = {(m, part): v[part] for m, v in out[target]["models"].items() for part in ("all", "transitions")}
        print(pd.DataFrame(flat).T.round(3).to_string())
        print("gain over logistic, 95%:", out[target]["lightgbm_gain_over_logistic_95"])


if __name__ == "__main__":
    main()
