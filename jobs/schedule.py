"""Phase 6: run the regular jobs, each in its own process, and remember when they ran.

Run:  python -m jobs.schedule

The times are kept in the database, so a restart does not repeat or skip a job.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

from ingest.db import connect

JOBS = {  # module -> how often. A job that fails is tried again after RETRY.
    "ingest.run": timedelta(hours=1),
    "jobs.score": timedelta(hours=1),  # does nothing until a new day has ended
    "jobs.retrain": timedelta(days=7),
}
RETRY = timedelta(hours=1)
LIMIT_S = 3 * 3600
SAVE = """
INSERT INTO job_runs (job, finished_at, ok, seconds) VALUES (%s, now(), %s, %s)
ON CONFLICT (job) DO UPDATE SET finished_at = EXCLUDED.finished_at, ok = EXCLUDED.ok, seconds = EXCLUDED.seconds
"""

log = logging.getLogger("schedule")


def is_due(every: timedelta, last: tuple[datetime, bool] | None, now: datetime) -> bool:
    if last is None:
        return True
    finished_at, ok = last
    return now - finished_at >= (every if ok else min(every, RETRY))


def run(job: str) -> None:
    log.info("%s starts", job)
    start = time.monotonic()
    try:
        ok = subprocess.run([sys.executable, "-m", job], timeout=LIMIT_S).returncode == 0
    except subprocess.TimeoutExpired:
        ok = False
    seconds = time.monotonic() - start
    with connect() as conn:
        conn.execute(SAVE, (job, ok, seconds))
    log.log(logging.INFO if ok else logging.ERROR, "%s %s after %.0f s", job, "done" if ok else "FAILED", seconds)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    while True:
        try:
            with connect() as conn:
                last = {j: (at, ok) for j, at, ok in conn.execute("SELECT job, finished_at, ok FROM job_runs")}
            for job, every in JOBS.items():
                if is_due(every, last.get(job), datetime.now(UTC)):
                    run(job)
        except Exception:
            log.exception("could not check the jobs; trying again")
        time.sleep(60)


if __name__ == "__main__":
    main()
