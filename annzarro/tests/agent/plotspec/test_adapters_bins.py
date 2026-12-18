"""The adapters of the family ``bins``: each equals the reference called directly with the arguments its step names."""
import inspect
import re

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.adapter_util import call, encodable, load, make_ctx, ref_module, same

R = ref_module("bins")
FAMILY = "bins"
BIN_RULES = ("bin.equal_width@1", "bin.equal_count@1", "bin.log@1", "bin.manual@1", "bin.categories@1")
SUBSET = "subset.rank@1"
#: Marked reference functions of the family with no adapter, with the reason.
NOT_ADAPTED = {}
#: Step params the adapter does not read, by rule base id, with the reason.
NOT_READ = {r: {"lo": "an output filled from the data (@data), not an input of the recipe", "hi": "an output filled from the data (@data), not an input of the recipe"}
            for r in ("bin.equal_width", "bin.log")}
SITE = {"subset_threshold": 1, "subset_size": 1}

RNG = np.random.default_rng(5)
VALUES = np.concatenate([RNG.normal(10, 20, 400), [0.0] * 30, [np.nan] * 5, [np.inf], [-3.5, 250.0, 1.0, 1.0]])
POSITIVE = np.abs(VALUES)
COUNTS = np.round(np.abs(RNG.normal(8, 5, 300)))
N_OBS = 500


def bin_step(rule, **params):
    return {"rule": rule, **params}


def run_bin(rule, values, step):
    return call(FAMILY, rule, "bin_edges", R, values, step)


def expected_bin(rule, values, recipe):
    method = rule.split("@")[0].split(".")[1]
    recipe = {"method": method, **{k: v for k, v in recipe.items() if v is not None}}
    found = R.bin_edges(values, recipe)
    levels, _ = R.bin_index(values, found, recipe)
    codes = np.where(levels == R.NO_LEVEL, -1, levels.astype(np.int64))
    return found, codes


# (rule, values, step params all set, step params none)
FULL = {
    "bin.equal_width@1": (POSITIVE, dict(bins=7, range=[2.0, 120.0], zero_bin=True, outside="exclude", edges_from="shown", edges_within="kept", lo=None, hi=None)),
    "bin.equal_count@1": (POSITIVE, dict(bins=3, zero_bin=True, outside="exclude", edges_from="shown", edges_within="kept")),
    "bin.log@1": (POSITIVE, dict(bins=6, range=[0.5, 100.0], zero_bin=True, outside="exclude", edges_from="shown", edges_within="kept", lo=None, hi=None)),
    "bin.manual@1": (VALUES, dict(thresholds=[0.0, 5.0, 40.0], zero_bin=True)),
    "bin.categories@1": (COUNTS, {}),
}
NONE_PARAMS = {
    "bin.equal_width@1": ("bins", "range", "zero_bin", "outside", "edges_from", "edges_within", "lo", "hi"),
    "bin.equal_count@1": ("bins", "zero_bin", "outside", "edges_from", "edges_within"),
    "bin.log@1": ("bins", "range", "zero_bin", "outside", "edges_from", "edges_within", "lo", "hi"),
}


def check_bin(rule, values, params):
    got = run_bin(rule, values, bin_step(rule, **params))
    found, codes = expected_bin(rule, values, params)
    assert got is not None
    assert same(got["codes"], codes) and got["codes"].dtype == np.int64
    assert same(np.asarray(got["edges"]), found["edges"])
    return got


@pytest.mark.parametrize("rule", BIN_RULES)
def test_the_factor_of_a_bin_rule_with_every_param_set_equals_the_reference(rule):
    values, params = FULL[rule]
    got = check_bin(rule, values, params)
    assert len(got["levels"]) > 1
    assert got["codes"].max() < len(got["levels"])
    if rule != "bin.categories@1":
        assert got["levels"][0] == "@zero" and (got["codes"] == 0).any()


