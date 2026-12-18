"""Review round 4, family grids: edges within the kept cells, level / bin / group limits (and a site's own), the empty zero bin.

Each test builds a panel set with the builder, exports it (``adapters.full_script``), runs the script on a fixture store and compares what it
prints with the product (core cell_groups / cell_grid) on the same rows. A ``test_finding_*`` test holds the RIGHT behaviour (the product's
number, or a stop where the product refuses); a failure is a finding. The other tests are checks of round-4 fixes that hold.
"""
import json
import subprocess
import sys

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.core import cost_limits
from annzarro.core import subset as product_subset
from annzarro.core.cell_groups import GroupError
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_reference_groups import run_grid, run_groups

S = C.source
O = C.obs
SUB = {"n": 2500, "seed": 11}
FIXTURE = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
N = 6000
LIM = {"name": "limits", "n_obs": N, "n_var": 2}
LSUB = {"n": 3000, "seed": 5}
KEEP = {"threshold": 1, "mode": "keep"}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("rv4_grids_store") / "plot.zarr"))


def lim_rows():
    return product_subset.select_indices(N, product_subset.parse_spec(LSUB), lambda name: [])[0]


@pytest.fixture(scope="module")
def lim_path(tmp_path_factory):
    """Text columns of exactly 12 / 200 / 201 / 2000 / 2001 values, two text factors of 40 x 50 (2,000 combinations) and 40 x 51 (2,040),
    integers of 8 / 9 values, a positive column (no zero) with NaN, and an integer column with one value only outside the subset LSUB."""
    import anndata
    import pandas as pd
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    i = np.arange(N)
    rng = np.random.default_rng(3)
    pos = rng.uniform(0.5, 5.0, N)
    pos[rng.choice(N, 300, replace=False)] = np.nan
    rarev = (i % 5).astype(np.int64)
    outside = np.setdiff1d(i, lim_rows())[0]
    rarev[outside] = 99
    text = {
        "t12": [f"u{v:02d}" for v in i % 12], "t200": [f"t{v:03d}" for v in i % 200], "t201": [f"t{v:03d}" for v in i % 201],
        "g2000": [f"g{v:04d}" for v in i % 2000], "g2001": [f"g{v:04d}" for v in i % 2001],
        "t200na": ["" if v % 37 == 0 else f"t{v % 200:03d}" for v in i],
        "a40": [f"a{v:02d}" for v in i % 40], "b50": [f"b{v:02d}" for v in (i // 40) % 50], "b51": [f"b{v:02d}" for v in (i // 40) % 51],
    }
    obs = pd.DataFrame({**text, "int8": (i % 8).astype(np.int64), "int9": (i % 9).astype(np.int64), "rarev": rarev,
                        "x": rng.normal(0, 1, N), "y": rng.normal(0, 1, N), "pos": pos},
                       index=[f"c{v}" for v in i])
    path = str(tmp_path_factory.mktemp("rv4_lim") / "lim.zarr")
    anndata.AnnData(X=np.zeros((N, 2), dtype="float32"), obs=obs, var=pd.DataFrame(index=["g1", "g2"])).write_zarr(
        path, convert_strings_to_categoricals=False)
    root = zarr_compat.open_group(path, mode="r+")
    for key, values in text.items():
        del root["obs"][key]
        _enc(zarr_compat.write_strings(root["obs"], key, [str(v) for v in values]), "string-array", "0.2.0")
    zarr_compat.consolidate(path)
    return path


@pytest.fixture(scope="module")
def script(tmp_path_factory, store_path):
    """``script(configs, subset, store=None, dataset=None, site=None)`` -> (numbers or None, completed process)."""
    def get(configs, subset=SUB, store=None, dataset=None, site=None):
        spec = build(C.panel_set("rv4", configs, subset), dataset=dataset or FIXTURE)
        folder = tmp_path_factory.mktemp("rv4")
        program, out = folder / "export.py", folder / "numbers.json"
        program.write_text(adapters.full_script(spec, limit=10 ** 8, site=site), encoding="utf-8")
        done = subprocess.run([sys.executable, str(program), "--dataset", str(store or store_path), "--numbers", str(out)],
                              capture_output=True, text=True, timeout=300, cwd=folder)
        got = json.loads(out.read_text(encoding="utf-8")) if done.returncode == 0 else None
        return got, done
    return get


def rows_of(subset):
    return product_subset.select_indices(st.N_OBS, product_subset.parse_spec(subset), lambda name: [])[0]


def grouping(parts, count=False, **more):
    out = {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": parts, "small": KEEP, **more}}
    if count:
        out["cell-count-a"] = {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": "cell-grouping-g"}}}
    return out


def count(mode, **axes):
    return {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": mode, **axes}}


def binned(key, **binning):
    return {"source": O(key), "binning": {**binning, "outside": binning.get("outside", "exclude")}}


def grid_or_refusal(path, mode, parts, rows=None, **limits):
    """The product's grid, or None when it refuses (a 4xx in the plan or a refusal in the result)."""
    try:
        with cost_limits.override(**limits):
            res = run_grid(path, mode, parts, rows)
    except GroupError:
        return None
    return None if res.refused is not None else res


def groups_or_refusal(path, parts, rows=None, small=KEEP, **limits):
    try:
        with cost_limits.override(**limits):
            res = run_groups(path, parts, rows, small)
    except GroupError:
        return None
    return None if res.refused is not None else res


def node(numbers, key):
    return None if numbers is None else numbers.get(key)


WIRE = {"bar": "categorical", "hist2d": "2d", "histogram": "1d", "heatmap": "categorical"}


def axes_of(axes):
    return [axes[k] for k in ("x", "y", "split") if k in axes]


# --- round-3 blocking 3: edges within the kept cells -----------------------------------------------------------------------------------------

B3 = {"method": "equal_count", "bins": 3, "edges_within": "kept"}
KEPT_FORMS = {
    # the round-3 input, and forms near it
    "r3_with_na_exclude_above": [{"source": O("with_na"), "rest": "exclude"}, {"source": O("measure"), "binning": B3}],
    "binned_first_nothing_above": [{"source": O("measure"), "binning": B3}, {"source": O("with_na"), "rest": "exclude"}],
    "rest_other_above": [{"source": O("with_na")}, {"source": O("measure"), "binning": B3}],
    "binned_log_exclude_above": [{"source": O("signed"), "binning": {"method": "log", "bins": 3}, "rest": "exclude"},
                                 {"source": O("weights"), "binning": B3}],
    "rest_exclude_on_the_binned_node_itself": [{"source": O("with_na")}, {"source": O("measure"), "binning": B3, "rest": "exclude"}],
    "same_binning_twice_around_an_exclude": [{"source": O("measure"), "binning": B3}, {"source": O("with_na"), "rest": "exclude"},
                                             {"source": O("measure"), "binning": B3}],
}


@needs_run
@pytest.mark.parametrize("subset", ["sub", "every"])
@pytest.mark.parametrize("which", sorted(KEPT_FORMS))
@pytest.mark.parametrize("edges_from", ["all", "shown"])
def test_edges_within_kept_is_the_products_number_or_a_stop(which, subset, edges_from, script, store_path):
    parts = json.loads(json.dumps(KEPT_FORMS[which]))
    for p in parts:
        if p.get("binning", {}).get("edges_within") == "kept":
            p["binning"]["edges_from"] = edges_from
    sub = SUB if subset == "sub" else None
    product = groups_or_refusal(store_path, parts, None if sub is None else rows_of(sub))
    numbers, done = script(grouping(parts), sub)
    mine = node(numbers, "cell-grouping-g#groups")
    assert done.returncode == 0, done.stderr[-2000:]
    assert mine is None or (product is not None and mine["sizes"] == [g["n"] for g in product.groups]), (mine and mine["sizes"][:6])


@needs_run
def test_the_round3_input_is_a_named_stop(script):
    parts = KEPT_FORMS["r3_with_na_exclude_above"]
    numbers, done = script(grouping(parts), None)
    assert node(numbers, "cell-grouping-g#groups") is None
    assert "EdgesWithinKept" in done.stderr + done.stdout


@needs_run
def test_a_nested_grouping_with_rest_exclude_above_kept_is_a_stop(script, store_path):
    cfg = {"cell-grouping-h": {"id": "cell-grouping-h", "version": 1, "partitionings": [{"source": O("with_na"), "rest": "exclude"}], "small": KEEP},
           **grouping([{"source": {"type": "cell-group", "key": "cell-grouping-h"}, "rest": "exclude"}, {"source": O("measure"), "binning": B3}])}
    numbers, done = script(cfg, None)
    assert node(numbers, "cell-grouping-g#groups") is None


@needs_run
def test_finding_manual_thresholds_with_edges_within_kept_are_counted_as_the_product(script, store_path):
    """The product turns edges_within to population for manual and categories (core/binning.py parse); the edges are the thresholds."""
    parts = [{"source": O("with_na"), "rest": "exclude"},
             {"source": O("measure"), "binning": {"method": "manual", "thresholds": [0.5, 1.5], "edges_within": "kept"}}]
    product = groups_or_refusal(store_path, parts, None)
    assert product is not None
    numbers, done = script(grouping(parts), None)
    mine = node(numbers, "cell-grouping-g#groups")
    assert mine is not None and mine["sizes"] == [g["n"] for g in product.groups], done.stderr[-800:]


@needs_run
def test_finding_a_count_axis_of_manual_thresholds_with_edges_within_kept_is_counted_as_the_product(script, store_path):
    x = binned("measure", method="manual", thresholds=[0.5, 1.5], edges_within="kept")
    product = grid_or_refusal(store_path, "1d", [x], rows_of(SUB))
    assert product is not None
    numbers, done = script(count("histogram", x=x))
    mine = node(numbers, "cell-count-a#counts")
    assert mine is not None and mine["counts"] == np.asarray(product.counts).tolist(), done.stderr[-800:]


@needs_run
def test_a_count_axis_with_edges_within_kept_is_a_stop_as_the_product_refuses(script, store_path):
    x = binned("measure", method="equal_count", bins=3, edges_within="kept")
    assert grid_or_refusal(store_path, "1d", [x], rows_of(SUB)) is None
    numbers, done = script(count("histogram", x=x))
    assert node(numbers, "cell-count-a#counts") is None


# --- round-3 blocking 4 / 5: limits at the edge, on every axis kind ---------------------------------------------------------------------------

AT_LIMIT = {
    "bar_text200": ("bar", {"x": S("t200")}, True),
    "bar_text201": ("bar", {"x": S("t201")}, False),
    "hist2d_split_int8": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                     "split": S("int8", method="categories")}, True),
    "hist2d_split_int9": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                     "split": S("int9", method="categories")}, False),
    "hist2d_split_8_bins": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                       "split": binned("pos", method="equal_width", bins=8)}, True),
    "hist2d_split_7_bins_and_zero": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                                "split": binned("pos", method="equal_width", bins=7, zero_bin=True)}, True),
    "hist2d_split_8_bins_and_zero": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                                "split": binned("pos", method="equal_width", bins=8, zero_bin=True)}, False),
    "bar_x_200_bins": ("bar", {"x": binned("x", method="equal_width", bins=200)}, True),
    "histogram_split_200_manual": ("histogram", {"x": binned("x", method="equal_width", bins=2),
                                                 "split": binned("y", method="manual", thresholds=[float(v) for v in np.linspace(-3, 3, 199)])}, True),
    "histogram_split_201_manual": ("histogram", {"x": binned("x", method="equal_width", bins=2),
                                                 "split": binned("y", method="manual", thresholds=[float(v) for v in np.linspace(-3, 3, 200)])}, False),
    "histogram_split_dup_thresholds": ("histogram", {"x": binned("x", method="equal_width", bins=2),
                                                     "split": binned("y", method="manual", thresholds=[float(v) for v in np.linspace(-3, 3, 199)] + [0.0, 0.0])}, True),
    "histogram_x_float_bins": ("histogram", {"x": binned("x", method="equal_width", bins=12.0)}, True),
}


