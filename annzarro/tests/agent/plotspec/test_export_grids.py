"""The exported script's grid, grouping and subset numbers against the product, on documents the lane's cases do not hold (a stored subset part, a
grouping with the default rest, a group turned off by its level id, a numeric axis with no binning, a categorical axis in category order).

Each test runs the exported script of a panel set on the fixture store and compares what it prints with the product on the same rows.
"""
import json
import subprocess
import sys

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.core import subset as product_subset
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_reference_groups import run_grid, run_groups

SUBSET = {"n": 2500, "seed": 11}
S = C.source


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review_grids_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def numbers_of(tmp_path_factory, store_path):
    """``numbers_of(name, configs, subset)``: the --numbers output of the exported script of that panel set, run --strict on the fixture store."""
    cache = {}

    def get(name, configs, subset=SUBSET, store=None, dataset=None, stored=None, strict=True):
        """``stored``: keys written into the view's subset step after the build (what a builder that carries them holds)."""
        if name not in cache:
            spec = build(C.panel_set(name, configs, subset), dataset=dataset or {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})
            spec["view"]["subset"].update(stored or {})
            folder = tmp_path_factory.mktemp("rv_" + name)
            program, out = folder / "export.py", folder / "numbers.json"
            program.write_text(adapters.full_script(spec, limit=10 ** 8), encoding="utf-8")
            done = subprocess.run([sys.executable, str(program), "--dataset", str(store or store_path), "--numbers", str(out)] + (["--strict"] if strict else []),
                                  capture_output=True, text=True, timeout=300, cwd=folder)
            assert done.returncode == 0, done.stderr[-2000:]
            cache[name] = (spec, json.loads(out.read_text(encoding="utf-8")))
        return cache[name]
    return get


def subset_rows(subset=SUBSET):
    rows, _ = product_subset.select_indices(st.N_OBS, product_subset.parse_spec(subset), lambda name: [])
    return rows


HISTOGRAMS = {
    "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": S("signed", method="log", bins=3)},
    "cell-count-b": {"id": "cell-count-b", "version": 1, "mode": "histogram", "x": S("signed", method="log", bins=3, zero_bin=True)},
    "cell-count-c": {"id": "cell-count-c", "version": 1, "mode": "histogram", "x": S("measure", method="equal_width", bins=5, zero_bin=True)},
    "cell-count-d": {"id": "cell-count-d", "version": 1, "mode": "hist2d", "x": S("measure", method="equal_count", bins=3),
                     "y": S("signed", method="equal_width", bins=2)},
    "cell-count-e": {"id": "cell-count-e", "version": 1, "mode": "bar", "x": S("with_na"), "split": S("population")},
}
WIRE = {"histogram": "1d", "hist2d": "2d", "bar": "categorical"}


# --- independent checks (expected to pass) -------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("panel", sorted(HISTOGRAMS))
def test_the_grid_counts_over_a_seeded_subset_are_the_products(panel, numbers_of, store_path):
    spec, numbers = numbers_of("histograms", HISTOGRAMS)
    assert numbers["view#subset"] == subset_rows().tolist()
    config = HISTOGRAMS[panel]
    parts = [config[k] for k in ("x", "split", "y") if k in config]
    product = run_grid(store_path, WIRE[config["mode"]], parts, subset_rows())
    mine = numbers[panel + "#counts"]
    assert mine["counts"] == np.asarray(product.counts).ravel().tolist(), panel
    assert int(np.prod(mine["shape"])) == np.asarray(product.counts).size
    assert mine["cells_counted"] == product.n_counted and mine["cells_shown"] == product.n_shown == SUBSET["n"]


@needs_run
def test_log_bins_without_the_zero_bin_put_values_at_or_below_zero_in_the_trailing_na_level(numbers_of, data):
    spec, numbers = numbers_of("histograms", HISTOGRAMS)
    signed = np.asarray(data.obs["signed"], dtype=np.float64)[subset_rows()]
    at_or_below = int(np.sum(np.isnan(signed) | (np.isfinite(signed) & (signed <= 0))))
    assert at_or_below > 0 and int(np.sum(signed < 0)) > 0, "the case needs negative values, not only zeros"
    assert numbers["cell-count-a#counts"]["counts"][-1] == at_or_below
    assert numbers["cell-count-a#factor:x"]["levels"][0] != "@zero"
    assert numbers["cell-count-b#factor:x"]["levels"][0] == "@zero"
    assert numbers["cell-count-b#counts"]["counts"][0] == at_or_below, "under the zero bin a negative value is in @zero, not @na"


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


