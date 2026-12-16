"""The adapters of the grid and of the grouping (``adapters/groups.py``) are held to the reference called directly."""
import ast
import inspect
import pathlib
import types

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import adapter_util as U
from annzarro.tests.agent.plotspec import cases as case_module

FAMILY = "groups"
R = U.ref_module("groups")
MODULE = U.load(FAMILY)
TEXT = pathlib.Path(MODULE.__file__).read_text(encoding="utf-8")
SITE = {"subset_threshold": 200_000, "subset_size": 100_000}

#: Rules of the family's reference that this module does not adapt, and why (none: every reference rule has an adapter).
NOT_ADAPTED = {}
#: Step params the adapter does not read, by rule, and why.
NOT_READ = {
    "count.count": {},
    "grid.counts": {k: "the grid does not make levels: the factor nodes' steps carry them" for k in ("unticked", "ticked", "fixed", "levels", "rest")},
    "groups.build": {"partitionings": "the factor inputs are the partitionings",
                     **{k: "the reference starts from codes; on a groups node the factor nodes carry them, on a factor node only a listed level changes the factor" for k in ("fixed", "rest")}},
}

# One literal factor of each form, 12 cells.
RAW_TEXT = np.array(["group_b", "group_a", "group_c", "group_a", "group_b", "", "group_a", "group_c", "group_a", "group_b", "group_a", "group_a"])
RAW_NUM = np.array([2.0, 1.0, np.nan, 1.0, 3.0, 2.0, 1.0, 2.0, 1.0, 2.0, 3.0, 1.0])
BINNED = {"codes": np.array([0, 1, 1, -1, 2, 2, 0, 1, 0, 1, 2, 0], dtype=np.int64), "levels": ["bin_0", "bin_1", "bin_2"], "edges": [0, 1, 2, 3]}
#: What the factors become: the codes and levels of the shared format, written by hand.
TEXT_CODES = [1, 0, 2, 0, 1, -1, 0, 2, 0, 1, 0, 0]
NUM_CODES = [1, 0, -1, 0, 2, 1, 0, 1, 0, 1, 2, 0]


def counts_of(*factors, **step):
    return U.call(FAMILY, "grid.counts@1", "cell_grid", R, None, {"rule": "grid.counts@1", **step}, factors, aspects=[f"factor:{k}" for k in "xyzw"[:len(factors)]])


def groups_of(*factors, **step):
    return U.call(FAMILY, "groups.build@1", "group_cells", R, None, {"rule": "groups.build@1", **step}, factors,
                  aspects=[f"factor:{i}" for i in range(len(factors))])


def direct_grid(codes, levels, **kw):
    return R.cell_grid(codes, levels, **kw)


def direct_groups(codes, levels, **kw):
    return R.group_cells(codes, levels, **kw)


TEXT_LEVELS, NUM_LEVELS, BIN_LEVELS = ["group_a", "group_b", "group_c"], [1.0, 2.0, 3.0], ["bin_0", "bin_1", "bin_2"]
#: What the grid (not the grouping) makes of a raw column with missing values: the missing cells in a level ``@na``, last (the product's grid does).
NA_TEXT = (np.array([3 if c < 0 else c for c in TEXT_CODES]), TEXT_LEVELS + ["@na"])
NA_NUM = (np.array([3 if c < 0 else c for c in NUM_CODES]), NUM_LEVELS + ["@na"])


# ------------------------------------------------------------------------------------------------ the factor forms

def test_a_raw_text_column_is_factorized_in_code_point_order_with_the_empty_text_missing():
    got = counts_of(RAW_TEXT)
    assert U.same(got, direct_grid([NA_TEXT[0]], [NA_TEXT[1]]))
    assert got["counts"].tolist() == [6, 3, 2, 1] and got["cells_counted"] == 12 and got["cells_shown"] == 12


def test_a_raw_number_column_is_factorized_numerically_with_nan_missing():
    got = counts_of(RAW_NUM)
    assert U.same(got, direct_grid([NA_NUM[0]], [NA_NUM[1]]))
    assert got["counts"].tolist() == [5, 4, 2, 1] and got["cells_counted"] == 12


def test_numbers_sort_by_value_not_by_their_text():
    column = np.array([10.0, 9.0, 100.0, 9.0])
    assert counts_of(column)["counts"].tolist() == [2, 1, 1]
    assert groups_of(column)["keys"] == [["9.0"], ["10.0"], ["100.0"]]


def test_a_none_in_an_object_column_is_missing():
    column = np.array(["group_b", None, "group_a", "", "group_a"], dtype=object)
    assert U.same(counts_of(column), direct_grid([np.array([1, 2, 0, 2, 0])], [["group_a", "group_b", "@na"]]))


