#!/usr/bin/env python3
"""Time the ``genes`` shape with ``"groups": "all"`` (one pass for every group; Cell-Gene P4a, cache-followons-082 1.5,
whose E5 measured 10.5G entries with a 50-group binning in 127 s on the 95.6M store): one JSON line per run.

    python scripts/bench_genes_all_groups.py --store PATH --group-by OBS_COLUMN [--layer X] [--threshold 0]
        [--subset N] [--repeats 2] [--check G]

Each run resolves the grouping (``cell_groups``) and makes the pass in this process (no server, no browser), and prints::

    {"store", "layer", "layout", "group_by", "groups", "n_shown", "repeat", "warm", "entries": entries read,
     "estimate_s", "resolve_s", "pass_s", "reply_bytes", "peak_rss_mb"}

``--check G`` (small stores only) also reads group number G alone (``row_moments``) and compares its slice bit for bit,
printing ``{"check": "ok" | "failed", ...}``: the correctness dry run, not a timing. Opens the store read-only. Run
timings under ``run-timed``; the dry run under ``run-test``.
"""
import argparse
import json
import os
import resource
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from annzarro.core import cell_groups as cg  # noqa: E402
from annzarro.core import gene_moments as gm  # noqa: E402
from annzarro.core import gene_score as gsc  # noqa: E402
from annzarro.core import get_reader  # noqa: E402
from annzarro.core import subset as cell_subset  # noqa: E402


def peak_rss_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1 << 20) if sys.platform == "darwin" else peak / 1024, 1)


def shown_rows(n_cells, n, seed=0):
    if not n or n >= n_cells:
        return None
    return np.sort(np.random.default_rng(seed).choice(n_cells, n, replace=False)).astype(np.int64)


def drain(steps):
    total = 0
    while True:
        try:
            total += next(steps)
        except StopIteration as stop:
            return total, stop.value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--store", required=True)
    ap.add_argument("--group-by", required=True, help="an obs column (categorical)")
    ap.add_argument("--layer", default="X")
    ap.add_argument("--threshold", type=float, default=0.0)
    ap.add_argument("--subset", type=int, default=0, help="show N random cells (seed 0); 0: every cell")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--check", type=int, default=None, help="compare group G with its one-group read")
    args = ap.parse_args(argv)

    path = os.path.abspath(args.store)
    reader = get_reader(path)
    body = {"shape": "genes", "partitionings": [{"source": {"type": "obs", "key": args.group_by}}], "groups": "all",
            "layer": args.layer, "thresholds": [args.threshold]}
    request = gm.parse_request(body)
    for repeat in range(args.repeats + 1):
        plan = gm.plan(reader, path, request)
        rows = shown_rows(plan.n_cells, args.subset)
        t0 = time.perf_counter()
        grouping = [r for e, r in cg.compute(plan.groups, rows) if e == "result"][0]
        cells = gm.mask_of(plan, rows, grouping)
        cover = gm.coverage(plan, cells)
        est = gm.estimate(plan, cover)
        t1 = time.perf_counter()
        result = [r for e, r in gm.compute(plan, cells, n_shown=None if rows is None else rows.size,
                                           entries_total=cover["entries"]) if e == "result"][0]
        t2 = time.perf_counter()
        head, blocks = result.to_reply()
        print(json.dumps({"store": os.path.basename(path), "layer": args.layer, "layout": plan.layout,
                          "group_by": args.group_by, "groups": len(head["groups"]), "n_shown": head["n_shown"],
                          "repeat": repeat, "warm": repeat > 0, "entries": cover["entries"],
                          "estimate_s": est["seconds"], "resolve_s": round(t1 - t0, 3), "pass_s": round(t2 - t1, 3),
                          "reply_bytes": int(sum(a.nbytes for _, a in blocks)), "peak_rss_mb": peak_rss_mb()}),
              flush=True)
        cell_subset.clear()
    if args.check is not None:
        g = int(args.check)
        with gsc.open_source(reader, path, args.layer) as source:
            _, one = drain(source.row_moments(cells.codes == g, [args.threshold]))
        ok = bool(np.array_equal(result.moments[g], one))
        print(json.dumps({"check": "ok" if ok else "failed", "group": head["groups"][g]}), flush=True)
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
