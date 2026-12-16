"""Review of the grids family (M3b lane 10): independent checks of the Cell Count's numbers on configurations the lane's tests do not use.

Each expected number is computed here from the fixture data with numpy (or from the product's own reply to a body written by hand), never by the
evaluator under test. The cells shown are the fixture's subset (the subset evaluator's stand-in, as the lane's tests do).

The tests marked ``xfail(strict=True)`` are findings: the page draws a number the evaluator does not give, and the answer presents the evaluator's
as ``by: server``. They pass (as xfail) while the finding stands and fail once it is fixed, so the fix must remove the mark.
"""
import numpy as np
import pytest

from annzarro.agent.plotspec import bounds
from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.reference import counts as RC
from annzarro.core import cell_grid as cgr
from annzarro.core import get_reader
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.numbers_helpers import held, number, run

SUBSET = {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review_grids") / "store.zarr")


@pytest.fixture
def shown(monkeypatch):
    def stand_in(ctx, node_id, node, step):
        ctx.rows = st.fixture_subset()
        return {}
    monkeypatch.setitem(ev.EVALUATORS, "subset.rank", stand_in)
    return st.fixture_subset()


def panel(panel_id, **config):
    return {"id": panel_id, "version": 1, **config}


def answer(path, configs, subset=None):
    return run(cs.panel_set("review", configs, subset), path)


def reply(path, body, rows=None):
    reader = get_reader(str(path))
    result = None
    for _kind, payload in cgr.compute(cgr.plan(reader, str(path), cgr.parse_request(body)), rows):
        result = payload
    assert result.refused is None, result.refused
    return result


def codes(data, name, rows):
    return data.obs[name].cat.codes.to_numpy()[rows]


def gene(data, name):
    return np.asarray(data.x[:, list(data.var_names).index(name)], dtype=np.float64).ravel()


# ------------------------------------------------------------------------------------------------------------------------ binning against the grid's reply

def data_measure(rows):
    return st.make_data(st.SEED).obs["measure"].to_numpy(dtype=np.float64)[rows]


def test_the_binning_of_a_count_axis_is_the_grids_own_axis_over_the_cells_shown(path, shown):
    """A histogram over a subset with a stored range: every output of bin.equal_width equals the axis of the product's reply to the page's body."""
    x = {"source": cs.obs("measure"), "binning": {"method": "equal_width", "bins": 4, "range": [30, 70], "outside": "exclude"}}
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode="histogram", x=x)}, SUBSET)
    body = {"shape": "grid", "mode": "1d", "subset": None, "partitionings": [
        {"source": {"type": "obs", "key": "measure"}, "binning": {"method": "equal_width", "bins": 4, "range": [30, 70], "outside": "exclude", "edges_from": "shown"}}]}
    axis = reply(path, body, shown).axes[0]
    assert axis["n_outside"][0] > 0 and axis["n_outside"][1] > 0                  # both sides are exercised
    node, rule = "cell-count-a#factor:x", "bin.equal_width"
    assert number(answered, node, rule, "edges") == held("float64[]", axis["edges"])
    assert number(answered, node, rule, "range") == held("float64[]", axis["range"])
    for name, value in (("bins_made", axis["bins_made"]), ("edges_n", axis["edges_n"]), ("n_zero", axis["n_zero"]), ("n_no_value", axis["n_no_value"]),
                        ("n_below", axis["n_outside"][0]), ("n_above", axis["n_outside"][1])):
        if name == "n_above":
            # the product's grid counts a +inf both in n_no_value and above the range (cell_groups: assign gives it no level, then x > hi);
            # core.binning, the rule's code, counts it once, as no value: the answer is core.binning's (review finding 4)
            value -= int(np.isposinf(np.asarray(data_measure(shown)) ).sum())
        assert number(answered, node, rule, name) == held("int", value), name


# ------------------------------------------------------------------------------------------------------------------------ the grid, shares, measures