@needs_run
@pytest.mark.parametrize("which", sorted(AT_LIMIT))
def test_an_axis_at_and_one_over_its_limit_is_as_the_product(which, script, lim_path):
    mode, axes, computes = AT_LIMIT[which]
    product = grid_or_refusal(lim_path, WIRE[mode], axes_of(axes))
    assert (product is not None) == computes
    numbers, done = script(count(mode, **axes), None, store=lim_path, dataset=LIM)
    mine = node(numbers, "cell-count-a#counts")
    if computes:
        assert mine is not None and mine["counts"] == np.asarray(product.counts).ravel().tolist(), done.stderr[-800:]
    else:
        assert mine is None


@needs_run
def test_finding_a_histogram_of_1500_bins_is_counted_as_the_product(script, store_path):
    """A 1-D x takes 2,000 bins (cell_grid.py:335 max_bins = the axis limit); the reference's own BINS_MAX is 1,000."""
    x = binned("measure", method="equal_width", bins=1500)
    product = grid_or_refusal(store_path, "1d", [x], rows_of(SUB))
    assert product is not None
    numbers, done = script(count("histogram", x=x))
    mine = node(numbers, "cell-count-a#counts")
    assert mine is not None and mine["counts"] == np.asarray(product.counts).tolist(), done.stderr[-600:]