@pytest.mark.parametrize("rule", ("bin.equal_width@1", "bin.equal_count@1", "bin.log@1", "bin.manual@1"))
def test_every_param_of_a_bin_rule_changes_the_result(rule):
    values, params = FULL[rule]
    full = run_bin(rule, values, bin_step(rule, **params))
    for key, value in params.items():
        if value is None or key in ("edges_from", "edges_within", "lo", "hi"):
            continue                       # these are validated and carried; they do not move an edge of this arithmetic
        if key == "outside" and rule == "bin.equal_count@1":
            continue                       # equal-count edges span the data: no value lies outside them
        without = {k: v for k, v in params.items() if k != key}
        if key == "thresholds":
            without[key] = [1.0]
        other = run_bin(rule, values, bin_step(rule, **without))
        assert not same(full, other), (rule, key)


@pytest.mark.parametrize("rule", BIN_RULES)
def test_a_second_setting_of_a_bin_rule_equals_the_reference_and_differs_from_the_first(rule):
    values, params = FULL[rule]
    second = {"bins": 5} if "bins" in params else ({"thresholds": [1.0, 2.0]} if rule == "bin.manual@1" else {})
    a = check_bin(rule, values, second)
    b = check_bin(rule, values, params)
    if second:
        assert not same(a, b)


@pytest.mark.parametrize("rule", ("bin.equal_width@1", "bin.equal_count@1", "bin.log@1"))
def test_a_bin_step_that_sets_nothing_equals_the_reference_with_its_defaults(rule):
    values = FULL[rule][0]
    got = run_bin(rule, values, bin_step(rule, **dict.fromkeys(NONE_PARAMS[rule])))
    found, codes = expected_bin(rule, values, {})
    assert same(got["codes"], codes) and same(np.asarray(got["edges"]), found["edges"])
    assert got["codes"].dtype == np.int64
    assert same(got, run_bin(rule, values, bin_step(rule)))


def test_a_manual_step_with_only_thresholds_and_a_categories_step_with_nothing_equal_the_reference():
    check_bin("bin.manual@1", VALUES, {"thresholds": [1.5, 9.0]})
    check_bin("bin.categories@1", COUNTS, {"zero_bin": None})


def test_the_levels_are_one_label_for_each_code():
    for rule in BIN_RULES:
        values, params = FULL[rule]
        for p in (params, {k: v for k, v in params.items() if k == "thresholds"}):
            got = run_bin(rule, values, bin_step(rule, **p))
            assert all(isinstance(x, str) for x in got["levels"])
            assert len(set(got["levels"])) == len(got["levels"])
            assert int(got["codes"].max()) < len(got["levels"])


def product_ids(method, values, **recipe):
    """The level ids the product gives a binning of ``values`` (``core/binning.py``: ``@zero``, ``bin:<i>``)."""
    from annzarro.core import binning as product
    found = product.edges(lambda: iter([np.asarray(values, dtype=np.float64)]), product.parse({"method": method, **recipe}, numeric=True))
    return product.level_ids(found)


@pytest.mark.parametrize("rule,recipe", [("bin.equal_width@1", dict(bins=4)), ("bin.equal_width@1", dict(bins=4, zero_bin=True)),
                                         ("bin.equal_count@1", dict(bins=3)), ("bin.log@1", dict(bins=5, zero_bin=True)),
                                         ("bin.manual@1", dict(thresholds=[1.0, 5.0, 40.0])), ("bin.manual@1", dict(thresholds=[2.0], zero_bin=True))])
def test_the_levels_are_the_products_level_ids(rule, recipe):
    method = rule.split("@")[0].split(".")[1]
    got = run_bin(rule, POSITIVE if method != "manual" else VALUES, bin_step(rule, **recipe))
    assert got["levels"] == product_ids(method, POSITIVE if method != "manual" else VALUES, **recipe)
    assert all(re.fullmatch(r"@zero|bin:[0-9]+", x) for x in got["levels"]) and got["levels"][-1] != "@na"