def test_a_heatmap_over_the_cells_shown_counts_shares_by_column_and_a_measures_sd(path, data, shown):
    """Population by with_na over the subset: the grid is numpy's crosstab (the missing level last), the column share and the population SD of
    weights are numpy's over the same cells."""
    configs = {"cell-count-a": panel("cell-count-a", mode="heatmap", x=cs.source("population"), y=cs.source("with_na"), value={"kind": "share", "of": "column"}),
               "cell-count-b": panel("cell-count-b", mode="bar", x=cs.source("population"), value={"kind": "measure"},
                                     measure={"source": cs.obs("weights"), "stat": "sd"})}
    answered = answer(path, configs, SUBSET)
    p, w = codes(data, "population", shown), codes(data, "with_na", shown)
    w = np.where(w < 0, 3, w)                                                        # @na is the fourth level of with_na
    grid = np.zeros((3, 4), dtype=np.int64)
    np.add.at(grid, (p, w), 1)
    assert number(answered, "cell-count-a#counts", "grid.counts", "counts") == held("grid", grid.astype(np.uint32))
    assert number(answered, "cell-count-a#counts", "grid.counts", "cells_shown") == held("int", shown.size)
    share = grid / grid.sum(axis=1, keepdims=True)                                   # column: the cells of the same x level
    got = number(answered, "cell-count-a#values", "count.share:column", "shares")
    assert np.allclose(np.asarray(got["value"]), share, rtol=0, atol=1e-15) and got["by"] == "server"
    weights = data.obs["weights"].to_numpy(dtype=np.float64)[shown]
    sd = [float(np.std(weights[p == k])) for k in range(3)]                          # ddof 0: the page's SD has no flat rule
    got = number(answered, "cell-count-b#values", "count.stat", "values")
    assert np.allclose(got["value"], sd, rtol=1e-12, atol=0)
    assert not np.allclose(got["value"], [float(np.std(weights[p == k], ddof=1)) for k in range(3)], rtol=1e-9, atol=0)


def test_a_grid_over_1024_values_is_a_summary_whose_sum_is_the_cells_counted(path, shown):
    x = {"source": cs.obs("ties"), "binning": {"method": "equal_width", "bins": 40}}
    y = {"source": cs.obs("signed"), "binning": {"method": "equal_width", "bins": 40}}
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode="hist2d", x=x, y=y)}, SUBSET)
    counts = number(answered, "cell-count-a#counts", "grid.counts", "counts")
    assert isinstance(counts["value"], dict) and set(counts["value"]) == {"shape", "sum", "min", "max", "sha256"}
    assert counts["value"]["shape"] == [40, 40] and bounds.never_listed(counts)       # 40 bins; no @na (neither column lacks a value)
    assert counts["value"]["sum"] == number(answered, "cell-count-a#counts", "grid.counts", "cells_counted")["value"] == shown.size


# ------------------------------------------------------------------------------------------------------------------------ order, regions, density

def test_levels_by_height_reversed_over_the_cells_shown(path, data, shown):
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode="bar", x=cs.source("levels70"), sort="height", reverse=True)}, SUBSET)
    n = np.bincount(codes(data, "levels70", shown), minlength=70)
    expected = [int(i) for i in np.argsort(-n, kind="stable")][::-1]               # tallest first, ties in level order, then turned round
    assert len(set(n.tolist())) > 1
    assert number(answered, "cell-count-a#draw", "order.levels", "order") == held("int[]", expected)
    assert number(answered, "cell-count-a#draw", "order.levels", "levels")["value"] == [f"c:level_{i:02d}" for i in expected]


def test_levels_by_the_height_of_a_measure_not_by_their_counts(path, data, shown):
    """Sorted by height where the height is a statistic: the order of the means, which is not the order of the counts."""
    configs = {"cell-count-a": panel("cell-count-a", mode="bar", x=cs.source("levels70"), sort="height", value={"kind": "measure"},
                                     measure={"source": cs.obs("signed"), "stat": "mean"})}
    answered = answer(path, configs, SUBSET)
    level = codes(data, "levels70", shown)
    signed = data.obs["signed"].to_numpy(dtype=np.float64)[shown]
    mean = np.array([signed[level == k].mean() for k in range(70)])
    expected = [int(i) for i in np.argsort(-mean, kind="stable")]
    assert expected != [int(i) for i in np.argsort(-np.bincount(level, minlength=70), kind="stable")]
    assert number(answered, "cell-count-a#draw", "order.levels", "order") == held("int[]", expected)