EXCLUDED = [{"source": C.obs("with_na"), "rest": "exclude"},
            {"source": C.obs("measure"), "binning": {"method": "equal_width", "bins": 2}, "rest": "exclude"}]


@needs_run
@pytest.mark.parametrize("small", [{"threshold": 300, "mode": "hide"}, {"threshold": 300, "mode": "collect"}, {"threshold": 2, "mode": "keep"}])
def test_the_groups_of_a_grouping_whose_factors_exclude_the_rest_are_the_products(small, numbers_of, store_path):
    configs = {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": EXCLUDED, "small": small}}
    spec, numbers = numbers_of("groups_" + small["mode"], configs)
    product = run_groups(store_path, EXCLUDED, subset_rows(), small)
    mine = numbers["cell-grouping-g#groups"]
    assert mine["sizes"] == [g["n"] for g in product.groups]
    assert mine["cells_grouped"] == int(product.n_grouped) < SUBSET["n"]
    if small["mode"] == "collect":
        assert mine["keys"][-1] == ["@small"] and product.groups[-1]["key"] == ["@small"]
    if small["mode"] == "hide":
        assert mine["n_small"] > 0


@needs_run
def test_a_subset_with_a_where_is_no_number_and_nothing_downstream_is_computed_over_every_cell(numbers_of):
    configs = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("population")},
               "cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": C.obs("rare")}]}}
    subset = {"n": 2000, "seed": 3, "where": [{"col": "population", "op": "in", "values": ["group_a"]}]}
    spec, numbers = numbers_of("where", configs, subset)
    assert numbers["view#subset"] is None
    computed = sorted(n for n, v in numbers.items() if v is not None)
    assert computed == [], computed
    assert {"cell-count-a#factor:x", "cell-count-a#counts", "cell-grouping-g#factor:0"} <= set(numbers)


# --- documents the lane's cases did not hold ------------------------------------------------------------------------------------------


@needs_run
def test_the_subset_rows_are_the_stored_part(numbers_of, store_path):
    subset = {"n": 2000, "seed": 3, "part": 2}
    configs = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("population")}}
    # the builder's copy of the part is the core's; the step is written here as it holds the part
    spec, numbers = numbers_of("part", configs, {"n": 2000, "seed": 3}, stored={"part": 2})
    assert spec["view"]["subset"]["part"] == 2
    assert numbers["view#subset"] == subset_rows(subset).tolist() != subset_rows({"n": 2000, "seed": 3}).tolist()
    product = run_grid(store_path, "categorical", [configs["cell-count-a"]["x"]], subset_rows(subset))
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(product.counts).ravel().tolist()


VISIBLE = {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": C.obs("population")}],
                               "visible": {"mode": "except", "keys": [["c:group_a"]]}},
           "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": "cell-grouping-g"}}}}


@needs_run
def test_a_group_turned_off_by_its_stored_key_is_not_shown(numbers_of):
    spec, numbers = numbers_of("visible", VISIBLE)
    group = numbers["cell-grouping-g#groups"]
    assert group["keys"] == [["c:group_a"], ["c:group_b"], ["c:group_c"]] and group["shown"] == [False, True, True]


@needs_run
def test_a_count_over_a_grouping_has_no_bar_for_a_group_turned_off(numbers_of, data):
    spec, numbers = numbers_of("visible", VISIBLE)
    counts = numbers["cell-count-a#counts"]
    pop = np.asarray(data.obs["population"].astype(str))[subset_rows()]
    page = [int(np.sum(pop == "group_b")), int(np.sum(pop == "group_c"))]
    assert counts["counts"] == page and counts["shape"] == [2]


@needs_run
def test_a_histogram_with_no_stored_binning_is_the_products_default_binning(numbers_of, store_path):
    configs = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": S("measure")}}
    spec, numbers = numbers_of("default_binning", configs, strict=False)
    # chosen: a stop (None, named NoDefaultBinning), since the default binning is the product's and no bin step is written for it; counting each distinct value is a wrong number
    assert numbers["cell-count-a#counts"] is None


@needs_run
def test_a_category_with_no_shown_cell_is_a_level_of_the_grid(numbers_of, store_path):
    configs = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("with_na"), "split": S("rare")}}
    spec, numbers = numbers_of("empty_category", configs)
    rows = subset_rows()
    product = run_grid(store_path, "categorical", [configs["cell-count-a"]["x"], configs["cell-count-a"]["split"]], rows)
    assert 0 < np.asarray(product.counts).size
    mine = numbers["cell-count-a#counts"]
    assert mine is None or mine["counts"] == np.asarray(product.counts).ravel().tolist()


