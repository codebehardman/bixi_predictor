"""The model that serves predictions: data/model/live.json, and one LightGBM file per target.

live.json names its version and is replaced last, so a reader never sees half of a new model.
"""

from __future__ import annotations

import json
import pathlib

import lightgbm as lgb

from features.build import TARGETS

MODEL_DIR = pathlib.Path("data/model")
INFO = MODEL_DIR / "live.json"


def load_info() -> dict:
    return json.loads(INFO.read_text())


def load_boosters(version: str) -> dict[str, lgb.Booster]:
    return {t: lgb.Booster(model_file=MODEL_DIR / f"live_{version}_{t}.txt") for t in TARGETS}


def save(info: dict, boosters: dict[str, lgb.Booster]) -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for target, booster in boosters.items():
        booster.save_model(MODEL_DIR / f"live_{info['version']}_{target}.txt", num_iteration=booster.best_iteration)
    new = INFO.with_suffix(".tmp")
    new.write_text(json.dumps(info, indent=2) + "\n")
    new.replace(INFO)