def test_a_degenerate_column_has_the_one_level_bin_0():
    got = run_bin("bin.equal_width@1", np.full(10, 4.0), bin_step("bin.equal_width@1", bins=3))
    assert got["levels"] == ["bin:0"] == product_ids("equal_width", np.full(10, 4.0), bins=3)
    zero = run_bin("bin.equal_width@1", np.full(10, 4.0), bin_step("bin.equal_width@1", bins=3, zero_bin=True))
    assert zero["levels"] == ["bin:0"]          # no cell is at zero: the axis lists @zero only when a cell is in it (cell_grid.py)
    with_zero = run_bin("bin.equal_width@1", np.array([0.0, 4.0, 4.0]), bin_step("bin.equal_width@1", bins=3, zero_bin=True))
    assert with_zero["levels"][0] == "@zero" and with_zero["codes"].tolist()[0] == 0


def test_a_number_split_by_its_values_has_the_level_id_of_each_value():
    from annzarro.core.cell_groups import canonical_label
    whole = run_bin("bin.categories@1", np.array([3.0, 1.0, 10.0, 3.0, np.nan]), bin_step("bin.categories@1"))
    assert whole["levels"] == ["c:1", "c:3", "c:10"] == [canonical_label(v) for v in (1, 3, 10)]
    fractions = np.array([0.5, 2.25, 0.5, 0.001, 123456789.0])
    got = run_bin("bin.categories@1", fractions, bin_step("bin.categories@1"))
    assert got["levels"] == [canonical_label(float(v)) for v in sorted(set(fractions.tolist()))] == ["c:0.001", "c:0.5", "c:2.25", "c:123456789"]
    ints = run_bin("bin.categories@1", np.array([7, 2, 7], dtype=np.int32), bin_step("bin.categories@1"))
    assert ints["levels"] == ["c:2", "c:7"]
    small = np.array([0.1, 0.25, 0.1], dtype=np.float32)
    assert run_bin("bin.categories@1", small, bin_step("bin.categories@1"))["levels"] == [canonical_label(np.float32(v)) for v in (0.1, 0.25)] == ["c:0.1", "c:0.25"]


def test_a_cell_with_no_value_is_marked_missing_and_a_cell_the_rule_leaves_out_is_not():
    values = np.array([1.0, np.nan, 2.0, 50.0, 3.0, np.nan])
    got = run_bin("bin.equal_width@1", values, bin_step("bin.equal_width@1", bins=3, range=[0.0, 3.0], outside="exclude"))
    assert got["missing"].tolist() == [False, True, False, False, False, True]
    assert got["codes"].tolist()[3] == -1 and got["codes"].tolist()[1] == -1, "both are in no level here; the grid tells them apart by `missing`"
    assert not got["missing"][3]
    infinite = run_bin("bin.equal_width@1", np.array([1.0, np.inf, -np.inf, np.nan]), bin_step("bin.equal_width@1", bins=2, range=[0.0, 3.0]))
    assert infinite["missing"].tolist() == [False, True, True, True], "under outside clamp an infinity has no value: the grid counts it in @na"
    kept_out = run_bin("bin.equal_width@1", np.array([1.0, np.inf, -np.inf, np.nan]), bin_step("bin.equal_width@1", bins=2, range=[0.0, 3.0], outside="exclude"))
    assert kept_out["missing"].tolist() == [False, False, False, True], "under outside exclude an infinity is left out of every level, not counted as missing"
    assert run_bin("bin.log@1", np.array([1.0, 8.0, -np.inf, np.inf]), bin_step("bin.log@1", bins=2, outside="exclude"))["missing"].tolist() == [False, False, True, False]
    low = np.array([-1.0, 0.0, 2.0, 8.0, np.nan])
    assert run_bin("bin.log@1", low, bin_step("bin.log@1", bins=2))["missing"].tolist() == [True, True, False, False, True]
    assert run_bin("bin.log@1", low, bin_step("bin.log@1", bins=2, zero_bin=True))["missing"].tolist() == [False, False, False, False, True]


def test_a_degenerate_column_has_the_one_level():
    got = run_bin("bin.equal_width@1", np.full(10, 3.0), bin_step("bin.equal_width@1"))
    assert got["levels"] == ["all"] or len(got["levels"]) == 1
    assert (got["codes"] == 0).all()
    empty = run_bin("bin.equal_count@1", np.full(4, np.nan), bin_step("bin.equal_count@1"))
    assert len(empty["levels"]) == 1 and (empty["codes"] == -1).all()


