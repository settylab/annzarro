"""The reference functions of the Cell-Gene statistics, the scalings, a one-row section's gene step and the Cell Count's values
(``annzarro/agent/plotspec/reference/stats.py``), held to the page number for number.

Three witnesses, none of them the function's own code:

* the page's own vectors: ``tests/data/oracle/group_statistics.json`` (``export_group_statistics_json.mjs``, the Cell-Gene's) and
  ``tests/data/count_value_vectors.json`` (``tests/js/count-value-vectors.test.mjs``, the Cell Count's), floats within 1e-12
  relative and NaN in the same places;
* the server's port, ``annzarro.core.group_statistics``, identical (NaN equal to NaN);
* a derivation from raw cells with numpy (the population SD, the rest of a group), for the edges the vectors do not name.

The rule is that the Cell-Gene's SD (a flat rule: 0 below 1e-12 of the mean square) and the Cell Count's (none) are two functions.
"""
import ast
import json
import math
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.reference import REFERENCES, stats
from annzarro.core import group_statistics as core

DATA = Path(__file__).resolve().parents[2] / "data"
ORACLE = json.loads((DATA / "oracle" / "group_statistics.json").read_text())
VECTORS = json.loads((DATA / "count_value_vectors.json").read_text())
STATS_PY = Path(stats.__file__)

#: The page's vectors are held bit for bit (the functions follow the page's order of operations); 1e-12 relative is the oracle's own bound
#: (annzarro/core/group_statistics.py) and the default of ``assert_close``, used where a value is derived another way
RTOL = 1e-12
#: the derivations from raw cells sum in numpy's order, not the moments': a looser bound (chosen)
RAW_RTOL = 1e-9
NAN = float("nan")


def arr(values):
    """A JSON list as float64: null is NaN."""
    return np.array([NAN if v is None else v for v in values], dtype=np.float64)


def moments(name):
    return np.array(ORACLE["moments"][name], dtype=np.float64).reshape(-1, 5)


def assert_close(actual, expected, what, rtol=RTOL):
    a = np.asarray(actual, dtype=np.float64)
    e = np.asarray(expected, dtype=np.float64)
    assert a.shape == e.shape, f"{what}: shape {a.shape} vs {e.shape}"
    assert np.array_equal(np.isnan(a), np.isnan(e)), f"{what}: NaN in different places: {a.tolist()} vs {e.tolist()}"
    infinite = np.isinf(e)
    assert np.array_equal(a[infinite], e[infinite]), f"{what}: an infinite value differs: {a[infinite].tolist()} vs {e[infinite].tolist()}"
    keep = ~np.isnan(e) & ~infinite
    off = np.abs(a[keep] - e[keep]) > rtol * np.abs(e[keep])
    assert not off.any(), f"{what}: {a[keep][off].tolist()} vs {e[keep][off].tolist()} (relative {rtol})"


def assert_identical(actual, expected, what):
    np.testing.assert_array_equal(np.asarray(actual, dtype=np.float64), np.asarray(expected, dtype=np.float64), err_msg=what)


def moments_of(cells_by_group, threshold):
    """[n, sum, sumsq, n_above, sum_above] of each group's cells, summed in plain float64 as the server sums them."""
    out = []
    for cells in cells_by_group:
        n = s = sq = na = sa = 0.0
        for v in cells:
            n += 1
            s += v
            sq += v * v
            if v > threshold:
                na += 1
                sa += v
        out.append([n, s, sq, na, sa])
    return np.array(out, dtype=np.float64)


# --- the rules are marked ----------------------------------------------------------------------------------------------------

EXPECTED_RULES = {
    **{f"stat.{i}": "group_statistic" for i in ("zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd", "count")},
    **{f"scale.{i}": "group_scaling" for i in ("none", "var", "group", "z_groups", "z_pooled")},
    **{f"row.{i}": "row_step" for i in ("mean", "mean_vs_rest", "mean_expressing", "sum", "sd")},
    # a one-row section under these four takes the arithmetic of group_statistic on a score's moments, or on the sizes (N7)
    **{f"row.{i}": "group_statistic" for i in ("zscore_mean", "fraction_of_cells", "count", "downMean")},
    **{f"count.share:{i}": "count_share" for i in ("all", "x", "split", "row", "column", "total")},
    **{f"count.{i}": "count_measure" for i in ("stat", "fraction_of_total", "zscore")},
}


def test_every_rule_of_this_module_is_marked_at_version_1_on_its_function():
    ours = {k: v for k, v in REFERENCES.items() if v[1].__module__ == stats.__name__}
    assert {k: v[1].__name__ for k, v in ours.items()} == EXPECTED_RULES
    assert {v[0] for v in ours.values()} == {1}


def test_the_module_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(STATS_PY.read_text())
    allowed = {"numpy", "math", "typing", "__future__", "decimal", "collections", "itertools", "functools"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name.split(".")[0] in allowed for a in node.names), ast.dump(node)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                assert node.level == 1 and node.module is None and [a.name for a in node.names] == ["rule"], \
                    f"only `from . import rule` may import from the package: {ast.dump(node)}"
            else:
                assert node.module.split(".")[0] in allowed, ast.dump(node)


# --- the Cell-Gene's statistics, against the page and the server's port --------------------------------------------------------

def test_group_statistic_equals_the_pages_columns():
    sizes = np.array(ORACLE["sizes"], dtype=np.float64)
    assert ORACLE["columns"], "the oracle has columns"
    for col in ORACLE["columns"]:
        m = None if col["stat"] == "count" else moments(col["gene"])
        got = stats.group_statistic(col["stat"], m, sizes)
        assert_identical(got, arr(col["values"]), f"{col['gene']} {col['stat']}")


