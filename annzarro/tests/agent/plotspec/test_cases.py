"""The fixture store and the panel sets of the plot specification (design-0100-plot-spec.md section 7).

Each property of the store is proved on the data with numpy alone (``PROVERS``), each case's ``exercises`` names only properties that exist,
each property is needed by some case, every document passes ``check_document`` with the store's facts (D1 as the tool refuses it today), and
the product is run once for each case kind to show the edge is reached.
"""
import json
import logging
import re

import numpy as np
import pytest

from annzarro.agent.check import DatasetFacts, check_document
from annzarro.core import binning as bn
from annzarro.core import cell_grid as cgr
from annzarro.core import get_reader
from annzarro.tests import store_cache, zarr_compat
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st

NINE = ["embedding_gene", "embedding_masked", "histogram_numeric", "equal_count_and_log", "bar_split", "grouping_mixed",
        "dots_signature", "signature_score", "linked_panels"]
REFUSED = {"d1_filtered": ["reference_loop"]}     # what check says of D1 (section 5): the shown table is no loop by elements, the filtered one is


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("plotspec") / "store.zarr")


@pytest.fixture(scope="module")
def facts(path):
    return DatasetFacts.read(path)


def column(data, name):
    return data.obs[name].to_numpy(dtype=np.float64)


def binning_of(method, bins, **kw):
    return bn.parse({"method": method, "bins": bins, **kw}, numeric=True)


def edges_of(values, method="equal_width", bins=4, **kw):
    return bn.edges(lambda: [np.asarray(values, dtype=np.float64)], binning_of(method, bins, **kw))


def level_of(values, edges, v):
    """The level ``bn.assign`` gives the first cell holding ``v``."""
    values = np.asarray(values, dtype=np.float64)
    return int(bn.assign(values, edges)[np.flatnonzero(values == v)[0]])


# ---------------------------------------------------------------------------------------------- the proofs, one for each property

def prove_embedding(data):
    umap = data.obsm["X_umap"]
    assert umap.shape == (st.N_OBS, 2) and np.isfinite(umap).all() and umap.std(axis=0).min() > 0


def prove_subset(data):
    rows = st.fixture_subset()
    assert rows.size == st.SUBSET_N < st.N_OBS and np.array_equal(rows, np.unique(rows)) and rows.min() >= 0 and rows.max() < st.N_OBS
    assert np.array_equal(rows, st.fixture_subset()) and not np.array_equal(rows, st.fixture_subset(seed=st.SUBSET_SEED + 1))


def prove_edge_inner(data):
    x = column(data, "measure")
    for zero_bin, want in ((False, [0, 25, 50, 75, 100]), (True, [20, 40, 60, 80, 100])):
        e = edges_of(x, zero_bin=zero_bin)
        assert list(e.edges) == want, (zero_bin, e.edges)
        offset = 1 if zero_bin else 0
        for v in want[1:-1]:                                    # a value exactly on each inner edge: the upper bin takes it
            assert (x == v).sum() >= 1
            here = np.searchsorted(e.edges, v, side="right") - 1
            assert level_of(x, e, v) == here + offset and here != np.searchsorted(e.edges, v, side="left") - 1


def prove_edge_max(data):
    x = column(data, "measure")
    for zero_bin in (False, True):
        e = edges_of(x, zero_bin=zero_bin)
        top = e.n_levels - 1
        assert x[np.isfinite(x)].max() == e.edges[-1] == 100.0 and (x == 100.0).sum() >= 2
        assert level_of(x, e, 100.0) == top                     # the last bin is closed above


def prove_zeros(data):
    x = column(data, "measure")
    assert (x == 0).sum() >= 0.2 * st.N_OBS and (x > 0).sum() > 0 and x[x > 0].min() == 20.0


def prove_nan(data):
    x = column(data, "measure")
    assert np.isnan(x).sum() >= 10
    assert (bn.assign(x, edges_of(x))[np.isnan(x)] == bn.NO_LEVEL).all()