@pytest.mark.parametrize("rule", BIN_RULES)
def test_a_bin_step_without_a_column_or_over_a_factor_gives_none(rule):
    assert run_bin(rule, None, bin_step(rule, thresholds=[1.0])) is None
    assert run_bin(rule, {"codes": np.array([0]), "levels": ["a"]}, bin_step(rule, thresholds=[1.0])) is None


def test_the_reference_refusal_of_a_recipe_propagates():
    with pytest.raises(ValueError, match="bad_bins"):
        run_bin("bin.equal_width@1", VALUES, bin_step("bin.equal_width@1", bins=1))


@pytest.mark.parametrize("rule", BIN_RULES)
def test_a_bin_result_is_written_by_the_script(rule):
    values, params = FULL[rule]
    assert encodable(run_bin(rule, values, bin_step(rule, **params)))


# ---------------------------------------------------------------------------------------------------------------------- the subset

def subset_step(**params):
    return {"rule": SUBSET, **{"n": None, "seed": 0, "where": [], "balance": None, **params}}


def run_subset(step, inputs=(), aspects=(), value=""):
    value = np.arange(N_OBS, dtype=np.int64) if isinstance(value, str) else value
    return call(FAMILY, SUBSET, "subset_rows", R, value, step, inputs=inputs, aspects=aspects)


BATCH = np.array([f"batch_{i}" for i in RNG.choice(4, N_OBS, p=[.5, .3, .15, .05])], dtype=object)
PASSING = np.flatnonzero(RNG.normal(0, 1, N_OBS) > -0.3).astype(np.int64)


def test_the_rows_of_a_subset_equal_the_reference():
    got = run_subset(subset_step(n=120, seed=7))
    assert same(got, R.subset_rows(N_OBS, 120, 7, None)) and got.dtype == np.int64
    assert not same(got, run_subset(subset_step(n=120, seed=8)))
    assert not same(got, run_subset(subset_step(n=121, seed=7)))


def test_a_subset_with_every_param_set_equals_the_reference():
    mask = np.zeros(N_OBS, dtype=bool)
    mask[PASSING] = True
    step = subset_step(n=60, seed=3, where=[{"col": "x", "op": ">", "value": -0.3}], balance="batch", part=1)
    got = run_subset(step, inputs=[PASSING, BATCH], aspects=["filter:rows", "column:batch"])
    assert same(got, R.subset_rows(N_OBS, 60, 3, mask, part=1, balance=BATCH))
    plain = R.subset_rows(N_OBS, 60, 3, None)
    assert not same(got, plain)
    assert not same(got, R.subset_rows(N_OBS, 60, 3, mask, part=0, balance=BATCH))
    assert not same(got, R.subset_rows(N_OBS, 60, 3, mask, part=1))
    assert not same(got, R.subset_rows(N_OBS, 60, 3, None, part=1, balance=BATCH))


def test_a_stored_part_is_the_part_of_the_subset_and_a_part_that_does_not_exist_is_an_error():
    for part in (0, 1, 2):
        got = run_subset(subset_step(n=120, seed=7, part=part))
        assert same(got, R.subset_rows(N_OBS, 120, 7, None, part=part))
    parts = [run_subset(subset_step(n=120, seed=7, part=part)) for part in (0, 1, 2)]
    assert not same(parts[0], parts[1]) and not same(parts[1], parts[2]) and not same(parts[0], parts[2])
    assert same(run_subset(subset_step(n=120, seed=7, part=None)), parts[0]) and same(run_subset(subset_step(n=120, seed=7)), parts[0])
    with pytest.raises(Exception, match="does not exist") as caught:
        run_subset(subset_step(n=120, seed=7, part=5))
    assert type(caught.value).__name__ == "PartRefused"          # named, not the builtin ValueError of the reference


def test_a_subset_that_sets_nothing_is_every_row():
    step = {"rule": SUBSET, "n": None, "seed": 0, "where": None, "balance": None, "part": None}
    assert same(run_subset(step), R.subset_rows(N_OBS, None, 0, None))
    assert same(run_subset({"rule": SUBSET}), np.arange(N_OBS, dtype=np.int64))