def test_three_sets_over_the_cells_shown_one_of_them_a_threshold(path, data, shown):
    sets = [{"source": cs.obs("population"), "member": {"levels": ["c:group_a"]}},
            {"source": cs.obs("with_na"), "member": {"levels": ["c:group_a", "c:group_b"]}},
            {"source": cs.obs("measure"), "member": {"op": ">", "value": 50}}]
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode="venn", sets=sets)}, SUBSET)
    m = data.obs["measure"].to_numpy(dtype=np.float64)[shown]
    member = [codes(data, "population", shown) == 0, np.isin(codes(data, "with_na", shown), [0, 1]),
              np.isfinite(m) & (m > 50)]                                                # the product puts a non-finite value in no set (cell_groups._prepare_compare)
    assert np.count_nonzero(np.isinf(m) & member[0] & member[1]) > 0                # an infinity would be in the third set by a plain comparison
    code = member[0].astype(int) + 2 * member[1].astype(int) + 4 * member[2].astype(int)
    sizes = np.bincount(code, minlength=8)
    assert number(answered, "cell-count-a#draw", "sets.regions", "universe") == held("int", shown.size)
    assert number(answered, "cell-count-a#draw", "sets.regions", "in_no_set") == held("int", int(sizes[0]))
    assert number(answered, "cell-count-a#draw", "sets.regions", "region_sizes") == held("int[]", [int(v) for v in sizes[1:]])
    assert number(answered, "cell-count-a#draw", "sets.regions", "set_size") == held("int[]", [int(s.sum()) for s in member])


def test_a_density_over_the_cells_shown_counts_the_finite_values_and_their_sample_sd(path, data, shown):
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode="density", x={"source": cs.obs("measure")})}, SUBSET)
    m = data.obs["measure"].to_numpy(dtype=np.float64)[shown]
    finite = m[np.isfinite(m)]
    assert finite.size < m.size                                                      # NaN and the infinity are in the subset
    assert number(answered, "cell-count-a#draw", "density.kde", "n") == held("int", int(finite.size))
    sigma = number(answered, "cell-count-a#draw", "density.kde", "sigma")["value"]
    assert np.isclose(sigma, np.std(finite, ddof=1), rtol=1e-12, atol=0)
    density = number(answered, "cell-count-a#draw", "density.kde", "density")
    assert density["type"] == "approx" and "sha256" not in density["value"] and density["value"]["shape"] == [1, 512]     # one line: no split


# ------------------------------------------------------------------------------------------------------------------------ findings (fixed in round 2)