def test_group_statistic_equals_the_core_port_identically():
    sizes = np.array(ORACLE["sizes"], dtype=np.float64)
    for gene in ORACLE["moments"]:
        m = moments(gene)
        for stat in core.STATISTIC_IDS:
            theirs = core.statistic_column(stat, None if stat == "count" else m, m.shape[0], sizes)
            assert_identical(stats.group_statistic(stat, None if stat == "count" else m, sizes), theirs, f"{gene} {stat}")


def test_the_statistic_ids_are_the_pages():
    assert tuple(stats.STATISTIC_IDS) == tuple(core.STATISTIC_IDS)
    assert tuple(stats.SCALINGS) == tuple(core.SCALINGS)
    assert tuple(stats.ROW_STEPS) == tuple(core.ROW_STEPS)


def test_pooled_reference_equals_the_page_and_the_core_port():
    assert ORACLE["references"]
    for ref in ORACLE["references"]:
        m = moments(ref["gene"])
        got = stats.pooled_reference(m, ref["counted"])
        assert_identical(got, arr([ref["mean"], ref["sd"]]), f"{ref['gene']} counted={ref['counted']}")
        assert_identical(got, core.pooled_reference(m, ref["counted"]), f"{ref['gene']} counted={ref['counted']} against the core port")


def test_group_scaling_equals_the_page_and_the_core_port_for_every_scaling():
    assert ORACLE["matrices"]
    for mat in ORACLE["matrices"]:
        values = arr(mat["values"])
        refs = [tuple(arr(p)) for p in mat["references"]]
        for scaling in stats.SCALINGS:
            given = refs if scaling == "z_pooled" else None
            got = stats.group_scaling(values, mat["rows"], mat["groups"], scaling, given)
            assert_identical(got, arr(mat["scaled"][scaling]), f"{mat['stat']} {scaling}")
            assert_identical(got, core.scale(values, mat["rows"], mat["groups"], scaling, given), f"{mat['stat']} {scaling} against the core port")


def test_a_group_turned_off_is_in_no_rest_and_no_pool():
    off = ORACLE["off"]
    narrowed = moments(off["gene"])[off["on"]]
    column = stats.group_statistic("mean_vs_rest", narrowed)
    assert_identical(column, arr(off["mean_vs_rest"]), "the rest over the groups that are on")
    reference = stats.pooled_reference(narrowed)
    assert_identical(reference, arr(off["reference"]), "the pool over the groups that are on")
    z = stats.group_scaling(column, 1, len(off["on"]), "z_pooled", [reference])
    assert_identical(z, arr(off["z_pooled"]), "z_pooled over the groups that are on")
    assert_identical(column, core.statistic_column("mean_vs_rest", narrowed, len(off["on"])), "against the core port")


def test_row_step_equals_the_page_and_the_core_port():
    assert ORACLE["combined"]
    groups = len(ORACLE["sizes"])
    for case in ORACLE["combined"]:
        inputs = [moments(g) for g in case["genes"]]
        got = stats.row_step(case["step"], case["stat"], inputs, groups)
        assert_identical(got, arr(case["values"]), f"{case['step']} {case['stat']} {case['genes']}")
        assert_identical(got, core.combine_rows(case["step"], case["stat"], inputs, groups), f"{case['step']} {case['stat']} against the core port")


# --- the Cell Count's values, against the page's vectors ---------------------------------------------------------------------------

def test_count_share_equals_the_pages_vectors_for_every_base():
    assert VECTORS["shares"]
    for v in VECTORS["shares"]:
        got = stats.count_share(arr(v["counts"]), v["axes"], v["base"])
        assert_identical(got, arr(v["values"]), f"{v['case']}: {v['base']}")


def test_count_measure_equals_the_pages_vectors_for_every_statistic():
    assert VECTORS["measures"]
    for v in VECTORS["measures"]:
        pooled = None if v["pooled"] is None else (v["pooled"]["n"], v["pooled"]["sum"], v["pooled"]["sumsq"])
        m = arr(v["moments"]).reshape(-1, 5)
        assert_identical(stats.count_measure(m, pooled, v["stat"]), arr(v["values"]), f"{v['case']}: {v['stat']}")


def test_the_vectors_and_the_module_name_the_same_bases_and_statistics():
    assert tuple(stats.SHARE_BASES) == tuple(VECTORS["share_bases"])
    assert tuple(stats.MEASURE_STATS) == tuple(VECTORS["measure_stats"])
    assert {v["base"] for v in VECTORS["shares"]} == set(stats.SHARE_BASES)
    assert {v["stat"] for v in VECTORS["measures"]} == set(stats.MEASURE_STATS)


# --- cases of its own: derived from raw cells --------------------------------------------------------------------------------------

CELLS = [[1.0, 2.0, 4.0], [], [3.0], [2.5, 2.5, 2.5, 2.5], [0.0, 0.0, 0.0], [-1.0, 0.25, 7.0, 7.0]]
THRESHOLD = 0.5


