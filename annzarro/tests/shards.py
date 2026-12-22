"""Split test files into balanced shards: ``pytest --shard I/N`` runs shard I of N.

CI runs the browser tests (annzarro/tests/browser) in parallel jobs, one shard each. A file
is never split: its server and fixtures stay in one process. Files are dealt out longest
first, each to the shard with the least time so far, by the seconds recorded in
``browser/durations.json``; a file not recorded counts as the median. Every shard job
collects the same files and computes the same split, so each file runs in exactly one.

After adding or growing browser tests, refresh the durations from any full run's per-test
times (any machine: only the proportions matter). ``gate L3`` records them::

    python -m annzarro.tests.shards .gate/runs/<run>-L3/durations.jsonl

A ``pytest --durations=0`` log of annzarro/tests/browser is read too. A recording that leaves
out more than ``MAX_UNRECORDED`` of the files (an L1 or L2 run) is refused, and the shard
tests (utils/test_browser_shards.py) fail once that many files have no entry.
"""
import glob
import json
import os
import re
import sys
from statistics import median

TESTS = os.path.dirname(os.path.abspath(__file__))
DURATIONS = os.path.join(TESTS, "browser", "durations.json")
PREFIX = "annzarro/tests/browser/"
# the share of browser files that may lack a recorded time before the durations count as stale
MAX_UNRECORDED = 0.2


def parse_shard(text):
    """``"I/N"`` as ``(I, N)``, 1 <= I <= N."""
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", text or "")
    if not match or not 1 <= int(match.group(1)) <= int(match.group(2)):
        raise ValueError(f"--shard takes I/N with 1 <= I <= N, not {text!r}")
    return int(match.group(1)), int(match.group(2))


def load_durations(path=DURATIONS):
    try:
        with open(path) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def split(files, n, durations):
    """``files`` (repo-relative paths) as ``n`` lists, every file in exactly one."""
    known = [durations[f] for f in files if f in durations]
    default = median(known) if known else 1.0
    shards = [[] for _ in range(n)]
    load = [0.0] * n
    for f in sorted(set(files), key=lambda f: (-durations.get(f, default), f)):
        i = load.index(min(load))
        shards[i].append(f)
        load[i] += durations.get(f, default)
    return shards


def unrecorded(files, durations):
    """The files with no recorded time: ``split`` can only guess their weight."""
    return [f for f in files if f not in durations]


def read_recording(path):
    """Seconds per browser file, from the gate's ``durations.jsonl`` or a ``--durations=0`` log."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = [ln for ln in fh if ln.strip()]
    total = {}
    if lines and lines[0].lstrip().startswith("{"):
        per_test = {}
        for line in lines:
            row = json.loads(line)
            per_test.setdefault(row["nodeid"], []).append(row["total"])
        for nodeid, seconds in per_test.items():
            f = nodeid.split("::")[0]
            if f.startswith(PREFIX):
                total[f] = total.get(f, 0.0) + median(seconds)
    else:
        for line in lines:
            m = re.match(r"([\d.]+)s (?:call|setup|teardown)\s+(%s[^:\s]+\.py)" % PREFIX, line)
            if m:
                total[m.group(2)] = total.get(m.group(2), 0.0) + float(m.group(1))
    return total


def browser_files():
    return [PREFIX + os.path.basename(p) for p in glob.glob(os.path.join(TESTS, "browser", "test_*.py"))]


def write_durations(recording, path=DURATIONS, files=None):
    """Record the times of ``recording`` for the browser files of this tree."""
    files = browser_files() if files is None else files
    seen = read_recording(recording)
    total = {f: seen[f] for f in files if f in seen}
    missing = unrecorded(files, total)
    if not total or len(missing) > MAX_UNRECORDED * len(files):
        sys.exit(f"{recording}: no time for {len(missing)} of {len(files)} browser files; "
                 "take a recording of the whole browser directory (nothing written)")
    with open(path, "w") as fh:
        json.dump({f: round(s, 1) for f, s in sorted(total.items())}, fh, indent=1)
        fh.write("\n")
    print(f"{len(total)} files, {sum(total.values()):.0f} s, written to {path}; "
          f"{len(missing)} files not in the recording count as the median")


if __name__ == "__main__":
    write_durations(sys.argv[1])