def prove_infinity(data):
    x = column(data, "measure")
    assert np.isposinf(x).sum() >= 1
    assert (bn.assign(x, edges_of(x))[np.isinf(x)] == bn.NO_LEVEL).all() and np.isfinite(x).sum() < x.size


def prove_log_nonpositive(data):
    x = column(data, "signed")
    assert (x < 0).sum() > 100 and (x == 0).sum() >= 1 and (x > 0).sum() > 100
    e = edges_of(x, "log", 4)
    assert (bn.assign(x, e)[x <= 0] == bn.NO_LEVEL).all() and (bn.assign(x, e)[x > 0] != bn.NO_LEVEL).all()


def prove_edges_merge(data):
    x = column(data, "ties")
    brute = np.quantile(x, [i / 4 for i in range(5)])
    assert len(np.unique(brute)) < len(brute)                   # equal edges
    e = edges_of(x, "equal_count", 4)
    assert e.n_bins < 4 and list(e.edges) == sorted(set(brute.tolist()))


def counts_of(data, name):
    col = data.obs[name]
    return col.value_counts(sort=False)


def prove_levels_over_palette(data):
    col = data.obs["levels70"]
    assert col.nunique() == len(col.cat.categories) == 70 > st.PALETTE_LEVELS


def prove_levels_300(data):
    col = data.obs["levels300"]
    assert col.nunique() == len(col.cat.categories) == 300 > st.LEVELS_LISTED


def prove_level_one_cell(data):
    counts = counts_of(data, "rare")
    assert (counts == 1).sum() == 1 and counts.min() == 1 and counts.sum() == st.N_OBS


def prove_missing_values(data):
    col = data.obs["with_na"]
    assert 100 <= col.isna().sum() < st.N_OBS // 2 and col.nunique() >= 2


def prove_bin_7919(data):
    x = column(data, "weights")
    e = edges_of(x)
    levels = bn.assign(x, e)
    assert (levels == 0).sum() == 7919 == int(np.histogram(x, bins=e.edges)[0][0])
    assert (np.diff(e.edges) > 0).all() and (np.histogram(x, bins=e.edges)[0] > 0).all()


def prove_max_1234_5(data):
    x = column(data, "weights")
    assert x.max() == 1234.5 == edges_of(x).edges[-1] and (x == 1234.5).sum() >= 1
    # no other number of the store is one of these two, so a reply holding either one came from this column
    for name in data.obs.columns:
        col = data.obs[name]
        if name == "weights":
            continue
        if col.dtype.name == "category":
            assert 7919 not in set(col.value_counts().tolist()), name
        else:
            v = col.to_numpy(dtype=np.float64)
            assert not (v == 1234.5).any() and not (v == 7919).any(), name
            finite = v[np.isfinite(v)]
            if finite.size and finite.min() < finite.max():
                assert 7919 not in set(np.histogram(finite, bins=edges_of(v).edges)[0].tolist()), name
    for arr in (data.x, data.counts):
        assert not (arr == 1234.5).any() and not (arr == 7919).any()


def prove_share_bases(data):
    """The six share bases give different shares on the store: x, split and all over a bar's x and split; row, column and total over a heatmap's."""
    import pandas as pd
    pop, na = data.obs["population"], data.obs["with_na"]
    kept = np.where(na.isna(), "@na", np.where(na == "group_a", "group_a", "@other"))        # the x of the bar case: one kept level, the rest, the missing
    bar = pd.crosstab(kept, pop).to_numpy(float)
    heat = pd.crosstab(na.astype(object).fillna("@na"), pop).to_numpy(float)
    for table, shares in ((bar, {"all": bar / bar.sum(), "x": bar / bar.sum(axis=1, keepdims=True), "split": bar / bar.sum(axis=0, keepdims=True)}),
                          (heat, {"total": heat / heat.sum(), "row": heat / heat.sum(axis=1, keepdims=True), "column": heat / heat.sum(axis=0, keepdims=True)})):
        names = sorted(shares)
        assert table.shape[0] >= 3 and table.min() > 0
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                assert not np.allclose(shares[a], shares[b]), (a, b)


