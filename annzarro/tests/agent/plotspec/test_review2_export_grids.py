"""Review round 2, family grids: the exported script's subset part, groupings, level ids and categorical axes against the product.

Each test builds a panel set, exports it, runs the script on a fixture store and compares what it prints with the product on the same rows.
The ``test_finding_*`` tests are strict xfails: each holds a disagreement with the product (a wrong number or a crash) found at f4b38d0aa.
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

S = C.source
O = C.obs
SUB = {"n": 2500, "seed": 11}
FIXTURE = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
N_CATS = 400


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("rv2_grids_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def cats_path(tmp_path_factory):
    """A store of categorical, boolean and nullable boolean columns the fixture store lacks."""
    import anndata
    import pandas as pd
    rng = np.random.default_rng(5)

    def cat(cats, p_na=0.1, used=None):
        codes = rng.integers(0, len(used if used is not None else cats), N_CATS)
        if used is not None:
            codes = np.asarray(used)[codes]
        codes[rng.random(N_CATS) < p_na] = -1
        return pd.Categorical.from_codes(codes, categories=cats)
    obs = pd.DataFrame({
        "k_unused": cat(["zeta", "alpha", "mid", "unused"], used=[0, 1, 2]),
        "b": rng.random(N_CATS) < 0.3,
        "nb": pd.array([True, False, None] * (N_CATS // 3) + [True] * (N_CATS % 3), dtype="boolean"),
        "icat": cat([30, 10, 20], 0.0),
        "fcat": cat([0.5, 1e-05, 2.0, 1.5e-07, 1e21, 0.1, 123456.789], 0.05),
        "ucat": cat(["a:b", "ü", "日本", "c:x", "@na"], 0.05),
        "bcat": cat([False, True], 0.1),
    }, index=[f"c{i}" for i in range(N_CATS)])
    path = str(tmp_path_factory.mktemp("rv2_cats") / "cats.zarr")
    anndata.AnnData(X=np.zeros((N_CATS, 2), dtype="float32"), obs=obs, var=pd.DataFrame(index=["g1", "g2"])).write_zarr(path)
    return path


CATS = {"name": "cats", "n_obs": N_CATS, "n_var": 2}


@pytest.fixture(scope="module")
def script(tmp_path_factory, store_path):
    """``script(configs, subset, store=None, dataset=None, numbers=True)`` -> (spec, numbers or None, completed process); run without --strict."""
    def get(configs, subset=SUB, store=None, dataset=None, numbers=True):
        spec = build(C.panel_set("rv2", configs, subset), dataset=dataset or FIXTURE)
        folder = tmp_path_factory.mktemp("rv2")
        program, out = folder / "export.py", folder / "numbers.json"
        program.write_text(adapters.full_script(spec, limit=10 ** 8), encoding="utf-8")
        args = [sys.executable, str(program), "--dataset", str(store or store_path)] + (["--numbers", str(out)] if numbers else [])
        done = subprocess.run(args, capture_output=True, text=True, timeout=300, cwd=folder)
        got = json.loads(out.read_text(encoding="utf-8")) if numbers and done.returncode == 0 else None
        return spec, got, done
    return get


def rows_of(subset):
    return product_subset.select_indices(st.N_OBS, product_subset.parse_spec(subset), lambda name: [])[0]


def stops(done):
    return {line.split('"')[1]: line.rsplit("(", 1)[1].rstrip(")") for line in done.stderr.splitlines() if line.startswith("not computed: ")}


BAR = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("population")}}


def grouping(parts, count=False, **more):
    out = {"cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": parts, "small": {"threshold": 1, "mode": "keep"}, **more}}
    if count:
        out["cell-count-a"] = {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": "cell-grouping-g"}}}
    return out


# --- finding 2: the stored subset part, carried by the builder (no step written by hand) ------------------------------------------------------


@needs_run
@pytest.mark.parametrize("part", [1, 2, 4])
def test_a_stored_part_carried_by_the_builder_gives_the_products_rows_and_counts(part, script, store_path):
    subset = {"n": 2000, "seed": 3, "part": part}
    spec, numbers, done = script(BAR, subset)
    assert done.returncode == 0 and spec["view"]["subset"]["part"] == part
    rows = rows_of(subset)
    assert numbers["view#subset"] == rows.tolist() != rows_of({"n": 2000, "seed": 3}).tolist()
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(run_grid(store_path, "categorical", [BAR["cell-count-a"]["x"]], rows).counts).tolist()


@needs_run
def test_a_part_beyond_the_last_is_a_stop_that_names_the_error_and_nothing_downstream_is_computed(script):
    with pytest.raises(product_subset.SubsetError):
        rows_of({"n": 2000, "seed": 3, "part": 5})
    spec, numbers, done = script(BAR, {"n": 2000, "seed": 3, "part": 5})
    assert done.returncode == 0 and numbers["view#subset"] is None and numbers["cell-count-a#counts"] is None
    assert stops(done)["view#subset"] == "ValueError"


@needs_run
@pytest.mark.parametrize("more", [{"where": [{"col": "population", "op": "in", "values": ["group_a"]}]}, {"balance": "population"}])
def test_a_part_with_a_where_or_a_balance_is_no_number_anywhere(more, script):
    spec, numbers, done = script(BAR, {"n": 2000, "seed": 3, "part": 2, **more})
    assert spec["view"]["subset"]["part"] == 2
    assert [n for n, v in numbers.items() if v is not None] == []


@needs_run
@pytest.mark.xfail(strict=True, reason="part True: the product refuses (part must be an integer); the script computes part 1")
def test_finding_a_part_the_product_refuses_is_not_computed(script):
    with pytest.raises(product_subset.SubsetError):
        rows_of({"n": 2000, "seed": 3, "part": True})
    spec, numbers, done = script(BAR, {"n": 2000, "seed": 3, "part": True})
    assert numbers["cell-count-a#counts"] is None


@needs_run
@pytest.mark.xfail(strict=True, reason="part -1: the product refuses; the script counts an empty subset [0, 0, 0]")
def test_finding_a_negative_part_is_not_computed(script):
    with pytest.raises(product_subset.SubsetError):
        rows_of({"n": 2000, "seed": 3, "part": -1})
    spec, numbers, done = script(BAR, {"n": 2000, "seed": 3, "part": -1})
    assert numbers["cell-count-a#counts"] is None


# --- finding 3: rest ----------------------------------------------------------------------------------------------------------------------------

REST = {
    "one_factor_default": [{"source": O("with_na")}],
    "with_population_hide": [{"source": O("with_na")}, {"source": O("population")}],
    "exclude_only": [{"source": O("with_na"), "rest": "exclude"}],
    "split_by_values": [{"source": O("ties"), "binning": {"method": "categories"}}],
    "edges_shown": [{"source": O("measure"), "binning": {"method": "equal_count", "bins": 3, "edges_from": "shown"}}],
}


@needs_run
@pytest.mark.parametrize("which", sorted(REST))
def test_a_grouping_under_each_rest_is_the_products(which, script, store_path):
    small = {"threshold": 300, "mode": "hide"} if which == "with_population_hide" else {"threshold": 1, "mode": "keep"}
    configs = grouping(REST[which])
    configs["cell-grouping-g"]["small"] = small
    spec, numbers, done = script(configs)
    product = run_groups(store_path, REST[which], rows_of(SUB), small)
    mine = numbers["cell-grouping-g#groups"]
    assert mine["keys"] == [g["key"] for g in product.groups] and mine["sizes"] == [g["n"] for g in product.groups]
    assert mine["cells_grouped"] == int(product.n_grouped)


@needs_run
@pytest.mark.xfail(strict=True, reason="rest 'drop': the product refuses (rest must be other or exclude); the script groups as 'other'")
def test_finding_a_rest_the_product_refuses_is_not_computed(script):
    spec, numbers, done = script(grouping([{"source": O("with_na"), "rest": "drop"}]))
    assert numbers["cell-grouping-g#groups"] is None


# --- new: a grouping's binned factor takes its edges from every cell (edges_from all is a grouping's default) ----------------------------------

EDGES_ALL = {"equal_count": {"method": "equal_count", "bins": 3}, "log": {"method": "log", "bins": 3}, "log_zero": {"method": "log", "bins": 3, "zero_bin": True}}


@needs_run
@pytest.mark.xfail(strict=True, reason="the grouping's edges come from the shown cells; the product's (edges_from all, a grouping's default) from every cell")
@pytest.mark.parametrize("which", sorted(EDGES_ALL))
def test_finding_a_grouping_bins_with_edges_from_every_cell(which, script, store_path):
    parts = [{"source": O("signed" if which.startswith("log") else "measure"), "binning": EDGES_ALL[which]}]
    spec, numbers, done = script(grouping(parts, count=True))
    product = run_groups(store_path, parts, rows_of(SUB), {"threshold": 1, "mode": "keep"})
    assert numbers["cell-grouping-g#groups"]["sizes"] == [g["n"] for g in product.groups]


@needs_run
@pytest.mark.xfail(strict=True, reason="a Count over that grouping counts the shown cells' bins: [832, 832, 833, 3], the product [790, 831, 876, 3]")
def test_finding_a_count_over_a_binned_grouping_is_the_products(script, store_path):
    parts = [{"source": O("measure"), "binning": EDGES_ALL["equal_count"]}]
    spec, numbers, done = script(grouping(parts, count=True))
    product = run_groups(store_path, parts, rows_of(SUB), {"threshold": 1, "mode": "keep"})
    assert numbers["cell-count-a#counts"]["counts"] == [g["n"] for g in product.groups]


@needs_run
@pytest.mark.xfail(strict=True, reason="a stored edges_from all on a Count axis is computed over the shown cells")
def test_finding_a_count_axis_with_edges_from_all_is_the_products(script, store_path):
    x = S("measure", method="equal_count", bins=3, edges_from="all")
    spec, numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": x}})
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(run_grid(store_path, "1d", [x], rows_of(SUB)).counts).tolist()


@needs_run
def test_with_no_subset_the_grouping_bins_equal_the_products(script, store_path):
    parts = [{"source": O("measure"), "binning": EDGES_ALL["equal_count"]}]
    spec, numbers, done = script(grouping(parts), subset=None)
    product = run_groups(store_path, parts, None, {"threshold": 1, "mode": "keep"})
    assert numbers["cell-grouping-g#groups"]["sizes"] == [g["n"] for g in product.groups]


# --- new: an infinity on a binned axis that clamps is in the product's @na -----------------------------------------------------------------------


@needs_run
@pytest.mark.xfail(strict=True, reason="+inf under outside clamp: the product counts it in @na (n_no_value 15, cells_counted 2500); the script leaves it out (13, 2498)")
def test_finding_an_infinity_on_a_clamped_axis_is_in_the_na_level(script, store_path):
    subset = {"n": 2500, "seed": 2}
    measure = np.asarray(st.make_data(st.SEED).obs["measure"], dtype=float)[rows_of(subset)]
    assert int(np.sum(measure == np.inf)) == 2
    x = S("measure", method="equal_width", bins=2)
    spec, numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": x}}, subset)
    product = run_grid(store_path, "1d", [x], rows_of(subset))
    mine = numbers["cell-count-a#counts"]
    assert (mine["counts"], mine["cells_counted"]) == (np.asarray(product.counts).tolist(), product.n_counted)


# --- finding 4 and lane 10 B1/B7: visible by level id; old forms are named stops ---------------------------------------------------------------

P2 = [{"source": O("with_na")}, {"source": O("measure"), "binning": {"method": "equal_width", "bins": 2}}]


@needs_run
@pytest.mark.parametrize("visible, off", [
    ({"mode": "except", "keys": [["@na"]]}, [["@na"]]),
    ({"mode": "only", "keys": [["c:group_b"]]}, [["c:group_a"], ["c:group_c"], ["@na"]]),
])
def test_visible_by_level_id_turns_off_the_named_groups_and_the_count_drops_them(visible, off, script):
    spec, numbers, done = script(grouping([{"source": O("with_na")}], count=True, visible=visible))
    g = numbers["cell-grouping-g#groups"]
    assert [k for k, s in zip(g["keys"], g["shown"]) if not s] == off
    assert numbers["cell-count-a#counts"]["counts"] == [n for n, s in zip(g["sizes"], g["shown"]) if s]


@needs_run
def test_visible_only_with_two_factor_keys(script):
    visible = {"mode": "only", "keys": [["c:group_b", "bin:1"], ["@na", "bin:0"]]}
    spec, numbers, done = script(grouping(P2, count=True, visible=visible))
    g = numbers["cell-grouping-g#groups"]
    assert [k for k, s in zip(g["keys"], g["shown"]) if s] == visible["keys"]
    assert numbers["cell-count-a#counts"]["counts"] == [n for n, s in zip(g["sizes"], g["shown"]) if s]


@needs_run
@pytest.mark.parametrize("more, name", [({"visible": {"mode": "only"}}, "NoGroupShown"), ({"visible": {"mode": "only", "keys": []}}, "NoGroupShown"),
                                        ({"groupOverrides": [{"name": "group_a", "off": True, "key": ["c:group_a"]}]}, "OffByOverride")])
def test_an_old_or_empty_switch_is_a_named_stop_and_the_count_over_it_stops_too(more, name, script):
    spec, numbers, done = script(grouping([{"source": O("with_na")}], count=True, **more))
    assert stops(done)["cell-grouping-g#groups"] == name
    assert numbers["cell-grouping-g#groups"] is None and numbers["cell-count-a#counts"] is None


@needs_run
@pytest.mark.xfail(strict=True, reason="an unknown visible mode: the page drops the field (every group on); the script reads it as except")
def test_finding_an_unknown_visible_mode_turns_no_group_off(script):
    spec, numbers, done = script(grouping([{"source": O("with_na")}], count=True, visible={"mode": "hide", "keys": [["c:group_a"]]}))
    g = numbers["cell-grouping-g#groups"]
    assert g is None or all(g["shown"])


# --- finding 5: a numeric axis with no binning --------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("configs, node", [
    ({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": S("measure")}}, "cell-count-a#counts"),
    ({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("population"), "split": S("signed")}}, "cell-count-a#counts"),
    (grouping([{"source": O("measure")}], count=True), "cell-grouping-g#groups"),
])
def test_a_numeric_axis_with_no_binning_is_a_stop_and_downstream_stops(configs, node, script):
    spec, numbers, done = script(configs)
    assert numbers[node] is None and node in stops(done)
    if "cell-grouping-g#groups" in numbers:
        assert numbers["cell-count-a#counts"] is None
    # what the stop says: generic, not a named reason
    assert stops(done)[node] == "no value"


# --- findings 12 and 21: categorical axes and level ids against the product --------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("column", ["k_unused", "b", "icat", "fcat", "ucat", "bcat"])
def test_a_categorical_axis_counts_in_category_order_with_empty_categories_and_na(column, script, cats_path):
    x = S(column)
    spec, numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": x}}, None, store=cats_path, dataset=CATS)
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(run_grid(cats_path, "categorical", [x]).counts).tolist()


@needs_run
@pytest.mark.parametrize("column", ["k_unused", "b", "icat", "ucat", "bcat"])
def test_the_group_keys_are_the_products_level_ids_and_visible_matches_them(column, script, cats_path):
    product = run_groups(cats_path, [{"source": O(column)}], None, {"threshold": 1, "mode": "keep"})
    keys = [g["key"] for g in product.groups]
    off = keys[0]
    spec, numbers, done = script(grouping([{"source": O(column)}], count=True, visible={"mode": "except", "keys": [off]}), None, store=cats_path, dataset=CATS)
    g = numbers["cell-grouping-g#groups"]
    assert g["keys"] == keys and g["sizes"] == [x["n"] for x in product.groups]
    assert [k for k, s in zip(g["keys"], g["shown"]) if not s] == [off]
    assert numbers["cell-count-a#counts"]["counts"] == [x["n"] for x in product.groups[1:]]


@needs_run
@pytest.mark.xfail(strict=True, reason="a float category under 1e-4: the script's id is c:1e-05, the product's c:0.00001; a stored visible key never matches")
def test_finding_a_float_category_under_1e4_has_the_products_level_id(script, cats_path):
    product = run_groups(cats_path, [{"source": O("fcat")}], None, {"threshold": 1, "mode": "keep"})
    keys = [g["key"] for g in product.groups]
    assert ["c:0.00001"] in keys
    spec, numbers, done = script(grouping([{"source": O("fcat")}], count=True, visible={"mode": "except", "keys": [["c:0.00001"]]}), None,
                                 store=cats_path, dataset=CATS)
    g = numbers["cell-grouping-g#groups"]
    assert g["keys"] == keys
    assert numbers["cell-count-a#counts"]["counts"] == [x["n"] for x in product.groups if x["key"] != ["c:0.00001"]]


@needs_run
@pytest.mark.xfail(strict=True, reason="a nullable boolean column: the product groups it (c:false, c:true, @na); the script's --numbers crashes on pd.NA")
def test_finding_a_nullable_boolean_column_is_grouped_as_the_product(script, cats_path):
    product = run_groups(cats_path, [{"source": O("nb")}], None, {"threshold": 1, "mode": "keep"})
    spec, numbers, done = script(grouping([{"source": O("nb")}]), None, store=cats_path, dataset=CATS)
    assert done.returncode == 0, done.stderr[-600:]
    assert numbers["cell-grouping-g#groups"]["sizes"] == [g["n"] for g in product.groups]


@needs_run
@pytest.mark.xfail(strict=True, reason="a categorical axis over more than the level limit: the product keeps the occupied categories (or refuses); the script keeps all 300")
def test_finding_an_axis_over_more_categories_than_the_limit_is_the_products(script, store_path):
    subset = {"n": 150, "seed": 2}
    x = S("levels300")
    product = run_grid(store_path, "categorical", [x], rows_of(subset))
    assert product.refused is None and np.asarray(product.counts).size < 300
    spec, numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": x}}, subset)
    assert numbers["cell-count-a#counts"]["counts"] == np.asarray(product.counts).tolist()


@needs_run
@pytest.mark.xfail(strict=True, reason="a 2D split over 70 categories: the product refuses (too_many_levels, limit 8); the script counts 3 x 2 x 70")
def test_finding_a_split_the_product_refuses_is_not_computed(script, store_path):
    cfg = {"id": "cell-count-a", "version": 1, "mode": "hist2d", "x": S("measure", method="equal_width", bins=2),
           "y": S("signed", method="equal_width", bins=2), "split": S("levels70")}
    product = run_grid(store_path, "2d", [cfg["x"], cfg["y"], cfg["split"]], rows_of(SUB))
    assert product.refused is not None and product.refused["reason"] == "too_many_levels"
    spec, numbers, done = script({"cell-count-a": cfg})
    assert numbers["cell-count-a#counts"] is None
