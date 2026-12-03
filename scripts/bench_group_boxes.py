#!/usr/bin/env python3
"""Time the ``boxes`` shape of ``/data/cell_groups`` on one store (slice A5's scale check; design
``cellgene-box-legend-083.md`` A.7): one JSON line per run, for setting ``group_boxes.PASS_RATE``.

    python scripts/bench_group_boxes.py --store PATH [--layer X] (--genes A,B,C | --first N | --spread N)
        [--zscore] [--subset N] [--repeats 3] [--bins 256] [--extremes 20] [--check]
        [--over groups --by OBS_KEY [--boxes gene_groups|group_genes] [--stat mean] [--scaling none]
         [--route genes|one_pass]]

``--over groups`` (slice A7a) times boxes over groups instead: one gene row per gene (section 0), grouped by the obs
column ``--by``; ``box_values`` is then the statistic values boxed, ``route`` the read route taken, and ``--check``
compares every record with the one made from the grouping shape's own moments (tests/server/test_group_boxes_groups.py's
reference) within 1e-12.

Each run plans and computes the request in this process (no server, no browser) and prints::

    {"store", "layer", "layout", "genes", "zscore", "n_shown", "repeat", "warm",
     "entries": stored entries read, "box_values": values the box passes went over,
     "estimate_s": the plan's seconds, "estimate_box_s": its box part at the current PASS_RATE,
     "wall_s": the whole compute, "box_s": the box passes (``summarize``), "read_s": wall_s - box_s,
     "box_values_per_s": box_values / box_s, "peak_rss_mb": this process's peak resident memory}

``read_s`` is the time not spent in the box passes: the reads, decoding and the moments' own bookkeeping. The pass
rate to set is the median ``box_values_per_s`` of the warm runs. ``--check`` (small stores only: it reads every
gene's dense column) compares each box with the NumPy reference of tests/core/test_group_boxes.py and prints
``{"check": "ok", ...}`` or exits 1; it is the correctness dry run, not a timing.

Opens the store read-only. Run timings under ``run-timed`` on an otherwise idle machine; the dry run under
``run-test``.
"""
import argparse
import json
import os
import resource
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from annzarro.core import gene_score as gsc  # noqa: E402
from annzarro.core import get_reader  # noqa: E402
from annzarro.core import group_boxes as gb  # noqa: E402
from annzarro.core import group_boxes_groups as gbg  # noqa: E402
from annzarro.core import subset as cell_subset  # noqa: E402


def peak_rss_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1 << 20) if sys.platform == "darwin" else peak / 1024, 1)


