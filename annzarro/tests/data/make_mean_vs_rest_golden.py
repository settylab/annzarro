"""NumPy reference for the Cell-Gene Plot's "Mean difference vs. rest" (A5 P1): writes tests/data/golden/mean_vs_rest.json.

Run:  python annzarro/tests/data/make_mean_vs_rest_golden.py [out.json]   (numpy only; a test reads the file, so it needs no NumPy)

Each case has seeded float32 values (2,000 cells x 6 genes), a group code per cell (-1: in no group) and, per gene and
group, the five moments the server sends (n, sum, sumsq, n_above, sum_above over the finite values, as float64 sums) AND the
expected value computed directly from the cells, never from the moments:

    value[g, j] = x[code == g, j finite].mean() - x[code != g and code >= 0, j finite].mean()     NaN when either side is empty
"""
import json
import sys
from pathlib import Path

import numpy as np

N_CELLS, N_GENES = 2000, 6


def moments_of(x, code, groups):
    """[groups][5] per gene: n, sum, sumsq, n_above (> 0), sum_above, over finite values, float64."""
    out = []
    for j in range(x.shape[1]):
        rows = []
        for g in range(groups):
            v = x[code == g, j].astype(np.float64)
            v = v[np.isfinite(v)]
            rows.append([float(v.size), float(v.sum()), float((v * v).sum()), float((v > 0).sum()), float(v[v > 0].sum())])
        out.append(rows)
    return out


def expected_of(x, code, groups, off=()):
    """Per gene and group. A group in `off` has no value (it does not exist), and its cells are in no rest."""
    on = [g for g in range(groups) if g not in off]
    out = []
    for j in range(x.shape[1]):
        col = x[:, j].astype(np.float64)
        fin = np.isfinite(col)
        vals = []
        for g in range(groups):
            if g in off:
                vals.append(None)
                continue
            inside = col[(code == g) & fin]
            rest = col[(code != g) & np.isin(code, on) & fin]
            vals.append(float(inside.mean() - rest.mean()) if inside.size and rest.size else None)
        out.append(vals)
    return out


def case(name, x, code, groups, note, off=()):
    out = {"name": name, "note": note, "groups": groups, "sizes": [int((code == g).sum()) for g in range(groups)],
           "ungrouped": int((code < 0).sum()), "moments": moments_of(x, code, groups), "expected": expected_of(x, code, groups, off)}
    if off:
        out["off"] = list(off)   # the groups turned off: the moments are the server's (every group), the expected values are over the others
    return out


def values(rng, scale=1.0, shift=0.0):
    x = rng.gamma(2.0, 1.0, (N_CELLS, N_GENES)) * (rng.random((N_CELLS, N_GENES)) < 0.4) * scale + shift
    return x.astype(np.float32)


def codes(rng, groups, none=0.05, weights=None):
    code = rng.choice(groups, size=N_CELLS, p=weights)
    code[rng.random(N_CELLS) < none] = -1
    return code


def build():
    rng = np.random.default_rng(20261129)
    cases = []
    x = values(rng)
    cases.append(case("plain", x, codes(rng, 8), 8, "8 groups, about 5% of the cells in no group"))

    x = values(rng)
    x[rng.random(N_CELLS) < 0.3, 1] = np.nan
    x[:, 2] = 0.0
    cases.append(case("nan_and_all_zero_rest", x, codes(rng, 5), 5, "gene 1 has NaN in 30% of the cells; gene 2 is 0 everywhere"))

    x = values(rng)
    x[:, 3] = 0.0
    code = codes(rng, 4)
    x[code == 0, 3] = 2.0
    cases.append(case("gene_zero_in_the_rest", x, code, 4, "gene 3 is 2 in group 0 and 0 in every other cell"))

    x = values(rng)
    code = codes(rng, 4)
    code[code == 2] = 1
    code[np.flatnonzero(code == 1)[:1]] = 2
    cases.append(case("group_of_one_cell", x, code, 4, "group 2 holds one cell, group 3 none of the cells"))

    x = values(rng)
    code = np.full(N_CELLS, -1)
    code[:1] = 1
    code[1:N_CELLS // 2] = 0
    code[N_CELLS // 2:N_CELLS // 2 + 0] = -1
    cases.append(case("rest_of_one_cell", x, code, 2, "group 1 has one cell, so group 0 has a rest of one cell"))

    x = values(rng)
    code = np.zeros(N_CELLS, dtype=int)
    code[rng.random(N_CELLS) < 0.1] = -1
    cases.append(case("one_group_holds_every_grouped_cell", x, code, 1, "no rest: every value is NaN"))

    x = values(rng)
    code = codes(rng, 3)
    cases.append(case("group_with_no_cells_in_the_reply", x, code, 4, "group 3 is in the reply with 0 cells"))

    x = values(rng)
    code = codes(rng, 6, none=0.5)
    cases.append(case("many_cells_in_no_group", x, code, 6, "half the cells are in no group: they must not count in the rest"))

    x = values(rng, scale=1.0, shift=1e6)
    x[:, 5] = (rng.normal(1e6, 1.0, N_CELLS)).astype(np.float32)
    cases.append(case("shifted_mean_1e6", x, codes(rng, 5), 5, "genes shifted to a mean of 1e6; gene 5 has SD 1 there"))
    # groups turned off (group-off-rev3-082.md S2c-v): the rest of a group is the other groups that are ON
    x = values(rng)
    code = codes(rng, 6)
    cases.append(case("one_group_off", x, code, 6, "group 2 is off: its cells are in no group's rest", off=(2,)))
    cases.append(case("two_groups_off", x, code, 6, "groups 1 and 4 are off", off=(1, 4)))
    cases.append(case("all_but_two_off", x, code, 6, "only groups 0 and 5 are on: each is the other's whole rest", off=(1, 2, 3, 4)))
    sizes = [int((code == g).sum()) for g in range(6)]
    cases.append(case("the_largest_group_off", x, code, 6, "the largest group is off", off=(int(np.argmax(sizes)),)))
    return {"comment": "NumPy reference for mean difference vs. rest (A5 P1). expected[gene][group] is null where a side has no cell with a value or the group is in `off`.",
            "cells": N_CELLS, "genes": N_GENES, "cases": cases}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "golden" / "mean_vs_rest.json"
    out.write_text(json.dumps(build(), separators=(",", ":")) + "\n")
    print(out, out.stat().st_size, "bytes")
