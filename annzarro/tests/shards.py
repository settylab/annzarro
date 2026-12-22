"""Split test files into balanced shards: ``pytest --shard I/N`` runs shard I of N.

CI runs the browser tests (annzarro/tests/browser) and the server's (everything else) in parallel
jobs, one shard each. A file is never split: its server and fixtures stay in one process. Files are
dealt out longest first, each to the shard with the least time so far, by the seconds recorded in
``browser/durations.json`` and ``durations.json``; a file not recorded counts as the median. Every
shard job collects the same files and computes the same split, so each file runs in exactly one.

After adding or growing tests, refresh the durations (any machine: only the proportions matter)::

    pytest -n 6 --dist loadfile --durations-jsonl durations.jsonl annzarro/tests/browser
    python -m annzarro.tests.shards durations.jsonl

A recording replaces the times of the browser tests, of the others, or of both: whichever it holds.
"""
import json
import os
import re
import sys
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
DURATIONS = {True: os.path.join(HERE, "browser", "durations.json"), False: os.path.join(HERE, "durations.json")}      # browser tests?


def parse_shard(text):
    """``"I/N"`` as ``(I, N)``, 1 <= I <= N."""
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", text or "")
    if not match or not 1 <= int(match.group(1)) <= int(match.group(2)):
        raise ValueError(f"--shard takes I/N with 1 <= I <= N, not {text!r}")
    return int(match.group(1)), int(match.group(2))


def load_durations():
    out = {}
    for path in DURATIONS.values():
        with open(path) as fh:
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


def _write_durations(*recordings):
    """Sum the seconds of ``--durations-jsonl`` recordings per file into ``DURATIONS``."""
    total = {True: {}, False: {}}
    for recording in recordings:
        with open(recording) as fh:
            for line in fh:
                row = json.loads(line)
                file = row["nodeid"].split("::")[0]
                times = total[file.startswith("annzarro/tests/browser/")]
                times[file] = times.get(file, 0.0) + row["total"]
    for browser, times in total.items():
        if times:
            with open(DURATIONS[browser], "w") as fh:
                json.dump({f: round(s, 1) for f, s in sorted(times.items())}, fh, indent=1)
                fh.write("\n")
            print(f"{len(times)} files, {sum(times.values()):.0f} s, written to {DURATIONS[browser]}")


if __name__ == "__main__":
    _write_durations(*sys.argv[1:])
