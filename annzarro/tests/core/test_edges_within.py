"""Edges within the cells the factors above keep (design "Edges from"): ``binning.edges_within: "kept"``.

Checked against a numpy reference written here: for factor 2 (binned) under every population (``shown``, ``all``),
with and without a subset, over a factor 1 that leaves cells out in each of the ways the design's table lists. The
reference takes the cells that factor 1 keeps from ``grouping_store``'s brute-force partitioning, picks the population,
finds the edges with ``numpy.quantile`` and assigns the cells itself, so nothing here is the engine's own code.
"""
import json

import numpy as np
import pytest

from annzarro.core import cell_groups as cg
from annzarro.core import get_reader
from annzarro.tests.core import grouping_store as gs
from annzarro.tests.core.test_cell_groups import data, run, store, stores  # noqa: F401  (fixtures)

N = gs.N_OBS


def obs(key, **kw):
    return {"source": {"type": "obs", "key": key}, **kw}


def binned(key, method="equal_count", bins=4, **binning):
    return obs(key, binning={"method": method, "bins": bins, **binning})


# the first factors: how a cell can lose its group ---------------------------------------------------------

NESTED = {"partitionings": [obs("cell_type"), obs("condition")], "small": {"threshold": 40, "mode": "hide"}}
FIRST = {
    "unticked_level": obs("cell_type", levels=["c:B cell", "c:T cell"], rest="exclude"),
    "binned_nan": {**binned("pseudotime", bins=3), "rest": "exclude"},
    "nested_hidden_small": {"source": {"type": "cell-group", "recipe": NESTED}, "rest": "exclude"},
    "other_keeps": obs("cell_type", levels=["c:B cell", "c:T cell"], rest="other"),
    "member_keeps": obs("depth", member={"op": ">", "value": 2.0}),
}
#: the first factors that leave cells out of every group
LEAVES_OUT = ("unticked_level", "binned_nan", "nested_hidden_small")


def _levels_codes(first, rows):
    """``(level ids, code of each dataset cell)`` of the first factor over the cells ``rows``; -1 is in no group."""
    if "recipe" in first["source"]:
        ref = gs.reference_groups(data_(), first["source"]["recipe"]["partitionings"], rows, first["source"]["recipe"]["small"])
        ids = ["g:" + cg.group_key_json(g["key"]) for g in ref["groups"]]
        return ids, ref["codes"]
    levels, codes, _ = gs.ref_partition(data_(), {k: v for k, v in first.items() if k != "rest"} | ({"rest": first["rest"]} if "rest" in first else {}), rows)
    return levels, codes


def data_():
    return gs.make_data()


def reference(first, second, rows, edges_from, within):
    """``(groups {key: n}, edges, edges_n)`` of ``first`` then ``second`` (a binned obs column) over ``rows``."""
    rows_ = np.arange(N) if rows is None else np.asarray(rows)
    shown = np.zeros(N, dtype=bool)
    shown[rows_] = True
    pop = shown if edges_from == "shown" else np.ones(N, dtype=bool)
    ids, codes = _levels_codes(first, rows_)
    if within == "kept":
        if edges_from == "shown":
            keep = codes >= 0
        else:                                                    # all cells: what the first factor keeps with no subset
            keep = _levels_codes(first, np.arange(N))[1] >= 0
        pop = pop & keep
    b = second["binning"]
    v = data_().obs[second["source"]["key"]].to_numpy(dtype=np.float64)
    finite = np.isfinite(v)
    edges = gs._edges(v[pop & finite], b)
    interior = np.asarray(edges[1:-1])
    out = {}
    for r in np.flatnonzero(shown & (codes >= 0)):
        if not finite[r]:
            level = "@na"
        elif edges[0] == edges[-1]:
            level = "bin:0"
        else:
            level = f"bin:{int(np.searchsorted(interior, v[r], side='right'))}"
        key = (ids[codes[r]], level)
        out[key] = out.get(key, 0) + 1
    return out, edges, int((pop & finite).sum())


def groups_of(res):
    return {tuple(g["key"]): g["n"] for g in res.groups}


def check(store, first, second, rows, edges_from, within):
    second = {**second, "binning": {**second["binning"], "edges_from": edges_from}}
    if within == "kept":
        second["binning"]["edges_within"] = "kept"
    res = run(store, [first, second], rows)
    assert res.refused is None, res.refused
    want, edges, edges_n = reference(first, second, rows, edges_from, within)
    p = res.partitionings[1]
    np.testing.assert_allclose(p["edges"], edges, rtol=1e-12)
    assert p["edges_n"] == edges_n and p["edges_from"] == edges_from
    assert groups_of(res) == want
    return res, p


@pytest.mark.parametrize("name", list(FIRST))
@pytest.mark.parametrize("rows", [None, "third"])
@pytest.mark.parametrize("within", ["population", "kept"])
@pytest.mark.parametrize("method", ["equal_count", "equal_width"])
def test_the_edges_come_from_the_cells_the_first_factor_keeps_and_nothing_else_changes(store, name, rows, within, method):
    rows = gs.SHOWN_THIRD if rows == "third" else None
    res, p = check(store, FIRST[name], binned("score", method, 4), rows, "shown", within)
    # the reply says it only when a factor above could leave cells out and the check is on
    assert ("edges_within" in p) == (within == "kept" and name in LEAVES_OUT)


