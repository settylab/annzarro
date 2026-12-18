"""Review round 3, family grids: the exported script against the product where its limits refuse, edges within kept cells, the zero bin.

Each test builds a panel set with the builder, exports it, runs the script on a fixture store and compares what it prints with the product on
the same rows. A ``test_finding_*`` test holds the RIGHT behaviour: it fails at d29c887fb (the failure is the finding). The other tests are checks
that hold.
"""
import json
import subprocess
import sys

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.adapters import bins as bins_adapter
from annzarro.agent.plotspec.adapters import groups as groups_adapter
from annzarro.agent.plotspec.build import build
from annzarro.core import subset as product_subset
from annzarro.core.cell_groups import canonical_label
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_reference_groups import run_grid, run_groups

S = C.source
O = C.obs
SUB = {"n": 2500, "seed": 11}
FIXTURE = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
N_TEXT = 3000
TEXT = {"name": "text", "n_obs": N_TEXT, "n_var": 2}
KEEP = {"threshold": 1, "mode": "keep"}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("rv3_grids_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def text_path(tmp_path_factory):
    """Plain text columns (string-array, not categorical), integers split by their values, and a column with no zero and infinities."""
    import anndata
    import pandas as pd
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    rng = np.random.default_rng(7)
    obs = pd.DataFrame({
        "text300": [f"t{i:03d}" for i in rng.integers(0, 300, N_TEXT)],
        "text12": [f"u{i:02d}" for i in rng.integers(0, 12, N_TEXT)],
        "int300": rng.integers(0, 300, N_TEXT).astype(np.int64),
        "int12": rng.integers(0, 12, N_TEXT).astype(np.int64),
        "x": rng.normal(0, 1, N_TEXT),
        "y": rng.normal(0, 1, N_TEXT),
        "withinf": rng.choice([0.5, 1.5, np.inf, -np.inf, np.nan, 2.0], N_TEXT),
    }, index=[f"c{i}" for i in range(N_TEXT)])
    path = str(tmp_path_factory.mktemp("rv3_text") / "text.zarr")
    anndata.AnnData(X=np.zeros((N_TEXT, 2), dtype="float32"), obs=obs, var=pd.DataFrame(index=["g1", "g2"])).write_zarr(
        path, convert_strings_to_categoricals=False)
    root = zarr_compat.open_group(path, mode="r+")
    for key in ("text300", "text12"):
        values = [str(v) for v in obs[key]]
        del root["obs"][key]
        _enc(zarr_compat.write_strings(root["obs"], key, values), "string-array", "0.2.0")
    zarr_compat.consolidate(path)
    return path


@pytest.fixture(scope="module")
def script(tmp_path_factory, store_path):
    """``script(configs, subset, store=None, dataset=None)`` -> (numbers or None, completed process); run without --strict."""
    def get(configs, subset=SUB, store=None, dataset=None):
        spec = build(C.panel_set("rv3", configs, subset), dataset=dataset or FIXTURE)
        folder = tmp_path_factory.mktemp("rv3")
        program, out = folder / "export.py", folder / "numbers.json"
        program.write_text(adapters.full_script(spec, limit=10 ** 8), encoding="utf-8")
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
    """A Count axis as the builder writes it (a Count axis leaves values outside the range out: outside exclude)."""
    return {"source": O(key), "binning": {**binning, "outside": "exclude"}}


def refused(result):
    return result.refused is not None


# --- edges within the kept cells (Not done: "edges_within kept for edges_from all") ------------------------------------------------------------

KEPT = {"all_subset": ({}, SUB), "all_every_cell": ({}, None), "shown_subset": ({"edges_from": "shown"}, SUB), "shown_every_cell": ({"edges_from": "shown"}, None)}


@needs_run
@pytest.mark.parametrize("which", sorted(KEPT))
def test_finding_edges_within_the_kept_cells_under_a_factor_that_leaves_cells_out_are_the_products(which, script, store_path):
    more, subset = KEPT[which]
    parts = [{"source": O("with_na"), "rest": "exclude"},
             {"source": O("measure"), "binning": {"method": "equal_count", "bins": 3, "edges_within": "kept", **more}}]
    product = run_groups(store_path, parts, None if subset is None else rows_of(subset), KEEP)
    numbers, done = script(grouping(parts), subset)
    mine = numbers["cell-grouping-g#groups"]
    assert mine is None or mine["sizes"] == [g["n"] for g in product.groups]


@needs_run
def test_finding_a_count_axis_with_edges_within_kept_is_refused_by_the_product_and_not_computed(script, store_path):
    from annzarro.core.cell_groups import GroupError
    x = binned("measure", method="equal_count", bins=3, edges_within="kept")
    with pytest.raises(GroupError):
        run_grid(store_path, "1d", [x], rows_of(SUB))
    numbers, done = script(count("histogram", x=x))
    assert numbers["cell-count-a#counts"] is None


# --- level limits on an axis that is not a stored categorical (Not done: "a 2D split over a non-categorical axis not refused") -------------

TEXT_AXES = {
    "bar_text300": ("bar", {"x": S("text300")}),
    "bar_split_text300": ("bar", {"x": S("text12"), "split": S("text300")}),
    "hist2d_split_text12": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2), "split": S("text12")}),
    "bar_int300_by_value": ("bar", {"x": S("int300", method="categories")}),
    "hist2d_split_int12_by_value": ("hist2d", {"x": binned("x", method="equal_width", bins=2), "y": binned("y", method="equal_width", bins=2),
                                               "split": S("int12", method="categories")}),
}
WIRE = {"bar": "categorical", "hist2d": "2d", "histogram": "1d", "heatmap": "categorical"}


