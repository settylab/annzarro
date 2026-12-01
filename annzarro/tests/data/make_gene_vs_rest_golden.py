"""NumPy reference for "Mean difference vs. rest" of a gene in the Gene Plot and the Gene Table (A5 P2b): writes
tests/data/golden/gene_vs_rest_off.json.

Run:  python annzarro/tests/data/make_gene_vs_rest_golden.py [out.json]   (numpy only; a test reads the file, so it needs no NumPy)

Each case has seeded float32 values (2,000 cells x 6 genes), a group code per cell (-1: in no group) and a list of groups that are
off. Per gene: the five moments of every group (what a plain `genes` request returns), the universe triple (n, mean, M2 over every
grouped cell with a finite value: the block of `"universe": true`), and the expected value of every group computed DIRECTLY from the
cells, never from the moments or the universe:

    value[g, j] = x[code == g, j finite].mean() - x[code != g and code in ON, j finite].mean()    NaN (null) when either side is empty

where ON are the groups that are not off (group-off-rev3-082.md: a group that is off is in no rest).
"""
import json
import sys
from pathlib import Path

import numpy as np

N_CELLS, N_GENES = 2000, 6


def moments_of(col, code, groups):
    rows = []
    for g in range(groups):
        v = col[code == g].astype(np.float64)
        v = v[np.isfinite(v)]
        rows.append([float(v.size), float(v.sum()), float((v * v).sum()), float((v > 0).sum()), float(v[v > 0].sum())])
    return rows


def universe_of(col, code):
    v = col[code >= 0].astype(np.float64)
    v = v[np.isfinite(v)]
    if not v.size:
        return [0.0, 0.0, 0.0]
    mean = float(v.mean())
    return [float(v.size), mean, float(((v - mean) ** 2).sum())]


def expected_of(col, code, groups, off):
    on = [g for g in range(groups) if g not in off]
    fin = np.isfinite(col)
    vals = []
    for g in range(groups):
        inside = col[(code == g) & fin].astype(np.float64)
        rest = col[(code != g) & np.isin(code, on) & fin].astype(np.float64)
        vals.append(float(inside.mean() - rest.mean()) if inside.size and rest.size else None)
    return vals


def case(name, x, code, groups, off, note):
    return {"name": name, "note": note, "groups": groups, "off": list(off),
            "sizes": [int((code == g).sum()) for g in range(groups)],
            "moments": [moments_of(x[:, j], code, groups) for j in range(x.shape[1])],
            "universe": [universe_of(x[:, j], code) for j in range(x.shape[1])],
            "expected": [expected_of(x[:, j], code, groups, set(off)) for j in range(x.shape[1])]}


def values(rng, scale=1.0, shift=0.0):
    x = rng.gamma(2.0, 1.0, (N_CELLS, N_GENES)) * (rng.random((N_CELLS, N_GENES)) < 0.4) * scale + shift
    return x.astype(np.float32)


def codes(rng, groups, none=0.05, weights=None):
    code = rng.choice(groups, size=N_CELLS, p=weights)
    code[rng.random(N_CELLS) < none] = -1
    return code


def build():
    rng = np.random.default_rng(20261130)
    cases = []
    x = values(rng)
    code = codes(rng, 8)
    cases.append(case("nothing_off", x, code, 8, [], "8 groups, nothing off: the universe alone is the rest"))
    cases.append(case("one_off", x, code, 8, [3], "group 3 is off: out of every rest"))
    cases.append(case("two_off", x, code, 8, [1, 6], "groups 1 and 6 are off"))
    cases.append(case("all_but_two_off", x, code, 8, [0, 1, 2, 3, 4, 5], "two groups on: the rest of each is the other one (merge)"))

    x = values(rng)
    code = codes(rng, 5, weights=[0.6, 0.1, 0.1, 0.1, 0.1])
    cases.append(case("the_largest_group_off", x, code, 5, [0], "the largest group (60% of the cells) is off"))

    x = values(rng)
    x[rng.random(N_CELLS) < 0.3, 1] = np.nan
    x[:, 2] = 0.0
    code = codes(rng, 5)
    cases.append(case("nan_and_all_zero_with_one_off", x, code, 5, [2], "gene 1 has NaN in 30% of the cells; gene 2 is 0 everywhere"))

    x = values(rng)
    code = codes(rng, 4)
    code[code == 2] = 1
    code[np.flatnonzero(code == 1)[:1]] = 2
    cases.append(case("group_of_one_cell_and_an_empty_off_group", x, code, 4, [3], "group 2 holds one cell; group 3 is off and has none"))

    x = values(rng)
    code = np.full(N_CELLS, -1)
    code[:1] = 1
    code[1:N_CELLS // 2] = 0
    cases.append(case("rest_of_one_cell", x, code, 2, [], "group 1 has one cell, so group 0 has a rest of one cell"))

    x = values(rng)
    code = codes(rng, 3)
    cases.append(case("one_group_on", x, code, 3, [1, 2], "one group on: it has no rest at all"))

    x = values(rng, scale=1.0, shift=1e6)
    x[:, 5] = (rng.normal(1e6, 1.0, N_CELLS)).astype(np.float32)
    code = codes(rng, 5)
    cases.append(case("shifted_mean_1e6_one_off", x, code, 5, [4], "genes shifted to a mean of 1e6; gene 5 has SD 1 there"))
    return {"comment": "NumPy reference for the Gene Plot's mean difference vs. rest with groups off (A5 P2b). expected[gene][group] is null where a side has no cell with a value.",
            "cells": N_CELLS, "genes": N_GENES, "cases": cases}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "golden" / "gene_vs_rest_off.json"
    out.write_text(json.dumps(build(), separators=(",", ":")) + "\n")
    print(out, out.stat().st_size, "bytes")
