"""Feeding the L1 picker (``pick.py``) from the coverage map and the recorded durations.

``pick.py`` is pure: tests with a cost and a cover set in, picks out. This module builds those inputs.

Cover. A unit of coverage is the group of map segments (maximal runs of lines that share one test set) with the same set: its key is
``"<js|py>:set<id>"`` (all segments of one language that share a map test set; the weight is the sum) and its weight is the number of lines times ``pick.line_weight``. A unit of a lane's
tests is every segment their set intersects. Units that a Node suite also executes weigh ``node_factor`` (0.25) in
the browser lane: Node runs them in L1 anyway, so the browser seconds go to what only a browser reaches. A source
file with recent churn weighs up to twice (``churn``: ``{path: commits since the previous release}``).

Cost. ``durations.json`` (``build_durations``): seconds per test from uninstrumented runs where there are any
(the recorder's ``durations.jsonl``, median per id), else the coverage run's ``wall_s`` divided by the instrumentation
factor (browser x1.2, JS and server coverage together). The fixed cost of the first test of a browser file (server
start, browser launch) is the recorder's setup of that test minus the median setup of the file's other tests
(``open_costs``); a file without a measurement costs ``default_open_s``.

Python 3.10 compatible, no I/O except the loaders.
"""
import json
import os
import statistics
import struct
import zlib

from annzarro.tests.layers import pick as pk

INSTRUMENTATION = {"browser": 1.2, "python": 1.3}
DEFAULT_COST = {"browser": 5.0, "python": 0.05}
LANE_KIND = {"browser": "browser", "python": "python"}
# files that run in their own stage of the gate (or are not tests of the product): never picked into the Python lane
PYTHON_SKIP_PREFIXES = ("annzarro/tests/static/", "annzarro/tests/integration/")
PYTHON_SKIP_FILES = ("annzarro/tests/js/test_js_suites.py",)


