"""The adapters of the statistics family (``annzarro/agent/plotspec/adapters/stats.py``) held to the reference called directly.

Each adapter maps a node's running value, a step and the input values to the arguments of one function of
``reference/stats.py``. The moments are never computed by an adapter: the tests hand them over in the reference's own structure
(a holder dict, see the adapter's docstring), made here from raw cells by a plain loop, and compare with the reference's own call.
"""
import ast
import types

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import REFERENCES
from annzarro.tests.agent.plotspec import adapter_util as au
from annzarro.tests.agent.plotspec.cases import CASES

FAMILY = "stats"
S = au.ref_module("stats")
MODULE = au.load(FAMILY)
SITE = {"subset_threshold": 200_000, "subset_size": 100_000}
GROUPS = 4

STAT_RULES = [f"stat.{s}" for s in ("zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd", "count")]
SCALE_RULES = [f"scale.{s}" for s in ("none", "var", "group", "z_groups", "z_pooled")]
COMBINE_RULES = {"row.mean": ("rows_mean", "mean"), "row.mean_vs_rest": ("rows_mean", "mean_vs_rest"),
                 "row.mean_expressing": ("rows_mean", "mean_expressing"), "row.sum": ("rows_sum", "sum"), "row.sd": ("rows_mean", "sd")}
ONE_ROW_RULES = {"row.zscore_mean": "zscore_mean", "row.fraction_of_cells": "fraction_of_cells", "row.downMean": "mean"}
SHARE_RULES = {f"count.share:{b}": b for b in ("all", "x", "split", "row", "column", "total")}
MEASURE_RULES = {"count.fraction_of_total": "fraction_of_total", "count.zscore": "zscore"}

#: reference functions of the module's marked rules that no adapter covers, with the reason
NOT_ADAPTED = {}
#: params the registry names for a rule that the adapter does not read, with the reason
NOT_READ = {
    "layer": "names the layer the server read to make the moments; the moments handed over are those",
    "gene": "names the gene the server read to make the moments; the moments handed over are those",
    "threshold": "the threshold of n_above and sum_above is in the moments handed over",
    "base": "the rule id names the base (count.share:split); the param repeats it",
}
#: params that are in the moments handed over and so never an argument, but that the adapter reads to STOP where the grouping sets one the step does not
READ_ONLY_TO_STOP = {"clip": "the clip of the z-score is in the moments of zscore_mean; the statistic is the mean of them",
                     "detect_above": "the threshold of n_above and sum_above is in the moments handed over"}
NOT_READ_BY_RULE = {"count.fraction_of_total": {"stat"}, "count.zscore": {"stat"}}   # the rule is its own statistic


# --- synthetic data in the reference's structures -----------------------------------------------------------------------

def moments_of(cells_by_group, threshold=0.5):
    """[n, sum, sumsq, n_above, sum_above] of each group's cells by a plain loop (test data only)."""
    out = []
    for cells in cells_by_group:
        n = s = sq = na = sa = 0.0
        for v in cells:
            n += 1
            s += v
            sq += v * v
            if v > threshold:
                na += 1
                sa += v
        out.append([n, s, sq, na, sa])
    return np.array(out, dtype=np.float64)


def gene(seed, empty=None, shift=0.0):
    rng = np.random.default_rng(seed)
    cells = [rng.gamma(2.0, 1.0, size=int(rng.integers(5, 12))) + shift * g for g in range(GROUPS)]
    if empty is not None:
        cells[empty] = []
    return moments_of(cells)


M_A, M_B, M_C = gene(1), gene(2, empty=1, shift=0.7), gene(3, shift=-0.3)
SIZES = [9, 8, 7, 6]
HOLDERS = [{"sizes": SIZES}, {"moments": [M_A, M_B]}, {"moments": [M_C]}]
ASPECTS = ["axis", "section:0", "section:1"]
ROWS = [M_A, M_B, M_C]


def call_adapter(adapters, rule, value, step, inputs=(), aspects=(), node=None, spec=None, row_input=None):
    ref = REFERENCES[rule][1]
    ctx = au.make_ctx(S, node=node, aspects=aspects, flows=[None] * len(aspects), row_input=row_input, spec=spec)
    return adapters[f"{rule}@1"](ctx["refs"][ref.__name__], value, {"rule": f"{rule}@1", **step}, list(inputs), ctx)


def run(rule, value, step, inputs=(), aspects=(), **kw):
    return call_adapter(MODULE.ADAPTERS, rule, value, step, inputs, aspects, **kw)


def matrix_of(stat="mean", holders=HOLDERS, aspects=ASPECTS, adapters=None):
    return call_adapter(adapters or MODULE.ADAPTERS, f"stat.{stat}", None, {}, holders, aspects)


TABLE_ROWS = 6
TABLE_M = np.vstack([moments_of([np.random.default_rng(10 + r).gamma(2.0, 1.0, size=6 + r)]) for r in range(TABLE_ROWS)])
POOLED = [float(TABLE_M[:, 0].sum()), float(TABLE_M[:, 1].sum()) + 3.0, float(TABLE_M[:, 2].sum()) + 11.0]
GRID = {"counts": np.arange(1, TABLE_ROWS + 1, dtype=np.uint32), "shape": [2, 3], "cells_counted": 21, "cells_shown": 25}
COUNT_ASPECTS = ["counts", "measure"]
COUNT_INPUTS = [GRID, {"moments": TABLE_M, "pooled": POOLED}]


def table_spec(names=("x", "split")):
    """A specification as far as the adapter reads it: a node of values over a counts node that is over the named factors."""
    nodes = {"p#counts": {"inputs": [f"p#factor:{n}" for n in names]}, "p#values": {"inputs": ["p#counts"]}}
    return nodes["p#values"], {"nodes": nodes}


# --- stat.*: the statistic of each row in each group --------------------------------------------------------------------

@pytest.mark.parametrize("rule", STAT_RULES)
def test_a_statistic_equals_the_reference_for_every_row_of_the_sections(rule):
    got = run(rule, None, {}, HOLDERS, ASPECTS)
    stat = rule.split(".")[1]
    expected = np.concatenate([S.group_statistic(stat, None if stat == "count" else m, SIZES) for m in ([M_A] if stat == "count" else ROWS)])
    assert au.same(got["values"], expected)
    assert (got["rows"], got["groups"]) == (1 if stat == "count" else 3, GROUPS)
    assert au.encodable(got)


