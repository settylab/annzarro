"""Split test files into balanced shards: ``pytest --shard I/N`` runs shard I of N.

CI runs the browser tests (annzarro/tests/browser) and the server's (everything else) in parallel
jobs, one shard each. A file is never split: its server and fixtures stay in one process. Files are
dealt out longest first, each to the shard with the least time so far, by the seconds recorded in
``browser/durations.json`` and ``durations.json``; a file not recorded counts as the median. Every
shard job collects the same files and computes the same split, so each file runs in exactly one.

After adding or growing tests, refresh the durations from any full run's per-test times (any machine: only
the proportions matter). ``gate L3`` records them, and so does ``pytest --durations-jsonl FILE``::

    python -m annzarro.tests.shards .gate/runs/<run>-L3/durations.jsonl

A recording replaces the times of the browser tests, of the others, or of both: whichever it holds. One that leaves out
more than ``MAX_UNRECORDED`` of those files (an L1 or L2 run) is refused.
"""
import glob
import json
import os
import re
import sys
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
DURATIONS = {True: os.path.join(HERE, "browser", "durations.json"), False: os.path.join(HERE, "durations.json")}      # browser tests?
PREFIX = "annzarro/tests/browser/"
# the share of files that may lack a recorded time before the durations count as stale
MAX_UNRECORDED = 0.2


def parse_shard(text):
    """``"I/N"`` as ``(I, N)``, 1 <= I <= N."""
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", text or "")
    if not match or not 1 <= int(match.group(1)) <= int(match.group(2)):
        raise ValueError(f"--shard takes I/N with 1 <= I <= N, not {text!r}")
    return int(match.group(1)), int(match.group(2))


def load_durations():
    out = {}
    for path in DURATIONS.values():
        with open(path, encoding="utf-8") as fh:
            out.update(json.load(fh))
    return out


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


def test_files(browser):
    """The test files of this tree: those of the browser folder, or all others."""
    top = os.path.dirname(os.path.dirname(HERE))
    found = [os.path.relpath(p, top).replace(os.sep, "/") for p in glob.glob(os.path.join(HERE, "**", "test_*.py"), recursive=True)]
    return sorted(f for f in found if f.startswith(PREFIX) == browser)


def write_durations(*recordings, paths=None, files=None):
    """Sum the seconds of ``--durations-jsonl`` recordings per file (a test that ran more than once: the median) into ``DURATIONS``."""
    per_test = {}
    for recording in recordings:
        with open(recording, encoding="utf-8") as fh:
            for line in filter(str.strip, fh):
                row = json.loads(line)
                per_test.setdefault(row["nodeid"], []).append(row["total"])
    total = {True: {}, False: {}}
    for nodeid, seconds in per_test.items():
        file = nodeid.split("::")[0]
        times = total[file.startswith(PREFIX)]
        times[file] = times.get(file, 0.0) + median(seconds)
    out = {}
    for browser, seen in total.items():
        if seen:
            wanted = test_files(browser) if files is None else [f for f in files if f.startswith(PREFIX) == browser]
            times = {f: seen[f] for f in wanted if f in seen}
            missing = unrecorded(wanted, times)
            if not times or len(missing) > MAX_UNRECORDED * len(wanted):
                sys.exit(f"no time for {len(missing)} of {len(wanted)} files: take a recording of the whole folder (nothing written)")
            out[browser] = times
    if not out:
        sys.exit("no test in the recording (nothing written)")
    for browser, times in out.items():
        path = (paths or DURATIONS)[browser]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({f: round(s, 1) for f, s in sorted(times.items())}, fh, indent=1)
            fh.write("\n")
        print(f"{len(times)} files, {sum(times.values()):.0f} s, written to {path}")


if __name__ == "__main__":
    write_durations(*sys.argv[1:])
