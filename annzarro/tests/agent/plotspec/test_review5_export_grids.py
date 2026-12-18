"""Review round 5, family grids: a grouping's levels on a Count axis at the limit (B2), the bins a consumer takes (minor 5), distinct
manual thresholds (minor 6).

Each test builds a panel set with the builder, exports it (``adapters.full_script``), runs the script on a store written here and compares
what it prints with the product (core cell_grid / cell_groups) on the same rows. A ``test_finding_*`` test holds the RIGHT behaviour (the
product's number, or a stop where the product refuses); a failure is a finding. The other tests are checks that hold.
"""
import json
import subprocess
import sys

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.export import ExportRefused
from annzarro.core import cell_grid as cgr
from annzarro.core import cost_limits
from annzarro.core.cell_groups import GroupError
from annzarro.core import get_reader
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_reference_groups import run_groups

S = C.source
O = C.obs
N = 6030
DS = {"name": "rv5", "n_obs": N, "n_var": 2}
KEEP = {"threshold": 1, "mode": "keep"}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    """Category columns of 199 / 200 values + missing and with_na (3 values + missing); text columns of 200, 201, 200 + the empty text; 200 (b200s) or 199 (b199s) values of 30 cells or more and 6 values of
    5 cells (small under a threshold of 10); int8 / int9; numbers x, y."""
    import anndata
    import pandas as pd
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    i = np.arange(N)
    rng = np.random.default_rng(5)
    small = [f"s{(v - 6000) // 5}" for v in range(6000, N)]
    text = {
        "t200": [f"t{v % 200:03d}" for v in i], "t201": [f"t{v % 201:03d}" for v in i],
        "e200": ["" if v % 37 == 0 else f"t{v % 200:03d}" for v in i],             # 200 values and the empty text, not a category
        "b200s": [f"b{v % 200:03d}" for v in i[:6000]] + small,
        "b199s": [f"b{v % 199:03d}" for v in i[:6000]] + small,
        "t12": [f"u{v % 12:02d}" for v in i], "t2001": [f"v{v % 2001:04d}" for v in i],
    }
    cats = {   # missing values as a category column's missing code (None), 199 / 200 / 3 categories
        "t199na": pd.Categorical([None if v % 41 == 0 else f"t{v % 199:03d}" for v in i], categories=[f"t{k:03d}" for k in range(199)]),
        "t200na": pd.Categorical([None if v % 37 == 0 else f"t{v % 200:03d}" for v in i], categories=[f"t{k:03d}" for k in range(200)]),
        "with_na": pd.Categorical([None if v % 11 == 0 else f"w{v % 3}" for v in i], categories=["w0", "w1", "w2"]),
    }
    obs = pd.DataFrame({**text, **cats, "int9": (i % 9).astype(np.int64), "int8": (i % 8).astype(np.int64),
                        "x": rng.normal(0, 1, N), "y": rng.normal(0, 1, N)}, index=[f"c{v}" for v in i])
    p = str(tmp_path_factory.mktemp("rv5_grids") / "rv5.zarr")
    anndata.AnnData(X=np.zeros((N, 2), dtype="float32"), obs=obs, var=pd.DataFrame(index=["g1", "g2"])).write_zarr(
        p, convert_strings_to_categoricals=False)
    root = zarr_compat.open_group(p, mode="r+")
    for key, values in text.items():
        del root["obs"][key]
        _enc(zarr_compat.write_strings(root["obs"], key, [str(v) for v in values]), "string-array", "0.2.0")
    zarr_compat.consolidate(p)
    return p


@pytest.fixture(scope="module")
def script(tmp_path_factory, path):
    def get(configs, site=None):
        spec = build(C.panel_set("rv5", configs, None), dataset=DS)
        folder = tmp_path_factory.mktemp("rv5")
        program, out = folder / "export.py", folder / "numbers.json"
        program.write_text(adapters.full_script(spec, limit=10 ** 8, site=site), encoding="utf-8")
        done = subprocess.run([sys.executable, str(program), "--dataset", path, "--numbers", str(out)],
                              capture_output=True, text=True, timeout=300, cwd=folder)
        assert done.returncode == 0, done.stderr[-2000:]
        return json.loads(out.read_text(encoding="utf-8")), done
    return get


