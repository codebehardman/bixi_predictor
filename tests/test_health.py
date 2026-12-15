from collector.health import health, snapshot_times


def test_counts_and_gap():
    now = 10_000
    times = [now - 600, now - 480, now - 120]
    count, gap = health(times, now, hours=1)
    assert count == 3
    assert gap == 3600 - 600  # from window start to first snapshot


def test_dead_collector_shows_gap():
    now = 100_000
    count, gap = health([now - 7200], now, hours=1)
    assert count == 0
    assert gap == 3600


def test_snapshot_times_ignores_other_files(tmp_path):
    for name in ["200.json.gz", "100.json.gz", "x.json.gz", "300.json.gz.tmp"]:
        (tmp_path / name).touch()
    assert snapshot_times(tmp_path) == [100, 200]