def test_a_subset_that_needs_a_column_it_has_not_gives_none():
    assert run_subset(subset_step(n=10, balance="batch")) is None
    assert run_subset(subset_step(n=10, where=[{"col": "x", "op": ">", "value": 0}])) is None
    assert run_subset(subset_step(n=10, balance="batch"), inputs=[{"codes": np.zeros(N_OBS, dtype=np.int64), "levels": ["a"]}], aspects=["factor:batch"]) is None
    assert run_subset(subset_step(n=10), value=None) is None


def test_a_subset_result_is_written_by_the_script():
    assert encodable(run_subset(subset_step(n=50, seed=2)))


# ---------------------------------------------------------------------------------------------------------------------- the tables

def test_needs_and_adapters_name_the_same_rules_and_every_reference_rule_of_the_family_is_adapted():
    module = load(FAMILY)
    assert set(module.NEEDS) == set(module.ADAPTERS) == {*BIN_RULES, SUBSET}
    for rule_id, (version, function) in reference.REFERENCES.items():
        if function.__module__ == R.__name__:
            assert f"{rule_id}@{version}" in module.ADAPTERS or f"{rule_id}@{version}" in NOT_ADAPTED, rule_id
    assert all(reason for reason in NOT_ADAPTED.values())
    assert all(isinstance(v, tuple) for v in module.NEEDS.values())


def test_every_param_the_registry_names_for_a_rule_is_read_or_has_a_reason():
    text = inspect.getsource(load(FAMILY))
    for rule_id in (*BIN_RULES, SUBSET):
        base = rule_id.split("@")[0]
        for param in facts.rules()[base]["params"]:
            reason = NOT_READ.get(base, {}).get(param)
            assert reason or re.search(r"[\"']%s[\"']" % re.escape(param), text), (base, param)


# ---------------------------------------------------------------------------------------------------------------------- the mutations

def exec_module(text):
    namespace = {"__name__": "mutant"}
    exec(compile(text, "mutant", "exec"), namespace)
    return namespace


def mutant_call(namespace, rule, reference_name, value, step, inputs=(), aspects=()):
    ctx = make_ctx(R, aspects=aspects)
    return namespace["ADAPTERS"][rule](ctx["refs"][reference_name], value, step, list(inputs), ctx)


def mutated(old, new):
    text = inspect.getsource(load(FAMILY))
    assert text.count(old) == 1, old
    return exec_module(text.replace(old, new))


def bin_equal(namespace, rule):
    values, params = FULL[rule]
    got = mutant_call(namespace, rule, "bin_edges", values, bin_step(rule, **params))
    found, codes = expected_bin(rule, values, params)
    return same(got["codes"], codes) and same(np.asarray(got["edges"]), found["edges"])


def test_the_unmutated_module_passes_the_check_the_mutations_must_fail():
    ns = exec_module(inspect.getsource(load(FAMILY)))
    assert all(bin_equal(ns, rule) for rule in BIN_RULES)


def test_a_dropped_param_fails_the_equality():
    ns = mutated('"bins", "thresholds", "zero_bin", "range"', '"thresholds", "zero_bin", "range"')
    assert not bin_equal(ns, "bin.equal_width@1")
    ns = mutated('"zero_bin", "range", "outside"', '"range", "outside"')
    assert not bin_equal(ns, "bin.log@1")
    ns = mutated('"thresholds", "zero_bin", "range"', '"thresholds", "range"')
    assert not bin_equal(ns, "bin.equal_count@1")


def test_a_wrong_method_fails_the_equality():
    ns = mutated('step["rule"].split("@")[0].split(".")[1]', '"equal_count"')
    assert not bin_equal(ns, "bin.equal_width@1")


def test_swapped_arguments_of_the_subset_fail_the_equality():
    ns = mutated('function(n_obs, n, seed, eligible', 'function(n_obs, seed, n, eligible')
    got = mutant_call(ns, SUBSET, "subset_rows", np.arange(N_OBS, dtype=np.int64), subset_step(n=120, seed=7))
    assert not same(got, R.subset_rows(N_OBS, 120, 7, None))