def test_the_statistics_are_those_of_the_cells_with_the_population_sd():
    m = moments_of(CELLS, THRESHOLD)
    sizes = np.array([len(c) for c in CELLS], dtype=np.float64)
    want = {"mean": [], "sum": [], "sd": [], "fraction_of_cells": [], "mean_expressing": [], "mean_vs_rest": [], "zscore_mean": []}
    for g, cells in enumerate(CELLS):
        rest = [v for h, other in enumerate(CELLS) if h != g for v in other]
        if not cells:
            for k in want:
                want[k].append(NAN)
            continue
        c = np.array(cells)
        above = c[c > THRESHOLD]
        want["mean"].append(c.mean())
        want["zscore_mean"].append(c.mean())
        want["sum"].append(c.sum())
        want["sd"].append(c.std(ddof=0))
        want["fraction_of_cells"].append(len(above) / len(c))
        want["mean_expressing"].append(above.mean() if len(above) else 0.0)
        want["mean_vs_rest"].append(c.mean() - np.mean(rest) if rest else NAN)
    for stat, expected in want.items():
        assert_close(stats.group_statistic(stat, m), expected, stat, RAW_RTOL)
    assert_close(stats.group_statistic("count", None, sizes), sizes, "count")


def test_the_cell_gene_flat_rule_is_1e_12_of_the_mean_square_not_looser():
    # cells at 1e5 and 1e5 + 2: variance 1 over a mean square of 1e10, a ratio of 1e-10: a spread, between 1e-12 and 1e-9
    m = moments_of([[1e5, 1e5 + 2]], 0.0)
    assert stats.group_statistic("sd", m).tolist() == [1.0]
    assert stats.pooled_reference(m)[1] == 1.0
    assert stats.group_statistic("sd", m).tolist() == core.statistic_column("sd", m, 1).tolist()


def test_a_group_of_one_cell_has_a_mean_and_no_spread_and_a_rest():
    m = moments_of([[5.0], [1.0, 3.0]], 0.0)
    assert stats.group_statistic("sd", m)[0] == 0.0
    assert stats.group_statistic("mean", m)[0] == 5.0
    assert stats.group_statistic("fraction_of_cells", m)[0] == 1.0
    assert stats.group_statistic("mean_expressing", m)[0] == 5.0
    assert_close(stats.group_statistic("mean_vs_rest", m), [5.0 - 2.0, 2.0 - 5.0], "one cell against its rest")
    assert math.isnan(stats.group_statistic("mean_vs_rest", moments_of([[5.0]], 0.0))[0]), "a group with no rest has no difference (NaN)"


def test_an_empty_group_has_no_value_except_its_count():
    m = moments_of([[], [1.0, 2.0]], 0.0)
    for stat in ("zscore_mean", "mean", "fraction_of_cells", "mean_expressing", "sum", "sd"):
        out = stats.group_statistic(stat, m)
        assert math.isnan(out[0]) and not math.isnan(out[1]), f"{stat}: {out.tolist()}"
    assert math.isnan(stats.group_statistic("mean_vs_rest", m)[0]), "an empty group has no difference"
    assert math.isnan(stats.group_statistic("mean_vs_rest", m)[1]), "and the group beside it has no rest"
    assert stats.group_statistic("count", None, np.array([0.0, 2.0])).tolist() == [0.0, 2.0]


def test_mean_expressing_is_0_where_a_group_has_cells_and_none_is_above():
    m = moments_of([[0.0, -1.0], [2.0]], 0.5)
    assert stats.group_statistic("mean_expressing", m).tolist() == [0.0, 2.0]
    assert stats.group_statistic("fraction_of_cells", m).tolist() == [0.0, 1.0]


def test_a_constant_gene_has_no_spread_whatever_its_offset_and_scales_to_zero():
    m = moments_of([[2.5] * 7, [2.5] * 3, [1e6 + 0.5] * 11], 0.0)
    assert stats.group_statistic("sd", m).tolist() == [0.0, 0.0, 0.0]
    assert stats.pooled_reference(m, [1, 1, 0]) == (2.5, 0.0), "the pool of two groups at one value is a constant too"
    assert stats.pooled_reference(m[2:])[1] == 0.0, "whatever its offset"
    row = np.array([2.5, 2.5, 2.5])
    for scaling, refs in (("var", None), ("z_groups", None), ("z_pooled", [(2.5, 0.0)])):
        assert stats.group_scaling(row, 1, 3, scaling, refs).tolist() == [0.0, 0.0, 0.0], scaling
    assert stats.group_scaling(row, 3, 1, "group", None).tolist() == [0.0, 0.0, 0.0], "a constant column"


def test_a_pooled_reference_leaves_out_a_group_turned_off_and_is_nan_with_no_cell():
    m = moments_of(CELLS, THRESHOLD)
    counted = [1, 0, 1, 1, 0, 1]
    mean, sd = stats.pooled_reference(m, counted)
    cells = np.array([v for g, c in enumerate(CELLS) if counted[g] for v in c])
    assert_close([mean, sd], [cells.mean(), cells.std(ddof=0)], "the counted groups' cells", RAW_RTOL)
    everyone = np.array([v for c in CELLS for v in c])
    assert_close(stats.pooled_reference(m), [everyone.mean(), everyone.std(ddof=0)], "every group counted", RAW_RTOL)
    assert abs(mean - everyone.mean()) > 0.01, "turning a group off moves the pool"
    nothing = stats.pooled_reference(m, [0] * len(CELLS))
    assert math.isnan(nothing[0]) and math.isnan(nothing[1])
    only_empty = stats.pooled_reference(m, [0, 1, 0, 0, 0, 0])
    assert math.isnan(only_empty[0]) and math.isnan(only_empty[1]), "a counted group with no cell is no cell"


def test_the_rest_of_a_group_holds_every_other_group_and_not_the_group():
    m = np.array([[2, 10, 0, 0, 0], [3, 6, 0, 0, 0], [5, 5, 0, 0, 0]], dtype=np.float64)       # means 5, 2, 1
    out = stats.group_statistic("mean_vs_rest", m)
    assert_close(out, [5 - 11 / 8, 2 - 15 / 7, 1 - 16 / 5], "group mean minus the mean of the others' cells")