@pytest.mark.parametrize("rule", [r for r in STAT_RULES if r != "stat.count"])
def test_a_statistic_of_one_section_differs_from_that_of_two_and_a_step_with_every_param_set_changes_nothing(rule):
    stat = rule.split(".")[1]
    one = run(rule, None, {}, [HOLDERS[0], HOLDERS[2]], [ASPECTS[0], ASPECTS[2]])
    assert au.same(one["values"], S.group_statistic(stat, M_C, SIZES))
    both = run(rule, None, {}, HOLDERS, ASPECTS)
    assert not au.same(one["values"], both["values"])
    params = {"layer": "counts", "gene": "gene_01", "clip": 3, "detect_above": 2.0, "channel": "size"}
    assert au.same(run(rule, None, params, HOLDERS, ASPECTS)["values"], both["values"])


def test_the_sizes_of_the_axis_are_what_the_count_reads_and_no_moments_are_read():
    got = run("stat.count", None, {}, [{"sizes": SIZES}], ["axis"])
    assert au.same(got["values"], S.group_statistic("count", None, SIZES))
    other = run("stat.count", None, {}, [{"sizes": [1, 2, 3, 4]}], ["axis"])
    assert au.same(other["values"], S.group_statistic("count", None, [1, 2, 3, 4]))
    assert not au.same(got["values"], other["values"])


def test_a_second_statistic_reads_the_moments_the_matrix_carries():
    first = matrix_of("mean")
    second = run("stat.fraction_of_cells", first, {}, [], [])
    assert au.same(second["values"], run("stat.fraction_of_cells", None, {}, HOLDERS, ASPECTS)["values"])
    assert not au.same(second["values"], first["values"])


def test_a_group_turned_off_through_the_counted_list_is_left_out_of_the_pool_of_z_pooled():
    matrix = matrix_of("mean")
    counted = {**matrix, "counted": [1, 1, 0, 1]}
    on = run("scale.z_pooled", matrix, {})
    off = run("scale.z_pooled", counted, {})
    refs = [S.pooled_reference(m, [1, 1, 0, 1]) for m in ROWS]
    assert au.same(off["values"], S.group_scaling(matrix["values"], 3, GROUPS, "z_pooled", refs))
    assert not au.same(on["values"], off["values"])
    held = run("stat.mean", None, {}, [{"sizes": SIZES, "counted": [1, 1, 0, 1]}, *HOLDERS[1:]], ASPECTS)
    assert au.same(run("scale.z_pooled", held, {})["values"], off["values"])


# --- scale.* --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule", SCALE_RULES)
def test_a_scaling_equals_the_reference_on_the_matrix_with_and_without_a_missing_group(rule):
    scaling = rule.split(".")[1]
    for matrix in (matrix_of("mean"), matrix_of("sd")):
        refs = [S.pooled_reference(m, None) for m in ROWS] if scaling == "z_pooled" else None
        got = run(rule, matrix, {})
        assert au.same(got["values"], S.group_scaling(matrix["values"], 3, GROUPS, scaling, refs))
        assert got["rows"] == 3 and got["groups"] == GROUPS
        assert au.encodable(got)
    assert np.isnan(matrix_of("mean")["values"]).any()


def test_the_scalings_differ_from_one_another_on_the_matrix():
    matrix = matrix_of("mean")
    results = [run(r, matrix, {})["values"] for r in SCALE_RULES]
    for i in range(len(results)):
        for j in range(i + 1, len(results)):
            assert not au.same(results[i], results[j]), (SCALE_RULES[i], SCALE_RULES[j])


# --- row.* ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule", sorted(COMBINE_RULES))
def test_a_combining_rule_equals_row_step_on_the_rows_of_the_named_sections(rule):
    matrix = matrix_of("mean")
    how, stat = COMBINE_RULES[rule]
    for sections, rows in (([1], [M_C]), ([0], [M_A, M_B]), ([0, 1], ROWS), (None, ROWS)):
        step = {"channel": "color"} if sections is None else {"channel": "color", "sections": sections}
        got = run(rule, None, step, [matrix], ["matrix"])
        assert au.same(got, S.row_step(how, stat, rows, GROUPS)), (rule, sections)
        assert au.encodable(got)
    assert not au.same(run(rule, None, {"sections": [1]}, [matrix], ["matrix"]), run(rule, None, {"sections": [0]}, [matrix], ["matrix"]))


@pytest.mark.parametrize("rule", sorted(ONE_ROW_RULES))
def test_a_one_row_rule_equals_group_statistic_on_the_one_selected_row(rule):
    matrix = matrix_of("mean")
    stat = ONE_ROW_RULES[rule]
    got = run(rule, None, {"channel": "size", "sections": [1]}, [matrix], ["matrix"])
    assert au.same(got, S.group_statistic(stat, M_C, SIZES))
    assert au.encodable(got)
    assert run(rule, None, {"sections": [0]}, [matrix], ["matrix"]) is None      # two rows are not a one-row section
    assert run(rule, None, {}, [matrix], ["matrix"]) is None
    single = matrix_of("mean", [HOLDERS[0], HOLDERS[2]], [ASPECTS[0], ASPECTS[2]])
    assert au.same(run(rule, None, {}, [single], ["matrix"]), S.group_statistic(stat, M_C, SIZES))
    assert not au.same(got, S.group_statistic(stat, M_A, SIZES))


def test_the_row_count_is_the_sizes_the_matrix_carries_and_reads_no_moments():
    matrix = matrix_of("mean")
    got = run("row.count", None, {"sections": [1]}, [matrix], ["matrix"])
    assert au.same(got, S.group_statistic("count", None, SIZES))
    other = {**matrix, "sizes": [5, 4, 3, 2]}
    assert au.same(run("row.count", None, {}, [other], ["matrix"]), S.group_statistic("count", None, [5, 4, 3, 2]))
    assert run("row.count", None, {}, [{**matrix, "sizes": None}], ["matrix"]) is None


# --- count.* --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule", sorted(SHARE_RULES))
@pytest.mark.parametrize("names", [("x", "split"), ("x", "y"), ("y", "x")])
def test_a_share_equals_count_share_with_the_inputs_named_by_the_counts_node(rule, names):
    node, spec = table_spec(names)
    node = {**node, "inputs": ["p#counts"]}
    got = run(rule, None, {"base": SHARE_RULES[rule]}, [GRID], ["counts"], node=node, spec=spec)
    axes = [{"input": n, "levels": k} for n, k in zip(names, GRID["shape"])]
    assert au.same(got, S.count_share(GRID["counts"], axes, SHARE_RULES[rule]))
    assert au.encodable(got)


