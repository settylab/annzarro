"""Review round 6, family grids (G1-G5 as fixed at a2b086977).

Each test builds a panel set with the builder, exports it (``adapters.full_script``), runs the script on a store written here and compares
what it prints with the product (core cell_grid / cell_groups) on the same rows, given the inputs the page sends (count-plot-model.js planGrid
:525-526: MODES[mode] and splitUsed; the top-level factor only in TOP_LEVEL_MODES = hist2d, heatmap). A ``test_finding_*`` test holds the RIGHT
behaviour (the product's number, or a stop where the product refuses or the page does not ask); a failure is a finding.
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
N = 3000
DS = {"name": "rv6", "n_obs": N, "n_var": 2}
KEEP = {"threshold": 1, "mode": "keep"}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    import anndata
    import pandas as pd
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    i = np.arange(N)
    rng = np.random.default_rng(6)
    text = {
        "t12": [f"u{v % 12:02d}" for v in i], "t8": [f"k{v % 8}" for v in i], "t9": [f"n{v % 9}" for v in i], "t200": [f"t{v % 200:03d}" for v in i],
        "e12": ["" if v % 7 == 0 else f"e{v % 12:02d}" for v in i],          # 12 values and the empty text
    }
    cats = {
        # a category column whose categories hold the empty text, with missing values; "" is not first in category order
        "ecat": pd.Categorical([None if v % 13 == 0 else ["b", "", "a"][v % 3] for v in i], categories=["b", "", "a"]),
        "with_na": pd.Categorical([None if v % 11 == 0 else f"w{v % 3}" for v in i], categories=["w0", "w1", "w2"]),
    }
    obs = pd.DataFrame({**text, **cats, "int8": (i % 8).astype(np.int64), "int9": (i % 9).astype(np.int64),
                        "x": rng.normal(0, 1, N), "y": rng.normal(0, 1, N)}, index=[f"c{v}" for v in i])
    p = str(tmp_path_factory.mktemp("rv6_grids") / "rv6.zarr")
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
        spec = build(C.panel_set("rv6", configs, None), dataset=DS)
        folder = tmp_path_factory.mktemp("rv6")
        program, out = folder / "export.py", folder / "numbers.json"
        program.write_text(adapters.full_script(spec, limit=10 ** 8, site=site), encoding="utf-8")
        done = subprocess.run([sys.executable, str(program), "--dataset", path, "--numbers", str(out)],
                              capture_output=True, text=True, timeout=300, cwd=folder)
        assert done.returncode == 0, done.stderr[-2000:]
        return json.loads(out.read_text(encoding="utf-8")), done
    return get


def grid(path, mode, parts, **limits):
    """The product's grid result, or None when it refuses."""
    body = {"shape": "grid", "mode": mode, "partitionings": parts}
    try:
        with cost_limits.override(**limits):
            plan = cgr.plan(get_reader(path), path, cgr.parse_request(body))
            res = list(cgr.compute(plan, None))[-1][1]
    except GroupError:
        return None
    return None if res.refused is not None else res


def counts_of(numbers):
    return None if numbers is None else numbers.get("cell-count-a#counts")


def count(mode, value=None, measure=None, **axes):
    cfg = {"id": "cell-count-a", "version": 1, "mode": mode, **axes}
    if value is not None:
        cfg["value"] = value
    if measure is not None:
        cfg["measure"] = measure
    return {"cell-count-a": cfg}


def binned(key, **binning):
    return {"source": O(key), "binning": {**binning, "outside": binning.get("outside", "exclude")}}


def same(mine, product, done):
    assert mine is not None, done.stderr[-800:] + done.stdout[-800:]
    assert mine["shape"] == [len(a["levels"]) for a in product.axes], (mine["shape"], [len(a["levels"]) for a in product.axes])
    assert mine["counts"] == np.asarray(product.counts).ravel().tolist()