def test_group_scaling_of_rows_with_a_missing_group_a_constant_row_and_a_row_of_nan():
    values = np.array([1, 2, 3, 4,
                       5, 5, 5, 5,
                       NAN, NAN, NAN, NAN,
                       1, NAN, 3, 5], dtype=np.float64)
    r, g = 4, 4
    sd = math.sqrt(1.25)
    var = stats.group_scaling(values, r, g, "var")
    assert_close(var, [0, 1 / 3, 2 / 3, 1, 0, 0, 0, 0, NAN, NAN, NAN, NAN, 0, NAN, 0.5, 1], "var: min to max of each row, flat 0, NaN stays")
    z = stats.group_scaling(values, r, g, "z_groups")
    row3 = [(v - 3) / math.sqrt(8 / 3) for v in (1, 3, 5)]
    assert_close(z, [(1 - 2.5) / sd, (2 - 2.5) / sd, (3 - 2.5) / sd, (4 - 2.5) / sd, 0, 0, 0, 0, NAN, NAN, NAN, NAN, row3[0], NAN, row3[1], row3[2]],
                 "z_groups: against the row's own mean and population SD")
    column = stats.group_scaling(values, r, g, "group")
    assert_close(column[[0, 4, 8, 12]], [0, 1, NAN, 0], "group: min to max of column 0 over the rows with a value, the NaN row stays")
    refs = [(2.5, sd), (5.0, 0.0), (NAN, NAN), (NAN, NAN)]
    zp = stats.group_scaling(values, r, g, "z_pooled", refs)
    assert_close(zp, [(1 - 2.5) / sd, (2 - 2.5) / sd, (3 - 2.5) / sd, (4 - 2.5) / sd, 0, 0, 0, 0, NAN, NAN, NAN, NAN, NAN, NAN, NAN, NAN],
                 "z_pooled: a pooled SD of 0 gives 0, a missing reference gives NaN")
    none = stats.group_scaling(values, r, g, "none")
    assert np.array_equal(none, values, equal_nan=True) and none is not values, "none: the same numbers in a new array"


def test_a_row_step_skips_a_gene_with_no_value_and_is_nan_where_none_has_one():
    a = moments_of([[1.0, 3.0], [], [4.0]], 0.0)
    b = moments_of([[5.0], [], []], 0.0)
    mean = stats.row_step("rows_mean", "mean", [a, b], 3)
    assert_close(mean, [(2.0 + 5.0) / 2, NAN, 4.0], "the mean of the genes with a value in the group")
    total = stats.row_step("rows_sum", "mean", [a, b], 3)
    assert_close(total, [7.0, NAN, 4.0], "the sum of the genes' values")
    z = stats.row_step("rows_z", "mean", [a], 3)
    assert_close(z, [-1.0, NAN, 1.0], "the gene's z-score across the groups with a value (population SD), then the mean")


# --- the Cell-Gene's SD and the Count's are two functions --------------------------------------------------------------------------

#: a row of three cells at 1e6, 1e6 + 1 and 1e6 + 2: its variance, 2/3, is below 1e-12 of its mean square (1e12), so the Cell-Gene's flat rule calls it a constant
OFFSET = np.array([[3.0, 3000003.0, 3000006000005.0, 3.0, 3000003.0]])


def test_the_cell_gene_sd_has_a_flat_rule_and_the_count_sd_has_none():
    assert stats.group_statistic("sd", OFFSET).tolist() == [0.0]
    pooled = (3.0, 3000003.0, 3000006000005.0)
    count_sd = stats.count_measure(OFFSET, pooled, "sd")
    mean = 3000003.0 / 3
    assert count_sd[0] == math.sqrt(max(0.0, 3000006000005.0 / 3 - mean * mean)) and count_sd[0] > 0.8, count_sd.tolist()


def test_the_count_pool_has_no_flat_rule_and_a_variance_that_rounds_below_0_is_0():
    # a pool of cells at 1e6 and 1e6 + 1: SD 0.5 (population), whatever the offset; the Cell-Gene's flat rule would make it 0
    m = np.array([[1.0, 1e6, 1e12, 0, 0], [1.0, 1e6 + 1, (1e6 + 1) ** 2, 0, 0]])
    pool = (2.0, 2e6 + 1, 1e12 + (1e6 + 1) ** 2)
    assert_identical(stats.count_measure(m, pool, "zscore"), [-1.0, 1.0], "a spread at an offset")
    # a pool whose variance rounds below 0 (sumsq / n - mean^2 = -5e-13): its SD is 0, so a z-score is 0 and never a root of a negative
    rows = np.array([[1.0, 3.0, 9.0, 0, 0], [1.0, 1.0, 1.0, 0, 0]])
    assert stats.count_measure(rows, (2.0, 4.0, 7.999999999999), "zscore").tolist() == [0.0, 0.0]


def test_the_count_sd_is_0_for_a_constant_row_and_never_the_root_of_a_negative():
    m = np.array([[4.0, 8.0, 16.0, 0, 0], [2.0, 4.0, 7.999999999999, 0, 0]])         # the second rounds to a variance just below 0
    out = stats.count_measure(m, (6.0, 12.0, 24.0), "sd")
    assert out.tolist() == [0.0, 0.0]


