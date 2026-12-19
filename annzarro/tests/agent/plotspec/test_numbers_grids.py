"""The numbers of the Cell Count's rules (family ``grids``): binning, the grid, its values, the colour range, the bar heights, the order of levels,
the regions of a set plot and the density's bandwidth.

Each test computes the number a second way and compares it, as the answer holds it (``numbers_helpers.held``), with what the evaluator wrote:
binning against ``annzarro.core.binning`` on a plain array and against the reference ``bin_edges``/``bin_index``; the grid against
``annzarro.core.cell_grid`` run on a request body written by hand here (not by the builder under test); the values, shares, heights, ranges and
regions against the reference functions fed with that grid's counts and moments, and against plain numpy where the arithmetic is simple.
The subset of a document is the fixture's own rows (a stand-in for the subset family's evaluator, which this branch does not hold).
"""
import base64

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.reference import bins as R
from annzarro.agent.plotspec.reference import counts as RC
from annzarro.agent.plotspec.reference import stats as RS
from annzarro.core import binning as B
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
    return st.make_store(tmp_path_factory.mktemp("plotspec_grids") / "store.zarr")


@pytest.fixture
def shown(monkeypatch):
    """The subset evaluator's stand-in: the fixture's rows are the cells shown."""
    def stand_in(ctx, node_id, node, step):
        ctx.rows = st.fixture_subset()
        return {}
    monkeypatch.setitem(ev.EVALUATORS, "subset.rank", stand_in)


def panel(panel_id, **config):
    return {"id": panel_id, "version": 1, **config}


def answer(path, configs, subset=None):
    return run(cs.panel_set("grids", configs, subset), path)


def column(data, name):
    return data.obs[name].to_numpy(dtype=np.float64)


def category_codes(data, name):
    return data.obs[name].cat.codes.to_numpy()


def product_grid(path, body, rows=None):
    """The grid the product computes for a request body written by hand: what the route does, in process."""
    reader = get_reader(str(path))
    plan = cgr.plan(reader, str(path), cgr.parse_request(body))
    result = None
    for _kind, payload in cgr.compute(plan, rows):
        result = payload
    assert result.refused is None, result.refused
    return result


def obs(key, **extra):
    return {"source": {"type": "obs", "key": key}, **extra}


def grid_body(mode, parts, **extra):
    return {"shape": "grid", "mode": mode, "partitionings": parts, "subset": None, **extra}


def binned(key, **recipe):
    return {"source": {"type": "obs", "key": key}, "binning": recipe}


# ------------------------------------------------------------------------------------------------------------------------ binning

REFERENCE_FACTS = {}


def product_edges(values, recipe, max_bins=2000):
    return B.edges(lambda: [np.asarray(values, dtype=np.float64)], B.parse(recipe, numeric=True, max_bins=max_bins, edges_default="shown"))


def expected_bins(values, recipe, seen=None, max_bins=2000):
    """What the answer must hold of a binning: the edges over ``values``, the range, the cells outside it among ``seen`` (the cells shown)."""
    e = product_edges(values, recipe, max_bins)
    ref = R.bin_edges(values, recipe, max_bins)
    assert np.array_equal(ref["edges"], e.edges) and ref["bins_made"] == e.n_bins              # the two definitions agree before they are used
    counters = B.Counts()
    B.assign(np.asarray(values if seen is None else seen, dtype=np.float64), e, counters)
    _levels, ref_counters = R.bin_index(np.asarray(values if seen is None else seen, dtype=np.float64), ref, e.binning.to_dict(), max_bins)
    assert (counters.n_below, counters.n_above, counters.n_not_positive, counters.n_no_value) == (
        ref_counters["n_below"], ref_counters["n_above"], ref_counters["n_not_positive"], ref_counters["n_no_value"])
    for name, theirs in (("bins_made", e.n_bins), ("edges_n", e.edges_n), ("n_zero", e.n_zero), ("n_no_value", e.n_no_value)):
        assert ref[name] == theirs, name
    REFERENCE_FACTS[id(e)] = ref                     # the edges object is frozen: the reference's facts are kept beside it
    # an infinite value is left out above/below the range only where the engine drops cells (a count plot's axis, `outside: exclude`, a derived method, edges that
    # are not degenerate: cell_groups.py `drop`); every caller here is a count plot's axis. Otherwise it has no level and is in @na with the NaN cells.
    if recipe.get("outside") == "exclude" and recipe["method"] in B.DEFAULT_BINS and not e.degenerate:
        shown_values = np.asarray(values if seen is None else seen, dtype=np.float64)
        up, down = int(np.isposinf(shown_values).sum()), int(np.isneginf(shown_values).sum())
        counters.n_no_value -= up + (0 if recipe["method"] == "log" else down)
        counters.n_above += up
        counters.n_below += 0 if recipe["method"] == "log" else down
    return e, counters


def check_bin(answered, element, rule, e, counters, *, extra=None):
    """Every output the registry declares of the rule, against the product's edges, the reference's facts and the counters of ``assign``."""
    from annzarro.agent import facts
    ref = REFERENCE_FACTS[id(e)]
    expected = {"edges": ("float64[]", e.edges), "bins_made": ("int", e.n_bins), "edges_n": ("int", e.edges_n), "n_zero": ("int", e.n_zero),
                "n_no_value": ("int", counters.n_no_value), "n_below": ("int", counters.n_below), "n_above": ("int", counters.n_above),
                "n_not_positive": ("int", counters.n_not_positive), "n_unmatched": ("int", counters.n_unmatched)}
    if e.range_used is not None:
        expected.update(range=("float64[]", list(e.range_used)), lo=("float64", e.range_used[0]), hi=("float64", e.range_used[1]))
        assert list(ref["range"]) == list(e.range_used)
    if e.degenerate and e.degenerate_value is not None:
        expected["value"] = ("float64", e.degenerate_value)
    declared = facts.rules()[rule]["outputs"]
    for name in declared:
        if name in expected:
            assert number(answered, element, rule, name) == held(*expected[name]), name
        else:
            assert name in ("value", "range", "lo", "hi"), f"{rule} declares {name}, which nothing here explains"
    for name, value in (extra or {}).items():
        assert number(answered, element, rule, name) == value


