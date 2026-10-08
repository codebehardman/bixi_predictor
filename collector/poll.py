import gzip, json, pathlib, time
import requests

# Confirm this URL from the feed list in Phase 0.4
STATUS_URL = "https://gbfs.velobixi.com/gbfs/2-2/en/station_status.json"
OUT = pathlib.Path("data/snapshots")
OUT.mkdir(parents=True, exist_ok=True)

last_seen = None
while True:
    try:
        payload = requests.get(STATUS_URL, timeout=10).json()
        if payload["last_updated"] != last_seen:
            last_seen = payload["last_updated"]
            with gzip.open(OUT / f"{last_seen}.json.gz", "wt") as f:
                json.dump(payload, f)
    except Exception as exc:
        print("poll failed:", exc)
    time.sleep(120)