def test_a_cell_a_bin_rule_left_out_is_in_no_level_and_a_cell_with_no_value_is_in_the_level_na():
    left_out = {"codes": np.array([0, -1, 1, 1]), "levels": ["bin_0", "bin_1"], "missing": np.array([False, False, False, False])}
    assert counts_of(left_out)["counts"].tolist() == [1, 2] and counts_of(left_out)["cells_counted"] == 3
    no_value = dict(left_out, missing=np.array([False, True, False, False]))
    got = counts_of(no_value)
    assert got["counts"].tolist() == [1, 2, 1] and got["cells_counted"] == 4
    assert groups_of(no_value)["sizes"] == [1, 2], "a grouping leaves a cell with no value in no group"


def test_a_binned_factor_is_read_by_its_codes_and_levels():
    assert U.same(counts_of(BINNED), direct_grid([BINNED["codes"]], [BIN_LEVELS]))


def test_a_raw_column_and_the_same_factor_in_codes_give_the_same_grid():
    codes = {"codes": np.array(TEXT_CODES), "levels": TEXT_LEVELS, "missing": RAW_TEXT == ""}
    assert U.same(counts_of(RAW_TEXT, BINNED), counts_of(codes, BINNED))
    assert U.same(groups_of(RAW_TEXT, BINNED), groups_of(codes, BINNED))


# ------------------------------------------------------------------------------------------------ grid.counts

@pytest.mark.parametrize("rule", ["grid.counts@1", "count.count@1"])
def test_the_grid_of_two_factors_is_the_reference_grid_with_the_first_axis_slowest(rule):
    got = U.call(FAMILY, rule, "cell_grid", R, None, {"rule": rule}, [RAW_TEXT, BINNED], aspects=["factor:x", "factor:split"])
    want = direct_grid([NA_TEXT[0], BINNED["codes"]], [NA_TEXT[1], BIN_LEVELS])
    assert U.same(got, want) and got["shape"] == [4, 3]
    swapped = U.call(FAMILY, rule, "cell_grid", R, None, {"rule": rule}, [BINNED, RAW_TEXT], aspects=["factor:x", "factor:split"])
    assert not U.same(swapped, got) and swapped["shape"] == [3, 4]


def test_the_page_modes_become_the_grids_modes_and_only_check_the_axes():
    pairs = {"bar": 1, "pie": 3, "heatmap": 2, "histogram": 2, "density": 1, "hist2d": 2, "density2d": 3}
    for mode, axes in pairs.items():
        got = counts_of(*[RAW_TEXT, BINNED, RAW_NUM][:axes], mode=mode)
        wire = {"bar": "categorical", "pie": "categorical", "heatmap": "categorical", "histogram": "1d", "density": "1d", "hist2d": "2d", "density2d": "2d"}[mode]
        assert U.same(got, direct_grid([NA_TEXT[0], BINNED["codes"], NA_NUM[0]][:axes], [NA_TEXT[1], BIN_LEVELS, NA_NUM[1]][:axes], mode=wire)), mode
    for mode in ("1d", "2d", "categorical"):
        assert U.same(counts_of(RAW_TEXT, BINNED, mode=mode), direct_grid([NA_TEXT[0], BINNED["codes"]], [NA_TEXT[1], BIN_LEVELS], mode=mode))


def test_a_mode_with_the_wrong_number_of_axes_raises_the_references_error():
    with pytest.raises(ValueError, match="takes 2 to 3 axes"):
        counts_of(RAW_TEXT, mode="hist2d")
    with pytest.raises(ValueError, match="takes 1 to 2 axes"):
        counts_of(RAW_TEXT, BINNED, RAW_NUM, mode="histogram")
    assert counts_of(RAW_TEXT, BINNED, RAW_NUM)["shape"] == [4, 3, 4]
    with pytest.raises(ValueError, match="takes 1 to 3 axes"):
        counts_of(RAW_TEXT, BINNED, RAW_NUM, RAW_NUM)


def test_a_step_that_sets_nothing_is_the_reference_with_its_defaults():
    step = {"rule": "grid.counts@1", "mode": None, "unticked": None, "ticked": None, "fixed": None, "levels": None, "rest": None}
    got = U.call(FAMILY, "grid.counts@1", "cell_grid", R, None, step, [RAW_TEXT, BINNED], aspects=["factor:x", "factor:y"])
    assert U.same(got, direct_grid([NA_TEXT[0], BINNED["codes"]], [NA_TEXT[1], BIN_LEVELS]))