def test_equal_width_edges_are_the_products_with_a_value_on_an_inner_edge_and_one_at_the_maximum(path, data):
    x = column(data, "measure")
    answered = answer(path, {"cell-count-a": cs.histogram_numeric()["document"]["view"]["layout"]["panelConfigs"]["cell-count-a"]})
    e, counters = expected_bins(x, {"method": "equal_width", "bins": 4, "outside": "exclude", "edges_from": "shown"})
    assert list(e.edges) == [0, 25, 50, 75, 100]
    check_bin(answered, "cell-count-a#factor:x", "bin.equal_width", e, counters)


def test_equal_width_with_the_zero_bin_takes_its_edges_from_the_values_that_are_not_zero(path, data):
    x = column(data, "measure")
    answered = answer(path, {"cell-count-b": cs.histogram_numeric()["document"]["view"]["layout"]["panelConfigs"]["cell-count-b"]})
    e, counters = expected_bins(x, {"method": "equal_width", "bins": 4, "zero_bin": True, "outside": "exclude", "edges_from": "shown"})
    assert list(e.edges) == [20, 40, 60, 80, 100]
    check_bin(answered, "cell-count-b#factor:x", "bin.equal_width", e, counters)


def test_equal_width_over_the_weights_of_test_nine_and_over_a_stored_range(path, data):
    configs = cs.histogram_numeric()["document"]["view"]["layout"]["panelConfigs"]
    answered = answer(path, {"cell-count-c": configs["cell-count-c"], "cell-count-d": configs["cell-count-d"]})
    w = column(data, "weights")
    e, counters = expected_bins(w, {"method": "equal_width", "bins": 4, "outside": "exclude", "edges_from": "shown"})
    assert e.edges[-1] == 1234.5
    check_bin(answered, "cell-count-c#factor:x", "bin.equal_width", e, counters)
    x = column(data, "measure")
    e, counters = expected_bins(x, {"method": "equal_width", "bins": 4, "range": [30, 70], "outside": "exclude", "edges_from": "shown"})
    assert counters.n_below > 0 and counters.n_above > 0                                          # finite values outside the stored range, both sides
    check_bin(answered, "cell-count-d#factor:x", "bin.equal_width", e, counters)


def test_equal_count_merges_equal_edges_and_log_leaves_the_values_at_or_below_zero_out(path, data):
    configs = cs.equal_count_and_log()["document"]["view"]["layout"]["panelConfigs"]
    answered = answer(path, configs)
    ties = column(data, "ties")
    e, counters = expected_bins(ties, {"method": "equal_count", "bins": 4, "outside": "exclude", "edges_from": "shown"})
    assert e.n_bins < 4
    check_bin(answered, "cell-count-a#factor:x", "bin.equal_count", e, counters)
    signed = column(data, "signed")
    e, counters = expected_bins(signed, {"method": "log", "bins": 4, "outside": "exclude", "edges_from": "shown"})
    not_positive = int(np.count_nonzero(signed <= 0))
    assert not_positive > 100
    check_bin(answered, "cell-count-b#factor:x", "bin.log", e, counters)
    assert counters.n_not_positive == not_positive


def test_manual_thresholds_are_the_edges_and_a_finite_value_is_never_outside(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="histogram", x={"source": {"type": "obs", "key": "measure"},
                                                                            "binning": {"method": "manual", "thresholds": [40, 10, 10, 70]}})}
    answered = answer(path, configs)
    assert number(answered, "cell-count-a#factor:x", "bin.manual", "edges") == held("float64[]", [10, 40, 70])
    assert number(answered, "cell-count-a#factor:x", "bin.manual", "bins_made") == held("int", 4)


def test_categories_are_the_sorted_distinct_values_and_the_cells_with_none(path, data):
    configs = {"cell-count-a": panel("cell-count-a", mode="bar", x={"source": {"type": "obs", "key": "ties"}, "binning": {"method": "categories"}})}
    answered = answer(path, configs)
    x = column(data, "ties")
    values = np.unique(x[np.isfinite(x)])
    element = "cell-count-a#factor:x"
    assert number(answered, element, "bin.categories", "edges") == held("float64[]", values)
    assert number(answered, element, "bin.categories", "bins_made") == held("int", values.size)
    assert number(answered, element, "bin.categories", "edges_n") == held("int", int(np.isfinite(x).sum()))
    assert number(answered, element, "bin.categories", "n_no_value") == held("int", int(np.count_nonzero(~np.isfinite(x))))
    assert number(answered, element, "bin.categories", "n_unmatched") == held("int", 0)