def prove_value_at_threshold(data):
    """Cells exactly at the threshold of the fraction-above measure (50): ``>`` and ``>=`` count different cells."""
    x = column(data, "measure")
    assert (x == 50.0).sum() >= 1 and (x > 50.0).sum() != (x >= 50.0).sum()


def prove_outside_range(data):
    """A range inside the data (30 to 70) leaves finite values outside it on both sides."""
    x = column(data, "measure")
    assert (x[np.isfinite(x)] < 30.0).sum() > 100 and (x[np.isfinite(x)] > 70.0).sum() > 100 and (x == 30.0).sum() == 0


def prove_gene_zeros(data):
    j = data.var_names.index(st.SIGNATURE["up"][0])
    assert (data.counts[:, j] == 0).mean() > 0.2 and (data.counts[:, j] > 0).any()
    assert (data.x[:, j] == 0).sum() == (data.counts[:, j] == 0).sum()


def prove_signature_up_down(data):
    pop = data.obs["population"].to_numpy()
    cols = lambda names: [data.var_names.index(g) for g in names]
    up, down = data.x[:, cols(st.SIGNATURE["up"])], data.x[:, cols(st.SIGNATURE["down"])]
    a, c = pop == "group_a", pop == "group_c"
    assert up[a].mean() > 1.5 * up[c].mean() and down[a].mean() * 1.5 < down[c].mean()


def prove_signature_constant(data):
    col = data.x[:, data.var_names.index(st.SIGNATURE["constant"])]
    assert col.min() == col.max() and np.isfinite(col).all()


def prove_signature_non_finite(data):
    j = data.var_names.index(st.SIGNATURE["non_finite"])
    assert (~np.isfinite(data.x[:, j])).sum() == 1
    assert np.isfinite(np.delete(data.x, j, axis=1)).all()


PROVERS = {name[len("prove_"):]: fn for name, fn in list(globals().items()) if name.startswith("prove_")}


def test_every_property_has_a_proof_and_a_proof_has_a_property():
    assert set(PROVERS) == set(st.PROPERTIES) and len(st.PROPERTIES) == len(set(st.PROPERTIES))


@pytest.mark.parametrize("name", st.PROPERTIES)
def test_the_store_holds_the_property_by_construction(data, name):
    PROVERS[name](data)


def test_every_property_is_needed_by_a_case_and_a_case_names_only_properties():
    used = [p for case in cs.CASES for p in case["exercises"]]
    assert set(used) <= set(st.PROPERTIES), sorted(set(used) - set(st.PROPERTIES))
    assert set(st.PROPERTIES) <= set(used), sorted(set(st.PROPERTIES) - set(used))


# ---------------------------------------------------------------------------------------------- the store

def test_two_builds_of_one_seed_give_the_same_arrays_and_another_seed_does_not():
    one, two = st.array_hashes(st.build_data(st.SEED)), st.array_hashes(st.build_data(st.SEED))
    assert one == two and len(one) > 10
    other = st.array_hashes(st.build_data(st.SEED + 1))
    assert other["obs/measure"] != one["obs/measure"] and other["x"] != one["x"]


def test_two_stores_written_from_one_seed_hold_the_same_bytes(tmp_path, monkeypatch):
    monkeypatch.delenv(store_cache.ENV, raising=False)           # the run's store cache would hand both paths one build
    def files(p):
        return {str(f.relative_to(p)): f.read_bytes() for f in sorted(p.rglob("*")) if f.is_file()}
    a, b, c = tmp_path / "a.zarr", tmp_path / "b.zarr", tmp_path / "c.zarr"
    st.make_store(a), st.make_store(b)
    st._write_store(c, "csc", st.build_data(st.SEED + 1))
    assert files(a) == files(b) and len(files(a)) > 20
    assert files(a) != files(c)                                  # the comparison can fail


