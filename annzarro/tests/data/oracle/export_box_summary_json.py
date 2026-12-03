"""Writes ``box_summary.json``: the oracle of the Cell-Gene Box and Violin record (A1, utils/box-summary.js; the server's
``boxes`` shape of A5 and its statistics of A7a are held to the same file).

Needs numpy and matplotlib (``cbook.boxplot_stats``), pinned below; the file records the versions it was made with. Run in a
throwaway venv, never the repo venv:

    python3 -m venv /tmp/box-oracle-venv && /tmp/box-oracle-venv/bin/pip install numpy==2.5.5 matplotlib==3.11.2
    /tmp/box-oracle-venv/bin/python annzarro/tests/data/oracle/export_box_summary_json.py        (``--check``: compare, exit 1 if stale)

For each case the file holds the values (NaN as null), ``hist`` (``numpy.histogram``, 256 bins over min to max; a constant column over
min -0.5 to max +0.5, as numpy does), ``low`` and ``high`` (the 20 lowest ascending and the 20 highest descending, null where a box has
fewer), and for each whisker rule (``tukey``: 1.5 x IQR, matplotlib's rule;
``range``: min to max) the record: ``n`` values with a finite value, ``n_no_value``, ``n_zero``, ``min``, ``lower``, ``q1``,
``median``, ``q3``, ``upper``, ``max``, ``mean``, ``sd`` (sample, ddof 1; null for n < 2), ``n_below`` and ``n_above`` (the values beyond
the whiskers). The file is compact, to stay inside the oracle folder's size budget.
Quartiles are numpy's default (linear) quantiles; the script asserts they equal matplotlib's.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "box_summary.json")
PINS = {"numpy": "2.5.5", "matplotlib": "3.11.2"}
BINS = 256
EXTREMES = 20


def cases():
    rng = np.random.default_rng(20261202)
    sparse = np.where(rng.random(400) < 0.877, 0.0, rng.gamma(2.0, 1.5, 400))
    return {
        "one value": [3.5],
        "two values": [1.0, 4.0],
        "five values": [1.0, 2.0, 3.0, 4.0, 5.0],
        "five values, unsorted": [4.0, 1.0, 5.0, 2.0, 3.0],
        "ties": [1.0, 1.0, 2.0, 2.0, 2.0, 3.0, 3.0, 9.0],
        "all equal": [2.5] * 7,
        "nan left out": [1.0, None, 2.0, float("nan"), 3.0, 4.0, None],
        "no value": [None, None],
        "a far outlier": [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 40.0],
        "a far low outlier and a far high one": [-50.0, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 40.0],
        "negative values": [-3.2, -1.5, -0.7, -0.1, 0.0, 0.4, 2.2, 5.1],
        "negative only": [-9.0, -8.0, -7.5, -7.0, -1.0],
        "zero inflated, 400 cells": [float(v) for v in sparse],
        "normal, 400 values": [float(v) for v in rng.normal(0.3, 2.0, 400)],
        "many outliers": [float(v) for v in np.concatenate([rng.normal(0, 1, 150), rng.normal(0, 30, 40)])],
    }


def record(values, whisker):
    arr = np.array([np.nan if v is None else v for v in values], dtype=np.float64)
    finite = arr[np.isfinite(arr)]
    out = {"n": int(finite.size), "n_no_value": int(arr.size - finite.size), "n_zero": int(np.sum(finite == 0.0))}
    nan = None
    if finite.size == 0:
        out.update({k: nan for k in ("min", "lower", "q1", "median", "q3", "upper", "max", "mean", "sd")})
        out.update({"n_below": 0, "n_above": 0})
        return out
    q1, med, q3 = (float(x) for x in np.quantile(finite, [0.25, 0.5, 0.75]))
    lo, hi = float(finite.min()), float(finite.max())
    if whisker == "tukey":
        from matplotlib.cbook import boxplot_stats
        stats = boxplot_stats(finite, whis=1.5)[0]
        assert (stats["q1"], stats["med"], stats["q3"]) == (q1, med, q3) or np.allclose([stats["q1"], stats["med"], stats["q3"]], [q1, med, q3], rtol=1e-14, atol=0)
        lower, upper = float(stats["whislo"]), float(stats["whishi"])
        # the fliers matplotlib reports are exactly the values beyond the whiskers
        assert sorted(stats["fliers"].tolist()) == sorted(finite[(finite < lower) | (finite > upper)].tolist())
    else:
        lower, upper = lo, hi
    out.update({
        "min": lo, "lower": lower, "q1": q1, "median": med, "q3": q3, "upper": upper, "max": hi,
        "mean": float(finite.mean()), "sd": float(finite.std(ddof=1)) if finite.size > 1 else nan,
        "n_below": int(np.sum(finite < lower)), "n_above": int(np.sum(finite > upper)),
    })
    return out


def shape(values):
    """What does not depend on the whisker rule: the histogram and the extremes."""
    arr = np.array([np.nan if v is None else v for v in values], dtype=np.float64)
    finite = np.sort(arr[np.isfinite(arr)])
    nan = None
    if finite.size == 0:
        return {"hist": [0] * BINS, "low": [nan] * EXTREMES, "high": [nan] * EXTREMES}
    lo, hi = float(finite[0]), float(finite[-1])
    first, last = (lo - 0.5, hi + 0.5) if lo == hi else (lo, hi)
    hist = np.histogram(finite, bins=BINS, range=(first, last))[0]
    low, high = finite[:EXTREMES].tolist(), finite[::-1][:EXTREMES].tolist()
    return {"hist": [int(c) for c in hist], "low": low + [nan] * (EXTREMES - len(low)), "high": high + [nan] * (EXTREMES - len(high))}


def build():
    import matplotlib
    for name, want in PINS.items():
        have = {"numpy": np.__version__, "matplotlib": matplotlib.__version__}[name]
        if have != want:
            sys.exit(f"refusing to run: {name} {have} is installed, {want} is pinned")
    return {"versions": PINS, "bins": BINS, "extremes": EXTREMES,
            "cases": [{"name": name, "values": [None if v is None or v != v else v for v in values], **shape(values),
                       "tukey": record(values, "tukey"), "range": record(values, "range")}
                      for name, values in cases().items()]}


def main():
    text = json.dumps(build(), separators=(",", ":"), allow_nan=False) + "\n"
    if "--check" in sys.argv:
        with open(OUT, encoding="utf-8") as f:
            sys.exit(0 if f.read() == text else 1)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main()