@pytest.mark.parametrize("edges_from", ["all", "shown"])
def test_edges_come_from_all_cells_or_from_the_cells_shown_as_the_binning_says(path, data, shown, edges_from):
    x = column(data, "weights")
    rows = st.fixture_subset()
    configs = {"cell-count-a": panel("cell-count-a", mode="histogram", x={"source": {"type": "obs", "key": "weights"},
                                                                            "binning": {"method": "equal_width", "bins": 5, "edges_from": edges_from, "outside": "exclude"}})}
    answered = answer(path, configs, SUBSET)
    over = x if edges_from == "all" else x[rows]
    other = x[rows] if edges_from == "all" else x
    assert not np.array_equal(product_edges(over, {"method": "equal_width", "bins": 5}).edges, product_edges(other, {"method": "equal_width", "bins": 5}).edges)
    e, counters = expected_bins(over, {"method": "equal_width", "bins": 5, "edges_from": edges_from, "outside": "exclude"}, seen=x[rows])
    check_bin(answered, "cell-count-a#factor:x", "bin.equal_width", e, counters)


# ------------------------------------------------------------------------------------------------------------------------ the grid

def test_a_histogram_counts_the_cells_of_each_bin_and_the_cells_it_counted(path, data):
    configs = {"cell-count-a": cs.histogram_numeric()["document"]["view"]["layout"]["panelConfigs"]["cell-count-a"]}
    answered = answer(path, configs)
    body = grid_body("1d", [binned("measure", method="equal_width", bins=4, outside="exclude", edges_from="shown")])
    product = product_grid(path, body)
    assert number(answered, "cell-count-a#counts", "grid.counts", "counts") == held("grid", product.counts)
    assert number(answered, "cell-count-a#counts", "grid.counts", "cells_counted") == held("int", product.n_counted)
    assert number(answered, "cell-count-a#counts", "grid.counts", "shape") == held("int[]", [5])
    assert number(answered, "cell-count-a#counts", "grid.counts", "cells_shown") == held("int", st.N_OBS)
    x = column(data, "measure")                                           # the numeric bins again, from the reference's levels
    levels, _ = R.bin_index(x, R.bin_edges(x, {"method": "equal_width", "bins": 4, "outside": "exclude"}), {"method": "equal_width", "bins": 4, "outside": "exclude"})
    assert list(product.counts[:4]) == [int(np.count_nonzero(levels == i)) for i in range(4)]


def test_the_counts_of_a_grid_are_over_the_cells_shown(path, data, shown):
    configs = {"cell-count-a": panel("cell-count-a", mode="bar", x=obs("population"))}
    answered = answer(path, configs, SUBSET)
    rows = st.fixture_subset()
    product = product_grid(path, grid_body("categorical", [obs("population")]), rows)
    assert number(answered, "cell-count-a#counts", "grid.counts", "counts") == held("grid", product.counts)
    assert number(answered, "cell-count-a#counts", "grid.counts", "cells_shown") == held("int", rows.size)
    assert list(product.counts) == list(np.bincount(category_codes(data, "population")[rows], minlength=3))


def test_a_grid_of_two_axes_is_numbered_first_axis_slowest(path, data):
    configs = {"cell-count-a": panel("cell-count-a", mode="heatmap", x=obs("population"), y=obs("with_na"))}
    answered = answer(path, configs)
    product = product_grid(path, grid_body("categorical", [obs("population"), obs("with_na")]))
    got = number(answered, "cell-count-a#counts", "grid.counts", "counts")
    assert got == held("grid", np.asarray(product.counts).reshape(3, -1))
    assert got["shape"][0] == 3 and int(np.sum(got["value"])) == product.n_counted


def test_a_grid_of_64_by_64_bins_is_summarised(path):
    configs = cs.grid_64()["document"]["view"]["layout"]["panelConfigs"]
    answered = answer(path, configs)
    body = grid_body("2d", [binned("ties", method="equal_width", bins=64, outside="exclude", edges_from="shown"),
                            binned("signed", method="equal_width", bins=64, outside="exclude", edges_from="shown")])
    product = product_grid(path, body)
    got = number(answered, "cell-count-a#counts", "grid.counts", "counts")
    assert got == held("grid", np.asarray(product.counts).reshape(64, 64))
    assert set(got["value"]) == {"shape", "sum", "min", "max", "sha256"}


# ------------------------------------------------------------------------------------------------------------------------ the values

def moments_of(product):
    return np.asarray(product.moments, dtype=np.float64).reshape(-1, 5)


def pooled_of(moments):
    n = s = ss = 0.0
    for row in moments:
        n += row[0]
        s += row[1]
        ss += row[2]
    return n, s, ss


@pytest.mark.parametrize("panel_id,stat,above", [("cell-count-b", "mean", None), ("cell-count-c", "sd", None), ("cell-count-d", "fraction_of_cells", 50)])
def test_a_statistic_of_the_measure_is_the_references_over_the_products_moments(path, data, panel_id, stat, above):
    configs = cs.bar_split()["document"]["view"]["layout"]["panelConfigs"]
    answered = answer(path, {panel_id: configs[panel_id]})
    measure = {"id": "m0", "source": {"type": "obs", "key": "measure"}, **({"above": above} if above is not None else {})}
    product = product_grid(path, grid_body("categorical", [obs("population")], measures=[measure]))
    moments = moments_of(product)
    expected = RS.count_measure(moments, pooled_of(moments), stat)
    rule = "count.stat"
    assert number(answered, f"{panel_id}#values", rule, "values") == held("grid", np.asarray(expected).reshape(3))
    x, codes = column(data, "measure"), category_codes(data, "population")
    plain = []
    for level in range(3):
        v = x[(codes == level) & np.isfinite(x)]
        plain.append({"mean": v.mean(), "sd": v.std(), "fraction_of_cells": np.mean(v > above) if above is not None else 0}[stat])
    assert np.allclose(expected, plain, rtol=1e-9)