WIRE = {"bar": "categorical", "pie": "categorical", "heatmap": "categorical", "histogram": "1d", "density": "1d", "hist2d": "2d", "density2d": "2d"}
BX, BY = binned("x", method="equal_width", bins=3), binned("y", method="equal_width", bins=2)
CAT8 = S("int8", method="categories")
TOP = {"kind": "top_level", "factor": S("t8")}      # 8 values: within a 2-D grid's third axis (grid_2d_split)


# --- G2: the inputs the page sends -----------------------------------------------------------------------------------------------------------

SENT = {
    # name: (mode, stored axes, value, measure, the inputs the page sends: MODES[mode], split only while splitUsed, factor only in TOP_LEVEL_MODES)
    "hist2d_share_with_a_stored_split": ("hist2d", {"x": BX, "y": BY, "split": CAT8}, {"kind": "share"}, None, ("x", "y")),
    "hist2d_share_of_row_with_a_stored_split": ("hist2d", {"x": BX, "y": BY, "split": CAT8}, {"kind": "share", "of": "row"}, None, ("x", "y")),
    "hist2d_measure_with_a_stored_split": ("hist2d", {"x": BX, "y": BY, "split": CAT8}, {"kind": "measure"},
                                           {"source": O("x"), "stat": "mean"}, ("x", "y")),
    "hist2d_top_level_with_a_stored_split": ("hist2d", {"x": BX, "y": BY, "split": CAT8}, TOP, None, ("x", "y", "factor")),
    "hist2d_top_level_with_a_stored_split_of_12": ("hist2d", {"x": BX, "y": BY, "split": S("t12")}, TOP, None, ("x", "y", "factor")),
    "bar_with_a_top_level_value": ("bar", {"x": S("t12")}, TOP, None, ("x",)),
    "bar_with_a_split_and_a_top_level_value": ("bar", {"x": S("t12"), "split": CAT8}, TOP, None, ("x", "split")),
    "pie_with_a_top_level_value": ("pie", {"x": S("t12")}, TOP, None, ("x",)),
    "histogram_with_a_top_level_value": ("histogram", {"x": BX}, TOP, None, ("x",)),
    "density_with_a_top_level_value": ("density", {"x": BX}, TOP, None, ("x",)),
    "density2d_with_a_top_level_value": ("density2d", {"x": BX, "y": BY}, TOP, None, ("x", "y")),
    "heatmap_share_with_a_stored_split": ("heatmap", {"x": S("t12"), "y": BY, "split": CAT8}, {"kind": "share"}, None, ("x", "y")),
    "density_with_a_stored_y": ("density", {"x": BX, "y": BY}, None, None, ("x",)),
}


@needs_run
@pytest.mark.parametrize("which", sorted(SENT))
def test_finding_the_counts_have_the_axes_the_page_sends(which, script, path):
    mode, axes, value, measure, sent = SENT[which]
    by = {**axes, **({"factor": value["factor"]} if value and value["kind"] == "top_level" else {})}
    product = grid(path, WIRE[mode], [by[k] for k in sent])
    assert product is not None
    numbers, done = script(count(mode, value=value, measure=measure, **axes))
    mine = counts_of(numbers)
    assert mine is None or (mine["shape"] == [len(a["levels"]) for a in product.axes]
                            and mine["counts"] == np.asarray(product.counts).ravel().tolist()), (mine["shape"], [len(a["levels"]) for a in product.axes])


@needs_run
@pytest.mark.parametrize("which", ["hist2d_top_level_with_a_stored_split", "hist2d_top_level_with_a_stored_split_of_12"])
def test_finding_a_hist2d_top_level_with_a_stored_split_is_counted_as_the_page(which, script, path):
    """The page sends x, y and the factor (split is not used under a top-level value); a stop here is over-cautious."""
    mode, axes, value, measure, sent = SENT[which]
    product = grid(path, "2d", [axes["x"], axes["y"], value["factor"]])
    numbers, done = script(count(mode, value=value, **axes))
    assert counts_of(numbers) is not None, done.stderr[-400:]
    same(counts_of(numbers), product, done)


# --- G1: every axis, the third included, at and over its limit -------------------------------------------------------------------------------

