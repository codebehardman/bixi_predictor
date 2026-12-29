"""Phase 6: compare stored predictions with what happened 30 minutes later.

Run:  python -m jobs.score

Scores every finished day that has no scores yet, then deletes predictions older than KEEP_DAYS.
The scores are kept. In summer the predictions grow by about 800,000 rows a day, too many to keep.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss

from features.build import TARGETS
from features.dataset import read_table
from ingest.clean import MONTREAL_TZ
from ingest.db import connect
from models.train import NOW_COLUMN

AHEAD = pd.Timedelta(minutes=30)
TOLERANCE = pd.Timedelta(minutes=3)  # snapshots arrive about every 2 minutes
KEEP_DAYS = 30

UNSCORED = f"""
SELECT DISTINCT (predicted_at AT TIME ZONE '{MONTREAL_TZ}')::date AS day FROM predictions
WHERE predicted_at < (date_trunc('day', (now() - interval '1 hour') AT TIME ZONE '{MONTREAL_TZ}')
                      AT TIME ZONE '{MONTREAL_TZ}')
EXCEPT SELECT day FROM live_scores ORDER BY day
"""
INSERT = """
INSERT INTO live_scores (day, target, model_version, predictions, happened, pr_auc, pr_auc_same_as_now, brier,
                         changes, warnings, warnings_right)
VALUES (%(day)s, %(target)s, %(model_version)s, %(predictions)s, %(happened)s, %(pr_auc)s, %(pr_auc_same_as_now)s,
        %(brier)s, %(changes)s, %(warnings)s, %(warnings_right)s)
ON CONFLICT DO NOTHING
"""


def add_outcomes(predictions: pd.DataFrame) -> pd.DataFrame:
    """Add bikes_later and docks_later: the station's state 30 minutes on. Drop rows where it is unknown."""
    predictions = predictions.sort_values("predicted_at")
    later = predictions[["station_id", "predicted_at", "bikes", "docks"]].rename(
        columns={"predicted_at": "then", "bikes": "bikes_later", "docks": "docks_later"}
    )
    found = pd.merge_asof(
        predictions.assign(then=predictions["predicted_at"] + AHEAD),
        later,
        on="then",
        by="station_id",
        direction="nearest",
        tolerance=TOLERANCE,
    )
    return found.dropna(subset=["bikes_later"])


def score(rows: pd.DataFrame, target: str, warn_at: float) -> dict:
    """The numbers for one target, from rows with outcomes."""
    now, prob = rows[NOW_COLUMN[target]] == 0, rows[target]
    happened = rows[f"{NOW_COLUMN[target]}_later"] == 0
    change, warned = happened & ~now, (prob >= warn_at) & ~now
    any_happened = bool(happened.any())
    return {
        "predictions": len(rows),
        "happened": int(happened.sum()),
        "pr_auc": float(average_precision_score(happened, prob)) if any_happened else None,
        "pr_auc_same_as_now": float(average_precision_score(happened, now)) if any_happened else None,
        "brier": float(brier_score_loss(happened, prob, labels=[False, True])),
        "changes": int(change.sum()),
        "warnings": int(warned.sum()),
        "warnings_right": int((warned & change).sum()),
    }


def score_day(conn, day: date) -> None:
    start = pd.Timestamp(day, tz=MONTREAL_TZ)
    end = pd.Timestamp(day + pd.Timedelta(days=1), tz=MONTREAL_TZ)
    rows = read_table(
        conn,
        f"""SELECT station_id, predicted_at, bikes, docks, empty_prob AS empty_in_30, full_prob AS full_in_30,
                   model_version FROM predictions
            WHERE predicted_at >= '{start.isoformat()}' AND predicted_at < '{(end + AHEAD + TOLERANCE).isoformat()}'""",
    )
    rows["predicted_at"] = pd.to_datetime(rows["predicted_at"], utc=True)
    rows = add_outcomes(rows)
    rows = rows[rows["predicted_at"] < end]
    for version, part in rows.groupby("model_version"):
        info = conn.execute("SELECT info FROM model_versions WHERE version = %s", (version,)).fetchone()
        if info is None:
            continue  # its warning levels are unknown
        for target in TARGETS:
            result = score(part, target, info[0]["targets"][target]["warn_at"])
            conn.execute(INSERT, {"day": day, "target": target, "model_version": version} | result)
    print(f"{day}: {len(rows):,} predictions scored")


def main() -> None:
    with connect() as conn:
        for (day,) in conn.execute(UNSCORED).fetchall():
            score_day(conn, day)
            conn.commit()
        old = conn.execute(
            "DELETE FROM predictions WHERE predicted_at < now() - make_interval(days => %s)", (KEEP_DAYS,)
        ).rowcount
    print(f"{old:,} old predictions deleted")


if __name__ == "__main__":
    main()
