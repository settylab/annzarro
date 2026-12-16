"""The evaluator of the family cellplot (colour, mask, colour range, draw order, table rows): its numbers equal the reference functions
(``annzarro/agent/plotspec/reference/page.py``, ``rows.py``) called by hand on the data read from the store's numpy arrays, never through the evaluator.

Three panel sets: ``embedding_gene`` (a subset, a log colour of a gene with zeros, one locked bound, the draw order), ``embedding_masked`` (a
table filter that removes the other points, hide NaN, a grouping as the colour: 70 levels, more than the palette) and ``measure_table`` (a subset,
a table on a number column, a numerical colour with NaN and an infinity). One mutation of each evaluator function is shown to fail the check.

The subset and the grouping have no evaluator in this lane's tree: the tests give them as the product's own values (``fixture_subset`` is what the
product resolves, test_cases.py) and as the joint codes of the two columns. ``view#focus.gene`` is no node of the specification; the helper
leaves it out of ``order`` (a framework point of the report).
"""
import math
import time

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators import cellplot
from annzarro.agent.plotspec.reference import page, rows as ref_rows
from annzarro.core import get_reader
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

# the reference functions as they are now: a mutation of the evaluator's module never reaches the expectations
REF_LOG, REF_DOMAIN, REF_DROP, REF_ORDER, REF_ROWS = page.log_color_values, page.color_domain, page.drawn_points, page.draw_order, ref_rows.table_rows
REAL_READ = getattr(cellplot, "_read", None)


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("cellplot") / "store.zarr")