def test_an_input_picked_by_the_wrong_aspect_fails_the_equality():
    ns = mutated('("column", "factor")', '("filter",)')
    mask = np.zeros(N_OBS, dtype=bool)
    mask[PASSING] = True
    step = subset_step(n=60, seed=3, where=[{"col": "x", "op": ">", "value": -0.3}], balance="batch", part=1)
    try:
        got = mutant_call(ns, SUBSET, "subset_rows", np.arange(N_OBS, dtype=np.int64), step, inputs=[PASSING, BATCH], aspects=["filter:rows", "column:batch"])
    except IndexError:
        return                              # the rows read as a column: the mutant fails outright
    assert not same(got, R.subset_rows(N_OBS, 60, 3, mask, part=1, balance=BATCH))


def test_a_dropped_part_fails_the_equality():
    ns = mutated('part=0 if part is None else part', 'part=0')
    step = subset_step(n=60, seed=3, part=1)
    got = mutant_call(ns, SUBSET, "subset_rows", np.arange(N_OBS, dtype=np.int64), step)
    assert not same(got, R.subset_rows(N_OBS, 60, 3, None, part=1))


# ---------------------------------------------------------------------------------------------------------------------- real steps

def test_every_bin_and_subset_step_the_builder_makes_is_accepted_on_a_synthetic_input():
    seen = set()
    for case in cm.CASES:
        spec = build(case["document"], site=SITE)
        nodes = dict(spec["nodes"])
        nodes["view#subset"] = {"steps": [spec["view"]["subset"]]}
        for node_id, node in nodes.items():
            for step in node["steps"]:
                rule = step["rule"]
                if rule == SUBSET:
                    got = run_subset({k: v for k, v in step.items()})
                    assert got is not None and encodable(got)
                    seen.add(rule)
                elif rule in BIN_RULES:
                    values = np.concatenate([[0.0, 1.0, 2.0, 5.0, 9.0, np.nan], POSITIVE[:50]])
                    params = {k: v for k, v in step.items() if k != "rule"}
                    if rule == "bin.manual@1" and not params.get("thresholds"):
                        params["thresholds"] = [1.0]
                    got = run_bin(rule, values, bin_step(rule, **params))
                    assert encodable(got) and len(got["codes"]) == len(values), (case["name"], node_id)
                    seen.add(rule)
    assert {"bin.equal_width@1", "bin.equal_count@1", "bin.log@1", SUBSET} <= seen


# --- the edges of a grouping come from every cell; a part the product refuses; the level ids of numbers ------------------------------------------


def run_bin_on_rows(rule, every, rows, step, readable=True):
    """The adapter on the rows ``rows`` of the column ``every``, as the script calls it (``ctx['rows']`` the node's rows, ``read_source`` the column over every cell)."""
    ctx = make_ctx(R, node={"source": {"slot": "obs", "key": "x", "axis": "cells"}})
    ctx["rows"] = np.asarray(rows, dtype=np.int64)
    if readable:
        ctx["read_source"] = lambda source: every
    return load(FAMILY).ADAPTERS[rule](ctx["refs"]["bin_edges"], every[ctx["rows"]], step, [], ctx)


@pytest.mark.parametrize("rule, params", [("bin.equal_count@1", {"bins": 3}), ("bin.equal_width@1", {"bins": 4}), ("bin.log@1", {"bins": 3, "zero_bin": True})])
def test_edges_from_all_are_found_over_every_cell_and_edges_from_shown_over_the_rows(rule, params):
    every = np.abs(np.random.default_rng(2).normal(5, 9, 300)) ** 1.5
    rows = np.argsort(every)[60:240]
    over_all = run_bin_on_rows(rule, every, rows, bin_step(rule, edges_from="all", **params))
    over_shown = run_bin_on_rows(rule, every, rows, bin_step(rule, edges_from="shown", **params))
    assert over_all["edges"] == run_bin(rule, every, bin_step(rule, **params))["edges"] != over_shown["edges"]
    assert over_shown["edges"] == run_bin(rule, every[rows], bin_step(rule, **params))["edges"]
    method = {"method": rule.split("@")[0].split(".")[1], **params}
    levels, _ = R.bin_index(every[rows], R.bin_edges(every, method), method)
    expected = np.where(levels == R.NO_LEVEL, -1, levels.astype(np.int64))
    if params.get("zero_bin") and not (expected == 0).any():        # the reference's level 0 is the zero bin; with no cell in it the axis has no such level
        expected = np.where(expected > 0, expected - 1, expected)
    assert over_all["codes"].tolist() == expected.tolist()