@needs_run
@pytest.mark.parametrize("key,computes", [("int8", True), ("int9", False)])
def test_a_hist2d_top_level_factor_of_8_and_9_levels_is_as_the_product(key, computes, script, path):
    """modeLimits('hist2d').factor = grid_2d_split (8)."""
    factor = S(key, method="categories")
    product = grid(path, "2d", [BX, BY, factor])
    assert (product is not None) == computes
    numbers, done = script(count("hist2d", value={"kind": "top_level", "factor": factor}, x=BX, y=BY))
    if computes:
        same(counts_of(numbers), product, done)
    else:
        assert counts_of(numbers) is None, counts_of(numbers)["shape"]


@needs_run
@pytest.mark.parametrize("groups,computes", [(12, True), (11, False)])
def test_a_heatmap_top_level_factor_under_a_lowered_groups_limit_is_as_the_product(groups, computes, script, path):
    factor = S("t12")
    product = grid(path, "categorical", [S("t9"), BY, factor], groups=groups)
    assert (product is not None) == computes
    numbers, done = script(count("heatmap", value={"kind": "top_level", "factor": factor}, x=S("t9"), y=BY), site={"limits": {"groups": groups}})
    if computes:
        same(counts_of(numbers), product, done)
    else:
        assert counts_of(numbers) is None, counts_of(numbers)["shape"]


@needs_run
@pytest.mark.parametrize("split,computes", [(3, True), (2, False)])
def test_a_hist2d_top_level_factor_under_a_lowered_2d_split_is_as_the_product(split, computes, script, path):
    factor3 = {"source": O("int8"), "binning": {"method": "manual", "thresholds": [2.5, 4.5], "outside": "exclude"}}
    product = grid(path, "2d", [BX, BY, factor3], grid_2d_split=split)
    assert (product is not None) == computes
    numbers, done = script(count("hist2d", value={"kind": "top_level", "factor": factor3}, x=BX, y=BY), site={"limits": {"grid_2d_split": split}})
    if computes:
        same(counts_of(numbers), product, done)
    else:
        assert counts_of(numbers) is None, counts_of(numbers)["shape"]


SITE_FORMS = {
    # name: (site value of grid_categorical_levels, the value the product applies (cost_limits.check accepts a whole float))
    "whole_float_100": (100.0, 100.0),
}


@needs_run
@pytest.mark.parametrize("which", sorted(SITE_FORMS))
def test_finding_a_site_limit_the_product_accepts_is_applied(which, script, path):
    """cost_limits.check (server/limits.py:255) accepts 100.0 for a whole-number limit; full_script keeps only ints (adapters/__init__.py:59)."""
    given, applied = SITE_FORMS[which]
    assert cost_limits.check({"grid_categorical_levels": given}) == []
    product = grid(path, "categorical", [S("t200")], grid_categorical_levels=applied)
    numbers, done = script(count("bar", x=S("t200")), site={"limits": {"grid_categorical_levels": given}})
    if product is None:
        assert counts_of(numbers) is None, counts_of(numbers)["shape"]
    else:
        same(counts_of(numbers), product, done)


@pytest.mark.parametrize("given", [True, 0, -5, "100", 2.5, None])
def test_a_site_limit_the_product_refuses_falls_back_to_the_default(given):
    """Not a valid site value: the product's check refuses it, so the default is in force; the script reads the default."""
    from annzarro.agent.plotspec.adapters import groups as G
    assert cost_limits.check({"groups": given}) != [] if given is not None else True
    ctx = {"limits": {"groups": given, "grid_categorical_levels": given}}
    assert G._limit_of(G._axis_limits(ctx, "categorical"), 0, ctx) == 200
    assert G._limit_of(G._axis_limits(ctx, "categorical"), 2, ctx) == 2000


