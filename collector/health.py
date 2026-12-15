"""Collector health check (guide step 0.7).

Run:  python -m collector.health [--hours 24] [--dir data/snapshots]
Prints the number of snapshots in the window and the longest gap between them.
Exit code 1 if the longest gap exceeds --max-gap-min (default 10), so cron can alert.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import time


def snapshot_times(snap_dir: pathlib.Path) -> list[int]:
    """Epoch seconds of every snapshot, sorted. Filenames are <last_updated>.json.gz."""
    times = []
    for p in snap_dir.glob("*.json.gz"):
        stem = p.name.removesuffix(".json.gz")
        if stem.isdigit():
            times.append(int(stem))
    return sorted(times)


def health(times: list[int], now: int, hours: float) -> tuple[int, int]:
    """Return (count, longest_gap_seconds) for snapshots in the last `hours`.

    The gap from the newest snapshot to `now` counts too: a dead collector must show up.
    """
    start = now - int(hours * 3600)
    window = [t for t in times if t >= start]
    if not window:
        return 0, now - start
    points = [start, *window, now]
    return len(window), max(b - a for a, b in zip(points, points[1:], strict=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/snapshots", type=pathlib.Path)
    ap.add_argument("--hours", default=24, type=float)
    ap.add_argument("--max-gap-min", default=10, type=float)
    args = ap.parse_args(argv)

    count, gap = health(snapshot_times(args.dir), int(time.time()), args.hours)
    print(f"snapshots in last {args.hours:g}h: {count}")
    print(f"longest gap: {gap / 60:.1f} min")
    ok = gap <= args.max_gap_min * 60
    print("OK" if ok else "UNHEALTHY")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