def grid(path, mode, parts, groups_off=None, **limits):
    """The product's grid result, or None when it refuses (a 4xx in the plan or a refusal in the result)."""
    body = {"shape": "grid", "mode": mode, "partitionings": parts}
    if groups_off:
        body["groups_off"] = groups_off
    try:
        with cost_limits.override(**limits):
            plan = cgr.plan(get_reader(path), path, cgr.parse_request(body))
            res = list(cgr.compute(plan, None))[-1][1]
    except GroupError:
        return None
    return None if res.refused is not None else res


def counts_of(numbers):
    return None if numbers is None else numbers.get("cell-count-a#counts")


def gcfg(parts, small=KEEP, key="cell-grouping-g", **more):
    return {key: {"id": key, "version": 1, "partitionings": parts, "small": small, **more}}


def gsrc(parts, small=KEEP, key="cell-grouping-g"):
    return {"source": {"type": "cell-group", "key": key, "recipe": {"partitionings": parts, "small": small}}}


GREF = {"source": {"type": "cell-group", "key": "cell-grouping-g"}}


def count(mode, **axes):
    return {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": mode, **axes}}


def binned(key, **binning):
    return {"source": O(key), "binning": {**binning, "outside": binning.get("outside", "exclude")}}


WIRE = {"bar": "categorical", "heatmap": "categorical", "histogram": "1d", "hist2d": "2d"}


def same(mine, product, done):
    assert mine is not None, done.stderr[-800:] + done.stdout[-800:]
    assert mine["counts"] == np.asarray(product.counts).ravel().tolist()
    assert mine["shape"] == [len(a["levels"]) for a in product.axes]


# --- B2: a grouping on a Count axis, at and one over the limit ------------------------------------------------------------------------------

BAR_EDGE = {
    # name: (partitionings, small, product computes)
    "199_and_na_is_200": ([{"source": O("t199na")}], KEEP, True),
    "200_and_na_is_201": ([{"source": O("t200na")}], KEEP, False),
    "200_and_na_rest_exclude_is_200": ([{"source": O("t200na"), "rest": "exclude"}], KEEP, True),
    "200": ([{"source": O("t200")}], KEEP, True),
    "201": ([{"source": O("t201")}], KEEP, False),
    "199_and_small_collect_is_200": ([{"source": O("b199s")}], {"threshold": 10, "mode": "collect"}, True),
    "200_and_small_collect_is_201": ([{"source": O("b200s")}], {"threshold": 10, "mode": "collect"}, False),
    "200_and_small_hidden": ([{"source": O("b200s")}], {"threshold": 10, "mode": "hide"}, None),
    "201_rest_exclude_is_201": ([{"source": O("t201"), "rest": "exclude"}], KEEP, False),
}


@needs_run
@pytest.mark.parametrize("which", sorted(BAR_EDGE))
def test_a_bar_over_a_grouping_at_and_one_over_the_axis_limit_is_as_the_product(which, script, path):
    parts, small, computes = BAR_EDGE[which]
    product = grid(path, "categorical", [gsrc(parts, small)])
    if computes is not None:
        assert (product is not None) == computes
    numbers, done = script({**gcfg(parts, small), **count("bar", x=GREF)})
    mine = counts_of(numbers)
    if product is None:
        assert mine is None, mine["shape"]
    else:
        same(mine, product, done)


@needs_run
@pytest.mark.parametrize("n_off", [1, 2])
def test_a_bar_over_201_groups_with_groups_turned_off_is_as_the_product_with_groups_off(n_off, script, path):
    """The page sends the off groups (count-plot-model.js:545-552) when the axis's groups in all are over its limit: they do not count."""
    parts = [{"source": O("t201")}]
    keys = [["c:t%03d" % k] for k in range(n_off)]
    product = grid(path, "categorical", [gsrc(parts)], groups_off=[['g:' + json.dumps(k, separators=(",", ":")) for k in keys]])
    assert product is not None
    numbers, done = script({**gcfg(parts, visible={"mode": "except", "keys": keys}), **count("bar", x=GREF)})
    mine = counts_of(numbers)
    assert mine is not None, done.stderr[-800:] + done.stdout[-800:]
    # the product's axis keeps the off groups as levels (they are drawn hidden); the script's axis drops them: compare the groups both show
    ids = product.axes[0]["levels"]
    shown = [c for lv, c in zip(ids, np.asarray(product.counts).tolist()) if lv not in {'g:' + json.dumps(k, separators=(",", ":")) for k in keys}]
    assert sorted(mine["counts"]) == sorted(shown)


SITE = {
    # name: (limits, mode, axes builder, product computes)
    "categorical_at_4_groups": ({"grid_categorical_levels": 4}, "bar", lambda: {"x": GREF}, True),
    "categorical_3_under_4_groups": ({"grid_categorical_levels": 3}, "bar", lambda: {"x": GREF}, False),
    "1d_split_4_at_4_groups": ({"grid_1d_split": 4}, "histogram", lambda: {"x": binned("x", method="equal_width", bins=3), "split": GREF}, True),
    "1d_split_3_under_4_groups": ({"grid_1d_split": 3}, "histogram", lambda: {"x": binned("x", method="equal_width", bins=3), "split": GREF}, False),
    "2d_split_4_at_4_groups": ({"grid_2d_split": 4}, "hist2d", lambda: {"x": binned("x", method="equal_width", bins=2),
                                                                       "y": binned("y", method="equal_width", bins=2), "split": GREF}, True),
    "2d_split_3_under_4_groups": ({"grid_2d_split": 3}, "hist2d", lambda: {"x": binned("x", method="equal_width", bins=2),
                                                                          "y": binned("y", method="equal_width", bins=2), "split": GREF}, False),
    # 2-D categorical, one column axis (3 values + @na: 3 count) and one grouping axis (4 groups: all count), both orders
    "heatmap_column_x_grouping_y_limit_3": ({"grid_categorical_levels": 3}, "heatmap", lambda: {"x": S("with_na"), "y": GREF}, False),
    "heatmap_grouping_x_column_y_limit_3": ({"grid_categorical_levels": 3}, "heatmap", lambda: {"x": GREF, "y": S("with_na")}, False),
    "heatmap_column_x_grouping_y_limit_4": ({"grid_categorical_levels": 4}, "heatmap", lambda: {"x": S("with_na"), "y": GREF}, True),
    "heatmap_grouping_x_column_y_limit_4": ({"grid_categorical_levels": 4}, "heatmap", lambda: {"x": GREF, "y": S("with_na")}, True),
}


def _product_axes(axes):
    parts = [{"source": O("with_na")}]
    return [gsrc(parts) if a is GREF else a for a in (axes[k] for k in ("x", "y", "split") if k in axes)]


@needs_run
@pytest.mark.parametrize("which", sorted(SITE))
def test_a_grouping_axis_under_a_lowered_site_limit_is_as_the_product(which, script, path):
    limits, mode, make, computes = SITE[which]
    axes = make()
    product = grid(path, WIRE[mode], _product_axes(axes), **limits)
    assert (product is not None) == computes
    numbers, done = script({**gcfg([{"source": O("with_na")}]), **count(mode, **axes)}, site={"limits": limits})
    mine = counts_of(numbers)
    if computes:
        same(mine, product, done)
    else:
        assert mine is None, mine["shape"]


@needs_run
@pytest.mark.parametrize("n,computes", [(8, True), (9, False)])
def test_a_hist2d_split_over_a_grouping_of_8_and_9_groups_is_as_the_product(n, computes, script, path):
    parts = [{"source": O("int%d" % n), "binning": {"method": "categories"}}]
    axes = {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2), "split": GREF}
    product = grid(path, "2d", [axes["x"], axes["y"], gsrc(parts)])
    assert (product is not None) == computes
    numbers, done = script({**gcfg(parts), **count("hist2d", **axes)})
    mine = counts_of(numbers)
    if computes:
        same(mine, product, done)
    else:
        assert mine is None, mine["shape"]