def test_the_store_has_the_shape_and_the_invented_names(data, path):
    assert data.x.shape == data.counts.shape == (9000, 40) and data.obsm["X_umap"].shape == (9000, 2)
    assert all(re.fullmatch(r"gene_\d\d", g) for g in data.var_names) and len(set(data.var_names)) == 40
    assert all(re.fullmatch(r"cell_\d{4}", c) for c in data.obs_names)
    labels = {str(v) for name in data.obs.columns if data.obs[name].dtype.name == "category" for v in data.obs[name].cat.categories}
    assert all(re.fullmatch(r"group_[a-z]+|singleton|level_\d+", v) for v in labels), sorted(labels)[:5]


def test_the_store_opens_with_the_reader_and_holds_the_data(data, path):
    reader = get_reader(path)
    assert len(reader.get_cell_gene_names(path, "cells")) == 9000
    assert list(reader.get_cell_gene_names(path, "genes")) == data.var_names
    root = zarr_compat.open_group(path, mode="r")
    stored = np.asarray(root["obs"]["weights"][:])
    assert np.array_equal(stored, column(data, "weights"))
    assert np.array_equal(np.asarray(root["obsm"]["X_umap"][:]), data.obsm["X_umap"])


def test_the_store_builds_in_under_five_seconds(tmp_path, monkeypatch):
    import time
    monkeypatch.delenv(store_cache.ENV, raising=False)           # a build, never a copy of the run's cached one
    st.make_data.cache_clear()
    t0 = time.perf_counter()
    st.make_store(tmp_path / "t.zarr")
    assert time.perf_counter() - t0 < 5.0


# ---------------------------------------------------------------------------------------------- the documents

def test_the_cases_are_the_nine_of_the_table_then_d1_and_the_sets_of_tests_4_and_11():
    names = [c["name"] for c in cs.CASES]
    assert names[:9] == NINE and names[9:] == ["d1_shown", "d1_filtered", "panels_24", "grid_64", "top_level_factor"] and len(set(names)) == len(names)
    assert all(set(c) == {"name", "document", "exercises"} and isinstance(c["exercises"], list) for c in cs.CASES)


def case_named(name):
    found = [c for c in cs.CASES if c["name"] == name]
    assert len(found) == 1, f"no case {name!r}"
    return found[0]


def errors(case, facts):
    return [f["code"] for f in check_document(case["document"], facts).findings if f["level"] == "error"]


@pytest.mark.parametrize("name", NINE + ["d1_shown", "d1_filtered", "panels_24", "grid_64", "top_level_factor"])
def test_a_document_passes_check_with_the_stores_facts_and_only_the_filtered_d1_is_refused(facts, name):
    assert errors(case_named(name), facts) == REFUSED.get(name, [])


def panels(case):
    return case["document"]["view"]["layout"]["panelConfigs"]


def test_d1_is_the_table_that_shows_a_grouping_of_its_own_rows_and_filtered_it_filters_on_that_column():
    shown, filtered = (case_named(n) for n in ("d1_shown", "d1_filtered"))
    table = lambda c: next(v for k, v in panels(c).items() if k.startswith("cell-table"))
    assert any(col.get("type") == "cell-group" for col in table(shown)["columns"]) and not table(shown).get("searchBuilderConfig")
    assert "cell-group_" in json.dumps(table(filtered)["searchBuilderConfig"])
    assert any(p["partitionings"][0]["source"]["type"] == "table" for k, p in panels(shown).items() if k.startswith("cell-grouping"))