def test_the_params_the_grid_does_not_read_change_nothing():
    plain = counts_of(RAW_TEXT, BINNED, mode="bar")
    every = counts_of(RAW_TEXT, BINNED, mode="bar", unticked=["c:group_a"], ticked=["c:group_b"], fixed=True, levels=["c:group_c"], rest="exclude")
    assert U.same(plain, every)


def test_the_grid_reads_only_the_factor_inputs_and_in_their_order():
    rows = np.arange(12, dtype=np.int64)
    got = U.call(FAMILY, "grid.counts@1", "cell_grid", R, None, {"rule": "grid.counts@1", "mode": "heatmap"}, [rows, RAW_TEXT, rows, BINNED],
                 aspects=["subset", "factor:x", "rows", "factor:y"], row_input=0)
    assert U.same(got, direct_grid([NA_TEXT[0], BINNED["codes"]], [NA_TEXT[1], BIN_LEVELS], mode="categorical"))


def test_the_sets_mode_is_not_computed_from_factors():
    assert counts_of(RAW_TEXT, BINNED, mode="venn") is None and counts_of(RAW_TEXT, BINNED, mode="sets") is None


# ------------------------------------------------------------------------------------------------ groups.build

def test_the_groups_of_two_factors_are_the_reference_groups_with_every_param_read():
    codes, levels = [np.array(TEXT_CODES), BINNED["codes"]], [TEXT_LEVELS, BIN_LEVELS]
    small = {"threshold": 3, "mode": "collect"}
    visible = {"mode": "only", "keys": [["group_a", "bin_0"], ["group_b", "bin_1"]]}
    plain = groups_of(RAW_TEXT, BINNED)
    every = groups_of(RAW_TEXT, BINNED, separator=" / ", small=small, visible=visible)
    assert U.same(plain, direct_groups(codes, levels))
    assert U.same(every, direct_groups(codes, levels, small=small, separator=" / ", visible=visible))
    assert not U.same(every, plain)
    assert every["groups"][0] == "group_a / bin_0" and every["groups"][-1] == "@small"
    for part in (dict(separator="::"), dict(small={"threshold": 3, "mode": "hide"}), dict(visible={"mode": "except", "keys": [["group_a", "bin_0"]]})):
        assert not U.same(groups_of(RAW_TEXT, BINNED, **part), plain), part
        assert U.same(groups_of(RAW_TEXT, BINNED, **part), direct_groups(codes, levels, **part)), part


def test_the_group_names_are_text_when_the_levels_are_numbers():
    got = groups_of(RAW_NUM)
    assert got["groups"] == ["1.0", "2.0", "3.0"] and got["sizes"] == [5, 4, 2]
    assert U.same(got, direct_groups([np.array(NUM_CODES)], [["1.0", "2.0", "3.0"]]))


def test_a_step_that_sets_nothing_on_a_groups_node_is_the_reference_with_its_defaults():
    step = {"rule": "groups.build@1", "partitionings": None, "separator": None, "small": None, "visible": None, "unticked": None, "ticked": None,
            "fixed": None, "levels": None, "rest": None}
    got = U.call(FAMILY, "groups.build@1", "group_cells", R, None, step, [RAW_TEXT, BINNED], aspects=["factor:0", "factor:1"])
    assert U.same(got, direct_groups([np.array(TEXT_CODES), BINNED["codes"]], [TEXT_LEVELS, BIN_LEVELS]))


def test_a_groups_node_whose_step_lists_levels_ignores_them_as_the_factor_nodes_carry_them():
    assert U.same(groups_of(RAW_TEXT, unticked=["c:group_a"], rest="other", fixed=True, partitionings=[{}]), groups_of(RAW_TEXT))


def factor_step(value, **step):
    return U.call(FAMILY, "groups.build@1", "group_cells", R, value, {"rule": "groups.build@1", **step}, [np.arange(3)], aspects=["subset"])


def test_a_factor_node_keeps_its_factor_through_the_grouping_step():
    assert U.same(factor_step(BINNED, rest="exclude"), BINNED)
    got = factor_step(RAW_TEXT, rest="other", fixed=False)
    assert U.same(got, {"codes": np.array(TEXT_CODES), "levels": TEXT_LEVELS}) and got["codes"].dtype == np.int64
    assert U.same(factor_step(RAW_NUM), {"codes": np.array(NUM_CODES), "levels": NUM_LEVELS})
    assert U.same(factor_step({"codes": [0, 1], "levels": ["a", "b"]}), {"codes": np.array([0, 1]), "levels": ["a", "b"]})