@needs_run
def test_a_bar_over_a_grouping_of_a_grouping_is_as_the_product(script, path):
    """Two hops: g partitions by the grouping h (3 groups + @na); the bar is over g."""
    inner = [{"source": O("with_na")}]
    outer = [{"source": {"type": "cell-group", "key": "cell-grouping-h"}}]
    product_outer = [{"source": {"type": "cell-group", "key": "cell-grouping-h", "recipe": {"partitionings": inner, "small": KEEP}}}]
    for limits, computes in (({"grid_categorical_levels": 4}, True), ({"grid_categorical_levels": 3}, False)):
        product = grid(path, "categorical", [gsrc(product_outer)], **limits)
        assert (product is not None) == computes
        numbers, done = script({**gcfg(inner, key="cell-grouping-h"), **gcfg(outer), **count("bar", x=GREF)}, site={"limits": limits})
        mine = counts_of(numbers)
        if computes:
            same(mine, product, done)
        else:
            assert mine is None, mine["shape"]


@needs_run
def test_finding_a_bar_over_200_text_values_and_the_empty_text_is_refused_as_the_product(script, path):
    """The product reads the empty text of a text column as a value, level ``c:`` (cell_groups.canonical_label: a string as it is), so 200
    values and "" are 201 levels over the bar's 200; the script reads "" as missing (groups.py ``_missing``), ``@na``, which does not count."""
    x = S("e200")
    product = grid(path, "categorical", [x])
    assert product is None
    numbers, done = script(count("bar", x=x))
    assert counts_of(numbers) is None, counts_of(numbers)["shape"]