GROUP_LIMIT = {
    "one_partitioning_2000": ([{"source": O("g2000")}], True),
    "one_partitioning_2001": ([{"source": O("g2001")}], False),
    "two_partitionings_2000_groups": ([{"source": O("a40")}, {"source": O("b50")}], True),
    "two_partitionings_2040_groups": ([{"source": O("a40")}, {"source": O("b51")}], False),
    "2040_groups_under_rest_exclude": ([{"source": O("a40"), "rest": "exclude"}, {"source": O("b51")}], False),
}


@needs_run
@pytest.mark.parametrize("which", sorted(GROUP_LIMIT))
def test_a_grouping_at_and_over_the_group_limit_is_as_the_product(which, script, lim_path):
    parts, computes = GROUP_LIMIT[which]
    product = groups_or_refusal(lim_path, parts, None)
    assert (product is not None) == computes
    numbers, done = script(grouping(parts), None, store=lim_path, dataset=LIM)
    mine = node(numbers, "cell-grouping-g#groups")
    if computes:
        assert mine is not None and mine["sizes"] == [g["n"] for g in product.groups], done.stderr[-800:]
    else:
        assert mine is None


@needs_run
def test_a_grouping_over_the_group_limit_that_small_collect_brings_under_is_refused_as_the_product(script, lim_path):
    parts = [{"source": O("a40")}, {"source": O("b51")}]
    small = {"threshold": 3, "mode": "collect"}
    assert groups_or_refusal(lim_path, parts, None, small) is None
    cfg = grouping(parts)
    cfg["cell-grouping-g"]["small"] = small
    numbers, done = script(cfg, None, store=lim_path, dataset=LIM)
    assert node(numbers, "cell-grouping-g#groups") is None