def test_edges_from_all_over_rows_with_no_way_to_read_every_cell_is_a_named_stop():
    every = np.arange(50.0)
    with pytest.raises(Exception) as caught:
        run_bin_on_rows("bin.equal_count@1", every, np.arange(10), bin_step("bin.equal_count@1", bins=2, edges_from="all"), readable=False)
    assert type(caught.value).__name__ == "EdgesNeedEveryCell"
    with_all_rows = run_bin("bin.equal_count@1", every, bin_step("bin.equal_count@1", bins=2, edges_from="all"))
    assert with_all_rows["edges"] == run_bin("bin.equal_count@1", every, bin_step("bin.equal_count@1", bins=2))["edges"]


@pytest.mark.parametrize("part", [True, -1, 1.5, "1", 2 ** 63])
def test_a_part_the_product_refuses_is_a_named_stop(part):
    with pytest.raises(Exception) as caught:
        run_subset(subset_step(n=120, seed=7, part=part))
    assert type(caught.value).__name__ == "PartRefused"


def test_a_part_written_as_a_whole_float_is_the_integer_part():
    assert same(run_subset(subset_step(n=120, seed=7, part=2.0)), R.subset_rows(N_OBS, 120, 7, None, part=2))


def test_a_float_category_has_the_level_id_the_page_writes():
    got = run_bin("bin.categories@1", np.array([1e-05, 1.5e-07, 0.0001, 0.5, 2.0, 1e21, 123456.789]), bin_step("bin.categories@1"))
    assert got["levels"] == ["c:1.5e-7", "c:0.00001", "c:0.0001", "c:0.5", "c:2", "c:123456.789", "c:1e+21"]


# --- a stored subset with a null n or a null seed (the builder writes null for a value that is no whole number) ------------------------------

def test_a_null_n_is_every_cell_as_the_page_reads_it():
    """subset.js canonicalSubset: ``n: null`` is valid (every cell); core/subset.py ``_int(..., allow_none=True)`` agrees."""
    assert same(run_subset(subset_step(n=None, seed=7)), R.subset_rows(N_OBS, None, 7, None))


@pytest.mark.parametrize("params", [{"seed": None}, {"n": None, "seed": None}, {"n": 120, "seed": None}], ids=["null seed", "both null", "n and null seed"])
def test_a_null_seed_is_a_named_stop(params):
    """canonicalSubset throws on a seed that is no whole number from 0 (only ``undefined`` means 0), so the page drops the subset and opens the
    site's default one: no number of ours matches it, and the stop is named."""
    with pytest.raises(Exception) as caught:
        run_subset(subset_step(**params))
    assert type(caught.value).__name__ == "SubsetValueDropped"


def test_a_subset_the_builder_says_it_dropped_a_value_of_is_a_named_stop():
    spec = {"findings": [{"level": "warn", "code": "subset_value_dropped", "message": "x"}]}
    with pytest.raises(Exception) as caught:
        call(FAMILY, SUBSET, "subset_rows", R, np.arange(N_OBS, dtype=np.int64), subset_step(n=None, seed=3), spec=spec)
    assert type(caught.value).__name__ == "SubsetValueDropped"
    other = {"findings": [{"level": "warn", "code": "something_else", "message": "x"}]}
    assert same(call(FAMILY, SUBSET, "subset_rows", R, np.arange(N_OBS, dtype=np.int64), subset_step(n=None, seed=3), spec=other),
                R.subset_rows(N_OBS, None, 3, None))
