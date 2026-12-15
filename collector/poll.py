"""Poll the BIXI GBFS feed and save station_status snapshots as gzip JSON.

Run:  python -m collector.poll
Env:  BIXI_DATA_DIR   (default: data)
      BIXI_POLL_SECS  (default: 120)

Design notes (be ready to explain these in an interview):
- Feed URLs come from the GBFS discovery file, not hard-coded paths.
- A snapshot is written only when the feed's last_updated changes (no duplicates).
- Files are written to a temp name then renamed, so a crash never leaves a
  half-written .json.gz that the loader would choke on.
- Every error is logged and the loop keeps going: a crash at 2 a.m. costs a night of data.
- station_information is saved once per UTC day, because stations move and capacities change.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import pathlib
import time
from datetime import UTC, datetime

import requests

DISCOVERY_URL = "https://gbfs.velobixi.com/gbfs/gbfs.json"
LANG = "en"

log = logging.getLogger("collector")


def discover_feeds(session: requests.Session) -> dict[str, str]:
    """Return {feed_name: url} from the GBFS discovery file."""
    payload = session.get(DISCOVERY_URL, timeout=10).json()
    return {f["name"]: f["url"] for f in payload["data"][LANG]["feeds"]}


def write_gzip_json(path: pathlib.Path, payload: dict) -> None:
    """Atomically write payload to path as gzip JSON."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(tmp, "wt") as f:
        json.dump(payload, f)
    tmp.replace(path)


def run(data_dir: pathlib.Path, poll_secs: int) -> None:
    snap_dir = data_dir / "snapshots"
    info_dir = data_dir / "station_info"
    snap_dir.mkdir(parents=True, exist_ok=True)
    info_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    feeds: dict[str, str] = {}
    last_seen: int | None = None

    while True:
        try:
            if not feeds:
                feeds = discover_feeds(session)
                log.info("feeds: %s", feeds)

            resp = session.get(feeds["station_status"], timeout=10)
            resp.raise_for_status()
            payload = resp.json()
            updated = int(payload["last_updated"])
            if updated != last_seen:
                path = snap_dir / f"{updated}.json.gz"
                if not path.exists():
                    write_gzip_json(path, payload)
                    log.info("saved %s (%d stations)", path.name, len(payload["data"]["stations"]))
                last_seen = updated

            day = datetime.now(UTC).strftime("%Y-%m-%d")
            info_path = info_dir / f"{day}.json.gz"
            if not info_path.exists():
                info = session.get(feeds["station_information"], timeout=10)
                info.raise_for_status()
                write_gzip_json(info_path, info.json())
                log.info("saved station_information %s", info_path.name)
        except Exception:
            log.exception("poll failed")
            feeds = {}  # re-discover next time in case URLs moved
        time.sleep(poll_secs)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(pathlib.Path(os.environ.get("BIXI_DATA_DIR", "data")), int(os.environ.get("BIXI_POLL_SECS", "120")))


if __name__ == "__main__":
    main()