def test_the_count_zscore_is_0_where_the_pooled_sd_is_not_above_0_and_a_row_with_no_cell_has_no_value():
    m = np.array([[2.0, 4.0, 8.0, 0, 0], [3.0, 6.0, 12.0, 0, 0], [0.0, 0.0, 0.0, 0, 0]])
    assert_close(stats.count_measure(m, (5.0, 10.0, 20.0), "zscore"), [0.0, 0.0, NAN], "a constant pool")
    assert_close(stats.count_measure(m, None, "zscore"), [0.0, 0.0, NAN], "no pool at all")
    spread = np.array([[2.0, 10.0, 60.0, 0, 0], [3.0, 20.0, 150.0, 0, 0]])
    mean = 60 / 9
    sd = math.sqrt(440 / 9 - mean * mean)
    assert_close(stats.count_measure(spread, (9.0, 60.0, 440.0), "zscore"), [(5 - mean) / sd, (20 / 3 - mean) / sd], "against the pool's mean and population SD")


def test_the_count_percent_of_total_is_times_100_and_has_no_value_for_a_pool_that_sums_to_0_or_is_missing():
    m = np.array([[2.0, 10.0, 60.0, 0, 0], [3.0, 20.0, 150.0, 0, 0], [0.0, 0.0, 0.0, 0, 0]])
    assert_close(stats.count_measure(m, (9.0, 60.0, 440.0), "fraction_of_total"), [100 * 10 / 60, 100 * 20 / 60, NAN], "100 times the row's sum over the pool's")
    assert_close(stats.count_measure(m, (9.0, 0.0, 440.0), "fraction_of_total"), [NAN, NAN, NAN], "a pool that sums to 0")
    assert_close(stats.count_measure(m, (9.0, math.inf, 440.0), "fraction_of_total"), [NAN, NAN, NAN], "a pool that is not finite")
    assert_close(stats.count_measure(m, None, "fraction_of_total"), [NAN, NAN, NAN], "no pool")


def test_the_count_measures_that_are_the_cell_genes_agree_where_the_page_has_one_rule():
    m = moments_of([[1.0, 2.0, 4.0], [0.0, 0.0], [], [3.0]], 0.5)
    for stat in ("mean", "sum", "fraction_of_cells", "mean_expressing"):
        assert_identical(stats.count_measure(m, (1.0, 1.0, 1.0), stat), stats.group_statistic(stat, m), stat)


# --- the Count's shares, derived from the table ------------------------------------------------------------------------------------

def test_shares_are_the_count_over_its_base_derived_with_numpy():
    table = np.array([[3.0, 1.0], [0.0, 0.0], [5.0, 2.0]])                       # x levels in rows, split levels in columns
    counts = table.reshape(-1)
    axes = [{"input": "x", "levels": 3}, {"input": "split", "levels": 2}]
    total = table.sum()
    assert_close(stats.count_share(counts, axes, "all"), (table / total).reshape(-1), "all")
    assert_close(stats.count_share(counts, axes, "total"), (table / total).reshape(-1), "total is the same cells as all")
    with np.errstate(invalid="ignore", divide="ignore"):
        by_x = table / table.sum(axis=1, keepdims=True)
        by_split = table / table.sum(axis=0, keepdims=True)
    assert_close(stats.count_share(counts, axes, "x"), by_x.reshape(-1), "x: the cells with the same x level (an empty level has no value)")
    assert_close(stats.count_share(counts, axes, "column"), by_x.reshape(-1), "column holds the x level too")
    assert_close(stats.count_share(counts, axes, "split"), by_split.reshape(-1), "split: the cells with the same split level")
    assert math.isnan(stats.count_share(counts, axes, "x")[2]), "the empty level"


def test_a_row_share_holds_the_y_level_and_a_base_on_an_input_the_table_lacks_is_the_total():
    heat = np.array([[4.0, 0.0, 2.0], [1.0, 0.0, 6.0]])                          # x in rows, y in columns
    axes = [{"input": "x", "levels": 2}, {"input": "y", "levels": 3}]
    with np.errstate(invalid="ignore", divide="ignore"):
        by_y = heat / heat.sum(axis=0, keepdims=True)
    assert_close(stats.count_share(heat.reshape(-1), axes, "row"), by_y.reshape(-1), "row: the cells with the same y")
    one = [{"input": "x", "levels": 4}]
    counts = np.array([1.0, 2.0, 3.0, 4.0])
    for base in ("split", "row"):
        assert_close(stats.count_share(counts, one, base), counts / 10, f"{base} on a table with no such input")


def test_shares_of_a_table_with_no_cell_have_no_value():
    for base in stats.SHARE_BASES:
        out = stats.count_share(np.zeros(2), [{"input": "x", "levels": 2}], base)
        assert np.isnan(out).all(), base


# --- what is refused ---------------------------------------------------------------------------------------------------------------

def test_a_name_the_page_does_not_know_is_refused():
    m = moments_of([[1.0]], 0.0)
    with pytest.raises(ValueError):
        stats.group_statistic("median", m)
    with pytest.raises(ValueError):
        stats.group_statistic("count", None)
    with pytest.raises(ValueError):
        stats.group_scaling(np.zeros(2), 1, 2, "rank")
    with pytest.raises(ValueError):
        stats.group_scaling(np.zeros(2), 1, 2, "z_pooled")
    with pytest.raises(ValueError):
        stats.row_step("rows_median", "mean", [m], 1)
    with pytest.raises(ValueError):
        stats.count_share(np.zeros(2), [{"input": "x", "levels": 2}], "diagonal")
    with pytest.raises(ValueError):
        stats.count_measure(np.zeros((1, 5)), None, "median")


# --- the four one-row rules that take group_statistic's arithmetic (N7) ---------------------------------------------------------------------------