@needs_run
@pytest.mark.parametrize("which", sorted(TEXT_AXES))
def test_finding_an_axis_over_its_level_limit_that_is_not_a_stored_category_is_not_computed(which, script, text_path):
    mode, axes = TEXT_AXES[which]
    product = run_grid(text_path, WIRE[mode], [axes[k] for k in ("x", "y", "split") if k in axes])
    assert refused(product) and product.refused["reason"] == "too_many_levels"
    numbers, done = script(count(mode, **axes), None, store=text_path, dataset=TEXT)
    assert numbers["cell-count-a#counts"] is None


@needs_run
def test_finding_a_count_over_a_grouping_of_more_groups_than_the_axis_takes_is_not_computed(script, store_path):
    parts = [{"source": O("levels300")}]
    product = run_grid(store_path, "categorical", [{"source": {"type": "cell-group", "key": "cell-grouping-g", "recipe": {"partitionings": parts, "small": KEEP}}}])
    assert refused(product) and product.refused["reason"] == "too_many_levels"
    numbers, done = script(grouping(parts, count=True), None)
    assert numbers["cell-count-a#counts"] is None


@needs_run
@pytest.mark.parametrize("which", ["two_factors_over_the_group_limit", "a_number_split_by_value_over_the_level_limit"])
def test_finding_a_grouping_the_product_refuses_for_its_limits_is_not_computed(which, script, store_path):
    if which == "two_factors_over_the_group_limit":
        parts, subset = [{"source": O("levels300")}, {"source": O("levels70")}], None
    else:
        parts, subset = [{"source": O("ties"), "binning": {"method": "categories", "edges_from": "all"}}], SUB
    product = run_groups(store_path, parts, None if subset is None else rows_of(subset), KEEP)
    assert refused(product)
    numbers, done = script(grouping(parts), subset)
    assert numbers["cell-grouping-g#groups"] is None


BINS_OVER = {
    "histogram_split_250_bins": ("histogram", {"x": binned("measure", method="equal_width", bins=2), "split": binned("signed", method="equal_width", bins=250)}),
    "hist2d_x_600_bins": ("hist2d", {"x": binned("measure", method="equal_width", bins=600), "y": binned("signed", method="equal_width", bins=2)}),
    "hist2d_split_10_bins": ("hist2d", {"x": binned("measure", method="equal_width", bins=2), "y": binned("signed", method="equal_width", bins=2),
                                        "split": binned("weights", method="equal_width", bins=10)}),
    "bar_x_250_bins": ("bar", {"x": binned("measure", method="equal_width", bins=250)}),
}


@needs_run
@pytest.mark.parametrize("which", sorted(BINS_OVER))
def test_finding_bins_over_an_axis_limit_are_not_computed(which, script, store_path):
    from annzarro.core.cell_groups import GroupError
    mode, axes = BINS_OVER[which]
    with pytest.raises(GroupError):
        run_grid(store_path, WIRE[mode], [axes[k] for k in ("x", "y", "split") if k in axes], rows_of(SUB))
    numbers, done = script(count(mode, **axes))
    assert numbers["cell-count-a#counts"] is None


# --- the zero bin with no zero among the cells: the product lists @zero only when a cell is in it ----------------------------------------------