def test_the_share_bases_differ_on_a_table_and_the_input_names_decide_which_axis_is_held():
    node, spec = table_spec(("x", "y"))
    results = {r: run(r, None, {}, [GRID], ["counts"], node=node, spec=spec) for r in SHARE_RULES}
    assert not au.same(results["count.share:x"], results["count.share:row"])
    assert not au.same(results["count.share:all"], results["count.share:x"])
    swapped = run("count.share:x", None, {}, [GRID], ["counts"], node=table_spec(("y", "x"))[0], spec=table_spec(("y", "x"))[1])
    assert not au.same(results["count.share:x"], swapped)


def test_a_share_without_the_names_of_its_inputs_or_with_the_wrong_number_is_none():
    node, spec = table_spec(("x",))
    assert run("count.share:x", None, {}, [GRID], ["counts"], node=node, spec=spec) is None
    assert run("count.share:x", None, {}, [GRID], ["counts"], node={"inputs": ["p#counts"]}, spec={}) is None
    assert run("count.share:x", None, {}, [GRID], ["counts"]) is None


@pytest.mark.parametrize("stat", ["mean", "sum", "sd", "fraction_of_cells", "mean_expressing", "fraction_of_total", "zscore"])
def test_the_measure_of_count_stat_equals_count_measure_for_each_statistic_and_a_missing_stat_is_the_mean(stat):
    got = run("count.stat", None, {"stat": stat, "threshold": 0.5}, COUNT_INPUTS, COUNT_ASPECTS)
    assert au.same(got, S.count_measure(TABLE_M, tuple(POOLED), stat))
    assert au.encodable(got)
    assert au.same(run("count.stat", None, {"stat": None, "threshold": None}, COUNT_INPUTS, COUNT_ASPECTS), S.count_measure(TABLE_M, tuple(POOLED), "mean"))
    assert not au.same(run("count.stat", None, {"stat": "sd"}, COUNT_INPUTS, COUNT_ASPECTS), run("count.stat", None, {}, COUNT_INPUTS, COUNT_ASPECTS))


@pytest.mark.parametrize("rule", sorted(MEASURE_RULES))
def test_a_measure_rule_is_its_own_statistic_whatever_the_stat_param_says(rule):
    stat = MEASURE_RULES[rule]
    expected = S.count_measure(TABLE_M, tuple(POOLED), stat)
    for step in ({}, {"stat": None}, {"stat": stat}, {"stat": "sd"}):
        assert au.same(run(rule, None, step, COUNT_INPUTS, COUNT_ASPECTS), expected), step
    assert not au.same(expected, S.count_measure(TABLE_M, tuple(POOLED), "mean"))
    no_pool = [GRID, {"moments": TABLE_M, "pooled": None}]
    assert au.same(run(rule, None, {}, no_pool, COUNT_ASPECTS), S.count_measure(TABLE_M, None, stat))
    assert not au.same(run(rule, None, {}, no_pool, COUNT_ASPECTS), expected)


# --- the inputs that do not fit give None ------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule", STAT_RULES)
def test_a_statistic_with_a_missing_or_empty_input_is_none(rule):
    assert run(rule, None, {}, [None, None, None], ASPECTS) is None
    assert run(rule, None, {}, [HOLDERS[0], None, HOLDERS[2]], ASPECTS) is None
    assert run(rule, None, {}, [], []) is None
    assert run(rule, None, {}, [{"unrelated": 1}], ["axis"]) is None


@pytest.mark.parametrize("rule", SCALE_RULES)
def test_a_scaling_of_nothing_or_of_a_bare_array_is_none(rule):
    assert run(rule, None, {}) is None
    assert run(rule, np.zeros(8), {}) is None
    if rule == "scale.z_pooled":
        assert run(rule, {**matrix_of("count"), "moments": None}, {}) is None


@pytest.mark.parametrize("rule", sorted({*COMBINE_RULES, *ONE_ROW_RULES, "row.count"}))
def test_a_row_rule_without_its_matrix_or_over_a_matrix_without_moments_is_none(rule):
    assert run(rule, None, {}, [None], ["matrix"]) is None
    assert run(rule, None, {}, [], []) is None
    assert run(rule, None, {}, [{"values": 1}], ["matrix"]) is None
    if rule != "row.count":
        assert run(rule, None, {}, [{**matrix_of("count"), "moments": None}], ["matrix"]) is None


@pytest.mark.parametrize("rule", sorted(SHARE_RULES))
def test_a_share_without_its_counts_is_none(rule):
    node, spec = table_spec()
    assert run(rule, None, {}, [None], ["counts"], node=node, spec=spec) is None
    assert run(rule, None, {}, [], [], node=node, spec=spec) is None
    assert run(rule, None, {}, [{"shape": [2, 3]}], ["counts"], node=node, spec=spec) is None


@pytest.mark.parametrize("rule", ["count.stat", "count.fraction_of_total", "count.zscore"])
def test_a_measure_without_its_counts_or_moments_is_none(rule):
    assert run(rule, None, {}, [None, COUNT_INPUTS[1]], COUNT_ASPECTS) is None
    assert run(rule, None, {}, [GRID, None], COUNT_ASPECTS) is None
    assert run(rule, None, {}, [GRID], ["counts"]) is None
    assert run(rule, None, {}, [GRID, np.arange(6.0)], COUNT_ASPECTS) is None     # a raw column: no moments, none computed here
    assert run(rule, None, {}, [GRID, {"pooled": POOLED}], COUNT_ASPECTS) is None


# --- the module's contract ------------------------------------------------------------------------------------------------

def rules_of_module():
    return {k for k, (version, f) in REFERENCES.items() if f.__module__ == S.__name__}


def test_needs_and_adapters_name_the_same_rules_and_every_marked_rule_of_the_reference_is_adapted_or_listed():
    assert set(MODULE.NEEDS) == set(MODULE.ADAPTERS)
    assert all(isinstance(v, tuple) and all(isinstance(a, str) for a in v) for v in MODULE.NEEDS.values())
    adapted = {k.split("@")[0] for k in MODULE.ADAPTERS}
    assert adapted | set(NOT_ADAPTED) == rules_of_module()
    assert not adapted & set(NOT_ADAPTED)
    assert all(NOT_ADAPTED.values())
    assert {f"{r}@1" for r in rules_of_module()} == set(MODULE.ADAPTERS)


def string_constants(text):
    tree = ast.parse(text)
    docstring = tree.body[0].value if tree.body and isinstance(tree.body[0], ast.Expr) else None
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n is not docstring}