@pytest.mark.parametrize("stat,rule", [("zscore", "count.zscore"), ("fraction_of_total", "count.fraction_of_total")])
def test_the_z_score_and_the_share_of_the_total_use_the_pool_of_every_cell_the_grid_counts(path, stat, rule):
    configs = {"cell-count-a": panel("cell-count-a", mode="bar", x=obs("population"), value={"kind": "measure"},
                                      measure={"source": {"type": "obs", "key": "measure"}, "stat": stat})}
    answered = answer(path, configs)
    product = product_grid(path, grid_body("categorical", [obs("population")], measures=[{"id": "m0", "source": {"type": "obs", "key": "measure"}}]))
    moments = moments_of(product)
    expected = RS.count_measure(moments, pooled_of(moments), stat)
    assert number(answered, "cell-count-a#values", rule, "values") == held("grid", np.asarray(expected).reshape(3))
    if stat == "fraction_of_total":
        assert np.isclose(sum(expected), 100.0)


@pytest.mark.parametrize("panel_id,base", list(zip("afghij", ("split", "all", "x", "row", "column", "total"))))
def test_a_share_is_each_count_over_the_total_of_its_base(path, panel_id, base):
    configs = cs.bar_split()["document"]["view"]["layout"]["panelConfigs"]
    answered = answer(path, {f"cell-count-{panel_id}": configs[f"cell-count-{panel_id}"]})
    if base in ("row", "column", "total"):
        body, names = grid_body("categorical", [obs("population"), obs("with_na")]), ("x", "y")
    else:
        # the case writes ``levels`` and ``rest`` inside the source, where the page reads none: it sends every level (cases.py: to report)
        body, names = grid_body("categorical", [obs("with_na"), obs("population")]), ("x", "split")
    product = product_grid(path, body)
    counts = np.asarray(product.counts)
    axes = [{"input": n, "levels": len(a["levels"])} for n, a in zip(names, product.axes)]
    assert counts.size == int(np.prod([a["levels"] for a in axes]))
    expected = RS.count_share(counts, axes, base).reshape([a["levels"] for a in axes])
    got = number(answered, f"cell-count-{panel_id}#values", f"count.share:{base}", "shares")
    assert got == held("grid", expected)
    table = counts.reshape(expected.shape).astype(np.float64)
    along = {"split": 0, "x": 1, "row": 0, "column": 1}.get(base)
    plain = table / (table.sum() if along is None else table.sum(axis=along, keepdims=True))
    assert np.allclose(expected, plain, equal_nan=True)


def test_the_most_frequent_level_of_the_factor_in_each_row(path, data):
    configs = {"cell-count-a": panel("cell-count-a", mode="heatmap", x=obs("population"), y=obs("with_na"),
                                      value={"kind": "top_level", "factor": obs("rare")})}
    answered = answer(path, configs)
    product = product_grid(path, grid_body("categorical", [obs("population"), obs("with_na"), obs("rare")]))
    n_levels = product.axes[2]["levels"]
    counts = np.asarray(product.counts).reshape(-1, len(n_levels))
    cells = [(r, f, int(counts[r, f])) for r in range(counts.shape[0]) for f in range(counts.shape[1])]
    ref = RC.count_top_level(cells, counts.shape[0], len(n_levels), n_levels)
    got = {name: number(answered, "cell-count-a#values", "count.top_level", name) for name in ("levels", "level", "share", "held")}
    assert got["levels"] == held("text[]", ref["levels"]) and got["level"] == held("int[]", ref["level"])
    assert got["share"] == held("float64[]", ref["share"]) and got["held"] == held("int[]", ref["held"])
    assert ref["level"][0] == int(np.argmax(counts[0]))


# ------------------------------------------------------------------------------------------------------------------------ the colour range

def test_the_colour_range_is_the_references_over_the_range_of_the_values_drawn(path):
    configs = {
        "cell-count-a": panel("cell-count-a", mode="heatmap", x=obs("population"), y=obs("with_na"), color={"min": 100}),
        "cell-count-b": panel("cell-count-b", mode="heatmap", x=obs("population"), y=obs("with_na"), color={"min": 50, "max": 900, "center": 400}),
        "cell-count-c": panel("cell-count-c", mode="heatmap", x=obs("population"), y=obs("with_na"), value={"kind": "measure"},
                              measure={"source": {"type": "obs", "key": "measure"}, "stat": "zscore"}),
        "cell-count-d": panel("cell-count-d", mode="bar", x=obs("population"), value={"kind": "measure"},
                              measure={"source": {"type": "obs", "key": "measure"}, "stat": "zscore"}),
    }
    answered = answer(path, configs)
    counts = np.asarray(product_grid(path, grid_body("categorical", [obs("population"), obs("with_na")])).counts, dtype=np.float64)
    data_range = [float(counts.min()), float(counts.max())]
    for panel_id, args in (("a", dict(minimum=100, mode="heatmap", data_range=data_range)),
                           ("b", dict(minimum=50, maximum=900, center=400, mode="heatmap", data_range=data_range)),
                           ("c", dict(mode="heatmap", diverging=True)), ("d", dict(mode="bar", diverging=True))):
        expected = RC.count_range(**args)
        for name in ("lo", "hi", "mid"):
            got = number(answered, f"cell-count-{panel_id}#color", "count.range", name)
            want = held("float64", expected[name])
            assert got == want, (panel_id, name, got, want)
    assert number(answered, "cell-count-c#color", "count.range", "mid")["value"] == 0                  # a z-score heatmap is centred on 0
    assert number(answered, "cell-count-d#color", "count.range", "mid")["value"] is None             # a flat bar has no fallback
    assert number(answered, "cell-count-a#color", "count.range", "hi")["value"] == data_range[1]       # a lone Min takes the other end from the data