def test_bar_split_claims_the_edges_of_its_measure_panels():
    assert {"nan", "infinity", "value_at_threshold"} <= set(case_named("bar_split")["exercises"])
    assert {"outside_range"} <= set(case_named("histogram_numeric")["exercises"])


def test_bar_split_has_a_panel_for_each_of_the_six_share_bases():
    bases = sorted(c["value"]["of"] for c in panels(case_named("bar_split")).values() if c.get("value", {}).get("kind") == "share")
    assert bases == sorted(["all", "x", "split", "row", "column", "total"])


def test_the_large_sets_are_what_tests_4_and_11_say(data):
    big = case_named("panels_24")
    assert len(panels(big)) == 24
    grid = case_named("grid_64")
    (count,) = panels(grid).values()
    assert count["id"].startswith("cell-count") and count["x"]["binning"]["bins"] == count["y"]["binning"]["bins"] == 64


def test_the_fixture_subset_is_what_the_product_resolves_for_the_cases_subset_on_the_store(path):
    from annzarro.core import subset as sb
    spec = sb.parse_spec(case_named("embedding_gene")["document"]["view"]["subset"])
    resolved = sb.get_subset(get_reader(path), path, spec).indices
    assert resolved.size == st.SUBSET_N and np.array_equal(resolved, st.fixture_subset())
    assert not np.array_equal(resolved, np.sort(np.random.default_rng(st.SUBSET_SEED).choice(st.N_OBS, st.SUBSET_N, replace=False)))


def test_the_subset_of_a_case_is_the_stores_seeded_subset():
    case = case_named("embedding_gene")
    assert case["document"]["view"]["subset"] == {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}


# ---------------------------------------------------------------------------------------------- the product, once for each case kind

def grid(path, mode, parts, **kw):
    request = cgr.parse_request({"shape": "grid", "mode": mode, "partitionings": parts, **kw})
    events = list(cgr.compute(cgr.plan(get_reader(path), path, request)))
    assert [e for e, _ in events][-1] == "result" and {e for e, _ in events[:-1]} <= {"progress"}
    head, blocks = events[-1][1].to_reply()
    return head, dict(blocks)


def partition(axis):
    """A Cell Count panel's axis (or a grouping's partitioning) as the grid's partitioning: its source, the levels kept and the binning, as written."""
    source = dict(axis["source"])
    keep = {k: v for k, v in {**{k: source.pop(k) for k in ("levels", "unticked", "rest") if k in source},
                              **{k: axis[k] for k in ("levels", "unticked", "rest") if k in axis}}.items()}
    return {"source": source, **keep, **({"binning": axis["binning"]} if "binning" in axis else {})}


def panel_of(name, panel_id):
    found = panels(case_named(name)).get(panel_id)
    assert found is not None, f"{name} has no panel {panel_id}"
    return found


def test_the_histogram_case_reaches_the_edge_and_the_last_bin(data, path):
    x = column(data, "measure")
    head, blocks = grid(path, "1d", [partition(panel_of("histogram_numeric", "cell-count-a")["x"])])
    axis = head["axes"][0]
    assert axis["edges"] == [0.0, 25.0, 50.0, 75.0, 100.0]
    assert axis["levels"][-1] == "@na" and len(axis["levels"]) == 5          # the NaN cells have a level of their own, last
    got = blocks["counts"].tolist()
    finite = x[np.isfinite(x)]
    assert got.pop() == int(np.isnan(x).sum())
    want = np.histogram(finite, bins=axis["edges"])[0].tolist()
    assert got == want and head["n_counted"] == finite.size + np.isnan(x).sum()
    # what the reply says of the cells with no value: NaN and the infinities (counted outside the range, above), and the zeros
    assert axis["n_no_value"] == int((~np.isfinite(x)).sum()) == 43 and axis["n_outside"] == [0, int(np.isposinf(x).sum())]
    assert axis["n_zero"] == int((x == 0).sum()) and axis["edges_n"] == finite.size
    lower_closed = np.bincount(np.clip(np.searchsorted(axis["edges"], finite, side="left") - 1, 0, 3), minlength=4).tolist()
    assert got != lower_closed                                   # the mutation the case exists for: a value on an edge goes up
    assert got[2] >= (x == 50.0).sum() and got[3] >= (x == 100.0).sum()