ROW_VECTORS = json.loads((DATA / "reference_row_vectors.json").read_text())
ROW_RULES = ("row.zscore_mean", "row.fraction_of_cells", "row.count", "row.downMean")

#: THE MAPPING the evaluator (lane 10) must apply per rule, held below to the page's own plan (``planFeatures``, ``buildMatrix`` of
#: static/js/panels/cell-gene/sections.js, run by tests/js/reference-row-vectors.test.mjs). A one-row section's values under a channel are
#: ``group_statistic(stat, moments, sizes)`` with, per rule:
#:
#: * row.zscore_mean:      stat "zscore_mean" (the channel's statistic); moments of the section's z-score mean SCORE feature (score method
#:                         ``zscore_mean``, its own ``above`` 0); no gene is read one by one.
#: * row.downMean:         stat "mean" (the channel's statistic) when the section has down genes (down > 0); moments of the score method ``mean``
#:                         of the source (up minus down), ``above`` 0. Without down genes a mean is the ROWS rule (row_step), not this one.
#: * row.fraction_of_cells: stat "fraction_of_cells"; moments of the ``fraction_of_genes`` score of the "any gene" recipe (the up genes, the down
#:                         genes when it has no up ones) whose recipe's ``detect_above`` is the CHANNEL's threshold (the threshold the genes are
#:                         counted at, 0 when the channel has none); the score's own moments count the cells above 0 (``above`` 0), which is the
#:                         "threshold 0" the rule's math names. Both statements hold: the genes' threshold is the channel's, the share's is 0.
#: * row.count:            stat "count"; the group SIZES (the reply's cell counts per group, cells with no value included), never a moments' n;
#:                         no moments are read.
#:
#: A group turned off is in none of the moments or sizes handed over (the page leaves it out before it reads them).
ROW_FEATURE = {
    "row.zscore_mean": lambda v: "zscore_mean",
    "row.downMean": lambda v: "mean",
    "row.fraction_of_cells": lambda v: f"fraction_of_genes@{json.dumps(v['channel_threshold'])}",
    "row.count": lambda v: None,
}


def _row_stat(rule):
    return {"row.zscore_mean": "zscore_mean", "row.downMean": "mean", "row.fraction_of_cells": "fraction_of_cells", "row.count": "count"}[rule]


def _row_inputs(v, feature=ROW_FEATURE):
    """What the evaluator hands group_statistic for this vector's rule: ``(stat, moments or None, sizes)``."""
    name = feature[v["rule"]](v)
    m = None if name is None else np.array([[NAN if x is None else x for x in row] for row in v["features"][name]], dtype=np.float64).reshape(-1, 5)
    return _row_stat(v["rule"]), m, np.array(v["sizes"], dtype=np.float64)


def check_row_rule(module, rule, feature=ROW_FEATURE):
    """None if ``module.group_statistic`` equals every page vector of ``rule`` (NaN in the same places, equal bit for bit), else what differs."""
    vectors = [v for v in ROW_VECTORS["vectors"] if v["rule"] == rule]
    if not vectors:
        return f"{rule}: no vector"
    for v in vectors:
        stat, m, sizes = _row_inputs(v, feature)
        expected = arr(v["values"])
        # count is also handed a moments table that is not the sizes (the mean feature's), as a count that reads moments would use it
        decoy = np.array([[NAN if x is None else x for x in row] for row in v["features"]["mean"]], dtype=np.float64).reshape(-1, 5) if stat == "count" else m
        try:
            got = module.group_statistic(stat, decoy, sizes)
        except Exception as e:                                                  # a mutation that raises is not an equality pass
            return f"{rule} / {v['case']} / {v['channel']} / t={v['channel_threshold']}: raised {e!r}"
        same = got.shape == expected.shape and np.array_equal(np.isnan(got), np.isnan(expected)) \
            and np.array_equal(got[~np.isnan(got)], expected[~np.isnan(expected)])
        if not same:
            return f"{rule} / {v['case']} / {v['channel']} / t={v['channel_threshold']}: {got.tolist()} vs the page's {expected.tolist()}"
    return None


@pytest.mark.parametrize("rule", ROW_RULES)
def test_group_statistic_equals_the_pages_one_row_section_for_each_row_rule(rule):
    """The row of a one-row section under ``rule``, as ``buildMatrix`` computes it over ``planFeatures``' feature, equals ``group_statistic`` on
    that feature's moments (or the sizes), with the mapping of ROW_FEATURE (see its comment: the evaluator's mapping per rule)."""
    assert check_row_rule(stats, rule) is None


def test_the_mapping_is_the_one_the_page_read_in_every_vector():
    """The score the page's plan read, its threshold and its step name per rule are the mapping above, vector by vector."""
    assert tuple(ROW_VECTORS["rules"]) == ROW_RULES
    for v in ROW_VECTORS["vectors"]:
        rule, read = v["rule"], v["read"]
        assert v["stat"] == _row_stat(rule), (rule, v["stat"])
        if rule == "row.count":
            assert read is None and v["step"] == "count"
            continue
        assert read["kind"] == "score" and read["above"] == 0, (rule, read)
        if rule == "row.fraction_of_cells":
            assert (v["step"], read["column"], read["any_gene"], read["recipe_detect_above"]) == ("any", "fraction_of_genes", True, v["channel_threshold"])
            assert ROW_FEATURE[rule](v) == f"fraction_of_genes@{json.dumps(read['recipe_detect_above'])}"
        else:
            assert (v["step"], read["column"], read["any_gene"], read["recipe_detect_above"]) == (_row_stat_method(rule), _row_stat_method(rule), False, None)
            assert ROW_FEATURE[rule](v) == read["column"]
        assert v["down"] == (2 if rule == "row.downMean" else 0)


