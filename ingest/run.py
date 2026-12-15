"""Phase 2.5: one command to bring the database up to date.

Run:  python -m ingest.run   (schedule hourly with cron)
"""

import pathlib

from ingest import load_snapshots, load_weather


def main() -> None:
    print("snapshots:", load_snapshots.load_dir(pathlib.Path("data/snapshots")))
    load_weather.main()  # TODO(you): make this fetch only hours not yet loaded


if __name__ == "__main__":
    main()
