"""Draw the benchmark chart in the README from bench/results/results.csv.

Run:  python -m bench.plot
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd

from bench.run import RESULTS

TITLES = {
    "Q1": "Q1  Latest report of every station",
    "Q2": "Q2  One station, one day",
    "Q3": "Q3  Hourly averages, 7 days",
    "Q4": "Q4  Busiest start stations, one month",
}
INK, MUTED, GRID, DOT = "#191919", "#666666", "#e6e6e6", "#257de0"


def main() -> None:
    data = pd.read_csv(RESULTS / "results.csv")
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex=True, layout="constrained")
    for ax, (test, title) in zip(axes.flat, TITLES.items(), strict=True):
        rows = data[data["test"] == test].sort_values("median", ascending=False)
        labels = rows["database"] + ", " + rows["setup"]
        ax.scatter(rows["median"], range(len(rows)), s=60, color=DOT, zorder=3)
        for y, ms in enumerate(rows["median"]):
            text = f"{ms:,.0f} ms" if ms >= 10 else f"{ms:.1f} ms"
            ax.annotate(text, (ms, y), xytext=(8, 0), textcoords="offset points", va="center", fontsize=9, color=INK)
        ax.set_yticks(range(len(rows)), labels, color=INK, fontsize=9)
        ax.set_ylim(-0.6, len(rows) - 0.4)
        ax.set_title(title, loc="left", fontsize=11, color=INK)
        ax.set_xscale("log")
        ax.set_xlim(0.3, 20_000)
        ax.set_xticks([1, 10, 100, 1000, 10_000], ["1 ms", "10 ms", "100 ms", "1 s", "10 s"])
        ax.minorticks_off()
        ax.grid(axis="x", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        ax.tick_params(axis="x", colors=MUTED, labelbottom=True)
        ax.spines[:].set_visible(False)
    fig.supxlabel("Median time, shorter is better. Each step is 10 times longer.", color=MUTED, fontsize=9)
    fig.savefig(RESULTS / "queries.png", dpi=150, facecolor="white")


if __name__ == "__main__":
    main()
