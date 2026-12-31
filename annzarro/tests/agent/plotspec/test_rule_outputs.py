"""The outputs the rules declare (static/js/panels/schema/rules.js) against the reference functions that give them.

An output of a rule is named for a key its reference function returns, so that the evaluator hands a reference result straight to the registry;
its kind is the kind of what the function returns. ``annzarro/tests/data/rule_output_names.json`` is the table Python reads (the Node test
``rule-outputs.test.mjs`` holds it equal to the registry); ``facts.rules()`` is the registry as the server sees it.

A function that returns an array or a tuple has no keys: for it only the names the table holds are held (check 5 holds that the function exists).
A function that returns a dict is called once with a small input, and every output it is declared to give must be a key of the result, of the kind
the registry says, with three named exceptions: ``COMPANIONS`` (a second function of the same module that returns what the reference does not:
``bin_index`` counts the cells outside the edges), ``DERIVED`` (a number that is one entry of a returned pair) and a ``None``, which is a number
the input did not make.
"""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec.reference import bins, counts, groups, page, rows, scores

TABLE = json.loads((Path(__file__).resolve().parents[2] / "data" / "rule_output_names.json").read_text(encoding="utf-8"))

#: outputs that the reference function does not return under their name: ``{(rule id, output): where the evaluator reads it}``
DERIVED = {
    ("bin.equal_width", "lo"): "range[0]", ("bin.equal_width", "hi"): "range[1]",
    ("bin.log", "lo"): "range[0]", ("bin.log", "hi"): "range[1]",
}

#: a second function of a reference's module whose result carries outputs the reference's does not: ``{reference name: (companion, outputs)}``
COMPANIONS = {
    "bin_edges": ("bin_index", ("n_below", "n_above", "n_unmatched", "n_not_positive")),
    "density_bandwidth": ("density_smooth", ("density",)),
}


#: references that keep a count as a float64, as the page does (a whole number, 5.0): an ``int`` output of theirs is read as the whole number the float holds
COUNTS_AS_FLOATS = ("set_regions", "count_table")


def whole(value):
    return isinstance(value, (float, np.floating)) and float(value).is_integer()


def kind_ok(kind, value, floats=False):
    """Whether ``value`` is of the kind (design-0100-plot-spec.md 11.5); a ``None`` is a number the input did not make; ``floats``: a whole float is an integer."""
    if floats and kind in ("int", "int[]"):
        value = int(value) if kind == "int" and whole(value) else [int(v) if whole(v) else v for v in value] if kind == "int[]" else value
    if value is None:
        return True
    scalar = (int, np.integer)
    real = (int, float, np.integer, np.floating)
    not_bool = not isinstance(value, (bool, np.bool_))
    if kind == "int":
        return isinstance(value, scalar) and not_bool
    if kind in ("float64", "float32"):
        return isinstance(value, real) and not_bool
    if kind == "text":
        return isinstance(value, str)
    if kind in ("grid", "approx"):
        return isinstance(value, (list, tuple, np.ndarray)) and all(isinstance(v, real) for v in np.asarray(value, dtype=object).reshape(-1).tolist())
    if kind.startswith("cells:"):
        return isinstance(value, np.ndarray) and value.dtype == np.dtype(kind.split(":")[1])
    items = list(value) if isinstance(value, (list, tuple, np.ndarray)) else None
    if items is None:
        return False
    element = kind[:-2]
    if element == "text":
        return all(isinstance(v, str) for v in items)
    if element == "int":
        return all(isinstance(v, scalar) and not isinstance(v, (bool, np.bool_)) or v is None for v in items)
    return all(isinstance(v, real) and not isinstance(v, (bool, np.bool_)) or v is None for v in items)       # float64[]


# --- one small call of each function that returns a dict: [(label, result)] ------------------------------------------------------------------------