def gene_names(reader, path, args):
    names = list(reader.get_cell_gene_names(path, "genes"))
    if args.genes:
        return args.genes.split(",")
    if args.first:
        return names[:args.first]
    step = max(len(names) // args.spread, 1)
    return names[::step][:args.spread]


def shown_rows(n_cells, n, seed=0):
    if not n or n >= n_cells:
        return None
    rng = np.random.default_rng(seed)
    return np.sort(rng.choice(n_cells, n, replace=False)).astype(np.int64)


def dense_column(path, layer, name, n_cells):
    """A gene's whole column as float64 (the reference's input): small stores only."""
    with gsc.open_source(get_reader(path), path, layer) as source:
        names = list(get_reader(path).get_cell_gene_names(path, "genes"))
        col = names.index(name)
        out = np.zeros(n_cells)
        for task, rows_values, _ in gsc.pipeline(source.tasks([col]), source.threads, gsc.READ_AHEAD_ENTRIES, None):
            for c, at, values in rows_values:
                if c == col:
                    if at is None:
                        out[:] = np.asarray(values, dtype=np.float64)
                    else:
                        at, values = gsc._canonical(np.asarray(at), np.asarray(values))
                        out[at] = values
        return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--store", required=True)
    ap.add_argument("--layer", default="X")
    pick = ap.add_mutually_exclusive_group(required=True)
    pick.add_argument("--genes", help="comma-separated gene names")
    pick.add_argument("--first", type=int, help="the first N genes of var")
    pick.add_argument("--spread", type=int, help="N genes spread evenly over var")
    ap.add_argument("--zscore", action="store_true", help="z-score every gene (transform zscore, clip 10)")
    ap.add_argument("--subset", type=int, default=0, help="show N random cells (seed 0); 0: every cell")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--bins", type=int, default=gb.BINS_DEFAULT)
    ap.add_argument("--extremes", type=int, default=gb.EXTREMES_DEFAULT)
    ap.add_argument("--check", action="store_true", help="compare with the NumPy reference (small stores only)")
    ap.add_argument("--over", choices=("cells", "groups"), default="cells")
    ap.add_argument("--by", help="--over groups: the obs column to group by")
    ap.add_argument("--boxes", choices=gbg.ARRANGEMENTS, default="gene_groups")
    ap.add_argument("--stat", default="mean")
    ap.add_argument("--scaling", default="none")
    ap.add_argument("--route", choices=("genes", "one_pass"), help="force a read route (default: by estimate)")
    args = ap.parse_args(argv)
    if args.over == "groups" and not args.by:
        ap.error("--over groups needs --by")

    path = os.path.abspath(args.store)
    reader = get_reader(path)
    names = gene_names(reader, path, args)
    features = [{"id": f"g{i}", "kind": "gene", "name": n, "layer": args.layer,
                 **({"transform": "zscore", "clip": 10} if args.zscore else {})} for i, n in enumerate(names)]
    body = {"shape": "boxes", "over": "cells", "features": features, "bins": args.bins, "extremes": args.extremes}
    if args.over == "groups":
        body.update(over="groups", partitionings=[{"source": {"type": "obs", "key": args.by}}], boxes=args.boxes,
                    rows=[{"section": 0, "kind": "gene", "feature": f["id"]} for f in features],
                    statistic={"stat": args.stat, "layer": args.layer}, scaling=args.scaling)
        gbg.FORCE_ROUTE = args.route
    request = gb.parse_request(body)

    timed = {"box_s": 0.0, "values": 0}
    real = gb.summarize

    def summarize(pieces, *a, **kw):
        t0 = time.perf_counter()
        try:
            return real(pieces, *a, **kw)
        finally:
            timed["box_s"] += time.perf_counter() - t0
            timed["values"] += sum(int(p.size) for p in pieces)
    gb.summarize = summarize

    result = None
    for repeat in range(args.repeats + 1):
        timed["box_s"], timed["values"] = 0.0, 0
        plan = gb.plan(reader, path, request)
        rows = shown_rows(plan.n_cells, args.subset)
        t0 = time.perf_counter()
        result = [r for e, r in gb.compute(plan, rows) if e == "result"][0]
        wall = time.perf_counter() - t0
        box_s = timed["box_s"]
        print(json.dumps({
            "store": os.path.basename(path), "layer": args.layer, "layout": plan.layout, "genes": len(names),
            "zscore": args.zscore, "n_shown": result.grouping.n_shown if args.over == "groups" else result.n_shown, "repeat": repeat, "warm": repeat > 0,
            "entries": plan.entries, "box_values": timed["values"], "estimate_s": round(plan.seconds, 3),
            "estimate_box_s": round(getattr(plan, "box_values", 0) / gb.PASS_RATE, 3), "wall_s": round(wall, 3),
            "box_s": round(box_s, 3), "read_s": round(wall - box_s, 3),
            "box_values_per_s": round(timed["values"] / box_s) if box_s > 0 else None,
            "statuses": sorted({f["status"] for f in result.features}), "peak_rss_mb": peak_rss_mb(),
            **({"over": "groups", "boxes": args.boxes, "route": result.route, "groups": len(result.grouping.groups),
                "refused": result.refused} if args.over == "groups" else {})}), flush=True)
        cell_subset.clear()

    if args.check and args.over == "groups":
        from annzarro.tests.server.test_group_boxes_groups import reference   # the tests' reference
        rows = shown_rows(gb.plan(reader, path, request).n_cells, args.subset)
        want = reference(path, body, rows)
        bad = [i for i, (s, _, e) in enumerate(want)
               if not (np.allclose(result.stats[i], s, rtol=1e-12, atol=1e-12, equal_nan=True)
                       and np.allclose(result.extreme_values[i], e, rtol=1e-12, atol=1e-12, equal_nan=True))]
        print(json.dumps({"check": "ok" if not bad else "failed", "boxes": len(want), "failed": bad}), flush=True)
        return 1 if bad else 0

    if args.check:
        from annzarro.tests.core.test_group_boxes import ref_box   # the tests' reference, one definition
        n_cells = gb.plan(reader, path, request).n_cells
        rows = shown_rows(n_cells, args.subset)
        bad = []
        for i, name in enumerate(names):
            if result.features[i]["status"] != "ok":
                continue
            col = dense_column(path, args.layer, name, n_cells)
            if args.zscore:
                ref = gsc.gene_reference(col, n_cells)
                fin = np.isfinite(col)
                col = col.copy()
                col[fin] = np.clip((col[fin] - ref.mean) / ref.sd, -10, 10)
            want = ref_box(col if rows is None else col[rows], args.bins, args.extremes)
            exact = [j for j, s in enumerate(gb.STATS) if s not in ("mean", "sd")]
            ok = np.allclose(result.stats[i], want[0], rtol=1e-12, atol=1e-12, equal_nan=True) and (
                args.zscore or (np.array_equal(result.stats[i][exact], want[0][exact], equal_nan=True)
                                and np.array_equal(result.hist[i], want[1])
                                and np.array_equal(result.extreme_values[i], want[2], equal_nan=True)))
            if not ok:
                bad.append(name)
        print(json.dumps({"check": "ok" if not bad else "failed", "genes": len(names), "failed": bad}), flush=True)
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
