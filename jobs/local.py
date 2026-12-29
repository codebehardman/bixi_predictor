"""Run the whole service on this computer: databases, collector, predictor, regular jobs, API and map.

Run:  python -m jobs.local      (Ctrl-C stops it)

Needs Docker running, a trained model in data/model/, and npm to build the map.
"""

from __future__ import annotations

import os
import pathlib
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from models.live import INFO

PORT = 8000
URL = f"http://localhost:{PORT}"
DASHBOARD = pathlib.Path("dashboard")
PAGE_SOURCES = ("src/**/*", "index.html", "package-lock.json", "vite.config.js")
PROGRAMS = {
    "collector": ["-m", "collector.poll"],
    "predictor": ["-m", "api.predict"],
    "scheduler": ["-m", "jobs.schedule"],
    "api": ["-m", "uvicorn", "api.main:app", "--port", str(PORT), "--log-level", "warning"],
}
READY_S = 180  # the first update after a long break has many snapshots to list


def run(*command: str, cwd: str | None = None) -> None:
    try:
        subprocess.run(command, cwd=cwd, check=True)
    except FileNotFoundError:
        sys.exit(f"{command[0]} is not installed.")
    except subprocess.CalledProcessError:
        sys.exit(f"This failed: {' '.join(command)}")


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def page_is_old(dashboard: pathlib.Path) -> bool:
    page = dashboard / "dist/index.html"
    if not page.exists():
        return True
    sources = (p for pattern in PAGE_SOURCES for p in dashboard.glob(pattern) if p.is_file())
    return max(p.stat().st_mtime for p in sources) > page.stat().st_mtime


def healthy() -> bool:
    try:
        return urllib.request.urlopen(f"{URL}/health", timeout=5).status == 200
    except (urllib.error.URLError, OSError):  # 503 until the first new prediction
        return False


def send(process: subprocess.Popen, what: signal.Signals) -> None:
    try:
        os.killpg(process.pid, what)
    except ProcessLookupError:
        pass  # it has already ended


def stop(running: dict[str, subprocess.Popen]) -> None:
    # Each program has its own process group, so a job that the scheduler started also stops.
    for process in running.values():
        send(process, signal.SIGTERM)
    for process in running.values():
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            send(process, signal.SIGKILL)


def main() -> None:
    if not INFO.exists():
        sys.exit("There is no trained model yet. The README explains how to build it.")
    if port_in_use(PORT):
        sys.exit(f"Port {PORT} is in use. The service may already be running: {URL}")
    if subprocess.run(["docker", "info"], capture_output=True).returncode:
        sys.exit("Docker is not running. Start Docker Desktop, wait a minute, and try again.")
    run("docker", "compose", "up", "-d", "--wait", "db", "redis")
    run(sys.executable, "-m", "jobs.migrate")
    if page_is_old(DASHBOARD):
        run("npm", "ci", cwd="dashboard")
        run("npm", "run", "build", cwd="dashboard")

    signal.signal(signal.SIGTERM, lambda *_: sys.exit())  # so that closing the terminal also stops the programs
    signal.signal(signal.SIGHUP, lambda *_: sys.exit())
    running, started, opened = {}, time.monotonic(), False
    try:
        for name, arguments in PROGRAMS.items():
            running[name] = subprocess.Popen([sys.executable, *arguments], start_new_session=True)
        while True:
            for name, process in running.items():
                if process.poll() is not None:
                    sys.exit(f"The {name} stopped with code {process.returncode}, so everything is stopping.")
            if not opened and healthy():
                print(f"\nReady: {URL}   (Ctrl-C stops it)\n", flush=True)
                webbrowser.open(URL)
                opened = True
            elif not opened and time.monotonic() - started > READY_S:
                print(f"\nStill no prediction. Look for errors above. The page is at {URL}\n", flush=True)
                opened = True
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop(running)
        print("Stopped. The databases still run; `docker compose stop` stops them.")


if __name__ == "__main__":
    main()