def _bins():
    x = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 10.0, math.nan]
    out = {}
    for method, recipe in (("equal_width", {"method": "equal_width", "bins": 4, "range": [1, 8]}), ("equal_count", {"method": "equal_count", "bins": 4}),
                           ("log", {"method": "log", "bins": 4, "range": [1, 8]}), ("manual", {"method": "manual", "thresholds": [2, 4]}),
                           ("categories", {"method": "categories"})):
        edges = bins.bin_edges(x, recipe)
        _, counters = bins.bin_index(x + [11.0, -1.0], edges, recipe)
        out[f"bin.{method}"] = [{**edges, **counters}]
    degenerate = {"method": "equal_width", "bins": 4}
    edges = bins.bin_edges([3.0, 3.0], degenerate)
    out["bin.equal_width"].append({**edges, **bins.bin_index([3.0], edges, degenerate)[1]})
    return out


def _smoke():
    levels = [["a", "b", "c"]]
    codes = [np.array([0, 1, 1, 2, 2, 2])]
    grid = groups.cell_grid(codes, levels)
    built = groups.group_cells(codes, levels, small={"threshold": 2, "mode": "collect"})
    axes = [{"set": 0, "levels": ["@out", "@in"]}, {"set": 1, "levels": ["@out", "@in"]}]
    density = counts.density_bandwidth(np.arange(100, dtype=np.float64))
    return {
        **_bins(),
        "points.drop": [page.drawn_points([0.0, 1.0, math.nan, 3.0], [0.0, 1.0, 2.0, 3.0], color=[0.0, 1.0, 2.0, math.nan], hide_nan=True, hide_outliers=True, color_min=0.5, color_max=5.0)],
        "density.kde": [{**density, "density": counts.density_smooth([0.0, 1.0, 4.0, 1.0, 0.0], density["step"], density["bandwidth"])}],
        "groups.build": [built],
        "grid.counts": [grid],
        "count.count": [grid],
        "cellgene.boxes": [rows.box_summary([1.0, 2.0, 3.0, 4.0, 100.0, math.nan])],
        "sets.regions": [counts.set_regions([5, 3, 2, 1], axes, 11)],
        "count.top_level": [counts.count_top_level([(0, 0, 3), (0, 1, 1), (1, 1, 2)], 2, 2, ["a", "b"])],
        "count.range": [counts.count_range(0, 1, mode="bar")],
        "order.levels": [counts.level_order("axis", levels=["a", "b", "c"], listed=None, level_of_row=[0, 1, 2], values=[1.0, 3.0, 2.0], sort="height")],
        "colour.categorical": [page.categorical_colours(["a", "b", "a", None], default_colours=["#111111", "#222222"])],
        "pie.slices": [counts.pie_slices(["a", "b", "@na"], [100, 1, 2])],
        "count.table": [counts.count_table("bar", [{"input": "x"}], [{"levels": ["a", "b"]}], [3, 4])],
    }


SMOKE = _smoke()


def declared(rule_id):
    return TABLE[rule_id]["outputs"]


# --- (a) names and kinds -------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule_id", sorted(SMOKE))
def test_every_declared_output_is_a_key_the_reference_returns_and_of_its_kind(rule_id):
    assert rule_id in TABLE, f"{rule_id} has a smoke call and is no rule with a reference in rule_output_names.json"
    companion = COMPANIONS.get(TABLE[rule_id]["reference"], (None, ()))[1]
    problems = []
    for result in SMOKE[rule_id]:
        for name, spec in declared(rule_id).items():
            if (rule_id, name) in DERIVED:
                continue
            if name not in result:
                problems.append(f"{rule_id}.{name} is no key of the result: {sorted(result)}")
            elif not kind_ok(spec["kind"], result[name], TABLE[rule_id]["reference"] in COUNTS_AS_FLOATS):
                problems.append(f"{rule_id}.{name} is declared {spec['kind']} and the function gave {type(result[name]).__name__}: {result[name]!r:.80}")
    assert not problems, "\n".join(problems)


def test_the_companions_give_what_they_are_named_for():
    for reference, (function, names) in COMPANIONS.items():
        module = {"bin_edges": bins, "density_bandwidth": counts}[reference]
        assert callable(getattr(module, function)), f"{function} is not a function of the module of {reference}"
        used = {name for rule_id, row in TABLE.items() if row["reference"] == reference for name in row["outputs"]}
        assert used & set(names), f"no rule of {reference} declares an output of {function}: remove the companion"


