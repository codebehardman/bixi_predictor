import numpy as np
import pandas as pd

from models.evaluate import best_threshold, scores
from models.train import historical_rate, split_days


def test_threshold_separates_a_perfect_ranking():
    truth, prob = np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.6, 0.9])
    threshold = best_threshold(truth, prob)
    assert threshold == 0.6
    assert scores(truth, prob, threshold)["f1"] == 1.0


def test_splits_are_in_time_order_and_near_70_15_15():
    a, b, c, d = split_days("2026-10-09", "2026-12-28")
    assert a < b < c < d
    assert [(b - a).days, (c - b).days, (d - c).days] == [56, 12, 12]


def test_historical_rate_uses_training_rows_and_falls_back_to_the_mean():
    at = pd.to_datetime(["2026-10-09 12:00", "2026-10-09 12:10", "2026-10-09 15:00"], utc=True)
    train = pd.DataFrame({"at": at, "station_id": "a", "is_weekend": 0.0, "empty_in_30": [True, False, False]})
    part = train.iloc[[0, 0]].assign(station_id=["a", "new"])
    np.testing.assert_allclose(historical_rate(train, part, "empty_in_30"), [0.5, 1 / 3])