def _unpack(blob):
    raw = zlib.decompress(blob)
    return struct.unpack("<%dI" % (len(raw) // 4), raw)


# ------------------------------------------------------------------------------------------------ durations

def build_durations(cov_dirs=(), jsonl_files=(), factors=None):
    """``{nodeid: {"s": seconds, "src": "jsonl" | "cov"}}``; a recorded (uninstrumented) run beats a coverage run."""
    factors = dict(INSTRUMENTATION, **(factors or {}))
    out = {}
    for d in cov_dirs:
        tdir = os.path.join(d, "tests")
        for name in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
            with open(os.path.join(tdir, name), encoding="utf-8") as fh:
                rec = json.load(fh)
            if rec.get("kind") == "node-suite" or not rec.get("wall_s"):
                continue
            seconds = float(rec["wall_s"]) / factors.get(rec["kind"], 1.0)
            out[rec["test"]] = {"s": round(seconds, 4), "src": "cov"}
    rows = {}
    for path in jsonl_files:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("outcome") in ("passed", "failed"):
                    rows.setdefault(r["nodeid"], []).append(r["total"])
    for nodeid, totals in rows.items():
        out[nodeid] = {"s": round(statistics.median(totals), 4), "src": "jsonl"}
    return out


def open_costs(jsonl_files, default=3.0):
    """``({file: seconds the first test of the file costs beyond the others}, default)`` from recorded setup phases."""
    by_file = {}
    for path in jsonl_files:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("setup") is None or r.get("outcome") not in ("passed", "failed"):
                    continue
                by_file.setdefault(r["nodeid"].split("::")[0], []).append(r["setup"])
    out = {}
    for f, setups in by_file.items():
        if len(setups) >= 3:
            out[f] = max(0.0, max(setups) - statistics.median(setups))
    return out, default


# --------------------------------------------------------------------------------------------------- universe

class Universe(object):
    def __init__(self, tests, weights, info):
        self.tests, self.weights, self.info = tests, weights, info


def universe(tm, lane, durations, node_factor=0.25, churn=None, churn_cap=10, skip=None, excluded=()):
    """The picker's inputs for one lane from an open ``testmap.TestMap``.

    ``skip(nodeid)`` is a predicate for tests that are never picked (unstable ids, open flakes...), ``excluded`` ids as
    well. Skipped-in-the-run tests are left out. Returns a ``Universe``.
    """
    kind = LANE_KIND[lane]
    churn = churn or {}
    outcomes = tm.outcomes()
    excluded = set(excluded)
    ids = {}                 # the map's test id -> (node id, file) of this lane's tests
    node_ids = set()
    rows = tm.db.execute("SELECT id, nodeid, kind, file FROM tests").fetchall()
    for tid, nodeid, k, f in rows:
        if k == "node-suite":
            node_ids.add(tid)
        elif k == kind:
            ids[tid] = (nodeid, f)
    dropped = {"skipped": 0, "excluded": 0, "lane-rule": 0}
    pickable = {}
    for tid, (nodeid, f) in ids.items():
        if outcomes.get(nodeid) == "skipped":
            dropped["skipped"] += 1
        elif nodeid in excluded or (skip and skip(nodeid)):
            dropped["excluded"] += 1
        elif lane == "python" and (f.startswith(PYTHON_SKIP_PREFIXES) or f in PYTHON_SKIP_FILES):
            dropped["lane-rule"] += 1
        elif lane == "browser" and "webkit" in nodeid.lower():
            dropped["excluded"] += 1
        else:
            pickable[tid] = (nodeid, f)
    covers = {tid: set() for tid in ids}
    weights = {}
    sources = {r[0]: r[1] for r in tm.db.execute("SELECT id, path FROM sources")}
    set_cache = {}
    done = set()
    query = ("SELECT g.source_id, g.line_from, g.line_to, g.set_id, s.tests FROM segments g "
             "JOIN sets s ON s.id = g.set_id ORDER BY g.source_id, g.line_from")
    for source_id, a, b, set_id, blob in tm.db.execute(query):
        members = set_cache.get(set_id)
        if members is None:
            tids = _unpack(blob)
            members = (tuple(t for t in tids if t in ids), any(t in node_ids for t in tids))
            if len(set_cache) < 200000:
                set_cache[set_id] = members
        lane_tests, in_node = members
        if not lane_tests:
            continue
        path = sources[source_id]
        lang = "js" if path.startswith("static/") else "py"
        # segments that share one test set are one unit of coverage (a test covers all of them or none), which keeps
        # the cover sets about a tenth of the size; the unit's weight is the sum of its segments'
        key = "%s:set%d" % (lang, set_id)
        weights[key] = weights.get(key, 0.0) + pk.line_weight(
            node_covered=(in_node and lane == "browser" and lang == "js"), node_factor=node_factor,
            churn_commits=churn.get(path, 0), churn_cap=churn_cap) * (b - a + 1)
        if key not in done:
            done.add(key)
            for t in lane_tests:
                covers[t].add(key)
    tests = {}
    default = DEFAULT_COST[lane]
    for tid, (nodeid, f) in pickable.items():
        d = durations.get(nodeid)
        tests[nodeid] = pk.Test(f, float(d["s"]) if d else default, frozenset(covers[tid]))
    info = {"lane": lane, "tests_in_map": len(ids), "pickable": len(tests), "dropped": dropped,
            "no_duration": sum(1 for n in tests if n not in durations),
            "failed_in_map_run": sorted(n for n, _ in pickable.values() if outcomes.get(n) == "failed")}
    return Universe(tests, weights, info)


# -------------------------------------------------------------------------------------------------- the pick

def pick_lane(uni, budget, open_cost=None, pins=None, excluded=(), fill=False, second_pass=True, crumb_seconds=0.0):
    """``pick.pick_prefix`` over a ``Universe`` (monotone in the budget); ``open_cost`` is the per-file dict. The Python
    lane runs without the second pass: its seconds buy more as the cheap fill (a second covering test of a line costs about
    what hundreds of cheap tests cost), which is where most of its tests, and so most of its assertions, come from."""
    pins = {p: r for p, r in (pins or {}).items() if p in uni.tests}
    return pk.pick_prefix(uni.tests, budget, weights=uni.weights, open_cost=open_cost or {}, pins=pins,
                          excluded=excluded, fill=fill, second_pass=second_pass, crumb_seconds=crumb_seconds)


def lane_open_costs(uni, measured, default):
    files = {t.file for t in uni.tests.values()}
    return {f: measured.get(f, default) for f in files}


def churn_counts(git_log_names):
    """``{path: commits}`` from ``git log --name-only --format=%x00`` text (one NUL per commit)."""
    counts = {}
    for commit in git_log_names.split("\0"):
        for path in {p for p in commit.split("\n") if p.strip()}:
            counts[path] = counts.get(path, 0) + 1
    return counts