def test_a_derived_output_is_declared_and_names_a_key_that_is_returned():
    for (rule_id, name), source in DERIVED.items():
        assert name in declared(rule_id), f"{rule_id}.{name} is derived and not declared: remove it from DERIVED"
        key = source.split("[")[0]
        assert all(key in result for result in SMOKE[rule_id]), f"{rule_id}.{name} is read from {source}, and the result has no key {key}"


def test_the_outputs_that_have_a_smoke_call_are_all_the_outputs_of_a_function_that_returns_a_dict():
    # a rule whose reference returns an array or a tuple has no keys to hold its names to; every other rule with outputs has a smoke call
    arrays = {"subset_rows", "log_color_values", "color_domain", "draw_order", "color_range", "table_rows", "group_statistic", "group_scaling", "row_step",
              "count_share", "count_measure", "bar_height", "gene_score", "resolve_genes", "swarm_sample"}
    missing = sorted(rule_id for rule_id, row in TABLE.items() if row["outputs"] and row["reference"] not in arrays and rule_id not in SMOKE)
    assert not missing, f"no smoke call for {missing}: add one in _smoke, or name the function in `arrays` if it returns no dict"


# --- (b) a page output says what of the window it came from ------------------------------------------------------------------------------------

def test_every_page_output_has_at_and_no_server_output_has_one():
    problems = []
    for rule_id, entry in facts.rules().items():
        for name, out in entry.get("outputs", {}).items():
            if out["by"] == "page" and not isinstance(out.get("at"), list):
                problems.append(f"{rule_id}.{name} is by page and has no `at`")
            if out["by"] == "server" and "at" in out:
                problems.append(f"{rule_id}.{name} is by server and has `at`")
    assert not problems, "\n".join(problems)


def test_a_rule_with_no_reference_gives_its_numbers_by_page():
    for rule_id, entry in facts.rules().items():
        if entry.get("pseudocode"):
            owners = {out["by"] for out in entry.get("outputs", {}).values()}
            assert owners <= {"page"}, f"{rule_id} has no reference function and an output by server: {owners}"


# --- (c) approx ------------------------------------------------------------------------------------------------------------------------------------

def test_the_approx_outputs_are_the_score_of_zscore_mean_and_of_control_adjusted():
    found = sorted(f"{rule_id}.{name}" for rule_id, entry in facts.rules().items() for name, out in entry["outputs"].items() if out.get("approx"))
    assert found == ["score.control_adjusted.score", "score.zscore_mean.score"]
    for rule_id in ("score.zscore_mean", "score.control_adjusted"):
        assert facts.rule(rule_id)["outputs"]["score"]["approx"] is True
        assert facts.rule(rule_id)["outputs"]["score"]["kind"] == "cells:float32"
    for rule_id in ("score.mean", "score.sum", "score.fraction_of_genes", "score.fraction_of_total"):
        assert "approx" not in facts.rule(rule_id)["outputs"]["score"]


def test_an_approx_output_is_a_per_cell_kind():
    for rule_id, entry in facts.rules().items():
        for name, out in entry["outputs"].items():
            if out.get("approx"):
                assert out["kind"].startswith("cells:"), f"{rule_id}.{name} is approx and not per cell"


def test_the_score_reference_returns_float32_per_cell_for_every_method():
    x = np.arange(60, dtype=np.float64).reshape(20, 3) ** 1.1
    for method in scores.METHODS:
        got = scores.gene_score(x, [0, 1], [], method)
        assert got.dtype == np.float32 and got.shape == (20,), method
        assert TABLE[f"score.{method}"]["outputs"]["score"]["kind"] == "cells:float32"


# --- (d) a value per row or per point is a per-cell kind, never a listed one ------------------------------------------------------------------

def test_the_row_order_of_a_table_and_the_offsets_of_a_swarm_are_per_cell_kinds():
    """Q36: the rows of a table are never listed; a sort order has one entry per row, a swarm offset one per point."""
    assert facts.rule("table.view")["outputs"]["order"]["kind"] == "cells:int64"
    assert facts.rule("cellgene.swarm")["outputs"]["offsets"]["kind"] == "cells:float64"
    assert facts.rule("table.view")["outputs"]["order"]["by"] == "page"