def _grouping(**extra):
    return {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": cs.obs("population")}], **extra}


def _measured_count(**extra):
    return panel("cell-count-c", mode="bar", x={"source": {"type": "cell-group", "key": "cell-grouping-g"}}, value={"kind": "measure"},
                 measure={"source": {"type": "layer", "key": "X", "column": "gene_01"}, "stat": "fraction_of_cells"}, **extra)


def test_finding_a_gene_measure_over_a_grouping_counts_above_the_groupings_threshold(path, data):
    answered = answer(path, {"cell-grouping-g": _grouping(detect_above=1.0), "cell-count-c": _measured_count()})
    x, p = gene(data, "gene_01"), data.obs["population"].cat.codes.to_numpy()
    expected = [float(np.mean(x[p == k] > 1.0)) for k in range(3)]                # what the page sends: above = the grouping's 1.0
    got = number(answered, "cell-count-c#values", "count.stat", "values")
    assert got["by"] == "server" and np.allclose(got["value"], expected, rtol=1e-12, atol=0), got


def test_finding_a_group_turned_off_in_the_grouping_is_no_bar_of_the_count(path, data):
    answered = answer(path, {"cell-grouping-g": _grouping(visible={"mode": "except", "keys": [["c:group_a"]]}), "cell-count-c": _measured_count()})
    x, p = gene(data, "gene_01"), data.obs["population"].cat.codes.to_numpy()
    expected = [float(np.mean(x[p == k] > 0)) for k in (1, 2)]                       # group_a is off: two bars
    got = number(answered, "cell-count-c#values", "count.stat", "values")
    assert got["by"] == "server" and got["value"] == pytest.approx(expected, rel=1e-12), got


def test_finding_a_count_axis_that_is_a_grouping_comes_in_the_groupings_order(path):
    answered = answer(path, {"cell-grouping-g": _grouping(order={"by": "size", "reverse": True}),
                             "cell-count-c": panel("cell-count-c", mode="bar", x={"source": {"type": "cell-group", "key": "cell-grouping-g"}})})
    # sizes 4000, 3000, 2000: by size reversed is the smallest first (grouping-order.js ruleSequence), and the page's axisOrder lists the groups so
    got = number(answered, "cell-count-c#draw", "order.levels", "order")
    assert got["by"] == "server" and got["value"] == [2, 1, 0], got


# ------------------------------------------------------------------------------------------------------------------------ round 2

def test_the_cells_with_no_value_of_a_log_binning_are_the_cells_of_the_na_bar(path, shown):
    """``n_no_value`` is the product's reply's: the cells shown with no bin, the values that are not positive included (finding 12)."""
    from annzarro.agent.plotspec import evaluate as ev  # noqa: F401  (the fixture patched it)
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode="histogram", x={"source": cs.obs("signed"), "binning": {"method": "log", "bins": 5}})})
    body = {"shape": "grid", "mode": "1d", "subset": None, "partitionings": [{"source": cs.obs("signed"), "binning": {"method": "log", "bins": 5, "edges_from": "shown"}}]}
    axis = reply(path, body, shown).axes[0]
    node = "cell-count-a#factor:x"
    assert axis["n_not_positive"] > 0 and axis["n_no_value"] >= axis["n_not_positive"]
    got = number(answered, node, "bin.log", "n_no_value")
    assert got == held("int", axis["n_no_value"]), (got, axis["n_no_value"])
    grid = number(answered, "cell-count-a#counts", "grid.counts", "counts")
    assert got["value"] == grid["value"][-1]                                                 # the @na bar of the same panel


def test_a_count_over_a_grouping_that_orders_by_name_is_refused_not_given_in_the_engines_order(path):
    answered = answer(path, {"cell-grouping-g": _grouping(order={"by": "name"}),
                             "cell-count-c": panel("cell-count-c", mode="bar", x={"source": {"type": "cell-group", "key": "cell-grouping-g"}})})
    got = number(answered, "cell-count-c#draw", "order.levels", "order")
    assert got["value"] is None and got.get("by") != "server" and got["why"] == "refused" and got["reason"] == "needs_page", got


def test_the_bars_of_a_count_over_a_grouping_with_a_group_off_are_the_groups_drawn(path, data):
    answered = answer(path, {"cell-grouping-g": _grouping(visible={"mode": "except", "keys": [["c:group_a"]]}),
                             "cell-count-c": panel("cell-count-c", mode="bar", x={"source": {"type": "cell-group", "key": "cell-grouping-g"}})})
    p = data.obs["population"].cat.codes.to_numpy()
    got = number(answered, "cell-count-c#draw", "bar.height", "values")
    assert got["by"] == "server" and got["value"] == [int(np.sum(p == k)) for k in (1, 2)], got


def test_the_levels_of_a_grouping_with_a_group_off_are_ordered_over_the_groups_drawn(path):
    answered = answer(path, {"cell-grouping-g": _grouping(order={"by": "size"}, visible={"mode": "except", "keys": [["c:group_a"]]}),
                             "cell-count-c": panel("cell-count-c", mode="bar", x={"source": {"type": "cell-group", "key": "cell-grouping-g"}})})
    got = number(answered, "cell-count-c#draw", "order.levels", "levels")
    assert got["by"] == "server" and len(got["value"]) == 2 and not any("group_a" in v for v in got["value"]), got