# ------------------------------------------------------------------------------------------------------------------------ bars, order, sets, density

def test_a_bar_that_fills_its_x_level_is_the_share_of_the_level(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="bar", x=obs("population"), split=obs("with_na"), arrangement="fill")}
    answered = answer(path, configs)
    product = product_grid(path, grid_body("categorical", [obs("population"), obs("with_na")]))
    counts = np.asarray(product.counts)
    axes = [{"input": "x", "levels": 3}, {"input": "split", "levels": 4}]
    expected = RC.bar_height(counts, axes, value=None, arrangement="fill", mode="bar")
    assert number(answered, "cell-count-a#draw", "bar.height", "values") == held("grid", np.asarray(expected).reshape(3, 4))
    assert np.allclose(np.asarray(expected).reshape(3, 4).sum(axis=1), 1.0)


def test_a_three_d_bar_takes_the_height_it_names(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="heatmap", view="3d", x=obs("population"), y=obs("with_na"), height="share:row")}
    answered = answer(path, configs)
    counts = np.asarray(product_grid(path, grid_body("categorical", [obs("population"), obs("with_na")])).counts)
    axes = [{"input": "x", "levels": 3}, {"input": "y", "levels": 4}]
    expected = RC.bar_height(counts, axes, height="share:row", mode="heatmap")
    assert number(answered, "cell-count-a#draw", "bar.height", "values") == held("grid", np.asarray(expected).reshape(3, 4))


def test_levels_by_height_are_the_references_order_and_reversed_on_request(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="bar", x=obs("with_na"), sort="height"),
               "cell-count-b": panel("cell-count-b", mode="bar", x=obs("with_na"), sort="height", reverse=True),
               "cell-count-c": panel("cell-count-c", mode="bar", x=obs("with_na"))}
    answered = answer(path, configs)
    product = product_grid(path, grid_body("categorical", [obs("with_na")]))
    ids = list(product.axes[0]["levels"])
    counts = [float(c) for c in product.counts]
    for panel_id, kw in (("a", dict(sort="height")), ("b", dict(sort="height", reverse=True)), ("c", {})):
        made = RC.level_order("axis", levels=ids, listed=None, level_of_row=list(range(len(ids))), values=counts, **kw)
        assert number(answered, f"cell-count-{panel_id}#draw", "order.levels", "levels") == held("text[]", made["levels"])
        assert number(answered, f"cell-count-{panel_id}#draw", "order.levels", "order") == held("int[]", made["order"])
    assert number(answered, "cell-count-b#draw", "order.levels", "levels")["value"] == number(answered, "cell-count-a#draw", "order.levels", "levels")["value"][::-1]


def test_a_set_order_by_name_needs_the_pages_collator(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="upset", sets=[
        {"source": {"type": "obs", "key": "population"}, "member": {"levels": ["c:group_a"]}},
        {"source": {"type": "obs", "key": "with_na"}, "member": {"levels": ["c:group_b"]}}], setOrder={"by": "name"})}
    answered = answer(path, configs)
    got = number(answered, "cell-count-a#draw", "order.levels", "levels")
    assert got["value"] is None and got["why"] == "refused" and got["reason"] == "needs_page"


@pytest.mark.parametrize("mode", ["upset", "venn"])
def test_the_regions_of_a_set_plot_and_the_cells_in_no_set(path, data, mode):
    sets = [{"source": {"type": "obs", "key": "population"}, "member": {"levels": ["c:group_a", "c:group_b"]}},
            {"source": {"type": "obs", "key": "with_na"}, "member": {"levels": ["c:group_b", "c:group_c"]}}]
    answered = answer(path, {"cell-count-a": panel("cell-count-a", mode=mode, sets=sets)})
    p, w = category_codes(data, "population"), category_codes(data, "with_na")
    in_a, in_b = np.isin(p, [0, 1]), np.isin(w, [1, 2])
    only_a, only_b = int(np.count_nonzero(in_a & ~in_b)), int(np.count_nonzero(~in_a & in_b))
    both, none = int(np.count_nonzero(in_a & in_b)), int(np.count_nonzero(~in_a & ~in_b))
    assert only_a + only_b + both + none == st.N_OBS and min(only_a, only_b, both, none) > 0
    assert number(answered, "cell-count-a#draw", "sets.regions", "in_no_set") == held("int", none)
    # the bits of a region are the sets as the plot lists them: a Venn gives every region by code, an UpSet the bars by cells
    want = [only_a, only_b, both] if mode == "venn" else sorted([only_a, only_b, both], reverse=True)
    assert number(answered, "cell-count-a#draw", "sets.regions", "region_sizes") == held("int[]", want)
    assert number(answered, "cell-count-a#draw", "sets.regions", "universe") == held("int", st.N_OBS)
    assert number(answered, "cell-count-a#draw", "sets.regions", "order") == held("int[]", [0, 1])
    assert number(answered, "cell-count-a#draw", "sets.regions", "set_index") == held("int[]", [0, 1])
    assert number(answered, "cell-count-a#draw", "sets.regions", "set_size") == held("int[]", [only_a + both, only_b + both])
    assert number(answered, "cell-count-a#draw", "sets.regions", "shown") == held("int[]", list(range(3)) if mode == "venn" else [int(i) for i in np.argsort([-v for v in (only_a, only_b, both)], kind="stable")])