def test_a_factor_node_that_lists_levels_is_not_computed_since_the_reference_does_not_take_them():
    for key in ("unticked", "ticked", "levels"):
        assert factor_step(RAW_TEXT, **{key: ["c:group_c"]}) is None, key
    assert factor_step(RAW_TEXT, unticked=[], ticked=None) is not None


def test_a_factor_node_feeds_the_grid_and_the_groups_node_as_a_factor():
    made = factor_step(BINNED)
    assert U.same(counts_of(made, RAW_TEXT), counts_of(BINNED, RAW_TEXT))
    assert U.same(groups_of(made), groups_of(BINNED))


# ------------------------------------------------------------------------------------------------ absent inputs, encoding, family

@pytest.mark.parametrize("rule,name", [("grid.counts@1", "cell_grid"), ("count.count@1", "cell_grid"), ("groups.build@1", "group_cells")])
def test_none_or_missing_inputs_give_none(rule, name):
    def run(inputs, aspects, value=None):
        return U.call(FAMILY, rule, name, R, value, {"rule": rule}, inputs, aspects=aspects)
    assert run([], []) is None
    assert run([None], ["factor:x"]) is None
    assert run([RAW_TEXT, None], ["factor:x", "factor:y"]) is None
    assert run([RAW_TEXT], ["subset"]) is None
    assert run([{"codes": None, "levels": None}], ["factor:x"]) is None
    assert run([RAW_TEXT], []) is None


def test_the_results_are_encodable_and_the_list_levels_are_plain_python():
    for got in (counts_of(RAW_TEXT, BINNED), counts_of(RAW_NUM), groups_of(RAW_TEXT, BINNED, small={"threshold": 3, "mode": "collect"}),
                groups_of(RAW_NUM), factor_step(RAW_NUM), factor_step(BINNED)):
        assert U.encodable(got)
    assert all(type(v) is float for v in factor_step(RAW_NUM)["levels"])
    assert all(type(v) is str for v in factor_step(RAW_TEXT)["levels"])