@needs_run
def test_finding_a_bar_over_text_with_the_empty_text_lists_it_as_the_product(script, path):
    """Under a raised limit both count; the product's level for "" is ``c:``, first in code-point order; the script's is ``@na``, last."""
    x = S("e200")
    limits = {"grid_categorical_levels": 300}
    product = grid(path, "categorical", [x], **limits)
    numbers, done = script(count("bar", x=x), site={"limits": limits})
    same(counts_of(numbers), product, done)


# --- minor 5: the bins a Count consumer takes -------------------------------------------------------------------------------------------------

BINS = {
    # name: (mode, axes, site limits, product computes)
    "hist2d_x_512": ("hist2d", {"x": binned("x", method="equal_width", bins=512), "y": binned("y", method="equal_width", bins=2)}, {}, True),
    "hist2d_x_600": ("hist2d", {"x": binned("x", method="equal_width", bins=600), "y": binned("y", method="equal_width", bins=2)}, {}, False),
    "hist2d_y_513": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=513)}, {}, False),
    "bar_x_300": ("bar", {"x": binned("x", method="equal_width", bins=300)}, {}, False),
    "bar_x_200_manual": ("bar", {"x": binned("x", method="manual", thresholds=[float(v) for v in np.linspace(-3, 3, 199)])}, {}, True),
    "bar_x_201_manual": ("bar", {"x": binned("x", method="manual", thresholds=[float(v) for v in np.linspace(-3, 3, 200)])}, {}, False),
    "histogram_x_2000": ("histogram", {"x": binned("x", method="equal_width", bins=2000)}, {}, True),
    "histogram_x_2001": ("histogram", {"x": binned("x", method="equal_width", bins=2001)}, {}, False),
    "histogram_x_1999_manual": ("histogram", {"x": binned("x", method="manual", thresholds=[float(v) for v in np.linspace(-3, 3, 1999)])}, {}, True),
    "histogram_split_201": ("histogram", {"x": binned("x", method="equal_width", bins=2), "split": binned("y", method="equal_width", bins=201)}, {}, False),
    "site_2d_raised_700": ("hist2d", {"x": binned("x", method="equal_width", bins=700), "y": binned("y", method="equal_width", bins=2)},
                           {"grid_2d_bins": 1000}, True),
    "site_1d_lowered_100_150": ("histogram", {"x": binned("x", method="equal_width", bins=150)}, {"grid_1d_bins": 100}, False),
    "heatmap_split_1500": ("heatmap", {"x": S("t12"), "y": binned("y", method="equal_width", bins=2),
                                       "split": binned("x", method="equal_width", bins=1500)}, {}, None),
    "heatmap_split_2500": ("heatmap", {"x": S("t12"), "y": binned("y", method="equal_width", bins=2),
                                       "split": binned("x", method="equal_width", bins=2500)}, {}, None),
}