@needs_run
@pytest.mark.parametrize("method", ["log", "equal_width"])
def test_finding_a_zero_bin_no_cell_is_in_is_no_level(method, script, store_path):
    x = binned("weights", method=method, bins=2, zero_bin=True)
    product = run_grid(store_path, "1d", [x], rows_of(SUB))
    numbers, done = script(count("histogram", x=x))
    mine = numbers["cell-count-a#counts"]
    assert (mine["counts"], mine["cells_counted"]) == (np.asarray(product.counts).tolist(), product.n_counted)


# --- checks that hold ---------------------------------------------------------------------------------------------------------------------------

DEFAULT_EDGES = {"equal_count": ("measure", {"method": "equal_count", "bins": 3}), "log": ("signed", {"method": "log", "bins": 3}),
                 "weights_width": ("weights", {"method": "equal_width", "bins": 4})}


@needs_run
@pytest.mark.parametrize("which", sorted(DEFAULT_EDGES))
def test_a_grouping_that_names_no_edges_from_takes_edges_from_every_cell_as_the_product(which, script, store_path):
    key, binning = DEFAULT_EDGES[which]
    parts = [{"source": O(key), "binning": binning}]
    product = run_groups(store_path, parts, rows_of(SUB), KEEP)
    numbers, done = script(grouping(parts, count=True))
    assert numbers["cell-grouping-g#groups"]["sizes"] == [g["n"] for g in product.groups]
    assert numbers["cell-count-a#counts"]["counts"] == [g["n"] for g in product.groups]


@needs_run
@pytest.mark.parametrize("edges_from", [None, "shown", "all"])
def test_a_count_axis_takes_its_edges_as_the_product(edges_from, script, store_path):
    b = {"method": "equal_count", "bins": 3, **({"edges_from": edges_from} if edges_from else {})}
    x = binned("measure", **b)
    product = run_grid(store_path, "1d", [x], rows_of(SUB))
    numbers, done = script(count("histogram", x=x))
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(product.counts).tolist()


@needs_run
@pytest.mark.parametrize("outside", ["clamp", "exclude"])
@pytest.mark.parametrize("method", ["equal_width", "log"])
def test_infinities_on_a_binned_axis_are_counted_as_the_product(outside, method, script, text_path):
    x = {"source": O("withinf"), "binning": {"method": method, "bins": 2, "outside": outside}}
    product = run_grid(text_path, "1d", [x])
    numbers, done = script(count("histogram", x=x), None, store=text_path, dataset=TEXT)
    mine = numbers["cell-count-a#counts"]
    assert (mine["counts"], mine["cells_counted"]) == (np.asarray(product.counts).tolist(), product.n_counted)


@needs_run
def test_a_split_by_a_grouping_with_an_off_group_counts_the_products_other_levels(script, store_path):
    cfg = grouping([{"source": O("with_na")}], visible={"mode": "except", "keys": [["c:group_b"]]})
    cfg["cell-count-a"] = {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("population"),
                           "split": {"source": {"type": "cell-group", "key": "cell-grouping-g"}}}
    product = run_grid(store_path, "categorical", [S("population"), S("with_na")], rows_of(SUB))
    numbers, done = script(cfg)
    full = np.asarray(product.counts).reshape(3, 4)
    assert numbers["cell-count-a#counts"]["counts"] == np.delete(full, 1, axis=1).ravel().tolist()


NUMBERS = [1e-05, 1.5e-07, 123456789012345680000.0, 1e21, -0.0, 0.1 + 0.2, 1e-7, 1e-6, 5e-324, 1.7976931348623157e308, -1.5e-07, 0.000123, 1e20, 2.5]


def test_the_level_id_of_a_number_is_the_products():
    for v in NUMBERS:
        assert groups_adapter._level_id(v) == "c:" + bins_adapter._number_text(v, repr(v)) == canonical_label(v), v
    for v in np.array([0.1, 1e-05, 3.3, 2.5e-07, 1e21], dtype=np.float32):
        assert bins_adapter._labels("categories", [float(v)], False, False, np.float32) == [canonical_label(v)]


@pytest.mark.parametrize("part", [True, -1, 1.5, "1", None.__class__, 2 ** 62 + 1])
def test_a_part_the_product_refuses_is_a_part_the_adapter_refuses(part):
    if part is None.__class__:
        part = [1]
    with pytest.raises(product_subset.SubsetError):
        product_subset.parse_spec({"n": 10, "part": part})
    step = {"rule": "subset.rank@1", "n": 10, "seed": 0, "where": [], "balance": None, "part": part}
    with pytest.raises(bins_adapter.PartRefused):
        bins_adapter.ADAPTERS["subset.rank@1"](lambda *a, **k: None, np.arange(100), step, [], {"aspects": []})
