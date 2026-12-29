import hashlib
import io
import os
import zipfile
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from jobs.local import page_is_old
from jobs.schedule import is_due
from jobs.score import add_outcomes, score
from jobs.starter import unpack

T0 = pd.Timestamp("2026-12-20 12:00", tz="UTC")


def test_outcome_is_the_state_30_minutes_later():
    minutes = [0, 2, 31, 90]
    rows = pd.DataFrame(
        {
            "station_id": "a",
            "predicted_at": [T0 + pd.Timedelta(minutes=m) for m in minutes],
            "bikes": [3, 2, 0, 9],
            "docks": [7, 8, 10, 1],
        }
    )
    other = rows.assign(station_id="b", bikes=5, docks=5)
    found = add_outcomes(pd.concat([rows, other])).query("station_id == 'a'")
    # 0 and 2 minutes both find the report at 31. The later ones have nothing 30 minutes on.
    assert found["bikes_later"].tolist() == [0, 0]
    assert found["docks_later"].tolist() == [10, 10]


def test_scores_count_warnings_and_changes():
    rows = pd.DataFrame(
        {
            "bikes": [0, 5, 5, 5, 5],
            "bikes_later": [0, 0, 0, 5, 5],
            "empty_in_30": [0.9, 0.5, 0.1, 0.4, 0.0],
        }
    )
    result = score(rows, "empty_in_30", warn_at=0.3)
    assert (result["predictions"], result["happened"]) == (5, 3)
    # The first row was already empty, so it is neither a change nor a warning.
    assert (result["changes"], result["warnings"], result["warnings_right"]) == (2, 2, 1)


def test_scores_when_it_never_happens():
    rows = pd.DataFrame({"bikes": [5, 5], "bikes_later": [4, 5], "empty_in_30": [0.1, 0.0]})
    result = score(rows, "empty_in_30", warn_at=0.3)
    assert (result["happened"], result["pr_auc"]) == (0, None)


def test_jobs_run_when_due_and_retry_sooner_after_a_failure():
    now, week = datetime(2026, 12, 28, tzinfo=UTC), timedelta(days=7)
    assert is_due(week, None, now)
    assert not is_due(week, (now - timedelta(days=6), True), now)
    assert is_due(week, (now - timedelta(days=7), True), now)
    assert is_due(week, (now - timedelta(hours=2), False), now)
    assert not is_due(week, (now - timedelta(minutes=5), False), now)


def test_the_page_is_built_again_only_after_a_change(tmp_path):
    source, page = tmp_path / "src/App.jsx", tmp_path / "dist/index.html"
    for path in (source, page):
        path.parent.mkdir()
        path.touch()
    os.utime(source, (100, 100))
    os.utime(page, (200, 200))
    assert not page_is_old(tmp_path)
    os.utime(source, (300, 300))
    assert page_is_old(tmp_path)
    page.unlink()
    assert page_is_old(tmp_path)


def test_the_starter_is_unpacked_only_if_it_is_the_expected_file(tmp_path):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("model/live.json", "{}")
    content = packed.getvalue()
    with pytest.raises(ValueError):
        unpack(content + b"x", hashlib.sha256(content).hexdigest(), tmp_path)
    assert not list(tmp_path.iterdir())
    unpack(content, hashlib.sha256(content).hexdigest(), tmp_path)
    assert (tmp_path / "model/live.json").read_text() == "{}"