def test_every_param_the_registry_names_is_read_or_listed_with_a_reason():
    text = open(MODULE.__file__, encoding="utf-8").read()
    constants = string_constants(text)
    registry = facts.rules()
    assert all(NOT_READ.values())
    for rule in sorted(r.split("@")[0] for r in MODULE.ADAPTERS):
        for param in registry[rule]["params"]:
            if param not in constants:       # a per-rule exemption is held by test_a_measure_rule_is_its_own_statistic
                assert param in NOT_READ or param in NOT_READ_BY_RULE.get(rule, ()), f"{rule}: param {param} is neither read nor listed"
    for rule, params in NOT_READ_BY_RULE.items():
        assert params <= set(registry[rule]["params"])
    for param in NOT_READ:
        assert param not in constants, f"{param} is read after all: take it off NOT_READ"
    for param in READ_ONLY_TO_STOP:
        assert param in constants, f"{param} is no longer read: the stop on the grouping's {param} is gone"


def test_the_module_imports_only_numpy_and_the_standard_library_and_never_names_the_product():
    text = open(MODULE.__file__, encoding="utf-8").read()
    assert "annzarro" not in text
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            assert all(a.name.split(".")[0] in {"numpy", "math", "json", "re", "itertools", "functools", "collections"} for a in node.names)
        assert not isinstance(node, ast.ImportFrom)
    assert MODULE.__doc__ and "moments" in MODULE.__doc__


# --- the real steps the builder makes --------------------------------------------------------------------------------------

def synthetic_input(aspect, node_id, nodes, results):
    """A value of the right format for the input ``node_id`` (the result of an earlier node of the family, else made here)."""
    if node_id in results:
        return results[node_id]
    base = aspect.split(":")[0]
    if base == "axis":
        return {"sizes": SIZES}
    if base == "section":
        return {"moments": [M_A, M_B] if aspect == "section:0" else [M_C]}
    if base == "counts":
        shape = [3] * len([i for i in nodes[node_id]["inputs"] if i.split("#", 1)[1].startswith(("factor", "column"))])
        return {"counts": np.arange(1, int(np.prod(shape)) + 1, dtype=np.uint32), "shape": shape}
    if base == "measure":
        return {"moments": np.vstack([TABLE_M, TABLE_M])[:9], "pooled": POOLED}
    raise AssertionError(f"no synthetic input for {aspect}")


def family_nodes():
    for case in CASES:
        spec = build(case["document"], site=SITE)
        order = sorted(spec["nodes"].items(), key=lambda kv: kv[1]["aspect"] != "matrix")
        yield case["name"], spec, order


def test_every_step_of_the_family_in_the_cases_runs_through_its_adapter_on_inputs_of_the_right_format():
    seen = set()
    for name, spec, order in family_nodes():
        results = {}
        for node_id, node in order:
            steps = [s for s in node.get("steps", []) if f"{s['rule']}" in MODULE.ADAPTERS]
            if not steps:
                continue
            aspects = [i.split("#", 1)[1] for i in node["inputs"]]
            assert all(any(a.split(":")[0] == need for a in aspects) for need in MODULE.NEEDS[steps[0]["rule"]]), (name, node_id)
            inputs = [synthetic_input(a, i, spec["nodes"], results) for a, i in zip(aspects, node["inputs"])]
            value = None
            for step in steps:
                value = call_adapter(MODULE.ADAPTERS, step["rule"].split("@")[0], value, {k: v for k, v in step.items() if k != "rule"}, inputs, aspects,
                                     node=node, spec=spec)
                assert value is not None, (name, node_id, step)
                assert au.encodable(value), (name, node_id, step)
                seen.add(step["rule"])
            results[node_id] = value
    assert {"count.share:split@1", "count.share:column@1", "count.stat@1", "stat.mean@1", "stat.fraction_of_cells@1", "scale.z_groups@1",
            "scale.z_pooled@1", "row.mean@1", "row.fraction_of_cells@1"} <= seen


# --- stops: what the page narrows or deletes and the specification cannot hand over (lane 12 round 2, finding 13) ---------------------------------

def page_spec(visible=None, choice=None, grouping_settings=None, matrix_steps=(), group_step=None, matrix_settings=None):
    """A specification as far as the Cell-Gene adapters read it: a grouping (``g``), the plot's axis (``c#axis``, its ``choice``), its matrix and its set."""
    groups = {"panel": "g", "aspect": "groups", "inputs": ["g#factor:0"], "steps": [{"rule": "groups.build@1", "visible": visible, **(group_step or {})}]}
    axis = {"panel": "c", "aspect": "axis", "inputs": ["g#groups"], "steps": [], **({"choice": choice} if choice else {})}
    matrix = {"panel": "c", "aspect": "matrix", "inputs": ["c#axis", "c#section:0", "c#section:1", "c#section:2"], "steps": [dict(s) for s in matrix_steps],
              **({"settings": matrix_settings} if matrix_settings else {})}
    nodes = {"g#factor:0": {"panel": "g", "aspect": "factor:0", "inputs": [], "steps": []}, "g#groups": groups,
             "g#stat": {"panel": "g", "aspect": "stat", "inputs": ["g#groups"], "steps": [], **({"settings": grouping_settings} if grouping_settings else {})},
             "c#axis": axis, "c#matrix": matrix, "c#set": {"panel": "c", "aspect": "set", "inputs": ["c#matrix"], "steps": []},
             "c#section:0": {"panel": "c", "aspect": "section:0", "inputs": [], "steps": []}}
    return nodes


def stopped(rule, spec_nodes, node_id="c#matrix", **kw):
    """The name of the exception the adapter of ``rule`` raises over the specification, or None when it computes (or gives no value)."""
    spec = {"nodes": spec_nodes}
    try:
        run(rule, kw.pop("value", None), kw.pop("step", {}), kw.pop("inputs", HOLDERS), kw.pop("aspects", ASPECTS), node=spec_nodes[node_id], spec=spec)
    except Exception as error:
        return type(error).__name__
    return None


def row_inputs():
    return dict(value=None, inputs=[matrix_of("mean")], aspects=["matrix"], step={"sections": [1]})


STAT_STOP_RULES = [r for r in STAT_RULES]
NARROWING = {
    "visible except a group": dict(visible={"mode": "except", "keys": [["c:a"]]}),
    "visible only a group": dict(visible={"mode": "only", "keys": [["c:a"]]}),
    "visible only none": dict(visible={"mode": "only", "keys": []}),
}