def test_needs_and_adapters_name_the_same_rules_and_every_reference_rule_is_adapted_or_excused():
    assert set(MODULE.NEEDS) == set(MODULE.ADAPTERS)
    assert MODULE.NEEDS["grid.counts@1"] == ("factor",) and MODULE.NEEDS["count.count@1"] == ("factor",)
    marked = {f"{rule}@{version}" for rule, (version, function) in reference.REFERENCES.items() if function.__module__ == R.__name__}
    assert marked == {"count.count@1", "grid.counts@1", "groups.build@1"}
    assert marked - set(NOT_ADAPTED) == set(MODULE.ADAPTERS)
    assert all(reason for reason in NOT_ADAPTED.values())
    tree = ast.parse(TEXT)
    names = {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
    assert {"NEEDS", "ADAPTERS"} <= names
    needs = next(n.value for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "NEEDS")
    assert isinstance(needs, ast.Dict) and all(isinstance(k, ast.Constant) for k in needs.keys)
    assert "annzarro" not in TEXT.lower() and ast.get_docstring(tree)
    imports = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imports == {"numpy"}


def test_every_param_the_registry_names_is_read_or_excused_with_a_reason():
    rules = facts.rules()
    for rule_id, adapter in MODULE.ADAPTERS.items():
        base, source = rule_id.split("@")[0], inspect.getsource(adapter)
        excused = NOT_READ[base]
        assert all(excused.values())
        params = rules[base].get("params", {})
        assert set(excused) <= set(params), rule_id
        for param in params:
            assert (f'"{param}"' in source) != (param in excused), (rule_id, param)


# ------------------------------------------------------------------------------------------------ the steps of the builder

def test_every_step_of_the_family_in_every_case_is_accepted_on_synthetic_inputs():
    seen, nones = {}, 0
    for case in case_module.CASES + [case_module.grid_64()]:
        spec = build(case["document"], site=SITE)
        for node_id, node in spec["nodes"].items():
            axes = [i for i in node.get("inputs", []) if i.rsplit("#", 1)[-1].startswith("factor:")]
            for step in node.get("steps", []):
                rule_id = step["rule"]
                if rule_id not in MODULE.ADAPTERS:
                    continue
                function = R.cell_grid if rule_id != "groups.build@1" else R.group_cells
                aspects = [i.rsplit("#", 1)[-1] for i in node.get("inputs", [])]
                if axes:
                    inputs, value = [RAW_TEXT if k % 2 == 0 else BINNED for k in range(len(aspects))], None
                    if rule_id == "grid.counts@1" and step.get("mode") == "histogram" and len(aspects) > 2:
                        continue
                else:
                    inputs, value = [np.arange(12)] * len(aspects), BINNED
                ctx = U.make_ctx(R, node=node, aspects=aspects, flows=["x"] * len(aspects))
                got = MODULE.ADAPTERS[rule_id](function, value, step, inputs, ctx)
                lists_levels = rule_id == "groups.build@1" and not axes and any(step.get(k) for k in ("unticked", "ticked", "levels"))
                assert (got is None) == lists_levels and U.encodable(got), (case["name"], node_id, rule_id)
                seen[rule_id] = seen.get(rule_id, 0) + 1
                nones += lists_levels
    assert set(seen) == set(MODULE.ADAPTERS) - {"count.count@1"} and all(seen.values()), seen
    assert nones >= 1


# ------------------------------------------------------------------------------------------------ mutations

def mutated(old, new, count=1):
    """The module's adapters with ``old`` replaced by ``new`` in the module text (the text is exec'd as a module of its own)."""
    assert TEXT.count(old) >= 1, old
    module = types.ModuleType("mutant")
    exec(compile(TEXT.replace(old, new), "mutant", "exec"), module.__dict__)
    return module


def body_results(module):
    """What a run of the adapters yields in several settings: a list of results or of the error types raised."""
    out = []

    def attempt(rule_id, name, step, inputs, aspects):
        ctx = U.make_ctx(R, aspects=aspects)
        try:
            out.append(module.ADAPTERS[rule_id](ctx["refs"][name], None, {"rule": rule_id, **step}, inputs, ctx))
        except ValueError as error:
            out.append(type(error).__name__)
    two = ["factor:x", "factor:y"]
    attempt("grid.counts@1", "cell_grid", {"mode": "heatmap"}, [RAW_TEXT, BINNED], two)
    attempt("grid.counts@1", "cell_grid", {"mode": "histogram"}, [RAW_TEXT, BINNED, RAW_NUM], ["factor:x", "factor:y", "factor:z"])
    attempt("grid.counts@1", "cell_grid", {"mode": "hist2d"}, [RAW_TEXT], ["factor:x"])
    attempt("grid.counts@1", "cell_grid", {}, [RAW_TEXT, BINNED], ["subset", "factor:y"])
    attempt("grid.counts@1", "cell_grid", {}, [BINNED, RAW_TEXT], two)
    attempt("groups.build@1", "group_cells", {"separator": " / ", "small": {"threshold": 3, "mode": "collect"}, "visible": {"mode": "except", "keys": [["group_a", "bin_0"]]}}, [RAW_TEXT, BINNED], two)
    attempt("groups.build@1", "group_cells", {}, [RAW_NUM, BINNED], two)
    return out


def results_equal(module):
    got, want = body_results(module), body_results(MODULE)
    return all(U.same(a, b) for a, b in zip(got, want))


def test_the_mutation_check_passes_the_real_module_and_sees_the_results_vary():
    assert results_equal(MODULE)
    results = body_results(MODULE)
    assert results[2] == "ValueError" and results[1] == "ValueError" and isinstance(results[0], dict)


MUTATIONS = {
    "the mode is dropped": ('kwargs = {} if mode is None else {"mode": _WIRE.get(mode, mode)}', "kwargs = {}"),
    "the page mode is not turned into the grid's": ('{"mode": _WIRE.get(mode, mode)}', '{"mode": mode}'),
    "the separator is dropped": ('kwargs["separator"] = step["separator"]', "pass"),
    "the small param is dropped": ('kwargs["small"] = step["small"]', "pass"),
    "the visible param is dropped": ('kwargs["visible"] = step["visible"]', "pass"),
    "the axes are swapped": ("return function(axes[0], axes[1], **kwargs)", "return function(axes[0][::-1], axes[1][::-1], **kwargs)"),
    "the codes and the levels are swapped": ("return function(axes[0], axes[1], **kwargs)", "return function(axes[1], axes[0], **kwargs)"),
    "an input is picked by the wrong aspect": ('_aspect(ctx, i) == "factor"', '_aspect(ctx, i) != "x"'),
    "the missing text is a level": ('return a == ("" if kind == "U" else b"")', "return np.zeros(a.shape, dtype=bool)"),
    "the labels are not turned into text": ("[str(v) for v in levels] if text else levels", "levels"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_a_mutated_adapter_fails_the_equality_check(name):
    old, new = MUTATIONS[name]
    try:
        module = mutated(old, new)
        same_as_real = results_equal(module)
    except (TypeError, ValueError, KeyError, AttributeError):
        same_as_real = False
    assert not same_as_real, name