@needs_run
@pytest.mark.parametrize("which", sorted(BINS))
def test_the_bins_a_count_axis_takes_are_the_products(which, script, path):
    mode, axes, limits, computes = BINS[which]
    product = grid(path, WIRE[mode], [axes[k] for k in ("x", "y", "split") if k in axes], **limits)
    if computes is not None:
        assert (product is not None) == computes
    cfg = count(mode, **{k: v for k, v in axes.items() if not (mode == "heatmap" and k == "split")})
    if mode == "heatmap" and "split" in axes:        # a heatmap has no split input: its third axis is the top-level factor of its value
        cfg["cell-count-a"]["value"] = {"kind": "top_level", "factor": axes["split"]}
    numbers, done = script(cfg, site={"limits": limits} if limits else None)
    mine = counts_of(numbers)
    if product is None:
        assert mine is None, mine["shape"]
    else:
        same(mine, product, done)


# Every Count axis is also held to the grouping's levels limit, limits.groups (cell_groups.py:839-844 prepare, :1190-1193): a raised grid limit
# above it, a lowered groups limit under the grid's, or an axis the grid does not limit (a heatmap's top_level factor) is refused at 2,000.
GROUPS_LIMIT = {
    "site_1d_bins_raised_3000_x_2500": ("histogram", {"x": binned("x", method="equal_width", bins=2500)}, {"grid_1d_bins": 3000}),
    "site_groups_lowered_1000_x_1500": ("histogram", {"x": binned("x", method="equal_width", bins=1500)}, {"groups": 1000}),
    "site_groups_lowered_100_bar_text200": ("bar", {"x": S("t200")}, {"groups": 100}),
    "site_groups_lowered_100_bar_150_bins": ("bar", {"x": binned("x", method="equal_width", bins=150)}, {"groups": 100}),
}


@needs_run
@pytest.mark.parametrize("which", sorted(GROUPS_LIMIT))
def test_finding_a_count_axis_over_the_groups_limit_is_refused_as_the_product(which, script, path):
    mode, axes, limits = GROUPS_LIMIT[which]
    parts = [axes[k] for k in ("x", "y", "split") if k in axes]
    assert grid(path, WIRE[mode], parts, **limits) is None
    numbers, done = script(count(mode, **axes), site={"limits": limits})
    assert counts_of(numbers) is None, counts_of(numbers)["shape"]


@needs_run
def test_finding_a_heatmaps_top_level_factor_of_2001_values_is_refused_as_the_product(script, path):
    """The grid does not limit a categorical third axis (_axis_limit None), the groups limit (2,000) does; the script's third axis has no limit."""
    axes = {"x": S("t12"), "y": binned("y", method="equal_width", bins=2)}
    factor = {"source": O("t2001")}
    assert grid(path, "categorical", [axes["x"], axes["y"], factor]) is None
    cfg = count("heatmap", **axes)
    cfg["cell-count-a"]["value"] = {"kind": "top_level", "factor": factor}
    numbers, done = script(cfg)
    assert counts_of(numbers) is None, counts_of(numbers)["shape"]


@needs_run
def test_a_heatmaps_top_level_factor_of_12_values_is_counted_as_the_product(script, path):
    axes = {"x": S("t12"), "y": binned("y", method="equal_width", bins=2)}
    factor = {"source": O("int8"), "binning": {"method": "categories"}}
    product = grid(path, "categorical", [axes["x"], axes["y"], factor])
    cfg = count("heatmap", **axes)
    cfg["cell-count-a"]["value"] = {"kind": "top_level", "factor": factor}
    numbers, done = script(cfg)
    same(counts_of(numbers), product, done)


@needs_run
def test_finding_a_stored_split_on_a_heatmap_is_not_an_axis_as_on_the_page(script, path):
    """The page's heatmap has no split input (count-plot-model.js:99 MODES.heatmap; :525 only inputs the mode has are sent): a stored split
    is not counted. The script must count x by y, or stop."""
    axes = {"x": S("t12"), "y": binned("y", method="equal_width", bins=2), "split": binned("x", method="equal_width", bins=3)}
    numbers, done = script(count("heatmap", **axes))
    mine = counts_of(numbers)
    assert mine is None or len(mine["shape"]) == 2, mine["shape"]