def test_max_bins_of_a_bin_node_with_a_grouping_and_a_count_axis_consumer():
    """A hand-built spec (the builder gives each consumer its own factor node): the grouping's 1,000 applies to the Count axis too."""
    from annzarro.agent.plotspec.adapters import bins as B
    spec = {"nodes": {"b": {"inputs": []}, "g": {"inputs": ["b"], "steps": [{"rule": "groups.build@1"}]},
                      "c": {"inputs": ["b"], "steps": [{"rule": "grid.counts@1", "mode": "histogram"}]}}}
    assert B._max_bins({"spec": spec, "node_id": "b"}) == 1000
    assert B._max_bins({"spec": spec, "node_id": "b", "limits": {"groups": 500}}) == 500


# --- G3: the empty text ---------------------------------------------------------------------------------------------------------------------

@needs_run
@pytest.mark.parametrize("key", ["e12", "ecat"])
def test_a_bar_over_text_with_the_empty_text_is_as_the_product(key, script, path):
    product = grid(path, "categorical", [S(key)])
    numbers, done = script(count("bar", x=S(key)))
    same(counts_of(numbers), product, done)


@needs_run
@pytest.mark.parametrize("key", ["e12", "ecat"])
def test_a_bar_split_by_text_with_the_empty_text_is_as_the_product(key, script, path):
    product = grid(path, "categorical", [S("t9"), S(key)])
    numbers, done = script(count("bar", x=S("t9"), split=S(key)))
    same(counts_of(numbers), product, done)


@needs_run
@pytest.mark.parametrize("parts", [[{"source": O("e12")}], [{"source": O("ecat")}], [{"source": O("ecat")}, {"source": O("e12")}],
                                   [{"source": O("ecat"), "rest": "exclude"}]], ids=["e12", "ecat", "ecat_by_e12", "ecat_rest_exclude"])
def test_a_grouping_over_text_with_the_empty_text_is_as_the_product(parts, script, path):
    product = run_groups(path, parts, None, KEEP)
    assert product.refused is None
    cfg = {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": parts, "small": KEEP}}
    numbers, done = script(cfg)
    mine = numbers.get("cell-grouping-g#groups")
    assert mine is not None, done.stdout[-800:]
    assert mine["sizes"] == [g["n"] for g in product.groups]
    if "keys" in mine:
        assert [list(k) for k in mine["keys"]] == [list(g["key"]) for g in product.groups], (mine["keys"][:4], [g["key"] for g in product.groups][:4])


# --- G4 / G5: thresholds ------------------------------------------------------------------------------------------------------------------------

BAD = {
    "a_bool_among_numbers": [0.5, False, 1.5],
    "an_int_too_large_for_a_double": [0.5, 10 ** 400, 1.5],
    "a_nested_list": [0.5, [[1.0]], 1.5],
    "a_numeric_string": [0.5, "1", 1.5],
    "199_numbers_and_true": [float(v) for v in np.linspace(-3, 3, 199)] + [True],
}


@needs_run
@pytest.mark.parametrize("which", sorted(BAD))
def test_finding_a_bad_threshold_is_the_stop_bad_number(which, script, path):
    """binning._finite_number refuses a bool, a text, a list (bad_number); the script must stop by that name, not crash or say TooManyBins."""
    axes = {"x": BX, "split": binned("y", method="manual", thresholds=BAD[which])}
    try:
        product = grid(path, "1d", [axes["x"], axes["split"]])
    except Exception:
        product = None
    assert product is None
    try:
        numbers, done = script(count("histogram", **axes))
    except ExportRefused:
        return
    assert counts_of(numbers) is None
    said = done.stdout + done.stderr
    assert "BadNumber" in said and "TooManyBins" not in said and "OverflowError" not in said and "TypeError" not in said, said[-600:]


@needs_run
def test_two_to_the_53_and_its_successor_with_197_more_on_a_split_are_counted_as_the_product(script, path):
    lin = [float(v) for v in np.linspace(-3, 3, 197)]
    axes = {"x": BX, "split": binned("y", method="manual", thresholds=lin + [2 ** 53, 2 ** 53 + 1, float(2 ** 53)])}     # 198 doubles: 199 bins
    product = grid(path, "1d", [axes["x"], axes["split"]])
    assert product is not None
    numbers, done = script(count("histogram", **axes))
    same(counts_of(numbers), product, done)