@pytest.mark.parametrize("name", sorted(NARROWING))
@pytest.mark.parametrize("rule", STAT_STOP_RULES)
def test_a_statistic_over_a_grouping_that_turns_a_group_off_is_a_stop(rule, name):
    assert stopped(rule, page_spec(**NARROWING[name])) == "GroupsTurnedOff"


@pytest.mark.parametrize("name", sorted(NARROWING))
@pytest.mark.parametrize("rule", SCALE_RULES)
def test_a_scaling_over_a_grouping_that_turns_a_group_off_is_a_stop(rule, name):
    assert stopped(rule, page_spec(**NARROWING[name]), value=matrix_of("mean"), inputs=[], aspects=[]) == "GroupsTurnedOff"


@pytest.mark.parametrize("name", sorted(NARROWING))
@pytest.mark.parametrize("rule", sorted({*COMBINE_RULES, *ONE_ROW_RULES, "row.count"}))
def test_a_row_rule_over_a_grouping_that_turns_a_group_off_is_a_stop(rule, name):
    assert stopped(rule, page_spec(**NARROWING[name]), node_id="c#set", **row_inputs()) == "GroupsTurnedOff"


@pytest.mark.parametrize("visible", [None, {"mode": "except", "keys": []}, {"mode": "weird", "keys": [["c:a"]]}, "all"])
def test_a_grouping_that_turns_no_group_off_is_no_stop(visible):
    nodes = page_spec(visible=visible)
    assert stopped("stat.mean", nodes) is None
    assert stopped("scale.z_groups", nodes, value=matrix_of("mean"), inputs=[], aspects=[]) is None
    assert stopped("row.mean", nodes, node_id="c#set", **row_inputs()) is None


def test_the_grouping_reached_through_another_grouping_is_read_too():
    nodes = page_spec()
    nodes["g#groups"]["inputs"] = ["h#groups"]
    nodes["h#groups"] = {"panel": "h", "aspect": "groups", "inputs": [], "steps": [{"rule": "groups.build@1", "visible": {"mode": "only", "keys": [["c:a"]]}}]}
    assert stopped("stat.mean", nodes) == "GroupsTurnedOff"


@pytest.mark.parametrize("choice", [{"unticked": ["c:b"]}, {"ticked": ["c:a"]}, {"fixed": True}, {"levels": ["c:a"]}])
@pytest.mark.parametrize("rule", ["stat.mean", "stat.count", "scale.group", "row.mean", "row.count"])
def test_a_level_choice_on_the_plots_cell_axis_is_a_stop(rule, choice):
    nodes = page_spec(choice=choice)
    if rule.startswith("stat."):
        assert stopped(rule, nodes) == "LevelsChosenOnTheAxis"
    elif rule.startswith("scale."):
        assert stopped(rule, nodes, value=matrix_of("mean"), inputs=[], aspects=[]) == "LevelsChosenOnTheAxis"
    else:
        assert stopped(rule, nodes, node_id="c#set", **row_inputs()) == "LevelsChosenOnTheAxis"


def test_a_level_choice_that_keeps_everything_is_no_stop():
    assert stopped("stat.mean", page_spec(choice=None)) is None
    assert stopped("stat.mean", page_spec(choice={})) is None


@pytest.mark.parametrize("rule", ["scale.z_groups", "scale.z_pooled"])
def test_a_z_scale_beside_a_z_score_mean_statistic_is_a_stop(rule):
    nodes = page_spec(matrix_steps=[{"rule": "stat.zscore_mean@1"}, {"rule": "stat.fraction_of_cells@1"}, {"rule": rule + "@1"}])
    assert stopped(rule, nodes, value=matrix_of("zscore_mean"), inputs=[], aspects=[]) == "ZScaleUnderZScore"


@pytest.mark.parametrize("rule", SCALE_RULES)
def test_a_scale_beside_another_statistic_and_a_scale_that_is_no_z_scale_are_no_stop(rule):
    other = page_spec(matrix_steps=[{"rule": "stat.mean@1"}, {"rule": rule + "@1"}])
    assert stopped(rule, other, value=matrix_of("mean"), inputs=[], aspects=[]) is None
    zscore = page_spec(matrix_steps=[{"rule": "stat.zscore_mean@1"}, {"rule": rule + "@1"}])
    assert (stopped(rule, zscore, value=matrix_of("zscore_mean"), inputs=[], aspects=[]) == "ZScaleUnderZScore") == (rule in ("scale.z_groups", "scale.z_pooled"))


@pytest.mark.parametrize("rule,setting", [("stat.fraction_of_cells", "detect_above"), ("stat.mean_expressing", "detect_above"), ("stat.zscore_mean", "clip")])
def test_a_threshold_the_grouping_sets_and_the_statistic_does_not_is_a_stop(rule, setting):
    nodes = page_spec(grouping_settings={setting: 1.0})
    assert stopped(rule, nodes) == "GroupingThreshold"
    assert stopped(rule, nodes, step={setting: None}) == "GroupingThreshold"
    assert stopped(rule, nodes, step={setting: 2.0}) is None                    # the statistic names its own: the moments handed over are of that
    assert stopped(rule, page_spec(grouping_settings={setting: None})) is None
    assert stopped(rule, page_spec(grouping_settings={"other": 1.0})) is None
    assert stopped(rule, page_spec()) is None


@pytest.mark.parametrize("rule,setting", [("row.fraction_of_cells", "detect_above"), ("row.mean_expressing", "detect_above"), ("row.zscore_mean", "clip")])
def test_a_threshold_the_grouping_sets_stops_a_row_rule_unless_the_matrix_step_of_its_statistic_names_one(rule, setting):
    stat = "stat." + rule.split(".")[1]
    nodes = page_spec(grouping_settings={setting: 1.0}, matrix_steps=[{"rule": stat + "@1", setting: None}])
    assert stopped(rule, nodes, node_id="c#set", **row_inputs()) == "GroupingThreshold"
    own = page_spec(grouping_settings={setting: 1.0}, matrix_steps=[{"rule": stat + "@1", setting: 2.0}])
    assert stopped(rule, own, node_id="c#set", **row_inputs()) is None
    assert stopped(rule, page_spec(matrix_steps=[{"rule": stat + "@1", setting: None}]), node_id="c#set", **row_inputs()) is None


@pytest.mark.parametrize("rule", ["stat.mean", "stat.sum", "stat.sd", "stat.mean_vs_rest", "stat.count"])
def test_a_grouping_threshold_stops_no_statistic_that_does_not_read_it(rule):
    assert stopped(rule, page_spec(grouping_settings={"detect_above": 1.0, "clip": 3.0})) is None