def _row_stat_method(rule):
    return {"row.zscore_mean": "zscore_mean", "row.downMean": "mean"}[rule]


def test_a_wrong_feature_or_threshold_for_a_rule_is_not_the_pages_row():
    """The mapping carries weight: the neighbouring feature (the mean score for the z-score, the z-score for the down mean, the threshold 0
    feature where the channel's is read, the other way round) gives other numbers than the page's."""
    wrong = {
        "row.zscore_mean": {**ROW_FEATURE, "row.zscore_mean": lambda v: "mean"},
        "row.downMean": {**ROW_FEATURE, "row.downMean": lambda v: "zscore_mean"},
        "row.fraction_of_cells": {**ROW_FEATURE, "row.fraction_of_cells": lambda v: "fraction_of_genes@0"},
    }
    for rule, feature in wrong.items():
        assert check_row_rule(stats, rule, feature) is not None, f"{rule}: the wrong feature went unnoticed"


def test_the_vectors_have_the_channel_threshold_edge_between_the_features_for_the_fraction():
    """Threshold 0 versus a channel threshold: two different features, and the rule reads the channel's one."""
    fraction = [v for v in ROW_VECTORS["vectors"] if v["rule"] == "row.fraction_of_cells" and v["channel"] == "color"]
    by_case = {}
    for v in fraction:
        by_case.setdefault(v["case"], {})[v["channel_threshold"]] = v["values"]
    assert any(t.get(0) != t.get(0.5) for t in by_case.values())


# the named mutations, one per rule: the wrong statistic for the rule, and for the count the moments instead of the sizes
def row_mutant(old, new):
    """``stats.py`` with ``old`` (found once) replaced by ``new``, run as a module of its own."""
    from types import SimpleNamespace
    source = STATS_PY.read_text()
    assert source.count(old) == 1, f"{old!r} is in stats.py {source.count(old)} times"
    assert source.count("from . import rule") == 1
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant_stats"}
    exec(compile(source, "mutant_stats.py", "exec"), namespace)
    return SimpleNamespace(**namespace)


SHARES = "shares between 0 and 1"                                             # the case whose fraction_of_genes moments are derived from cells
NAN_ROW = "NaN moments"                                                       # the self-inconsistent case that used to be the only one to tell SUM/n apart
FOUR = "four groups"
_MEAN_LINE = 'if stat in ("zscore_mean", "mean"):'

#: rule -> [(name, what the mutation does, the text it replaces, the replacement, the case that must fail on its value assertion)]. Each text is
#: unique in stats.py (row_mutant asserts it). The last item is a case NAME PREFIX that is not NAN_ROW: the reading must die on an equality case
#: that is consistent. The SUM, SUM_ABOVE and N_ABOVE readings of the fraction are the 'SHARES' case: its shares lie strictly between 0 and 1,
#: so SUM (= SUM_ABOVE, a share is never negative) != N_ABOVE != n (writer glue, see reference-row-vectors.test.mjs).
ROW_MUTATIONS = {
    "row.zscore_mean": [
        ("sum", "a z-score mean read as a sum", _MEAN_LINE, 'if stat == "zscore_mean":\n        return float(m[g, SUM])\n    if stat == "mean":', FOUR),
        ("sum_above/n", "a z-score mean read as SUM_ABOVE / n (reviewer s1)", _MEAN_LINE,
         'if stat == "zscore_mean":\n        return float(m[g, SUM_ABOVE]) / n\n    if stat == "mean":', FOUR),
        ("n_above/n", "a z-score mean read as N_ABOVE / n", _MEAN_LINE,
         'if stat == "zscore_mean":\n        return float(m[g, N_ABOVE]) / n\n    if stat == "mean":', FOUR),
    ],
    "row.fraction_of_cells": [
        ("sum_above/n", "the fraction as the sum of the cells above, per cell", "return float(m[g, N_ABOVE]) / n\n",
         "return float(m[g, SUM_ABOVE]) / n\n", SHARES),
        ("sum/n", "the fraction as the sum of the shares, per cell (reviewer s2)", "return float(m[g, N_ABOVE]) / n\n",
         "return float(m[g, SUM]) / n\n", SHARES),
        ("n_above/n_above", "the fraction over the cells above, not over all the cells", "return float(m[g, N_ABOVE]) / n\n",
         "return float(m[g, N_ABOVE]) / float(m[g, N_ABOVE]) if m[g, N_ABOVE] > 0 else 0.0\n", SHARES),
        ("n_above/size", "the fraction over the group's size, not over the cells with a value", "return float(m[g, N_ABOVE]) / n\n",
         "return float(m[g, N_ABOVE]) / (n + 1)\n", SHARES),
    ],
    "row.count": [
        ("moments n", "a count read from the moments' n, not the sizes", "return np.array(sizes, dtype=np.float64)",
         "return np.array(sizes if moments is None else _moments(moments)[:, N], dtype=np.float64)", FOUR),
        ("nan at 0", "a count of an empty group read as no value (reviewer s3)", "return np.array(sizes, dtype=np.float64)",
         "s = np.array(sizes, dtype=np.float64)\n        return np.where(s > 0, s, np.nan)", "groups with no cell"),
    ],
    "row.downMean": [
        ("sd", "a mean read as the SD", _MEAN_LINE,
         'if stat == "mean":\n        return _spread_of(n, float(m[g, SUM]), float(m[g, SUMSQ]))\n    if stat == "zscore_mean":', FOUR),
        ("sum/n_above", "a mean read over the cells above (reviewer s4)", _MEAN_LINE,
         'if stat == "mean":\n        return float(m[g, SUM]) / float(m[g, N_ABOVE]) if m[g, N_ABOVE] > 0 else 0.0\n    if stat == "zscore_mean":', FOUR),
        ("n_above/n", "a mean read as N_ABOVE / n", _MEAN_LINE,
         'if stat == "mean":\n        return float(m[g, N_ABOVE]) / n\n    if stat == "zscore_mean":', FOUR),
    ],
}
ROW_MUTATION_LIST = [(rule, *m) for rule, ms in ROW_MUTATIONS.items() for m in ms]