def test_a_density_has_the_sample_sd_the_cells_counted_and_the_bandwidth_of_the_page(path, data):
    configs = {"cell-count-a": panel("cell-count-a", mode="density", x=obs("weights"), adjust=2),
               "cell-count-b": panel("cell-count-b", mode="density", x=obs("weights"), split=obs("population"))}
    answered = answer(path, configs)
    w = column(data, "weights")
    ref = RC.density_bandwidth(w, 1, 2.0, 512)
    assert ref["n"] == int(np.isfinite(w).sum()) and np.isclose(ref["sigma"], np.std(w[np.isfinite(w)], ddof=1))
    assert number(answered, "cell-count-a#draw", "density.kde", "n") == held("int", ref["n"])
    assert number(answered, "cell-count-a#draw", "density.kde", "sigma") == held("float64", ref["sigma"])
    assert number(answered, "cell-count-a#draw", "density.kde", "bandwidth") == held("float64", ref["bandwidth"])
    for name in ("scott", "step"):
        assert number(answered, "cell-count-a#draw", "density.kde", name) == held("float64", ref[name])
    for name in ("quantiles", "range"):
        assert number(answered, "cell-count-a#draw", "density.kde", name) == held("float64[]", ref[name])
    assert ref["bandwidth"] >= RC.FLOOR_STEPS * ref["step"] or ref["bandwidth"] > 0
    summary = number(answered, "cell-count-a#draw", "density.kde", "density")
    assert summary["type"] == "approx" and summary["value"]["shape"][-1] == 512 and summary["value"]["min"] >= 0
    split = number(answered, "cell-count-b#draw", "density.kde", "density")
    assert split["value"]["shape"] == [3, 512]


# ------------------------------------------------------------------------------------------------------------------------ what the product refuses

def test_a_limit_the_product_refuses_is_a_refusal_with_its_reason(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="hist2d", x={"source": {"type": "obs", "key": "ties"}, "binning": {"method": "equal_width", "bins": 600}},
                                      y={"source": {"type": "obs", "key": "signed"}, "binning": {"method": "equal_width", "bins": 10}})}
    answered = answer(path, configs)
    got = number(answered, "cell-count-a#counts", "grid.counts", "counts")
    assert got["value"] is None and got["why"] == "refused" and got["reason"] == "too_many_bins"


def test_every_rule_of_the_family_with_a_server_output_has_a_function_but_the_two_that_need_the_page():
    from annzarro.agent import facts
    from annzarro.agent.plotspec.evaluators import grids
    family = ("bin", "grid", "count", "bar", "order", "sets", "density")
    wanted = sorted(rule for rule, meta in facts.rules().items() if rule.split(".")[0] in family and not meta.get("pseudocode")
                    and any(out.get("by", "server") == "server" for out in (meta.get("outputs") or {}).values()))
    assert [r for r in wanted if r not in grids.EVALUATORS] == []


def test_a_table_source_is_the_rows_the_table_passes(path, data, monkeypatch):
    rows = np.flatnonzero(category_codes(data, "population") == 1).astype(np.int64)
    monkeypatch.setitem(ev.EVALUATORS, "table.filter", lambda ctx, node_id, node, step: {"passing": int(rows.size), "rows": rows})
    configs = {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                                "searchBuilderConfig": cs.rows_where("population", "group_b")},
               "cell-count-b": panel("cell-count-b", mode="bar", x={"source": {"type": "table", "key": "cell-table-a"}})}
    answered = answer(path, configs)
    flags = np.zeros(st.N_OBS, dtype=bool)
    flags[rows] = True
    packed = base64.b64encode(np.packbits(flags, bitorder="little").tobytes()).decode("ascii")
    body = grid_body("categorical", [{"source": {"type": "table", "ref": "s0"}}], sets={"s0": {"encoding": "bitset-base64", "length": st.N_OBS, "data": packed}})
    product = product_grid(path, body)
    assert number(answered, "cell-count-b#counts", "grid.counts", "counts") == held("grid", product.counts)
    assert int(np.sum(product.counts)) == st.N_OBS and rows.size in list(product.counts)


def test_a_grouping_made_from_a_table_is_a_source_with_the_tables_rows_inside_its_recipe(path, data, monkeypatch):
    rows = np.flatnonzero(category_codes(data, "population") == 1).astype(np.int64)
    monkeypatch.setitem(ev.EVALUATORS, "table.filter", lambda ctx, node_id, node, step: {"passing": int(rows.size), "rows": rows})
    configs = cs.linked_panels()["document"]["view"]["layout"]["panelConfigs"]
    answered = answer(path, {k: configs[k] for k in ("cell-table-a", "cell-grouping-b", "cell-count-d")})
    got = number(answered, "cell-count-d#counts", "grid.counts", "counts")
    in_table = np.zeros(st.N_OBS, dtype=bool)
    in_table[rows] = True
    crossed = np.zeros((2, 3), dtype=int)
    np.add.at(crossed, (in_table.astype(int), category_codes(data, "population")), 1)
    by_hand = sorted(int(n) for n in crossed.reshape(-1) if n)
    assert sorted(int(n) for n in got["value"] if n) == by_hand == [2000, 3000, 4000]
    assert got["shape"] == [len(got["value"])]


def _cell_gene_ctx(page, monkeypatch):
    from types import SimpleNamespace
    from annzarro.agent.plotspec.evaluators import _grouping_page
    monkeypatch.setattr(_grouping_page, "page_grouping", lambda ctx, panel: page)
    return SimpleNamespace(config=lambda panel: {"id": panel}, spec={"nodes": {"g#groups": {"panel": "cell-grouping-g"}}},
                           raw={"g#groups": {"groups.build": {"groups": ["a", "b", "c", "@small"], "sizes": [5, 50, 20, 3]}}})