def measure_table():
    table = {"id": "cell-table-a", "columns": [{"type": "obs", "key": "measure"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": {"logic": "AND", "criteria": [{"condition": ">", "data": "measure", "origData": "obs_measure_main", "type": "num", "value": ["90"]}]}}
    plot = {"id": "cell-plot-b", **cs.umap(color={"type": "obs", "key": "measure"}), "tableFilter": "cell-table-a", "removeNonTableEntries": True,
            "hideNaN": True}
    return cs.case("measure_table", {"cell-table-a": table, "cell-plot-b": plot}, ["embedding", "subset", "nan", "infinity"],
                   subset={"n": st.SUBSET_N, "seed": st.SUBSET_SEED})


def measure_grey():
    """The same table, the other points kept and drawn grey (no ``removeNonTableEntries``)."""
    case = measure_table()
    case["document"]["view"]["layout"]["panelConfigs"]["cell-plot-b"]["removeNonTableEntries"] = False
    return {**case, "name": "measure_grey"}


DOCS = {"embedding_gene": cs.embedding_gene(), "embedding_masked": cs.embedding_masked(), "measure_table": measure_table(), "measure_grey": measure_grey()}


def joint_codes(data):
    """The stand-in for ``groups.build`` of cell-grouping-b: the joint level of the two factors, -1 where the second has no value."""
    a = data.obs["levels70"].cat.codes.to_numpy().astype(np.int64)
    b = data.obs["with_na"].cat.codes.to_numpy().astype(np.int64)
    return np.where(b < 0, -1, a * 4 + b).astype(np.int32)


def evaluated(name, path, data, **kw):
    """The case's answer with the subset and the grouping given as the product's values."""
    case = DOCS[name]
    spec = build(case["document"], dataset=nh.DATASET)
    spec["order"] = [i for i in spec["order"] if i in spec["nodes"] or i == ev.SUBSET]
    subset = st.fixture_subset() if case["document"]["view"].get("subset") else None

    def subset_rule(ctx, node_id, node, step):
        ctx.rows = subset
        return {}

    def groups_rule(ctx, node_id, node, step):
        codes = joint_codes(data)
        codes = codes if ctx.rows is None else codes[ctx.rows]
        return {"codes": codes, "groups": [f"g{i}" for i in range(int(codes.max()) + 1)]}

    saved = dict(ev.EVALUATORS)
    ev.EVALUATORS.update({"subset.rank": subset_rule, "groups.build": groups_rule})
    try:
        kw.setdefault("strict", True)
        return ev.evaluate(spec, case["document"], lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, **kw)
    finally:
        ev.EVALUATORS.clear()
        ev.EVALUATORS.update(saved)


# ------------------------------------------------------------------------------------------------ what the product computes, by hand

def table_points(data, rows):
    """The shown cells' columns the plots read: x, y, the measure, the population, the groups codes (None: every cell)."""
    pick = (lambda a: a) if rows is None else (lambda a: a[rows])
    umap = data.obsm["X_umap"]
    return {"x": pick(umap[:, 0]), "y": pick(umap[:, 1]), "measure": pick(data.obs["measure"].to_numpy(dtype=np.float32)),
            "population": pick(data.obs["population"].astype(str).to_numpy()), "codes": pick(joint_codes(data)),
            "gene": pick(data.x[:, 0])}


def expect_gene(data):
    p = table_points(data, st.fixture_subset())
    logv, floor = REF_LOG(p["gene"].astype(np.float64), 0.5)
    dropped = REF_DROP(p["x"], p["y"], None, logv, "numerical", False, False, 0.5, None)
    apart = REF_DROP(p["x"], p["y"], None, logv, "numerical", False, False, 0.5, None)
    lo, hi = REF_DOMAIN(logv, color_min=0.5, color_max=None, locked=True, center=False, hide_outliers=False, log=True, units="data",
                        first_load=True, locked_limits=None, keep=apart["mask"])
    order = REF_ORDER(logv[dropped["mask"]], scale=None, centred=False, color_min=math.log10(0.5), color_max=None, by_color=True, three_d=False)
    n = len(p["x"])
    return {("cell-plot-a#rows", "table.filter", "passing"): nh.held("int", n),
            ("cell-plot-a#rows", "table.filter", "rows"): nh.held("cells:int64", np.arange(n, dtype=np.int64)),
            ("cell-plot-a#color", "color.log10", "floor"): nh.held("float32", floor),
            **{("cell-plot-a#mask", "points.drop", k): nh.held("int", dropped[k]) for k in ("drawn", "no_xyz", "no_color", "outliers")},
            ("cell-plot-a#colorScale", "color.domain", "lo"): nh.held("float32", lo),
            ("cell-plot-a#colorScale", "color.domain", "hi"): nh.held("float32", hi),
            ("cell-plot-a#draw", "draw.order", "order"): nh.held("cells:int64", order)}


def expect_masked(data):
    p = table_points(data, None)
    pop = data.obs["population"].astype(str).to_numpy()
    in_table = np.flatnonzero(pop == "group_a")                              # numpy alone
    columns = [{"key": "obs_population_main", "title": "population", "type": "string", "values": pop.tolist()}]
    by_hand = REF_ROWS(len(pop), columns, cs.rows_where("population", "group_a"))
    assert np.array_equal(in_table, by_hand)
    colour = np.array([None if c < 0 else int(c) for c in p["codes"][in_table]], dtype=object)
    dropped = REF_DROP(p["x"][in_table], p["y"][in_table], None, colour, "categorical", True, False, None, None)
    assert dropped["drawn"] == int(np.count_nonzero(p["codes"][in_table] >= 0)) and dropped["no_color"] == int(np.count_nonzero(p["codes"][in_table] < 0))
    out = {("cell-table-a#filter", "table.filter", "passing"): nh.held("int", in_table.size),
           ("cell-table-a#filter", "table.filter", "rows"): nh.held("cells:int64", in_table),
           ("cell-plot-c#rows", "table.filter", "passing"): nh.held("int", in_table.size),
           ("cell-plot-c#rows", "table.filter", "rows"): nh.held("cells:int64", in_table)}
    out.update({("cell-plot-c#mask", "points.drop", k): nh.held("int", dropped[k]) for k in ("drawn", "no_xyz", "no_color", "outliers")})
    return out


def expect_measure(data):
    p = table_points(data, st.fixture_subset())
    c = p["measure"].astype(np.float64)
    t = np.flatnonzero(p["measure"] > 90)                                     # numpy alone: the table keeps the cells above 90
    full = np.zeros(len(c), dtype=bool)
    on = REF_DROP(p["x"][t], p["y"][t], None, c[t], "numerical", True, False, None, None)
    full[t] = on["mask"]
    lo, hi = REF_DOMAIN(c, color_min=None, color_max=None, locked=False, center=False, hide_outliers=False, log=False, units="drawn",
                        first_load=True, locked_limits=None, keep=full)
    order = REF_ORDER(c[full], scale=None, centred=False, color_min=None, color_max=None, by_color=True, three_d=False)
    out = {("cell-table-a#filter", "table.filter", "rows"): nh.held("cells:int64", t),
           ("cell-table-a#filter", "table.filter", "passing"): nh.held("int", t.size),
           ("cell-plot-b#rows", "table.filter", "rows"): nh.held("cells:int64", t),
           ("cell-plot-b#colorScale", "color.domain", "lo"): nh.held("float32", lo),
           ("cell-plot-b#colorScale", "color.domain", "hi"): nh.held("float32", hi),
           ("cell-plot-b#draw", "draw.order", "order"): nh.held("cells:int64", order)}
    out.update({("cell-plot-b#mask", "points.drop", k): nh.held("int", on[k]) for k in ("drawn", "no_xyz", "no_color", "outliers")})
    return out


EXPECT = {"embedding_gene": expect_gene, "embedding_masked": expect_masked, "measure_table": expect_measure}


def mismatches(name, path, data):
    """Every expected number the answer does not hold equal (a refusal or a missing output counts as one)."""
    answer = evaluated(name, path, data)
    wrong = []
    for (element, rule, output), expected in EXPECT[name](data).items():
        got = nh.number(answer, element, rule, output)
        if got != expected:
            wrong.append((element, rule, output, got, expected))
    return wrong


# ------------------------------------------------------------------------------------------------ (a) equal to the reference, (b) every output

@pytest.mark.parametrize("name", sorted(EXPECT))
def test_the_numbers_equal_the_reference_functions_called_by_hand(name, path, data):
    assert mismatches(name, path, data) == []


@pytest.mark.parametrize("name", sorted(EXPECT))
def test_every_output_the_rules_declare_by_server_is_in_the_answer_or_says_why(name, path, data):
    from annzarro.agent import facts
    registry = facts.rules()
    answer = evaluated(name, path, data)
    checked = 0
    for node in answer["nodes"].values():
        for rule_at, outs in (node.get("numbers") or {}).items():
            declared = {k for k, v in registry[rule_at.partition("@")[0]]["outputs"].items() if v.get("by") != "page"}
            if not declared & {"floor", "lo", "hi", "drawn", "no_xyz", "no_color", "outliers", "order", "passing", "rows"}:
                continue
            assert declared <= set(outs), (rule_at, declared - set(outs))
            for output in declared:
                got = outs[output]
                assert got.get("by") == "server" or got.get("why") not in (None, "no_reference"), (rule_at, output, got)
                checked += 1
    assert checked >= 5


def test_the_log_colour_of_a_gene_with_zeros_and_one_locked_bound(path, data):
    answer = evaluated("embedding_gene", path, data)
    assert nh.number(answer, "cell-plot-a#color", "color.log10", "floor") == {"value": 0.5, "type": "float32", "by": "server"}
    assert nh.number(answer, "cell-plot-a#colorScale", "color.domain", "lo")["value"] == float(np.float32(math.log10(0.5)))   # the locked Min, in drawn units
    top = float(data.x[st.fixture_subset(), 0].max())
    assert nh.number(answer, "cell-plot-a#colorScale", "color.domain", "hi")["value"] == float(np.float32(math.log10(top)))   # the other end is the data's
    assert nh.number(answer, "cell-plot-a#mask", "points.drop", "drawn")["value"] == st.SUBSET_N


def test_the_table_removes_the_other_points_and_the_missing_group_is_hidden(path, data):
    answer = evaluated("embedding_masked", path, data)
    pop = data.obs["population"].astype(str).to_numpy()
    codes = joint_codes(data)
    assert nh.number(answer, "cell-plot-c#mask", "points.drop", "drawn")["value"] == int(np.count_nonzero((pop == "group_a") & (codes >= 0)))
    assert nh.number(answer, "cell-plot-c#mask", "points.drop", "no_color")["value"] == int(np.count_nonzero((pop == "group_a") & (codes < 0)))
    assert len(np.unique(codes[codes >= 0])) > cs.st.PALETTE_LEVELS                                          # 70 levels x 4 > the palette
    for element, rule, output in (("cell-plot-c#colorScale", "color.domain", "lo"), ("cell-plot-c#draw", "draw.order", "order")):
        got = nh.number(answer, element, rule, output)
        assert got == {"value": None, "why": "refused", "reason": "not_numeric_colour"}, got


def test_the_colour_range_is_that_of_the_points_the_table_keeps(path, data):
    answer = evaluated("measure_table", path, data)
    kept = data.obs["measure"].to_numpy(dtype=np.float32)[st.fixture_subset()]
    kept = kept[kept > 90]
    finite = kept[np.isfinite(kept)]
    assert nh.number(answer, "cell-plot-b#colorScale", "color.domain", "lo")["value"] == float(finite.min())
    assert nh.number(answer, "cell-plot-b#colorScale", "color.domain", "hi")["value"] == float(finite.max())
    assert float(finite.min()) > 90.0


def test_without_remove_the_other_points_are_drawn_grey_and_are_in_the_colour_range(path, data):
    """plot-make.js hands ``updateColorSliderUI`` the filtered data, which holds the grey points when the table does not remove them."""
    grey = evaluated("measure_grey", path, data)
    removed = evaluated("measure_table", path, data)
    assert nh.number(grey, "cell-plot-b#mask", "points.drop", "drawn")["value"] == st.SUBSET_N
    assert nh.number(grey, "cell-plot-b#mask", "points.drop", "no_color")["value"] == 0
    c = data.obs["measure"].to_numpy(dtype=np.float32)[st.fixture_subset()].astype(np.float64)
    table = c > 90
    finite = c[np.isfinite(c) & ~(table & np.isnan(c))]                        # every drawn point, the grey ones too
    assert nh.number(grey, "cell-plot-b#colorScale", "color.domain", "lo")["value"] == float(finite.min())
    assert nh.number(grey, "cell-plot-b#colorScale", "color.domain", "hi")["value"] == float(finite.max())
    assert nh.number(grey, "cell-plot-b#draw", "draw.order", "order") == nh.number(removed, "cell-plot-b#draw", "draw.order", "order")
    assert nh.number(grey, "cell-plot-b#rows", "table.filter", "passing")["value"] == nh.number(removed, "cell-plot-b#rows", "table.filter", "passing")["value"]


# ------------------------------------------------------------------------------------------------ what is the page's to decide, and what is not read

def evaluator(rule):
    assert rule in cellplot.EVALUATORS, f"no evaluator for {rule}"
    return cellplot.EVALUATORS[rule]


def _ctx_of(spec, path, rows=None):
    ctx = ev.Context(spec, {}, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = rows
    return ctx


def _axes(panel):
    umap = {"slot": "obsm", "key": "X_umap", "axis": "cells"}
    return {f"{panel}#x": {"panel": panel, "aspect": "x", "inputs": [], "steps": [], "source": {**umap, "column": "0"}},
            f"{panel}#y": {"panel": panel, "aspect": "y", "inputs": [], "steps": [], "source": {**umap, "column": "1"}}}


def test_a_colour_that_follows_the_focus_with_no_stored_gene_is_decided_at_open(path):
    nodes = {**_axes("p"), "p#color": {"panel": "p", "aspect": "color", "inputs": [], "steps": [],
                                       "source": {"slot": "layer", "key": "X", "axis": "both", "column": None, "follows": "focus"}},
             "p#mask": {"panel": "p", "aspect": "mask", "inputs": ["p#color"], "steps": [{"rule": "points.drop@1", "hide_nan": False, "hide_outliers": False,
                                                                                          "min": None, "max": None}]}}
    ctx = _ctx_of({"nodes": nodes, "order": list(nodes)}, path)
    with pytest.raises(ev.Refused) as e:
        evaluator("points.drop")(ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])
    assert e.value.reason == "decided_at_open"


def test_a_colour_that_is_the_score_of_another_node_is_read_from_its_raw_output(path, data):
    nodes = {**_axes("p"), "sg#score": {"panel": "sg", "aspect": "score", "inputs": [], "steps": [{"rule": "score.zscore_mean@1"}]},
             "p#color": {"panel": "p", "aspect": "color", "inputs": ["sg#score"], "steps": []},
             "p#mask": {"panel": "p", "aspect": "mask", "inputs": ["p#color"], "steps": [{"rule": "points.drop@1", "hide_nan": True, "hide_outliers": False,
                                                                                          "min": None, "max": None}]},
             "p#colorScale": {"panel": "p", "aspect": "colorScale", "inputs": ["p#mask"], "steps": [
                 {"rule": "color.domain@1", "min": None, "max": None, "units": None, "locked": False, "center": True, "hide_outliers": False}]}}
    rows = st.fixture_subset()
    score = np.random.default_rng(3).normal(0, 1, rows.size)
    score[::50] = np.nan
    ctx = _ctx_of({"nodes": nodes, "order": list(nodes)}, path, rows)
    ctx.raw["sg#score"] = {"score.zscore_mean": {"score": score}}
    got = evaluator("color.domain")(ctx, "p#colorScale", nodes["p#colorScale"], nodes["p#colorScale"]["steps"][0])
    c = score.astype(np.float32).astype(np.float64)
    umap = data.obsm["X_umap"][rows]
    keep = REF_DROP(umap[:, 0], umap[:, 1], None, c, "numerical", True, False, None, None)["mask"]
    expected = REF_DOMAIN(c, color_min=None, color_max=None, locked=False, center=True, hide_outliers=False, log=False, units="drawn", first_load=True,
                          locked_limits=None, keep=keep)
    assert (got["lo"], got["hi"]) == expected and got["lo"] == -got["hi"] and np.isfinite(got["hi"])


def test_a_live_search_text_is_refused_not_ignored(path, data):
    case = cs.case("searched", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchText": "group_a"}}, [])
    spec = build(case["document"], dataset=nh.DATASET)
    spec["order"] = [i for i in spec["order"] if i in spec["nodes"] or i == ev.SUBSET]
    answer = ev.evaluate(spec, case["document"], lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True)
    made = [n["numbers"] for k, n in answer["nodes"].items() if k.endswith("#filter")]
    assert made and made[0]["table.filter@1"]["rows"] == {"value": None, "why": "refused", "reason": "search_text"}


# ------------------------------------------------------------------------------------------------ (c) one mutation of each function

def mutate(monkeypatch, name, replacement):
    monkeypatch.setattr(page, name, replacement)


def fails_when_mutated(monkeypatch, case, rule, name, replacement, path, data):
    """The check holds before the mutation and a number of ``rule`` is wrong after it."""
    assert mismatches(case, path, data) == []
    mutate(monkeypatch, name, replacement)
    assert any(w[1] == rule for w in mismatches(case, path, data))


def test_mutation_the_log_floor_ignored_fails_the_check(monkeypatch, path, data):
    fails_when_mutated(monkeypatch, "embedding_gene", "color.log10", "log_color_values", lambda values, floor=None: REF_LOG(values, None), path, data)


def test_mutation_the_hide_nan_rule_not_given_to_the_mask_fails_the_check(monkeypatch, path, data):
    fails_when_mutated(monkeypatch, "embedding_masked", "points.drop", "drawn_points", lambda *a, **k: REF_DROP(*a, **{**k, "hide_nan": False}), path, data)


def test_mutation_the_mask_applied_after_the_domain_fails_the_check(monkeypatch, path, data):
    fails_when_mutated(monkeypatch, "measure_table", "color.domain", "color_domain", lambda *a, **k: REF_DOMAIN(*a, **{**k, "keep": None}), path, data)


def test_mutation_the_draw_order_not_sorting_fails_the_check(monkeypatch, path, data):
    fails_when_mutated(monkeypatch, "embedding_gene", "draw.order", "draw_order",
                       lambda colors, *a, **k: REF_ORDER(colors, *a, **{**k, "by_color": False}), path, data)


def test_mutation_the_rows_not_restricted_to_the_subset_fails_the_check(monkeypatch, path, data):
    assert mismatches("measure_table", path, data) == []
    monkeypatch.setattr(cellplot, "_read", lambda ctx, node: ctx.read_source(node["source"], rows=None), raising=False)
    assert any(w[1] == "table.filter" for w in mismatches("measure_table", path, data))