def test_mean_vs_rest_over_a_pool_that_turns_a_group_off_is_a_stop_and_the_other_statistics_are_not():
    off = [{"sizes": SIZES, "counted": [1, 0, 1, 1]}, *HOLDERS[1:]]
    with pytest.raises(MODULE.RestOverOffGroups):
        run("stat.mean_vs_rest", None, {}, off, ASPECTS)
    assert run("stat.mean", None, {}, off, ASPECTS) is not None
    held = run("stat.mean", None, {}, off, ASPECTS)
    with pytest.raises(MODULE.RestOverOffGroups):
        run("row.mean_vs_rest", None, {"sections": [1]}, [held], ["matrix"])
    assert run("row.mean", None, {"sections": [1]}, [held], ["matrix"]) is not None
    on = [{"sizes": SIZES, "counted": [1, 1, 1, 1]}, *HOLDERS[1:]]
    assert run("stat.mean_vs_rest", None, {}, on, ASPECTS) is not None
    assert run("stat.mean_vs_rest", None, {}, HOLDERS, ASPECTS) is not None


def test_a_stop_comes_before_the_missing_moments_that_would_give_none():
    assert stopped("stat.mean", page_spec(**NARROWING["visible only none"]), inputs=[], aspects=[]) == "GroupsTurnedOff"
    assert stopped("stat.mean", page_spec(), inputs=[], aspects=[]) is None


def test_a_node_the_page_narrows_is_not_computed_in_the_exported_script_and_says_why():
    """The cases' own Cell-Gene documents, made to narrow in each way, through the builder: every node of the family stops, with the stop's name."""
    import copy
    document = copy.deepcopy(next(c for c in CASES if c["name"] == "dots_signature")["document"])
    configs = document["view"]["layout"]["panelConfigs"]
    configs["cell-grouping-g"]["visible"] = {"mode": "except", "keys": [["c:group_a"]]}
    configs["cell-gene-a"]["cellAxis"]["unticked"] = ["c:group_b"]
    spec = build(document, site=SITE)
    assert spec["nodes"]["cell-gene-a#axis"]["choice"] == {"unticked": ["c:group_b"]}
    assert "choice" not in spec["nodes"]["cell-gene-b#axis"]
    for name in ("cell-gene-a", "cell-gene-b"):
        node = spec["nodes"][f"{name}#matrix"]
        ctx = au.make_ctx(S, node=node, aspects=[i.split("#", 1)[1] for i in node["inputs"]], spec=spec)
        with pytest.raises(Exception) as caught_error:
            MODULE.ADAPTERS[node["steps"][0]["rule"]](ctx["refs"]["group_statistic"], None, node["steps"][0], [{"sizes": SIZES}, {"moments": [M_A]}, {"moments": [M_C]}], ctx)
        assert type(caught_error.value).__name__ == ("LevelsChosenOnTheAxis" if name == "cell-gene-a" else "GroupsTurnedOff")


# --- an old statistic id on a colour or a size: the page reads it as another statistic and drops its limits (lane 12, B3) ----------------------------

@pytest.mark.parametrize("key", ["color.stat", "size.stat"])
def test_an_old_statistic_id_on_a_colour_or_a_size_is_a_stop(key):
    nodes = page_spec(matrix_settings={key: "pct_expressing", "color.layer": "X"})
    assert stopped("stat.fraction_of_cells", nodes) == "OldStatisticId"
    assert stopped("scale.z_groups", nodes, value=matrix_of("mean"), inputs=[], aspects=[]) == "OldStatisticId"
    assert stopped("row.mean", nodes, node_id="c#set", **row_inputs()) == "OldStatisticId"


def test_a_current_statistic_id_among_the_settings_is_no_stop():
    nodes = page_spec(matrix_settings={"color.stat": "fraction_of_cells", "color.layer": "X"})
    assert stopped("stat.mean", nodes) is None
    assert stopped("row.mean", nodes, node_id="c#set", **row_inputs()) is None


def test_a_built_cell_gene_with_an_old_statistic_id_keeps_it_in_the_settings_and_is_a_stop():
    import copy
    document = copy.deepcopy(next(c for c in CASES if c["name"] == "dots_signature")["document"])
    document["view"]["layout"]["panelConfigs"]["cell-gene-a"]["color"] = {"stat": "pct_expressing", "layer": "X", "limits": [0, 3], "center": 1}
    spec = build(document, site=SITE)
    assert spec["nodes"]["cell-gene-a#matrix"]["settings"]["color.stat"] == "pct_expressing"
    assert "color.stat" not in spec["nodes"]["cell-gene-b#matrix"].get("settings", {})
    for name, expected in (("cell-gene-a", "OldStatisticId"), ("cell-gene-b", None)):
        node = spec["nodes"][f"{name}#matrix"]
        ctx = au.make_ctx(S, node=node, aspects=[i.split("#", 1)[1] for i in node["inputs"]], spec=spec)
        try:
            MODULE.ADAPTERS[node["steps"][0]["rule"]](ctx["refs"]["group_statistic"], None, node["steps"][0], [{"sizes": SIZES}, {"moments": [M_A]}, {"moments": [M_C]}], ctx)
            got = None
        except Exception as caught_error:
            got = type(caught_error).__name__
        assert got == expected, name


def test_an_axis_levels_list_beside_an_empty_or_invalid_ticked_list_is_still_a_level_choice_the_builder_carries_and_the_adapter_stops_on():
    import copy
    for ticked in ([], [""], [3]):
        document = copy.deepcopy(next(c for c in CASES if c["name"] == "dots_signature")["document"])
        document["view"]["layout"]["panelConfigs"]["cell-gene-a"]["cellAxis"].update({"levels": ["c:group_a", "c:group_b"], "ticked": ticked})
        spec = build(document, site=SITE)
        assert spec["nodes"]["cell-gene-a#axis"]["choice"]["levels"] == ["c:group_a", "c:group_b"], ticked
        assert stopped("stat.mean", spec["nodes"], node_id="cell-gene-a#matrix") == "LevelsChosenOnTheAxis", ticked


# --- mutations of the adapter are caught ---------------------------------------------------------------------------------------

def mutated(old, new):
    """The adapter's ADAPTERS from its text with ``old`` replaced by ``new`` (once; it must be there)."""
    text = open(MODULE.__file__, encoding="utf-8").read()
    assert text.count(old) == 1, old
    namespace = {}
    exec(compile(text.replace(old, new), "mutant", "exec"), namespace)
    return namespace["ADAPTERS"]


