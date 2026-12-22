"""CI's browser shards (``pytest --shard I/N``) run every browser test exactly once."""
import glob
import json
import os
import subprocess
import sys

import pytest

from annzarro.tests.shards import (MAX_UNRECORDED, load_durations, parse_shard, split, unrecorded,
                                   write_durations)

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
BROWSER = sorted(os.path.relpath(p, REPO).replace(os.sep, "/")
                 for p in glob.glob(os.path.join(REPO, "annzarro", "tests", "browser", "test_*.py")))
SHARDS = 4      # .github/workflows/full-suite.yml: matrix shard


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
    loads = [sum(durations.get(f, 0) for f in s) for s in split(BROWSER, SHARDS, durations)]
    assert max(loads) < 1.25 * sum(loads) / SHARDS, loads


def test_most_browser_files_have_a_recorded_duration():
    missing = unrecorded(BROWSER, load_durations())
    assert len(missing) <= MAX_UNRECORDED * len(BROWSER), (
        f"{len(missing)} of {len(BROWSER)} browser files have no recorded duration, so the shards are guesswork; "
        "refresh: python -m annzarro.tests.shards .gate/runs/<run>-L3/durations.jsonl")


def test_the_gates_recording_is_summed_per_browser_file(tmp_path):
    a, b = "annzarro/tests/browser/test_a.py", "annzarro/tests/browser/test_b.py"
    rows = [(a + "::test_1", 2.0), (a + "::test_2[x y]", 3.0), (b + "::test_1", 1.0), ("annzarro/tests/e2e/test_c.py::test_1", 9.0)]
    recording, out = tmp_path / "durations.jsonl", tmp_path / "durations.json"
    recording.write_text("".join(json.dumps({"nodeid": n, "total": t}) + "\n" for n, t in rows))
    write_durations(str(recording), str(out), files=[a, b])
    assert load_durations(str(out)) == {a: 5.0, b: 1.0}


def test_a_recording_of_a_few_files_does_not_replace_the_durations(tmp_path):
    a = "annzarro/tests/browser/test_a.py"
    recording, out = tmp_path / "durations.jsonl", tmp_path / "durations.json"
    recording.write_text(json.dumps({"nodeid": a + "::test_1", "total": 2.0}) + "\n")
    with pytest.raises(SystemExit):
        write_durations(str(recording), str(out), files=[a, "annzarro/tests/browser/test_b.py"])
    assert not out.exists()


@pytest.mark.parametrize("text", ["0/4", "5/4", "1", "a/b", ""])
def test_a_malformed_shard_is_refused(text):
    with pytest.raises(ValueError):
        parse_shard(text)


def _collected(*args):
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                          "-p", "no:xdist", *args, "annzarro/tests/browser"],
                         cwd=REPO, capture_output=True, text=True, timeout=300)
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
