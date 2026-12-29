"""The files that Git does not hold but the service needs: the trained model and the usual trips per station.

They are published as starter.zip in a GitHub release, and jobs.local downloads them on the first start.

Run:  python -m jobs.starter      (writes data/starter.zip from this computer's model and database)

After you publish a new one, change URL and SHA256 below.
"""

from __future__ import annotations

import hashlib
import io
import pathlib
import subprocess
import urllib.request
import zipfile

from ingest.db import connect
from models import live

URL = "https://github.com/codebehardman/bixi_predictor/releases/download/data-2026-12-28/starter.zip"
SHA256 = "daf3ef0da9efcee2f1c547d0a116cf55b06c20bedbc8786100c2cd48848d49b4"
DATA = pathlib.Path("data")
DUMP = DATA / "seed.dump"
TABLES = ("stations", "station_flow")
IN_DB = ["docker", "compose", "exec", "-T", "db"]


def unpack(content: bytes, sha256: str, folder: pathlib.Path) -> None:
    """Check that the file is the expected one, then unpack it. The model description goes last."""
    if hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError("starter.zip is not the expected file")
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        for name in sorted(z.namelist(), key=lambda n: n.endswith("live.json")):
            z.extract(name, folder)


def download() -> None:
    print(f"Downloading the trained model from {URL}")
    with urllib.request.urlopen(URL, timeout=60) as reply:
        unpack(reply.read(), SHA256, DATA)


def restore() -> None:
    """Fill the tables that are still empty. Tables with data are left alone."""
    if not DUMP.exists():
        return
    with connect() as conn:
        empty = [t for t in TABLES if not conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone()]
    for table in empty:
        with DUMP.open("rb") as f:
            command = [*IN_DB, "pg_restore", "-U", "bixi", "-d", "bixi", "--data-only", "-t", table]
            subprocess.run(command, stdin=f, check=True)
        print(f"filled the table {table}")


def main() -> None:
    tables = [a for t in TABLES for a in ("-t", t)]
    with DUMP.open("wb") as f:
        subprocess.run([*IN_DB, "pg_dump", "-U", "bixi", "-Fc", "--data-only", *tables, "bixi"], stdout=f, check=True)
    version = live.load_info()["version"]
    model = [live.INFO, *sorted(live.MODEL_DIR.glob(f"live_{version}_*.txt"))]
    path = DATA / "starter.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for file in [DUMP, *model]:
            z.write(file, file.relative_to(DATA))
    print(f"{path}: {path.stat().st_size / 1e6:.0f} MB, sha256 {hashlib.sha256(path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