def caught(adapters, body):
    """True when ``body(adapters)`` fails an assertion (or raises) on the mutant."""
    try:
        body(adapters)
    except Exception:
        return True
    return False


def check_measure(adapters):
    expected = S.count_measure(TABLE_M, tuple(POOLED), "sd")
    assert au.same(call_adapter(adapters, "count.stat", None, {"stat": "sd"}, COUNT_INPUTS, COUNT_ASPECTS), expected)


def check_sections(adapters):
    got = call_adapter(adapters, "row.mean", None, {"sections": [1]}, [matrix_of("mean", adapters=adapters)], ["matrix"])
    assert au.same(got, S.row_step("rows_mean", "mean", [M_C], GROUPS))


def check_counted(adapters):
    matrix = {**matrix_of("mean", adapters=adapters), "counted": [1, 1, 0, 1]}
    got = call_adapter(adapters, "scale.z_pooled", matrix, {})
    assert au.same(got["values"], S.group_scaling(matrix["values"], 3, GROUPS, "z_pooled", [S.pooled_reference(m, [1, 1, 0, 1]) for m in ROWS]))


def check_share(adapters):
    node, spec = table_spec(("x", "split"))
    got = call_adapter(adapters, "count.share:split", None, {}, [GRID], ["counts"], node=node, spec=spec)
    assert au.same(got, S.count_share(GRID["counts"], [{"input": "x", "levels": 2}, {"input": "split", "levels": 3}], "split"))


def check_statistic(adapters):
    got = call_adapter(adapters, "stat.mean", None, {}, HOLDERS, ASPECTS)
    assert au.same(got["values"], np.concatenate([S.group_statistic("mean", m, SIZES) for m in ROWS]))


def check_one_row(adapters):
    got = call_adapter(adapters, "row.downMean", None, {"sections": [1]}, [matrix_of("mean", adapters=adapters)], ["matrix"])
    assert au.same(got, S.group_statistic("mean", M_C, SIZES))


def check_scaling(adapters):
    matrix = matrix_of("mean")
    got = call_adapter(adapters, "scale.group", matrix, {})
    assert au.same(got["values"], S.group_scaling(matrix["values"], 3, GROUPS, "group"))


def check_count(adapters):
    got = call_adapter(adapters, "stat.count", None, {}, HOLDERS, ASPECTS)
    assert au.same(got["values"], S.group_statistic("count", None, SIZES))


def check_statistic_of_sd(adapters):
    got = call_adapter(adapters, "stat.sd", None, {}, HOLDERS, ASPECTS)
    assert au.same(got["values"], np.concatenate([S.group_statistic("sd", m, SIZES) for m in ROWS]))


def must_stop(adapters, name, rule, nodes, node_id="c#matrix", value=None, step=None, inputs=HOLDERS, aspects=ASPECTS):
    try:
        call_adapter(adapters, rule, value, step or {}, inputs, aspects, node=nodes[node_id], spec={"nodes": nodes})
    except Exception as error:
        assert type(error).__name__ == name, type(error).__name__
        return
    raise AssertionError("no stop")


def check_stop_visible(adapters):
    must_stop(adapters, "GroupsTurnedOff", "stat.mean", page_spec(visible={"mode": "except", "keys": [["c:a"]]}))


def check_stop_visible_only(adapters):
    must_stop(adapters, "GroupsTurnedOff", "stat.mean", page_spec(visible={"mode": "only", "keys": []}))


def check_stop_choice(adapters):
    must_stop(adapters, "LevelsChosenOnTheAxis", "row.mean", page_spec(choice={"unticked": ["c:b"]}), node_id="c#set", **{k: v for k, v in row_inputs().items()})


def check_stop_z_scale(adapters):
    nodes = page_spec(matrix_steps=[{"rule": "stat.zscore_mean@1"}, {"rule": "scale.z_pooled@1"}])
    must_stop(adapters, "ZScaleUnderZScore", "scale.z_pooled", nodes, value=matrix_of("zscore_mean"), inputs=[], aspects=[])


def check_stop_threshold(adapters):
    must_stop(adapters, "GroupingThreshold", "stat.fraction_of_cells", page_spec(grouping_settings={"detect_above": 1.0}))


def check_stop_row_threshold(adapters):
    nodes = page_spec(grouping_settings={"detect_above": 1.0}, matrix_steps=[{"rule": "stat.fraction_of_cells@1", "detect_above": None}])
    must_stop(adapters, "GroupingThreshold", "row.fraction_of_cells", nodes, node_id="c#set", **row_inputs())


def check_stop_rest(adapters):
    must_stop(adapters, "RestOverOffGroups", "stat.mean_vs_rest", {"n": {}}, node_id="n", inputs=[{"sizes": SIZES, "counted": [1, 0, 1, 1]}, *HOLDERS[1:]])


def check_stop_old_statistic(adapters):
    must_stop(adapters, "OldStatisticId", "stat.mean", page_spec(matrix_settings={"color.stat": "pct_expressing"}))


def check_stop_inner_grouping(adapters):
    nodes = page_spec()
    nodes["g#groups"]["inputs"] = ["h#groups"]
    nodes["h#groups"] = {"panel": "h", "aspect": "groups", "inputs": [], "steps": [{"rule": "groups.build@1", "visible": {"mode": "only", "keys": [["c:a"]]}}]}
    must_stop(adapters, "GroupsTurnedOff", "stat.mean", nodes)


