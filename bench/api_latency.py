"""Phase 4.3 benchmark: how long /stations takes with and without the Redis cache.

Run:  python -m bench.api_latency      (needs Postgres, Redis and at least one stored prediction)

Starts the API twice, on spare ports, and sends the same requests to each, one at a time and
then from 8 clients at once.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np

REQUESTS = 1000
WARM_UP = 50
CLIENTS = 8


def timed(client: httpx.Client) -> float:
    start = time.perf_counter()
    client.get("/stations").raise_for_status()
    return (time.perf_counter() - start) * 1000


def many(url: str, count: int) -> list[float]:
    with httpx.Client(base_url=url) as client:
        return [timed(client) for _ in range(count)]


def wait_until_up(url: str) -> None:
    for _ in range(100):
        try:
            httpx.get(f"{url}/stations").raise_for_status()
            return
        except httpx.HTTPError:
            time.sleep(0.1)
    raise RuntimeError(f"{url} did not start")


def report(label: str, ms: list[float], seconds: float) -> None:
    p50, p95 = np.percentile(ms, [50, 95])
    print(f"{label:28} p50 {p50:6.2f} ms   p95 {p95:6.2f} ms   {len(ms) / seconds:6.0f} requests/s")


def measure(name: str, port: int, cache_seconds: int) -> None:
    url = f"http://127.0.0.1:{port}"
    command = [sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(port), "--log-level", "warning"]
    server = subprocess.Popen(command, env=os.environ | {"BIXI_CACHE_SECONDS": str(cache_seconds)})
    try:
        wait_until_up(url)
        many(url, WARM_UP)
        for clients in (1, CLIENTS):
            start = time.perf_counter()
            with ThreadPoolExecutor(clients) as pool:
                runs = list(pool.map(many, [url] * clients, [REQUESTS // clients] * clients))
            report(f"{name}, {clients} at a time", sum(runs, []), time.perf_counter() - start)
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    measure("no cache", 8011, 0)
    measure("Redis cache", 8012, 60)