@needs_run
def test_a_categorical_axis_is_counted_in_its_category_order(numbers_of, tmp_path_factory):
    import anndata
    import pandas as pd
    rng = np.random.default_rng(1)
    cat = pd.Categorical.from_codes(rng.integers(0, 3, 60), categories=["zeta", "alpha", "mid"])
    path = str(tmp_path_factory.mktemp("cat") / "cat.zarr")
    anndata.AnnData(X=np.zeros((60, 2), dtype="float32"), obs=pd.DataFrame({"k": cat}, index=[f"c{i}" for i in range(60)]),
                    var=pd.DataFrame(index=["g1", "g2"])).write_zarr(path)
    configs = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("k")}}
    spec, numbers = numbers_of("category_order", configs, None, store=path, dataset={"name": "cat", "n_obs": 60, "n_var": 2})
    product = run_grid(path, "categorical", [configs["cell-count-a"]["x"]])
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(product.counts).tolist()


@needs_run
def test_a_grouping_keeps_the_cells_with_no_value_in_an_na_group(numbers_of, store_path):
    parts = [{"source": C.obs("with_na")}, {"source": C.obs("measure"), "binning": {"method": "equal_width", "bins": 2}}]
    small = {"threshold": 2, "mode": "keep"}
    spec, numbers = numbers_of("groups_default_rest", {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": parts, "small": small}})
    product = run_groups(store_path, parts, subset_rows(), small)
    assert any("@na" in g["key"] for g in product.groups) and int(product.n_grouped) == SUBSET["n"]
    mine = numbers["cell-grouping-g#groups"]
    assert mine["cells_grouped"] == int(product.n_grouped)
    assert mine["sizes"] == [g["n"] for g in product.groups]


MIXED = {"other_then_exclude": [{"source": C.obs("with_na"), "rest": "other"}, {"source": C.obs("measure"), "binning": {"method": "equal_width", "bins": 2}, "rest": "exclude"}],
         "exclude_then_other": [{"source": C.obs("with_na"), "rest": "exclude"}, {"source": C.obs("measure"), "binning": {"method": "equal_width", "bins": 2}, "rest": "other"}],
         "stored_other_on_both": [{"source": C.obs("with_na"), "rest": "other"}, {"source": C.obs("measure"), "binning": {"method": "equal_width", "bins": 2}, "rest": "other"}]}


@needs_run
@pytest.mark.parametrize("which", sorted(MIXED))
def test_a_grouping_with_a_stored_rest_on_each_factor_is_the_products(which, numbers_of, store_path):
    parts, small = MIXED[which], {"threshold": 2, "mode": "keep"}
    spec, numbers = numbers_of("rest_" + which, {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": parts, "small": small}})
    product = run_groups(store_path, parts, subset_rows(), small)
    mine = numbers["cell-grouping-g#groups"]
    assert mine["sizes"] == [g["n"] for g in product.groups] and mine["keys"] == [g["key"] for g in product.groups]
    assert mine["cells_grouped"] == int(product.n_grouped)


def test_the_site_limits_of_the_script_are_the_grid_and_group_limits_of_the_product_and_nothing_else():
    """``full_script(site=)`` keeps a name only when it is one of the product's six axis and group limits (a key of ``cost_limits``) with a whole
    number above 0; every other name, a hostile one too, never reaches the script. Without the filter this fails."""
    import ast
    import re
    from annzarro.core import cost_limits
    spec = build(C.panel_set("site_limits", HISTOGRAMS, SUBSET), dataset={"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})

    def limits_of(site):
        text = adapters.full_script(spec, limit=10 ** 8, site=site)
        (line,) = [ln for ln in text.split("\n") if ln.startswith("LIMITS = ")]
        return json.loads(ast.literal_eval(re.fullmatch(r"LIMITS = json\.loads\((.*)\)", line).group(1)))

    every = {name: 7 for name in cost_limits.defaults()}
    assert limits_of({"limits": every}) == {name: 7 for name in ("grid_2d_bins", "grid_2d_split", "grid_1d_bins", "grid_1d_split", "grid_categorical_levels", "groups")}
    hostile = {"limits": {"__import__('os').system('x')": 3, "unknown_limit": 3, "grid_cells": 5, "box_values": 9, "groups": True, "grid_1d_bins": "50",
                          "grid_1d_split": 0, "grid_2d_bins": -4, "grid_2d_split": 2.0, "grid_categorical_levels": 12}}
    assert limits_of(hostile) == {"grid_2d_split": 2, "grid_categorical_levels": 12}      # 2.0 is a whole number: the product's check accepts it
    assert limits_of({"limits": ["groups", 3]}) == limits_of({"limits": None}) == limits_of(None) == {}