def test_a_range_inside_the_data_counts_the_finite_values_outside_it_below_and_above(data, path):
    x = column(data, "measure")
    panel = panel_of("histogram_numeric", "cell-count-d")
    head, blocks = grid(path, "1d", [partition(panel["x"])])
    axis = head["axes"][0]
    assert axis["edges"] == [30.0, 40.0, 50.0, 60.0, 70.0] and axis["range"] == [30.0, 70.0]
    finite = x[np.isfinite(x)]
    assert axis["n_outside"] == [int((finite < 30).sum()), int((finite > 70).sum()) + int(np.isposinf(x).sum())]
    inside = finite[(finite >= 30) & (finite <= 70)]
    assert blocks["counts"].tolist()[:4] == np.histogram(inside, bins=axis["edges"])[0].tolist() and head["n_counted"] == inside.size + np.isnan(x).sum()


def test_the_zero_bin_variant_takes_the_zeros_apart_and_edges_come_from_the_rest(data, path):
    x = column(data, "measure")
    head, blocks = grid(path, "1d", [partition(panel_of("histogram_numeric", "cell-count-b")["x"])])
    assert head["axes"][0]["edges"] == [20.0, 40.0, 60.0, 80.0, 100.0]
    assert head["axes"][0]["levels"][0] == "@zero" and blocks["counts"][0] == (x == 0).sum()


def test_a_grid_of_64_by_64_is_one_block_of_4096_counts(path):
    panel = panel_of("grid_64", "cell-count-a")
    head, blocks = grid(path, panel["mode"].replace("hist2d", "2d"), [partition(panel["x"]), partition(panel["y"])])
    assert [len(a["levels"]) for a in head["axes"]] == [64, 64] and blocks["counts"].size == 4096


def test_the_categorical_case_counts_the_missing_cells_apart(data, path):
    panel = panel_of("bar_split", "cell-count-i")                  # a heatmap of with_na by population
    head, blocks = grid(path, "categorical", [partition(panel["x"]), partition(panel["y"])])
    assert head["axes"][1]["levels"][-1] == "@na"
    counts = blocks["counts"].reshape([len(a["levels"]) for a in head["axes"]])
    assert counts[:, -1].sum() == int(data.obs["with_na"].isna().sum()) and counts.sum() == st.N_OBS


def test_the_grouping_case_collects_the_one_cell_level_and_leaves_the_cells_with_no_value_in_no_group(data, path):
    from annzarro.core import cell_groups as cg
    panel = panel_of("grouping_mixed", "cell-grouping-a")
    request = cg.parse_request({"shape": "grouping", "partitionings": [partition(p) for p in panel["partitionings"]], "small": panel["small"]})
    events = list(cg.compute(cg.plan(get_reader(path), path, request), None))
    assert [e for e, _ in events][-1] == "result"
    result = events[-1][1]
    assert result.refused is None
    x = column(data, "measure")
    one = np.flatnonzero(data.obs["rare"].to_numpy() == "singleton")
    assert one.size == 1 and np.isfinite(x[one[0]])               # its group is the smallest there is, so it is collected
    keys = {tuple(g["key"]): g for g in result.groups}
    assert [g["n"] for g in result.groups if g["key"] == ["@small"]] == [1]
    assert not any("c:singleton" in k for k in keys)
    assert int((result.codes == 0xFF).sum()) == int((~np.isfinite(x)).sum()) == 43 and result.n_grouped == st.N_OBS - 43
    assert len(result.groups) == 13                                # 3 levels x (the zero bin and 3 bins), then @small
