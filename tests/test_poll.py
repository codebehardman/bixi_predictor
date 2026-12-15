import gzip
import json

from collector.poll import write_gzip_json


def test_write_is_atomic_and_readable(tmp_path):
    path = tmp_path / "1.json.gz"
    write_gzip_json(path, {"a": 1})
    assert json.load(gzip.open(path, "rt")) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))