STRAY = {
    # name: (mode, stored axes, value, the inputs the page sends: count-plot-model.js:525 MODES[mode] and splitUsed :390-393)
    "bar_with_a_stored_y": ("bar", {"x": S("t12"), "y": S("int8", method="categories")}, None, ("x",)),
    "pie_with_a_stored_split": ("pie", {"x": S("t12"), "split": S("int8", method="categories")}, None, ("x",)),
    "hist2d_split_while_the_value_is_a_top_level": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                                    "split": S("int8", method="categories")},
                                                    {"kind": "top_level", "factor": S("t12")}, ("x", "y", "factor")),
}


@needs_run
@pytest.mark.parametrize("which", sorted(STRAY))
def test_finding_a_stored_input_the_mode_does_not_read_is_not_an_axis_as_on_the_page(which, script, path):
    mode, axes, value, sent = STRAY[which]
    by = {**axes, **({"factor": value["factor"]} if value else {})}
    product = grid(path, WIRE.get(mode, "categorical") if mode != "pie" else "categorical", [by[k] for k in sent])
    cfg = count(mode, **axes)
    if value:
        cfg["cell-count-a"]["value"] = value
    numbers, done = script(cfg)
    mine = counts_of(numbers)
    assert mine is None or (product is not None and mine["shape"] == [len(a["levels"]) for a in product.axes]
                            and mine["counts"] == np.asarray(product.counts).ravel().tolist()), mine["shape"]


@needs_run
def test_a_grouping_partitioning_of_1001_bins_is_refused_as_the_product(script, path):
    parts = [{"source": O("x"), "binning": {"method": "equal_width", "bins": 1001}}]
    try:
        res = run_groups(path, parts, None, KEEP)
        refused = res.refused is not None
    except GroupError:
        refused = True
    assert refused
    numbers, done = script(gcfg(parts))
    assert numbers.get("cell-grouping-g#groups") is None


# --- minor 6: distinct thresholds -----------------------------------------------------------------------------------------------------------

LIN = [float(v) for v in np.linspace(-3, 3, 198)]
THRESHOLDS = {
    # name: thresholds of a histogram's split (limit 200 levels: 199 distinct thresholds)
    "int_and_float_equal": LIN + [1, 1.0, 1.0 + 0.0],                       # 199 distinct
    "unsorted": list(reversed(LIN)) + [5.0],                               # 199 distinct
    "minus_zero_and_zero": LIN + [-0.0, 0.0] if 0.0 not in LIN else LIN,   # 199 distinct
    "ints_equal_as_doubles": LIN + [2 ** 53, 2 ** 53 + 1],                 # 199 distinct doubles, 200 distinct Python numbers
}


@needs_run
@pytest.mark.parametrize("which", sorted(THRESHOLDS))
def test_finding_manual_thresholds_at_the_split_limit_are_counted_as_the_product(which, script, path):
    axes = {"x": binned("x", method="equal_width", bins=2), "split": binned("y", method="manual", thresholds=THRESHOLDS[which])}
    product = grid(path, "1d", [axes["x"], axes["split"]])
    assert product is not None
    numbers, done = script(count("histogram", **axes))
    same(counts_of(numbers), product, done)


BAD = {
    "nan": [0.5, float("nan"), 1.5],
    "a_list_inside": [0.5, [1.0], 1.5],
    "a_dict_inside": [0.5, {"v": 1.0}, 1.5],
    "true": [0.5, True, 1.5],
}


@needs_run
@pytest.mark.parametrize("which", sorted(BAD))
def test_finding_a_bad_threshold_is_a_named_stop_as_the_product_refuses(which, script, path):
    """The product refuses a non-number or non-finite threshold (binning.py:201 bad_number); the script must stop with the reference's
    name (BadNumber), not crash in its own bin count with a TypeError."""
    axes = {"x": binned("x", method="manual", thresholds=BAD[which])}
    assert grid(path, "1d", [axes["x"]]) is None
    try:
        numbers, done = script(count("histogram", **axes))
    except ExportRefused:
        return                                            # refused before any script is written: honest

    assert counts_of(numbers) is None
    said = done.stdout + done.stderr
    assert "TypeError" not in said, said[-600:]