def test_the_groups_of_a_cell_gene_plot_are_ordered_by_their_size_with_the_collected_group_last(monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    ctx = _cell_gene_ctx({"order": [], "off": [], "groups": [0, 1, 2, 3]}, monkeypatch)
    node = {"panel": "cell-gene-a", "inputs": ["g#groups"]}
    ordered = grids.EVALUATORS["order.levels"](ctx, "cell-gene-a#order", node, {"sort_groups": True})
    assert ordered == {"order": [1, 2, 0, 3], "levels": ["b", "c", "a", "@small"]}
    assert grids.EVALUATORS["order.levels"](ctx, "cell-gene-a#order", node, {"sort_groups": False}) == {"order": [0, 1, 2, 3], "levels": ["a", "b", "c", "@small"]}
    assert RC.level_order("groups", sizes=[5, 50, 20, 3], collected=[False, False, False, True], sort_groups=True, names=["a", "b", "c", "@small"])["levels"] == ordered["levels"]


def test_the_groups_of_a_cell_gene_plot_follow_the_groupings_display_order_as_a_base(monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    ctx = _cell_gene_ctx({"order": [], "off": [], "groups": [2, 0, 1, 3]}, monkeypatch)
    node = {"panel": "cell-gene-a", "inputs": ["g#groups"]}
    assert grids.EVALUATORS["order.levels"](ctx, "cell-gene-a#order", node, {"sort_groups": False}) == {"order": [2, 0, 1, 3], "levels": ["c", "a", "b", "@small"]}
    by_size = grids.EVALUATORS["order.levels"](ctx, "cell-gene-a#order", node, {"sort_groups": True})
    assert by_size == {"order": [1, 2, 0, 3], "levels": ["b", "c", "a", "@small"]}


def test_a_cell_gene_plot_whose_grouping_has_groups_turned_off_is_refused_not_ordered_as_if_they_were_drawn(monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    ctx = _cell_gene_ctx({"order": [], "off": ['g:["b"]'], "groups": [0, 1, 2, 3]}, monkeypatch)
    with pytest.raises(ev.Refused) as caught:
        grids.EVALUATORS["order.levels"](ctx, "cell-gene-a#order", {"panel": "cell-gene-a", "inputs": ["g#groups"]}, {"sort_groups": False})
    assert caught.value.reason == "needs_page"


# ------------------------------------------------------------------------------------------------------------------------ one mutation for each function

def _fails(test, *args):
    with pytest.raises(AssertionError):
        test(*args)


def test_mutation_binning_that_takes_the_edges_from_the_other_cells_than_the_binning_says_is_caught(path, data, shown, monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_edges_rows", lambda edges_from: None if edges_from == "shown" else "shown")
    _fails(test_edges_come_from_all_cells_or_from_the_cells_shown_as_the_binning_says, path, data, None, "shown")
    _fails(test_edges_come_from_all_cells_or_from_the_cells_shown_as_the_binning_says, path, data, None, "all")


def test_mutation_a_grid_over_every_cell_instead_of_the_cells_shown_is_caught(path, data, shown, monkeypatch):
    from annzarro.agent.plotspec.evaluators import _grids_context as gc
    monkeypatch.setattr(gc, "_rows_of", lambda ctx: None)
    _fails(test_the_counts_of_a_grid_are_over_the_cells_shown, path, data, None)


def test_mutation_the_wrong_measure_statistic_is_caught(path, data, monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_measure_stat", lambda step: "mean")
    _fails(test_a_statistic_of_the_measure_is_the_references_over_the_products_moments, path, data, "cell-count-c", "sd", None)
    _fails(test_the_z_score_and_the_share_of_the_total_use_the_pool_of_every_cell_the_grid_counts, path, "zscore", "count.zscore")


@pytest.mark.parametrize("panel_id,base", [("h", "row"), ("g", "x"), ("a", "split")])
def test_mutation_the_wrong_share_base_is_caught(path, monkeypatch, panel_id, base):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_share_base", lambda step: "total")
    _fails(test_a_share_is_each_count_over_the_total_of_its_base, path, panel_id, base)


def test_mutation_a_plot_that_never_sums_the_factor_away_is_caught(path, monkeypatch):
    from annzarro.agent.plotspec.evaluators import _grids_context as gc
    monkeypatch.setattr(gc, "_value_kind", lambda config: "count")
    _fails(test_the_most_frequent_level_of_the_factor_in_each_row, path, None)


def test_mutation_a_colour_that_is_never_diverging_is_caught(path, monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_diverging", lambda step: False)
    _fails(test_the_colour_range_is_the_references_over_the_range_of_the_values_drawn, path)


def test_mutation_an_arrangement_that_is_never_fill_is_caught(path, monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_arrangement", lambda step: "stack")
    _fails(test_a_bar_that_fills_its_x_level_is_the_share_of_the_level, path)


def test_mutation_an_order_that_is_never_reversed_is_caught(path, monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_reverse", lambda step: False)
    _fails(test_levels_by_height_are_the_references_order_and_reversed_on_request, path)


@pytest.mark.parametrize("mode", ["upset", "venn"])
def test_mutation_a_set_plot_read_in_the_other_mode_is_caught(path, data, monkeypatch, mode):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_sets_mode", lambda config: "venn" if config["mode"] == "upset" else "upset")
    _fails(test_the_regions_of_a_set_plot_and_the_cells_in_no_set, path, data, mode)


def test_mutation_a_density_that_ignores_the_adjust_is_caught(path, data, monkeypatch):
    from annzarro.agent.plotspec.evaluators import grids
    monkeypatch.setattr(grids, "_adjust", lambda step: 1.0)
    _fails(test_a_density_has_the_sample_sd_the_cells_counted_and_the_bandwidth_of_the_page, path, data)


def test_the_count_of_a_count_plot_is_the_grids_counts_and_the_cells_it_counted(path):
    """No builder step names ``count.count`` today (a stored Count always has a statistic or a share), so the function is called as the walk would."""
    import time
    from annzarro.agent.plotspec.build import build
    from annzarro.agent.plotspec.evaluators import grids
    from annzarro.tests.agent.plotspec.numbers_helpers import DATASET
    document = cs.panel_set("grids", {"cell-count-a": panel("cell-count-a", mode="bar", x=obs("population"))})
    spec = build(document, dataset=DATASET)
    ctx = ev.Context(spec, document, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None                                                            # every cell: the subset was not run here
    got = grids.EVALUATORS["count.count"](ctx, "cell-count-a#counts", spec["nodes"]["cell-count-a#counts"], {"rule": "count.count@1"})
    product = product_grid(path, grid_body("categorical", [obs("population")]))
    assert list(got["counts"]) == list(product.counts) and got["cells_counted"] == product.n_counted == st.N_OBS


# ------------------------------------------------------------------------------------------------------------------------ the table the page draws

def test_the_cells_with_no_value_are_no_bar_of_a_histogram_so_a_share_and_a_height_leave_them_out(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="histogram", x={"source": {"type": "obs", "key": "measure"}, "binning": {"method": "equal_width", "bins": 4, "outside": "exclude"}},
                                      value={"kind": "share", "of": "all"})}
    answered = answer(path, configs)
    product = product_grid(path, grid_body("1d", [binned("measure", method="equal_width", bins=4, outside="exclude", edges_from="shown")]))
    assert len(product.counts) == 5 and product.axes[0]["levels"][-1] == "@na"           # the grid has the level of the cells with no value
    bars = np.asarray(product.counts[:4], dtype=np.float64)
    assert number(answered, "cell-count-a#values", "count.share:all", "shares") == held("grid", bars / bars.sum())
    assert number(answered, "cell-count-a#draw", "bar.height", "values") == held("grid", bars / bars.sum())


def test_the_colour_range_of_a_count_is_over_the_bars_drawn(path):
    configs = {"cell-count-a": panel("cell-count-a", mode="hist2d", x={"source": {"type": "obs", "key": "ties"}, "binning": {"method": "equal_width", "bins": 5}},
                                      y={"source": {"type": "obs", "key": "signed"}, "binning": {"method": "equal_width", "bins": 5}}, color={"max": 1e9})}
    answered = answer(path, configs)
    body = grid_body("2d", [binned("ties", method="equal_width", bins=5, outside="exclude", edges_from="shown"),
                            binned("signed", method="equal_width", bins=5, outside="exclude", edges_from="shown")])
    product = product_grid(path, body)
    levels = [len(a["levels"]) for a in product.axes]
    grid = np.asarray(product.counts).reshape(levels)
    bars = grid[:5, :5]                                                    # @na is no level of a binned input
    assert levels == [5, 5] or grid.size > bars.size
    assert number(answered, "cell-count-a#color", "count.range", "lo") == held("float64", float(bars.min()))


def test_the_table_of_a_plot_is_the_references_over_the_grid_and_a_pie_collects_its_thin_slices(path):
    import time
    from annzarro.agent.plotspec.build import build
    from annzarro.agent.plotspec.evaluators import grids
    from annzarro.tests.agent.plotspec.numbers_helpers import DATASET
    document = cs.panel_set("grids", {"cell-count-a": panel("cell-count-a", mode="pie", x=obs("levels70"), sliceMin=2),
                                       "cell-count-b": panel("cell-count-b", mode="bar", x=obs("population"), value={"kind": "measure"},
                                                              measure={"source": {"type": "obs", "key": "measure"}, "stat": "mean"})})
    spec = build(document, dataset=DATASET)
    ctx = ev.Context(spec, document, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None                                                            # every cell: the subset was not run here
    node = spec["nodes"]["cell-count-b#counts"]
    got = grids.EVALUATORS["count.table"](ctx, "cell-count-b#counts", node, {"rule": "count.table@1"})
    product = product_grid(path, grid_body("categorical", [obs("population")], measures=[{"id": "m0", "source": {"type": "obs", "key": "measure"}}]))
    assert list(got["dims"]) == [3] and got["rows"] == 3 and list(got["stride"]) == [1] and list(np.ravel(got["count"])) == list(product.counts)
    assert np.array_equal(got["moments"], np.asarray(product.moments).reshape(3, 5)) and got["total"] == product.n_counted == got["counted"]
    # a pie of 70 levels of 128 cells each: every slice is 1/70 = 1.4% of the pie, so a smallest slice of 2% collects them all but the rule keeps one
    pie = grids.EVALUATORS["pie.slices"](ctx, "cell-count-a#counts", spec["nodes"]["cell-count-a#counts"], {"rule": "pie.slices@1"})
    reply = product_grid(path, grid_body("categorical", [obs("levels70")]))
    expected = RC.pie_slices(list(reply.axes[0]["levels"]), [int(c) for c in reply.counts], 2, None, False)
    assert pie == {"total": expected["total"], "other": expected["other"]} and pie["total"] == st.N_OBS