MUTATIONS = {
    "a param dropped (the stat of count.stat)": ('(step.get("stat") or "mean")', '"mean"', check_measure),
    "a param dropped (the sections of a row rule)": ('named, sections = step.get("sections"), matrix.get("sections")',
                                                      'named, sections = None, matrix.get("sections")', check_sections),
    "a param dropped (the counted groups)": ('references = [pooled(m, value.get("counted")) for m in value["moments"]]',
                                              'references = [pooled(m, None) for m in value["moments"]]', check_counted),
    "two arguments swapped (the pool and the statistic)": ('function(held["moments"], None if pooled is None else tuple(pooled), stat)',
                                                            'function(held["moments"], stat, None if pooled is None else tuple(pooled))', check_measure),
    "two arguments swapped (the rows and the groups of a scaling)": ('function(value["values"], value["rows"], value["groups"], scaling, references)',
                                                                      'function(value["values"], value["groups"], value["rows"], scaling, references)', check_scaling),
    "two arguments swapped (the step and the statistic of row_step)": ('function(how, stat, rows, matrix["groups"])',
                                                                        'function(stat, how, rows, matrix["groups"])', check_sections),
    "the input picked by the wrong aspect (counts)": ('held = _picked(inputs, ctx, "counts")\n    if not held or not isinstance(held[0][1], dict)',
                                                      'held = _picked(inputs, ctx, "measure")\n    if not held or not isinstance(held[0][1], dict)', check_share),
    "the input picked by the wrong aspect (matrix)": ('for _, v, _ in _picked(inputs, ctx, "matrix"):', 'for _, v, _ in _picked(inputs, ctx, "counts"):',
                                                      check_one_row),
    "the sizes dropped from the count": ('columns = [function("count", None, sizes)]', 'columns = [function("count", None, None)]', check_count),
    "the statistic named by another rule": ('stat = _STAT[_rule(step)]\n    got = _gather', 'stat = "mean"\n    got = _gather', check_statistic_of_sd),
    "the grouping's visible not read (except)": ('(visible.get("mode") == "except" and bool(visible.get("keys")))', 'False', check_stop_visible),
    "the grouping's visible not read (only)": ('visible.get("mode") == "only" or', 'False or', check_stop_visible_only),
    "the plot's level choice not read": ('if node.get("choice"):\n            raise LevelsChosenOnTheAxis', 'if False:\n            raise LevelsChosenOnTheAxis', check_stop_choice),
    "the z Scale beside a z-score mean not stopped": ('if scaling in ("z_groups", "z_pooled") and any(', 'if scaling in () and any(', check_stop_z_scale),
    "the grouping's threshold not stopped": ('setting = _INHERITED.get(_rule(step).split(".")[1])', 'setting = None', check_stop_threshold),
    "the grouping's threshold not stopped for a row rule": ('return any(s.get(setting) is not None for s in node.get("steps")', 'return not any(s.get(setting) is not None for s in node.get("steps")', check_stop_row_threshold),
    "the pool of the rest not stopped": ('if counted is not None and any(not c for c in counted):', 'if False:', check_stop_rest),
    "the old statistic id not stopped": ('if "pct_expressing" in (node.get("settings") or {}).values():', 'if False:', check_stop_old_statistic),
    "the plot's own node not read for a stop": ('for node in [ctx.get("node") or {}, *_upstream(ctx)]:', 'for node in _upstream(ctx):', check_stop_old_statistic),
    "the groupings behind a grouping not followed": ('new = [n for n in node.get("inputs") or [] if n not in seen]', 'new = []', check_stop_inner_grouping),
    "the rows of every section read as one": ('sections[aspect.split(":", 1)[1]] = list(range(len(rows), len(rows) + len(held)))',
                                              'sections["0"] = list(range(len(rows), len(rows) + len(held)))', check_sections),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_a_mutated_adapter_fails_the_equality_check(name):
    old, new, body = MUTATIONS[name]
    original = types.SimpleNamespace(**{"ADAPTERS": MODULE.ADAPTERS})
    assert not caught(original.ADAPTERS, body), "the check must pass on the real adapter"
    assert caught(mutated(old, new), body), f"the mutation `{name}` went unnoticed"


# --- the groups an 0.8.2 link switched off, and the rules the script cannot feed (review round 2, stats N3, N6) ------------------------------------------

def override(entry):
    nodes = page_spec()
    nodes["g#stat"]["look"] = {"groupOverrides": [entry]}
    return nodes


@pytest.mark.parametrize("rule", STAT_STOP_RULES)
def test_a_statistic_over_a_group_an_older_override_switched_off_is_a_stop(rule):
    assert stopped(rule, override({"key": ["c:group_a"], "off": True})) == "GroupsTurnedOff"


@pytest.mark.parametrize("rule", SCALE_RULES)
def test_a_scaling_over_a_group_an_older_override_switched_off_is_a_stop(rule):
    assert stopped(rule, override({"key": ["c:group_a"], "off": True}), value=matrix_of("mean"), inputs=[], aspects=[]) == "GroupsTurnedOff"


def test_a_row_rule_over_a_group_an_older_override_switched_off_is_a_stop():
    assert stopped("row.mean", override({"key": ["c:group_a"], "off": True}), node_id="c#set", **row_inputs()) == "GroupsTurnedOff"


@pytest.mark.parametrize("entry", [{"key": ["c:group_a"], "off": False}, {"key": ["c:group_a"]}, {"off": True}, {"key": [], "off": True}, "off", None])
def test_an_override_that_switches_nothing_off_is_no_stop(entry):
    assert stopped("stat.mean", override(entry)) is None
    assert stopped("scale.z_groups", override(entry), value=matrix_of("mean"), inputs=[], aspects=[]) is None


def test_an_override_of_another_panels_grouping_is_no_stop():
    nodes = page_spec()
    nodes["other#stat"] = {"panel": "other", "aspect": "stat", "inputs": [], "steps": [], "look": {"groupOverrides": [{"key": ["c:group_a"], "off": True}]}}
    assert stopped("stat.mean", nodes) is None


#: a rule of each family whose input no node of a built specification supplies; its node is pseudocode (adapters/__init__.py UNFED)
UNFED_RULES = ["stat.mean@1", "scale.z_groups@1", "row.mean@1", "count.stat@1", "count.fraction_of_total@1", "count.zscore@1", "cellgene.range@1"]


@pytest.mark.parametrize("rule", UNFED_RULES)
def test_every_rule_the_script_cannot_feed_is_in_the_unfed_list(rule):
    from annzarro.agent.plotspec import adapters
    assert rule.startswith(adapters.UNFED), rule


def test_a_built_node_of_a_count_measure_or_a_colour_range_is_pseudocode_in_the_script():
    import re
    from annzarro.agent.plotspec import adapters
    from annzarro.tests.agent.plotspec import test_spec_reads_every_key as check7
    seen = set()
    for name, document in check7.corpus():
        spec = build(document, site=SITE)
        fed = {i for i, n in spec["nodes"].items() if any(str(st.get("rule", "")).startswith(("count.zscore@", "count.fraction_of_total@", "cellgene.range@")) for st in n.get("steps") or [])}
        if not fed:
            continue
        text = adapters.full_script(spec, limit=10 ** 9)
        code = {eval(x) for x in re.findall(r"^out\[(.*?)\] = _run\(", text, re.M)}
        assert not fed & code, (name, sorted(fed & code))
        seen |= {st["rule"] for i in fed for st in spec["nodes"][i]["steps"]}
    assert "cellgene.range@1" in seen, seen
