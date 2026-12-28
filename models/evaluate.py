"""Scores shared by the baselines and the models."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve
from sklearn.metrics import precision_recall_fscore_support as prf


def best_threshold(truth: np.ndarray, prob: np.ndarray) -> float:
    """The threshold with the highest F1. Choose it on validation data, never on test data."""
    precision, recall, thresholds = precision_recall_curve(truth, prob)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-12)
    return float(thresholds[np.argmax(f1[:-1])])


def scores(truth: np.ndarray, prob: np.ndarray, threshold: float) -> dict[str, float]:
    precision, recall, f1, _ = prf(truth, prob >= threshold, average="binary", zero_division=0)
    return {
        "rows": len(truth),
        "threshold": threshold,
        "base_rate": float(np.mean(truth)),
        "pr_auc": float(average_precision_score(truth, prob)),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "brier": float(brier_score_loss(truth, prob)),
    }


def gain_interval(truth, prob, other, day, repeats=100, seed=0) -> tuple[float, float]:
    """95% interval for the PR-AUC gain of prob over other, by resampling whole days.

    Rows from the same day are alike, so resampling single rows would make the interval too narrow.
    """
    rng = np.random.default_rng(seed)
    rows = [np.flatnonzero(day == d) for d in np.unique(day)]
    gains = []
    for _ in range(repeats):
        pick = np.concatenate([rows[i] for i in rng.integers(len(rows), size=len(rows))])
        gains.append(
            average_precision_score(truth[pick], prob[pick]) - average_precision_score(truth[pick], other[pick])
        )
    low, high = np.percentile(gains, [2.5, 97.5])
    return float(low), float(high)
