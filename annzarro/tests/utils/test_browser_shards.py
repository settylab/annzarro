"""CI's shards (``pytest --shard I/N``) run every test exactly once and take about equally long."""
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from annzarro.tests import shards as shards_module
from annzarro.tests.shards import load_durations, parse_shard, split

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
BROWSER = sorted(os.path.relpath(p, REPO).replace(os.sep, "/")
                 for p in glob.glob(os.path.join(REPO, "annzarro", "tests", "browser", "test_*.py")))
SHARDS = 8                  # .github/workflows/full-suite.yml: the browser tests
SERVER_SHARDS = 4           # the same: everything else on Python 3.13
RELEASE_ZARR_SHARDS = 3     # the same: everything but the page's tests, with the release zarr
SERVER = sorted(p.relative_to(REPO).as_posix() for p in Path(REPO, "annzarro", "tests").rglob("test_*.py") if p.parent.name != "browser")


@pytest.mark.parametrize("n", [1, 2, 3, SHARDS, 7, len(BROWSER) + 3],
                         ids=["1-shard", "2-shards", "3-shards", "ci-shards", "7-shards", "more-shards-than-files"])
def test_every_browser_file_is_in_exactly_one_shard(n):
    shards = split(BROWSER, n, load_durations())
    flat = [f for s in shards for f in s]
    assert len(shards) == n
    assert sorted(flat) == BROWSER


def test_a_file_without_a_recorded_duration_still_runs():
    files = BROWSER + ["annzarro/tests/browser/test_not_recorded_yet.py"]
    assert sorted(f for s in split(files, SHARDS, load_durations()) for f in s) == sorted(files)


def test_the_recorded_durations_balance_the_shards():
    durations = load_durations()
    for files, n in ((BROWSER, SHARDS), (SERVER, SERVER_SHARDS), ([f for f in SERVER if "/e2e/" not in f], RELEASE_ZARR_SHARDS)):
        recorded = [f for f in files if f in durations]
        assert len(recorded) >= 0.8 * len(files), "too many files without a time: record them again (annzarro/tests/shards.py)"
        loads = [sum(durations.get(f, 0) for f in s) for s in split(files, n, durations)]
        assert max(loads) < 1.1 * sum(loads) / n, loads


def test_a_recording_replaces_the_times_of_the_tests_it_holds(tmp_path, monkeypatch):
    paths = {browser: tmp_path / f"{browser}.json" for browser in (True, False)}
    monkeypatch.setattr(shards_module, "DURATIONS", paths)
    for path in paths.values():
        path.write_text('{"annzarro/tests/gone.py": 1.0}')
    recording = tmp_path / "r.jsonl"
    recording.write_text("".join(json.dumps({"nodeid": f"annzarro/tests/core/test_a.py::{t}", "total": s}) + "\n" for t, s in (("x", 1.25), ("y[a::b]", 2.0))))
    shards_module._write_durations(recording, recording)
    assert load_durations() == {"annzarro/tests/gone.py": 1.0, "annzarro/tests/core/test_a.py": 6.5}
    assert json.loads(paths[False].read_text()) == {"annzarro/tests/core/test_a.py": 6.5}


@pytest.mark.parametrize("text", ["0/4", "5/4", "1", "a/b", ""])
def test_a_malformed_shard_is_refused(text):
    with pytest.raises(ValueError):
        parse_shard(text)


def _collected(*args):
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                          "-p", "no:xdist", *args, "annzarro/tests/browser"],
                         cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    return [line for line in out.stdout.splitlines() if "::" in line]


def test_the_shards_collect_every_browser_test_once():
    """Through pytest itself: the --shard hook in conftest.py, on the real collection."""
    if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
        pytest.importorskip("playwright.sync_api")
    every = _collected()
    assert every
    parts = [_collected("--shard", f"{i}/{SHARDS}") for i in range(1, SHARDS + 1)]
    assert all(parts)
    assert sorted(t for p in parts for t in p) == sorted(every)