@needs_run
def test_finding_a_count_over_a_grouping_whose_collected_groups_fit_the_axis_is_counted_as_the_product(script, lim_path):
    """t201 alone, small collect: the product's axis counts the groups that are not reserved (@small is not)."""
    parts = [{"source": O("t201")}]
    small = {"threshold": 30, "mode": "collect"}           # t201 over 6,000 cells: 171 values of 30 cells, 30 of 29 (collected)
    recipe = {"source": {"type": "cell-group", "key": "cell-grouping-g", "recipe": {"partitionings": parts, "small": small}}}
    product = grid_or_refusal(lim_path, "categorical", [recipe])
    assert product is not None
    cfg = grouping(parts, count=True)
    cfg["cell-grouping-g"]["small"] = small
    numbers, done = script(cfg, None, store=lim_path, dataset=LIM)
    mine = node(numbers, "cell-count-a#counts")
    assert mine is not None and mine["counts"] == np.asarray(product.counts).tolist(), done.stderr[-800:]


# --- round-3 minor 9: a site's own limits ----------------------------------------------------------------------------------------------------

SITE = {
    "categorical_10_text12": ({"grid_categorical_levels": 10}, "bar", {"x": S("t12")}),
    "2d_split_4_int8": ({"grid_2d_split": 4}, "hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                                        "split": S("int8", method="categories")}),
    "1d_bins_50_x60": ({"grid_1d_bins": 50}, "histogram", {"x": binned("x", method="equal_width", bins=60)}),
    "2d_bins_16_x20": ({"grid_2d_bins": 16}, "hist2d", {"x": binned("x", method="equal_width", bins=20), "y": binned("y", method="equal_width", bins=2)}),
    "1d_split_10_text12": ({"grid_1d_split": 10}, "histogram", {"x": binned("x", method="equal_width", bins=2), "split": S("t12")}),
}


@needs_run
@pytest.mark.parametrize("which", sorted(SITE))
def test_a_site_that_lowers_a_grid_limit_is_refused_as_the_product(which, script, lim_path):
    limits, mode, axes = SITE[which]
    assert grid_or_refusal(lim_path, WIRE[mode], axes_of(axes), **limits) is None
    assert grid_or_refusal(lim_path, WIRE[mode], axes_of(axes)) is not None
    numbers, done = script(count(mode, **axes), None, store=lim_path, dataset=LIM, site={"limits": limits})
    assert node(numbers, "cell-count-a#counts") is None


@needs_run
def test_a_site_that_lowers_the_group_limit_is_refused_as_the_product(script, store_path):
    parts = [{"source": O("with_na")}]                      # 3 levels + @na = 4 groups
    assert groups_or_refusal(store_path, parts, None, groups=3) is None
    numbers, done = script(grouping(parts), None, site={"limits": {"groups": 3}})
    assert node(numbers, "cell-grouping-g#groups") is None
    numbers, done = script(grouping(parts), None, site={"limits": {"groups": 4}})
    assert node(numbers, "cell-grouping-g#groups") is not None


# --- round-3 major 6: the zero bin -----------------------------------------------------------------------------------------------------------

ZERO = {
    "equal_count_pos": ("histogram", {"x": binned("pos", method="equal_count", bins=3, zero_bin=True)}),
    "log_pos_nan": ("histogram", {"x": binned("pos", method="log", bins=3, zero_bin=True)}),
    "manual_pos": ("histogram", {"x": binned("pos", method="manual", thresholds=[1.0, 2.0], zero_bin=True)}),
    "hist2d_x_empty_zero": ("hist2d", {"x": binned("pos", method="equal_width", bins=3, zero_bin=True), "y": binned("y", method="equal_width", bins=2)}),
    "hist2d_y_empty_zero": ("hist2d", {"x": binned("y", method="equal_width", bins=2), "y": binned("pos", method="equal_width", bins=3, zero_bin=True)}),
    "clamp_pos": ("histogram", {"x": binned("pos", method="equal_width", bins=3, zero_bin=True, outside="clamp")}),
}


@needs_run
@pytest.mark.parametrize("which", sorted(ZERO))
def test_an_empty_zero_bin_is_no_level_and_the_counts_are_the_products(which, script, lim_path):
    mode, axes = ZERO[which]
    product = grid_or_refusal(lim_path, WIRE[mode], axes_of(axes), lim_rows())
    numbers, done = script(count(mode, **axes), LSUB, store=lim_path, dataset=LIM)
    mine = node(numbers, "cell-count-a#counts")
    assert mine is not None, done.stderr[-800:]
    assert (mine["counts"], mine["cells_counted"]) == (np.asarray(product.counts).ravel().tolist(), product.n_counted)
    assert mine["shape"] == [len(ax["levels"]) for ax in product.axes]


@needs_run
def test_a_number_by_value_with_edges_from_all_lists_a_value_only_outside_the_subset_as_the_product(script, lim_path):
    x = {"source": O("rarev"), "binning": {"method": "categories", "edges_from": "all"}}
    product = grid_or_refusal(lim_path, "categorical", [x], lim_rows())
    numbers, done = script(count("bar", x=x), LSUB, store=lim_path, dataset=LIM)
    mine = node(numbers, "cell-count-a#counts")
    assert mine is not None, done.stderr[-800:]
    assert mine["counts"] == np.asarray(product.counts).tolist()


# --- the reserved groups of a grouping on a Count axis: the product's axis ids are g:<key json>, so @na / @small groups count -------------

def _count_over(parts, small=KEEP):
    cfg = grouping(parts, count=True)
    cfg["cell-grouping-g"]["small"] = small
    recipe = {"source": {"type": "cell-group", "key": "cell-grouping-g", "recipe": {"partitionings": parts, "small": small}}}
    return cfg, recipe


@needs_run
def test_finding_a_count_over_a_grouping_of_200_groups_and_a_na_group_is_refused_as_the_product(script, lim_path):
    cfg, recipe = _count_over([{"source": O("t200na")}])
    assert grid_or_refusal(lim_path, "categorical", [recipe]) is None
    numbers, done = script(cfg, None, store=lim_path, dataset=LIM)
    assert node(numbers, "cell-count-a#counts") is None, node(numbers, "cell-count-a#counts")["shape"]


SITE_RESERVED = {
    "na_group": ([{"source": O("with_na")}], KEEP),                                        # group_a, group_b, group_c, @na
    "small_group": ([{"source": O("rare")}], {"threshold": 10, "mode": "collect"}),        # 3 groups + @small
    "na_first_of_two": ([{"source": O("with_na")}, {"source": O("rare")}], KEEP),         # "@na | ..." groups
}


@needs_run
@pytest.mark.parametrize("which", sorted(SITE_RESERVED))
def test_finding_a_count_over_a_grouping_counts_its_reserved_groups_for_the_limit_as_the_product(which, script, store_path):
    parts, small = SITE_RESERVED[which]
    cfg, recipe = _count_over(parts, small)
    res = groups_or_refusal(store_path, parts, None, small)
    n = len(res.groups)
    assert grid_or_refusal(store_path, "categorical", [recipe], grid_categorical_levels=n - 1) is None
    numbers, done = script(cfg, None, site={"limits": {"grid_categorical_levels": n - 1}})
    assert node(numbers, "cell-count-a#counts") is None, node(numbers, "cell-count-a#counts")["shape"]