def failing_cases(module, rule, feature=ROW_FEATURE):
    """{case name: what differs} over every vector of ``rule`` that ``module.group_statistic`` does not equal (a raise counts as a failure)."""
    failed = {}
    for v in ROW_VECTORS["vectors"]:
        if v["rule"] != rule:
            continue
        one = {**ROW_VECTORS, "vectors": [v]}
        saved = globals()["ROW_VECTORS"]
        globals()["ROW_VECTORS"] = one
        try:
            got = check_row_rule(module, rule, feature)
        finally:
            globals()["ROW_VECTORS"] = saved
        if got is not None:
            failed.setdefault(v["case"], got)
    return failed


@pytest.mark.parametrize("rule", ROW_RULES)
def test_a_named_mutation_of_each_row_rule_makes_its_equality_fail(rule):
    assert check_row_rule(stats, rule) is None                                  # the function as it is passes
    for name, what, old, new, case in ROW_MUTATIONS[rule]:
        failed = failing_cases(row_mutant(old, new), rule)
        assert failed, f"{rule}: `{what}` went unnoticed"
        assert any(c.startswith(case) for c in failed), f"{rule} / {name}: `{what}` did not die on the case {case!r}, only on {sorted(failed)}"


@pytest.mark.parametrize("rule, name, what, old, new, case", ROW_MUTATION_LIST, ids=[f"{m[0]}:{m[1]}" for m in ROW_MUTATION_LIST])
def test_a_row_mutation_dies_on_a_case_that_is_not_the_nan_row_on_its_value(rule, name, what, old, new, case):
    """Each named reading dies on a consistent case, and where it does, on the page's VALUE (the equality), not on a raise; the self-inconsistent NaN
    row is not what tells it apart (it was, for SUM/n, before the SHARES case)."""
    failed = {c: m for c, m in failing_cases(row_mutant(old, new), rule).items() if not c.startswith(NAN_ROW)}
    hits = {c: m for c, m in failed.items() if c.startswith(case)}
    assert hits, f"{rule} / {name}: `{what}` survives the case {case!r} (it dies only on {sorted(failed) or 'the NaN row'})"
    assert all("raised" not in m and "vs the page's" in m for m in hits.values()), hits


def test_the_shares_case_is_consistent_the_way_the_any_gene_recipe_produces_it():
    """The new fraction rows: shares strictly between 0 and 1 exist, SUM == SUM_ABOVE (a share is never negative), and SUM, N_ABOVE and n
    pairwise differ in a group; the moments satisfy the recipe's invariants (n_above <= n, sum <= n_above, sumsq <= sum)."""
    rows = [v for v in ROW_VECTORS["vectors"] if v["rule"] == "row.fraction_of_cells" and v["case"].startswith(SHARES) and v["channel"] == "color"]
    assert len(rows) == 2
    for v in rows:
        m = np.array(v["features"][f"fraction_of_genes@{json.dumps(v['channel_threshold'])}"], dtype=np.float64)
        n, total, sumsq, n_above, sum_above = m.T
        assert np.array_equal(total, sum_above) and (n_above <= n).all() and (total <= n_above).all() and (sumsq <= total + 1e-12).all()
        assert ((total != n_above) & (n_above != n) & (total != n) & (n_above > 0)).any()
        assert ((total / n > 0) & (total / n < 1)).any() and (total / n != n_above / n).any()


def test_a_group_statistic_reading_the_sum_of_the_shares_fails_the_new_case_on_the_equality(monkeypatch):
    """FAIL FIRST: a group_statistic that gives fraction_of_cells as SUM / n (monkeypatched over the real one) differs from the page on the new case."""
    real = stats.group_statistic

    def sum_over_n(stat, moments, sizes=None):
        if stat != "fraction_of_cells":
            return real(stat, moments, sizes)
        m = np.asarray(moments, dtype=np.float64).reshape(-1, 5)
        with np.errstate(all="ignore"):
            return np.where(m[:, 0] > 0, m[:, 1] / m[:, 0], np.nan)

    monkeypatch.setattr(stats, "group_statistic", sum_over_n)
    failed = failing_cases(stats, "row.fraction_of_cells")
    shares = [m for c, m in failed.items() if c.startswith(SHARES)]
    assert shares and "vs the page's" in shares[0] and "raised" not in shares[0]


def test_a_row_mutation_that_changes_nothing_changes_no_result():
    unchanged = row_mutant("FLAT = 1e-12", "FLAT = 1e-12")
    for rule in ROW_RULES:
        assert check_row_rule(unchanged, rule) is None


def test_every_row_rule_marked_on_group_statistic_has_a_mutation():
    marked = {k for k, v in REFERENCES.items() if v[1] is stats.group_statistic and k.startswith("row.")}
    assert marked == set(ROW_MUTATIONS) == set(ROW_RULES)
    assert all(ms for ms in ROW_MUTATIONS.values())