@pytest.mark.parametrize("name", ["binned_nan", "unticked_level"])
def test_the_pseudotime_with_ties_and_missing_values_is_cut_over_the_kept_cells(store, name):
    check(store, FIRST[name], binned("pseudotime", "equal_count", 5), None, "shown", "kept")
    check(store, FIRST[name], binned("pseudotime", "equal_count", 5), gs.SHOWN_THIRD, "shown", "kept")


def test_the_kept_cells_are_cut_into_bins_that_are_equal_to_within_one(store):
    first = FIRST["unticked_level"]
    res = run(store, [first, binned("score", bins=5, edges_within="kept", edges_from="shown")], None)
    kept = int((gs.make_data().obs["cell_type"].isin(["B cell", "T cell"])).sum())
    counts = [lv["n"] for lv in res.partitionings[1]["levels"] if lv["id"].startswith("bin:")]
    assert sum(counts) == kept and max(counts) - min(counts) <= 1, counts
    assert res.partitionings[1]["edges_n"] == kept


def test_the_order_is_the_feature_a_factor_above_the_one_that_leaves_cells_out_has_the_whole_population(store):
    second = binned("score", bins=4, edges_within="kept", edges_from="shown")
    swapped = run(store, [second, FIRST["unticked_level"]], None)
    plain = run(store, [binned("score", bins=4, edges_from="shown"), FIRST["unticked_level"]], None)
    assert swapped.partitionings[0]["edges"] == plain.partitionings[0]["edges"]
    assert "edges_within" not in swapped.partitionings[0], "the first factor has no factor above: the check has no effect"
    assert groups_of(swapped) == groups_of(plain)


def test_with_no_factor_above_leaving_cells_out_kept_reads_and_gives_exactly_what_population_does(store):
    def one(within):
        told = []
        part = {"source": {"type": "layer", "key": "logged", "column": gs.gene(5)},
                "binning": {"method": "equal_count", "bins": 4, "edges_from": "shown", **({"edges_within": "kept"} if within else {})}}
        parts = [FIRST["other_keeps"], part]
        req = cg.parse_request({"shape": "grouping", "partitionings": parts})
        plan = cg.plan(get_reader(store), store, req)
        res = [p for e, p in cg.compute(plan, gs.SHOWN_THIRD, on_entries=told.append) if e == "result"][0]
        return res, sum(told)
    a, read_a = one(False)
    b, read_b = one(True)
    assert read_a == read_b and read_a > 0
    assert np.array_equal(a.codes, b.codes) and a.groups == b.groups
    assert a.partitionings[1]["edges"] == b.partitionings[1]["edges"] and "edges_within" not in b.partitionings[1]


def test_a_cell_in_no_group_so_far_has_no_level_in_the_kept_factor_and_its_counts_are_the_kept_cells(store):
    res = run(store, [FIRST["unticked_level"], binned("score", bins=3, edges_within="kept", edges_from="shown", )], None,
              want={"codes": True})
    p = res.partitionings[1]
    assert sum(lv["n"] for lv in p["levels"]) == res.n_grouped
    assert p["n_no_value"] == 0


def test_the_cache_key_follows_edges_within(store):
    base = [FIRST["unticked_level"], binned("score", bins=3, edges_from="shown")]
    kept = json.loads(json.dumps(base))
    kept[1]["binning"]["edges_within"] = "kept"
    key = lambda parts: cg.plan(get_reader(store), store, cg.parse_request({"shape": "grouping", "partitionings": parts})).cache_key
    assert key(base) != key(kept)


@pytest.mark.parametrize("slab", [7, 400, 5000])
@pytest.mark.parametrize("narrow,table", [(cg._NARROW_MAX, cg._TABLE_MAX), (40, cg._TABLE_MAX), (2, 3), (300, 1)])
def test_the_mask_is_current_between_folds_on_every_path_of_the_intersection(store, monkeypatch, slab, narrow, table):
    """Section 13 of the design: ``fold.codes`` is the running intersection after each fold, whether the code space is
    narrow, widened through a table or through sorting, or compacted; and whatever the slab size."""
    monkeypatch.setattr(cg.cs, "SLAB_ROWS", slab)
    monkeypatch.setattr(cg, "_NARROW_MAX", narrow)
    monkeypatch.setattr(cg, "_TABLE_MAX", table)
    first = [obs("sample"), obs("condition"), obs("cell_type", levels=["c:B cell", "c:T cell"], rest="exclude")]
    second = binned("score", bins=5, edges_from="shown", edges_within="kept")
    for rows in (None, gs.SHOWN_THIRD):
        res = run(store, [*first, second], rows)
        v = gs.make_data().obs
        shown = np.arange(N) if rows is None else np.asarray(rows)
        keep = np.zeros(N, dtype=bool)
        keep[shown] = v["cell_type"].isin(["B cell", "T cell"]).to_numpy()[shown]
        want = gs._edges(v["score"].to_numpy(dtype=np.float64)[keep], second["binning"])
        np.testing.assert_allclose(res.partitionings[3]["edges"], want, rtol=1e-12)
        assert res.partitionings[3]["edges_n"] == int(keep.sum()) and res.n_grouped == int(keep.sum())
