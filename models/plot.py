"""Draw the calibration chart in the README from the saved test predictions.

Run:  python -m models.plot      (after both runs of models.train)
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from features.build import TARGETS
from features.dataset import DATASET
from models.train import RESULTS

SERIES = {"autumn": ("Autumn test, 10 to 15 Nov", "#257de0"), "all": ("Winter test, 16 to 27 Dec", "#f47230")}
TITLES = {"empty_in_30": "Empty in 30 minutes", "full_in_30": "Full in 30 minutes"}
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
MIN_ROWS = 200  # a point from fewer rows is mostly noise


def main() -> None:
    fig, axes = plt.subplots(1, 2, figsize=(9, 4.4), sharey=True, layout="constrained")
    for ax, target in zip(axes, TARGETS, strict=True):
        ax.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=(0, (4, 4)), label="Perfect")
        for run, (label, color) in SERIES.items():
            df = pd.read_parquet(DATASET.parent / f"{run}_test_predictions.parquet")
            bins = np.minimum((df[f"{target}_prob"] * 10).astype(int), 9)
            points = df.groupby(bins).agg(
                said=(f"{target}_prob", "mean"), happened=(target, "mean"), n=(target, "size")
            )
            points = points[points["n"] >= MIN_ROWS]
            ax.plot(points["said"], points["happened"], color=color, linewidth=2, marker="o", markersize=7,
                    markeredgecolor="white", markeredgewidth=1.5, label=label)  # fmt: skip
        ax.set_title(TITLES[target], loc="left", color=INK, fontsize=11)
        ax.set_xlabel("Chance the model gave", color=MUTED)
        ax.set(xlim=(0, 1), ylim=(0, 1), aspect="equal")
        ax.xaxis.set_major_formatter("{x:.0%}")
        ax.yaxis.set_major_formatter("{x:.0%}")
        ax.grid(color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(colors=MUTED, length=0)
        ax.spines[:].set_visible(False)
    axes[0].set_ylabel("How often it happened", color=MUTED)
    axes[0].legend(frameon=False, labelcolor=INK, loc="upper left", fontsize=9)
    fig.savefig(RESULTS / "calibration.png", dpi=160, facecolor="white", bbox_inches="tight")


if __name__ == "__main__":
    main()
