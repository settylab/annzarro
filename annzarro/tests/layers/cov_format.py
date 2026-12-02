"""The per-test coverage record: the one shape every collector writes and the map (S3) reads.

One JSON file per test under ``<out>/tests/``::

    {"v": 1, "test": "<pytest node id | node suite file>", "kind": "browser" | "python" | "node-suite",
     "wall_s": 1.2, "flush_s": 0.3,
     "outcome": "passed" | "failed" | "skipped",           # a failed test keeps its coverage
     "incomplete": ["navigation"],                        # absent when complete: reasons lines may be missing
     "js": {"static/js/app.js": [[3, 9], [12, 12]]},          # repo-relative path -> inclusive line runs
     "py": {"annzarro/server/app.py": [[10, 40]]}}

Several collectors may contribute to one test (browser JS, server subprocess Python, in-process Python); writing a
record merges by union, so the order does not matter and a repeated harvest changes nothing.
"""
import hashlib
import json
import os
import re

from annzarro.tests.layers.cov_v8 import runs, unruns

VERSION = 1


def slug(key):
    """File-name-safe, collision-free name for a node id."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", key)[-120:] + "." + hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def record_path(out, key):
    return os.path.join(out, "tests", slug(key) + ".json")


def write_record(out, key, kind, js=None, py=None, wall_s=None, flush_s=None, incomplete=None, outcome=None):
    """Merge ``js``/``py`` (``{path: iterable of line numbers}``) into the record of ``key``."""
    path = record_path(out, key)
    rec = {"v": VERSION, "test": key, "kind": kind, "js": {}, "py": {}}
    if os.path.exists(path):
        with open(path) as fh:
            rec = json.load(fh)
    for name, new in (("js", js), ("py", py)):
        for src, lines in (new or {}).items():
            have = unruns(rec[name].get(src, []))
            rec[name][src] = runs(sorted(have | set(lines)))
    if incomplete:
        rec["incomplete"] = sorted(set(rec.get("incomplete", [])) | set(incomplete))
    if outcome and rec.get("outcome") != "failed":              # a failure in any shard or phase stands
        rec["outcome"] = outcome
    if wall_s is not None:
        rec["wall_s"] = round(wall_s, 2)
    if flush_s is not None:
        rec["flush_s"] = round(flush_s, 2)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp%d" % os.getpid()
    with open(tmp, "w") as fh:
        json.dump(rec, fh, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, path)
    return path


def load_records(out):
    """Every record under ``out`` (one or several merged shard folders may be passed as a list), sorted by test."""
    folders = [out] if isinstance(out, str) else list(out)
    recs = []
    for folder in folders:
        d = os.path.join(folder, "tests")
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.endswith(".json"):
                with open(os.path.join(d, name)) as fh:
                    recs.append(json.load(fh))
    return sorted(recs, key=lambda r: r["test"])


def to_sets(rec, which):
    """``{path: set(lines)}`` for ``which`` in ``js`` / ``py``."""
    return {p: unruns(rs) for p, rs in rec.get(which, {}).items()}
