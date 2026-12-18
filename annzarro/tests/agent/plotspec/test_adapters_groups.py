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
                     "fixed": "the reference starts from codes; on a groups node the factor nodes carry them, on a factor node only a listed level changes the factor"},
}

# One literal factor of each form, 12 cells.
RAW_TEXT = np.array(["group_b", "group_a", "group_c", "group_a", "group_b", None, "group_a", "group_c", "group_a", "group_b", "group_a", "group_a"], dtype=object)
RAW_NUMBERS = np.array([2.0, 1.0, np.nan, 1.0, 3.0, 2.0, 1.0, 2.0, 1.0, 2.0, 3.0, 1.0])
#: What a number split by its values (``bin.categories``) hands over: codes, the product's level ids, and where there is no value.
RAW_NUM = {"codes": np.array([1, 0, -1, 0, 2, 1, 0, 1, 0, 1, 2, 0], dtype=np.int64), "levels": ["c:1", "c:2", "c:3"], "missing": np.isnan(RAW_NUMBERS)}
BINNED = {"codes": np.array([0, 1, 1, -1, 2, 2, 0, 1, 0, 1, 2, 0], dtype=np.int64), "levels": ["bin:0", "bin:1", "bin:2"], "edges": [0, 1, 2, 3]}
#: What the factors become: the codes and levels of the shared format, written by hand.
TEXT_CODES = [1, 0, 2, 0, 1, -1, 0, 2, 0, 1, 0, 0]
NUM_CODES = [1, 0, -1, 0, 2, 1, 0, 1, 0, 1, 2, 0]


def counts_of(*factors, labels="xyzw", **step):
    return U.call(FAMILY, "grid.counts@1", "cell_grid", R, None, {"rule": "grid.counts@1", **step}, factors, aspects=[f"factor:{k}" for k in list(labels)[:len(factors)]] if isinstance(labels, str) else [f"factor:{k}" for k in labels])


def groups_of(*factors, **step):
    return U.call(FAMILY, "groups.build@1", "group_cells", R, None, {"rule": "groups.build@1", **step}, factors,
                  aspects=[f"factor:{i}" for i in range(len(factors))])


def direct_grid(codes, levels, **kw):
    return R.cell_grid(codes, levels, **kw)


def direct_groups(codes, levels, **kw):
    return R.group_cells(codes, levels, **kw)


TEXT_LEVELS, NUM_LEVELS, BIN_LEVELS = ["c:group_a", "c:group_b", "c:group_c"], ["c:1", "c:2", "c:3"], ["bin:0", "bin:1", "bin:2"]
#: What the grid (not the grouping) makes of a raw column with missing values: the missing cells in a level ``@na``, last (the product's grid does).
NA_TEXT = (np.array([3 if c < 0 else c for c in TEXT_CODES]), TEXT_LEVELS + ["@na"])
NA_NUM = (np.array([3 if c < 0 else c for c in NUM_CODES]), NUM_LEVELS + ["@na"])
#: What a grouping makes of each factor under the default ``rest``: every cell with no level is in the level ``@na``, last.
NA_BIN = (np.array([3 if c < 0 else c for c in BINNED["codes"]]), BIN_LEVELS + ["@na"])


class Tagged(np.ndarray):
    """A column as the exported reader hands over a categorical one: its values and the ``categories`` list, in the column's own order."""
    categories = None

    def __array_finalize__(self, obj):
        self.categories = getattr(obj, "categories", None)


def categorical(values, categories):
    out = np.asarray(values, dtype=object).view(Tagged)
    out.categories = list(categories)
    return out


# ------------------------------------------------------------------------------------------------ the factor forms

def test_a_raw_text_column_is_factorized_in_code_point_order_with_a_none_missing():
    got = counts_of(RAW_TEXT)
    assert U.same(got, direct_grid([NA_TEXT[0]], [NA_TEXT[1]]))
    assert got["counts"].tolist() == [6, 3, 2, 1] and got["cells_counted"] == 12 and got["cells_shown"] == 12


def test_a_number_split_by_its_values_is_read_by_its_codes_and_level_ids_with_nan_missing():
    got = counts_of(RAW_NUM)
    assert U.same(got, direct_grid([NA_NUM[0]], [NA_NUM[1]]))
    assert got["counts"].tolist() == [5, 4, 2, 1] and got["cells_counted"] == 12


def test_a_raw_number_column_is_no_factor_the_product_bins_it_by_default_and_that_is_not_modelled():
    column = np.array([10.0, 9.0, 100.0, 9.0])
    for raw in (column, RAW_NUMBERS, np.array([3, 1, 2]), np.array([True, False]).astype(np.int8)):
        for call in (lambda: counts_of(raw), lambda: groups_of(raw), lambda: factor_step(raw), lambda: counts_of(raw, BINNED)):
            with pytest.raises(Exception) as caught:
                call()
            assert type(caught.value).__name__ == "NoDefaultBinning", "a stop with its own name, not a bare no-value"


def test_a_boolean_column_has_the_two_levels_false_and_true_even_when_one_is_empty():
    got = counts_of(np.array([True, True, False, True]))
    assert got["shape"] == [2] and got["counts"].tolist() == [1, 3]
    only_true = counts_of(np.array([True, True]))
    assert only_true["shape"] == [2] and only_true["counts"].tolist() == [0, 2]


def test_a_none_in_an_object_column_is_missing():
    column = np.array(["group_b", None, "group_a", None, "group_a"], dtype=object)
    assert U.same(counts_of(column), direct_grid([np.array([1, 2, 0, 2, 0])], [["c:group_a", "c:group_b", "@na"]]))


def test_the_empty_text_is_the_level_c_first_in_code_point_order_not_missing():
    """The product's canonical_label writes "" as ``c:``; the page's level id does the same."""
    for column in (np.array(["b", "", "a", "", "a"]), np.array(["b", "", "a", "", "a"], dtype=object), np.array([b"b", b"", b"a", b"", b"a"])):
        got = counts_of(column)
        assert U.same(got, direct_grid([np.array([2, 0, 1, 0, 1])], [["c:", "c:a", "c:b"]]))
        assert got["counts"].tolist() == [2, 2, 1] and got["cells_counted"] == 5


def test_an_input_the_page_mode_does_not_read_is_no_axis():
    """MODES[mode] of the count-plot model: a bar reads x and split, a pie x, a heatmap x and y; a stored y or split is not sent."""
    both = [RAW_TEXT, BINNED]
    assert counts_of(*both, mode="bar", labels=["x", "y"])["shape"] == [4]
    assert counts_of(*both, mode="pie", labels=["x", "split"])["shape"] == [4]
    assert counts_of(*both, mode="heatmap", labels=["x", "split"])["shape"] == [4]
    assert counts_of(*both, mode="bar", labels=["x", "split"])["shape"] == [4, 3]
    assert counts_of(*both, RAW_NUM, mode="heatmap", labels=["x", "y", "split"])["shape"] == [4, 3]
    assert counts_of(*both, RAW_NUM, mode="heatmap", labels=["x", "y", "value"])["shape"] == [4, 3, 4], "a top-level factor is read"
    assert counts_of(*both, RAW_NUM, mode="hist2d", labels=["x", "y", "value"])["shape"] == [4, 3, 4]
    for mode, labels in (("bar", ["x", "value"]), ("pie", ["x", "value"]), ("histogram", ["x", "value"]), ("density", ["x", "value"])):
        assert counts_of(*both, mode=mode, labels=labels)["shape"] == [4], mode + ": the page sends the value's factor only in hist2d and heatmap"
    assert counts_of(*both, RAW_NUM, mode="density2d", labels=["x", "y", "value"])["shape"] == [4, 3]


def _value_ctx(kind):
    """A ctx whose panel's ``#color`` step carries the value ``kind`` (None: no value or a count), as the builder writes it."""
    nodes = {"p#counts": {"panel": "p", "steps": []}, "p#color": {"panel": "p", "steps": [{"rule": "count.range@1", "kind": kind}]}}
    return {"node": {"panel": "p"}, "spec": {"nodes": nodes}}


@pytest.mark.parametrize("kind,labels,shape", [
    (None, ["x", "y", "split"], [4, 3, 3]), ("count", ["x", "y", "split"], [4, 3, 3]),
    ("share", ["x", "y", "split"], [4, 3]), ("measure", ["x", "y", "split"], [4, 3]),
    ("top_level", ["x", "y", "split", "value"], [4, 3, 4]),
])
def test_a_hist2d_sends_its_split_only_while_it_shows_counts(kind, labels, shape):
    """splitUsed (count-plot-model.js): the split is read when the value is absent or a count; the top-level value's factor is an axis of its own."""
    factors = [RAW_TEXT, BINNED, BINNED, RAW_NUM][:len(labels)]
    got = U.call(FAMILY, "grid.counts@1", "cell_grid", R, None, {"rule": "grid.counts@1", "mode": "hist2d"}, factors, aspects=[f"factor:{k}" for k in labels],
                 node=_value_ctx(kind)["node"], spec=_value_ctx(kind)["spec"])
    assert got["shape"] == shape


def test_a_cell_a_bin_rule_left_out_is_in_no_level_and_a_cell_with_no_value_is_in_the_level_na():
    left_out = {"codes": np.array([0, -1, 1, 1]), "levels": ["bin:0", "bin:1"], "missing": np.array([False, False, False, False])}
    assert counts_of(left_out)["counts"].tolist() == [1, 2] and counts_of(left_out)["cells_counted"] == 3
    no_value = dict(left_out, missing=np.array([False, True, False, False]))
    got = counts_of(no_value)
    assert got["counts"].tolist() == [1, 2, 1] and got["cells_counted"] == 4
    # a grouping has no cell a bin rule "left out": it clamps, so a cell with no level has no value, and with the default rest it is in the level @na
    assert groups_of(no_value)["sizes"] == [1, 2, 1] and groups_of(no_value)["keys"][-1] == ["@na"]
    assert groups_of(left_out)["sizes"] == [1, 2, 1]


def test_a_binned_factor_is_read_by_its_codes_and_levels():
    assert U.same(counts_of(BINNED), direct_grid([BINNED["codes"]], [BIN_LEVELS]))


def test_a_raw_column_and_the_same_factor_in_codes_give_the_same_grid():
    codes = {"codes": np.array(TEXT_CODES), "levels": TEXT_LEVELS, "missing": np.array([v is None for v in RAW_TEXT])}
    assert U.same(counts_of(RAW_TEXT), counts_of(codes))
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
        labels = {"pie": ["x", "z", "w"], "histogram": ["x", "split"]}.get(mode, "xyzw")      # the labels the mode reads (a stray x, y or split is no axis)
        got = counts_of(*[RAW_TEXT, BINNED, RAW_NUM][:axes], mode=mode, labels=labels)
        wire = {"bar": "categorical", "pie": "categorical", "heatmap": "categorical", "histogram": "1d", "density": "1d", "hist2d": "2d", "density2d": "2d"}[mode]
        assert U.same(got, direct_grid([NA_TEXT[0], BINNED["codes"], NA_NUM[0]][:axes], [NA_TEXT[1], BIN_LEVELS, NA_NUM[1]][:axes], mode=wire)), mode
    for mode in ("1d", "2d", "categorical", "Bar", "sets"):      # a name outside the page's modes is drawn as a bar: x and split, a categorical grid
        assert U.same(counts_of(RAW_TEXT, BINNED, mode=mode, labels=["x", "split"]),
                      direct_grid([NA_TEXT[0], BINNED["codes"]], [NA_TEXT[1], BIN_LEVELS], mode="categorical")), mode
        assert counts_of(RAW_TEXT, BINNED, mode=mode, labels=["x", "y"])["shape"] == [4], mode


def test_a_stored_null_mode_is_a_bar_that_reads_x_and_split_only():
    """normalizeCountPlot turns a stored null (or any mode it does not know) into the bar: x and split are sent, a stored y is not (R8-G2)."""
    bar = counts_of(RAW_TEXT, BINNED, mode="bar", labels=["x", "split"])
    for mode in (None, [], 5):
        assert U.same(counts_of(RAW_TEXT, BINNED, mode=mode, labels=["x", "split"]), bar), mode
        assert counts_of(RAW_TEXT, BINNED, mode=mode, labels=["x", "y"])["shape"] == [4], mode


def test_a_mode_with_the_wrong_number_of_axes_raises_the_references_error():
    with pytest.raises(ValueError, match="takes 2 to 3 axes"):
        counts_of(RAW_TEXT, mode="hist2d")
    with pytest.raises(ValueError, match="takes 1 to 2 axes"):
        counts_of(RAW_TEXT, BINNED, RAW_NUM, mode="histogram", labels=["x", "split", "z"])
    assert counts_of(RAW_TEXT, BINNED, RAW_NUM)["shape"] == [4, 3, 4]
    with pytest.raises(ValueError, match="takes 1 to 3 axes"):
        counts_of(RAW_TEXT, BINNED, RAW_NUM, RAW_NUM)


def test_a_step_that_sets_nothing_is_the_reference_with_its_defaults():
    step = {"rule": "grid.counts@1", "unticked": None, "ticked": None, "fixed": None, "levels": None, "rest": None}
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
    assert counts_of(RAW_TEXT, BINNED, mode="venn") is None and counts_of(RAW_TEXT, BINNED, mode="upset") is None


# ------------------------------------------------------------------------------------------------ groups.build

def test_the_groups_of_two_factors_are_the_reference_groups_with_every_param_read():
    codes, levels = [NA_TEXT[0], NA_BIN[0]], [NA_TEXT[1], NA_BIN[1]]
    small = {"threshold": 3, "mode": "collect"}
    visible = {"mode": "only", "keys": [["c:group_a", "bin:0"], ["c:group_b", "bin:1"]]}
    plain = groups_of(RAW_TEXT, BINNED)
    every = groups_of(RAW_TEXT, BINNED, separator=" / ", small=small, visible=visible)
    assert U.same(plain, direct_groups(codes, levels))
    assert U.same(every, direct_groups(codes, levels, small=small, separator=" / ", visible=visible))
    assert not U.same(every, plain)
    assert every["groups"][0] == "c:group_a / bin:0" and every["groups"][-1] == "@small"
    for part in (dict(separator="::"), dict(small={"threshold": 3, "mode": "hide"}), dict(visible={"mode": "except", "keys": [["c:group_a", "bin:0"]]})):
        assert not U.same(groups_of(RAW_TEXT, BINNED, **part), plain), part
        assert U.same(groups_of(RAW_TEXT, BINNED, **part), direct_groups(codes, levels, **part)), part


def test_the_group_names_are_text_when_the_levels_are_numbers():
    plain = {"codes": np.array(NUM_CODES), "levels": [1.0, 2.0, 3.0]}
    got = groups_of(plain)
    assert got["groups"] == ["1.0", "2.0", "3.0", "@na"] and got["sizes"] == [5, 4, 2, 1]
    assert U.same(got, direct_groups([NA_NUM[0]], [["1.0", "2.0", "3.0", "@na"]]))
    assert groups_of(RAW_NUM)["groups"] == ["c:1", "c:2", "c:3", "@na"]


def test_a_step_that_sets_nothing_on_a_groups_node_is_the_reference_with_its_defaults():
    step = {"rule": "groups.build@1", "partitionings": None, "separator": None, "small": None, "visible": None, "unticked": None, "ticked": None,
            "fixed": None, "levels": None, "rest": None}
    got = U.call(FAMILY, "groups.build@1", "group_cells", R, None, step, [RAW_TEXT, BINNED], aspects=["factor:0", "factor:1"])
    assert U.same(got, direct_groups([NA_TEXT[0], NA_BIN[0]], [NA_TEXT[1], NA_BIN[1]]))


def test_a_groups_node_whose_step_lists_levels_ignores_them_as_the_factor_nodes_carry_them():
    assert U.same(groups_of(RAW_TEXT, unticked=["c:group_a"], rest="other", fixed=True, partitionings=[{}]), groups_of(RAW_TEXT))


def factor_step(value, **step):
    return U.call(FAMILY, "groups.build@1", "group_cells", R, value, {"rule": "groups.build@1", **step}, [np.arange(3)], aspects=["subset"])


def test_a_factor_node_keeps_its_factor_through_the_grouping_step():
    assert U.same(factor_step(BINNED, rest="exclude"), BINNED)
    got = factor_step(RAW_TEXT, rest="other", fixed=False)
    assert U.same(got, {"codes": NA_TEXT[0], "levels": NA_TEXT[1]}) and got["codes"].dtype == np.int64
    assert U.same(factor_step(RAW_TEXT), got), "no rest is the default, other"
    gone = factor_step(RAW_TEXT, rest="exclude")
    assert U.same(gone, {"codes": np.array(TEXT_CODES), "levels": TEXT_LEVELS}), "rest exclude leaves a cell with no value in no group"
    assert U.same(factor_step(RAW_NUM), {"codes": NA_NUM[0], "levels": NA_NUM[1]})
    assert U.same(factor_step(BINNED), {"codes": NA_BIN[0], "levels": NA_BIN[1], "edges": BINNED["edges"]})
    assert U.same(factor_step({"codes": [0, 1], "levels": ["a", "b"]}), {"codes": np.array([0, 1]), "levels": ["a", "b"]})


def test_a_factor_node_that_lists_levels_is_not_computed_since_the_reference_does_not_take_them():
    for key in ("unticked", "ticked", "levels"):
        with pytest.raises(Exception) as caught:
            factor_step(RAW_TEXT, **{key: ["c:group_c"]})
        assert type(caught.value).__name__ == "NarrowedByLevels", key
    assert factor_step(RAW_TEXT, unticked=[], ticked=None) is not None


def test_a_factor_node_feeds_the_grid_and_the_groups_node_as_a_factor():
    made = factor_step(BINNED, rest="exclude")
    assert U.same(counts_of(made, RAW_TEXT), counts_of(BINNED, RAW_TEXT))
    assert U.same(groups_of(made), groups_of(BINNED, rest="exclude"))


# ------------------------------------------------------------------------------------------------ level ids, categories, rest, visible

def test_a_categorical_column_has_a_level_for_each_category_in_category_order_an_empty_one_kept():
    column = categorical(["mid", "zeta", None, "mid", "zeta", "zeta"], ["zeta", "alpha", "mid"])
    got = counts_of(column)
    assert got["shape"] == [4] and got["counts"].tolist() == [3, 0, 2, 1], "zeta, alpha (no cell), mid, then @na"
    assert groups_of(column)["keys"] == [["c:zeta"], ["c:mid"], ["@na"]]
    assert factor_step(column)["levels"] == ["c:zeta", "c:alpha", "c:mid", "@na"]
    full = categorical(["mid", "zeta"], ["zeta", "alpha", "mid"])
    assert counts_of(full)["shape"] == [3] and counts_of(full)["counts"].tolist() == [1, 0, 1], "no cell with no value: no @na level"


def test_a_category_that_is_a_number_or_a_boolean_has_the_products_level_id():
    assert factor_step(categorical([1, 2, 10.0], [10, 2, 1]))["levels"] == ["c:10", "c:2", "c:1"]
    assert factor_step(categorical([0.5, 100.0, 0.001], [0.5, 100.0, 0.001]))["levels"] == ["c:0.5", "c:100", "c:0.001"]
    assert factor_step(categorical([True, False], [False, True]))["levels"] == ["c:false", "c:true"]
    assert counts_of(categorical(["1", 1], ["1", 1])) is None, "two categories with one level id are ambiguous: not computed"


def grouping_of(*factors, rests):
    """The groups node over factor nodes whose own step is ``groups.build`` with the given ``rest`` (None: the node has no such step, only a bin step)."""
    nodes = {f"g#factor:{i}": {"steps": ([{"rule": "groups.build@1", "rest": rest}] if rest else [{"rule": "bin.equal_width@1", "outside": "clamp"}])}
             for i, rest in enumerate(rests)}
    return U.call(FAMILY, "groups.build@1", "group_cells", R, None, {"rule": "groups.build@1"}, list(factors),
                  aspects=[f"factor:{i}" for i in range(len(factors))], node={"inputs": list(nodes)}, spec={"nodes": nodes})


def test_the_default_rest_puts_a_cell_with_no_value_in_a_group_of_its_own_and_exclude_leaves_it_in_none():
    codes = [np.array(TEXT_CODES), BINNED["codes"]]
    got = groups_of(RAW_TEXT, BINNED)
    assert got["cells_grouped"] == 12 and ["@na", "bin:2"] in got["keys"] and ["c:group_a", "@na"] in got["keys"]
    excluded = grouping_of(factor_step(RAW_TEXT, rest="exclude"), factor_step(BINNED, rest="exclude"), rests=["exclude", "exclude"])
    assert excluded["cells_grouped"] == int(np.sum((codes[0] >= 0) & (codes[1] >= 0))) == 10
    assert all("@na" not in key for key in excluded["keys"])
    mixed = grouping_of(factor_step(RAW_TEXT, rest="exclude"), BINNED, rests=["exclude", None])
    assert ["c:group_a", "@na"] in mixed["keys"] and all(key[0] != "@na" for key in mixed["keys"]) and mixed["cells_grouped"] == 11
    assert not U.same(excluded, got) and not U.same(mixed, got)


def test_a_grouping_factor_node_with_a_groups_step_decided_its_rest_and_a_bin_node_without_one_has_the_default():
    gone = factor_step(RAW_TEXT, rest="exclude")
    got = grouping_of(gone, BINNED, rests=["exclude", None])
    assert all(key[0] != "@na" for key in got["keys"]) and any(key[1] == "@na" for key in got["keys"])
    assert any(key[0] == "@na" for key in grouping_of(gone, BINNED, rests=[None, None])["keys"]), "the same value under a node with no groups step gets the default"


def test_a_grouping_over_a_bin_step_that_excludes_what_is_outside_is_not_computed_the_product_refuses_it():
    node = {"steps": [{"rule": "bin.equal_width@1", "outside": "exclude"}, {"rule": "groups.build@1", "rest": None}]}
    with pytest.raises(Exception) as caught:
        U.call(FAMILY, "groups.build@1", "group_cells", R, BINNED, {"rule": "groups.build@1"}, [np.arange(3)], aspects=["subset"], node=node)
    assert type(caught.value).__name__ == "OutsideExcluded"
    nodes = {"g#factor:0": {"steps": [{"rule": "bin.log@1", "outside": "exclude"}]}}
    with pytest.raises(Exception) as caught:
        U.call(FAMILY, "groups.build@1", "group_cells", R, None, {"rule": "groups.build@1"}, [BINNED], aspects=["factor:0"],
               node={"inputs": ["g#factor:0"]}, spec={"nodes": nodes})
    assert type(caught.value).__name__ == "OutsideExcluded"


def test_visible_is_matched_by_the_stored_level_ids():
    visible = {"mode": "except", "keys": [["c:group_a"]]}
    got = groups_of(RAW_TEXT, visible=visible)
    assert got["keys"] == [["c:group_a"], ["c:group_b"], ["c:group_c"], ["@na"]] and got["shown"] == [False, True, True, True]
    binned = groups_of(BINNED, visible={"mode": "only", "keys": [["bin:1"], ["@na"]]})
    assert binned["keys"] == [["bin:0"], ["bin:1"], ["bin:2"], ["@na"]] and binned["shown"] == [False, True, False, True]
    assert groups_of(RAW_TEXT, visible={"mode": "except", "keys": [["group_a"]]})["shown"] == [True] * 4, "a raw value is no level id"


def test_a_count_over_a_grouping_has_no_level_for_a_group_the_grouping_turned_off():
    grouping = groups_of(RAW_TEXT, visible={"mode": "except", "keys": [["c:group_a"]]})
    carried = {"codes": grouping["codes"], "levels": grouping["groups"], "shown": grouping["shown"]}      # what the export's carry hands the count
    got = counts_of(carried)
    on = [i for i, flag in enumerate(grouping["shown"]) if flag]
    assert got["shape"] == [3] and got["counts"].tolist() == [grouping["sizes"][i] for i in on] == [3, 2, 1]
    assert got["cells_counted"] == 6 and got["cells_shown"] == 12
    assert counts_of(dict(carried, shown=[True] * 4))["shape"] == [4]
    assert counts_of({k: v for k, v in carried.items() if k != "shown"})["shape"] == [4]
    assert counts_of(dict(carried, shown=None))["shape"] == [4]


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
    assert all(type(v) is str for v in factor_step(RAW_NUM)["levels"])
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
                lists_levels = rule_id == "groups.build@1" and not axes and any(step.get(k) for k in ("unticked", "ticked", "levels"))
                if lists_levels:
                    with pytest.raises(Exception) as caught:
                        MODULE.ADAPTERS[rule_id](function, value, step, inputs, ctx)
                    assert type(caught.value).__name__ == "NarrowedByLevels", (case["name"], node_id, rule_id)
                    got = None
                else:
                    got = MODULE.ADAPTERS[rule_id](function, value, step, inputs, ctx)
                assert (got is None) == lists_levels and U.encodable(got), (case["name"], node_id, rule_id)
                seen[rule_id] = seen.get(rule_id, 0) + 1
                nones += lists_levels
    assert set(seen) == set(MODULE.ADAPTERS) - {"count.count@1"} and all(seen.values()), seen
    assert nones >= 1


# ------------------------------------------------------------------------------------------------ old forms the page normalises first: a stop (lane 12, B1 and B7)

LOOK = {"g#look": {"panel": "g", "aspect": "look", "steps": [], "look": {"groupOverrides": [{"name": "a", "off": True, "key": ["c:group_a"]}]}}}


def stop_of(module, step=None, nodes=None, panel="g"):
    """The name of the exception the groups adapter raises on a text factor, or None when it computes."""
    ctx = U.make_ctx(R, aspects=["factor:0"], node={"panel": panel}, spec={"nodes": nodes or {}})
    try:
        module.ADAPTERS["groups.build@1"](ctx["refs"]["group_cells"], None, {"rule": "groups.build@1", **(step or {})}, [RAW_TEXT], ctx)
    except Exception as error:
        return type(error).__name__
    return None


def override(**entry):
    return {"g#look": {**LOOK["g#look"], "look": {"groupOverrides": [{"name": "a", **entry}]}}}


def test_a_group_switched_off_by_an_entry_of_an_older_link_is_a_stop():
    assert stop_of(MODULE, nodes=LOOK) == "OffByOverride"
    assert stop_of(MODULE, nodes=override(off=True, key=["c:group_a"], label="x")) == "OffByOverride"


@pytest.mark.parametrize("entry", [dict(off=False, key=["c:group_a"]), dict(key=["c:group_a"]), dict(off=True), dict(off=True, key=None), dict(label="x")])
def test_an_override_entry_that_switches_nothing_off_is_no_stop(entry):
    assert stop_of(MODULE, nodes=override(**entry)) is None


def test_the_override_entries_of_another_panel_are_not_read():
    assert stop_of(MODULE, nodes=LOOK, panel="h") is None
    assert stop_of(MODULE, nodes={}) is None


@pytest.mark.parametrize("visible", [{"mode": "only"}, {"mode": "only", "keys": []}, {"mode": "only", "keys": None}])
def test_a_visible_list_of_mode_only_that_names_no_group_is_a_stop(visible):
    assert stop_of(MODULE, {"visible": visible}) == "NoGroupShown"


@pytest.mark.parametrize("visible", [None, {"mode": "only", "keys": [["c:group_a"]]}, {"mode": "except", "keys": [["c:group_a"]]}, {"mode": "except"}])
def test_any_other_visible_list_is_no_stop(visible):
    assert stop_of(MODULE, {"visible": visible}) is None


def test_a_built_grouping_with_an_old_switch_or_an_empty_only_list_is_a_stop_on_its_node():
    import copy
    for config, name in (({"groupOverrides": [{"name": "group_a", "off": True, "key": ["c:group_a"]}]}, "OffByOverride"), ({"visible": {"mode": "only"}}, "NoGroupShown")):
        document = copy.deepcopy(next(c for c in case_module.CASES if c["name"] == "dots_signature")["document"])
        document["view"]["layout"]["panelConfigs"]["cell-grouping-g"].update(config)
        spec = build(document, site=SITE)
        assert stop_of(MODULE, spec["nodes"]["cell-grouping-g#groups"]["steps"][0], spec["nodes"], panel="cell-grouping-g") == name


def check_old_switch(module):
    assert stop_of(module, nodes=LOOK) == "OffByOverride"


def check_only_none(module):
    assert stop_of(module, {"visible": {"mode": "only"}}) == "NoGroupShown"


STOP_MUTATIONS = {
    "the switch of an older link not read": ('e.get("off") is True and e.get("key")', "False", check_old_switch),
    "the look of another panel read": ('node.get("panel") == panel', 'True', lambda m: _other_panel(m)),
    "an empty only list not a stop": ('visible.get("mode") == "only" and not visible.get("keys")', "False", check_only_none),
    "the stop not made": ("    _stop_on_old_forms(step, ctx)\n", "", check_old_switch),
}


def _other_panel(module):
    assert stop_of(module, nodes=LOOK, panel="h") is None


@pytest.mark.parametrize("name", sorted(STOP_MUTATIONS))
def test_a_mutation_of_the_old_form_stops_is_caught(name):
    old, new, check = STOP_MUTATIONS[name]
    check(MODULE)
    mutant = mutated(old, new)
    with pytest.raises(AssertionError):
        check(mutant)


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
    attempt("grid.counts@1", "cell_grid", {"mode": "histogram"}, [RAW_TEXT, BINNED, RAW_NUM], ["factor:x", "factor:split", "factor:z"])
    attempt("grid.counts@1", "cell_grid", {"mode": "hist2d"}, [RAW_TEXT], ["factor:x"])
    attempt("grid.counts@1", "cell_grid", {}, [RAW_TEXT, BINNED], ["subset", "factor:y"])
    attempt("grid.counts@1", "cell_grid", {}, [BINNED, RAW_TEXT], two)
    attempt("groups.build@1", "group_cells", {"separator": " / ", "small": {"threshold": 3, "mode": "collect"}, "visible": {"mode": "except", "keys": [["c:group_a", "bin:0"]]}}, [RAW_TEXT, BINNED], two)
    attempt("groups.build@1", "group_cells", {}, [RAW_NUM, BINNED], two)
    attempt("groups.build@1", "group_cells", {}, [{"codes": np.array(NUM_CODES), "levels": [1.0, 2.0, 3.0]}], ["factor:0"])
    attempt("groups.build@1", "group_cells", {}, [categorical(["b", "z", None, "b"], ["z", "b", "unused"])], ["factor:0"])
    attempt("grid.counts@1", "cell_grid", {}, [categorical(["b", "z", None, "b"], ["z", "b", "unused"])], ["factor:x"])
    attempt("grid.counts@1", "cell_grid", {}, [np.array(["b", "", "a", "a"], dtype=object)], ["factor:x"])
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
    "the separator is dropped": ('("separator", "small", "visible")', '("small", "visible")'),
    "the small param is dropped": ('("separator", "small", "visible")', '("separator", "visible")'),
    "the visible param is dropped": ('("separator", "small", "visible")', '("separator", "small")'),
    "the axes are swapped": ("return function(axes[0], axes[1], **kwargs)", "return function(axes[0][::-1], axes[1][::-1], **kwargs)"),
    "the codes and the levels are swapped": ("return function(axes[0], axes[1], **kwargs)", "return function(axes[1], axes[0], **kwargs)"),
    "an input is picked by the wrong aspect": ('_aspect(ctx, i) == "factor"', '_aspect(ctx, i) != "x"'),
    "the empty text is missing": ('type(v).__name__ == "NAType" or (isinstance', 'type(v).__name__ == "NAType" or v == "" or (isinstance'),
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


# ------------------------------------------------------------------------------------------------ levels over the limit, number ids, nullable booleans, rest, visible


def many(n_categories, used):
    """A categorical column of ``n_categories`` categories, one cell in each of the first ``used`` ones."""
    return categorical([f"k{i:03d}" for i in range(used)], [f"k{i:03d}" for i in range(n_categories)])


def stop_name(call):
    with pytest.raises(Exception) as caught:
        call()
    return type(caught.value).__name__


def test_a_categorical_axis_over_the_level_limit_keeps_the_occupied_categories_only():
    column = many(300, 5)
    got = counts_of(column, mode="bar")
    assert got["shape"] == [5] and got["counts"].tolist() == [1] * 5
    assert counts_of(many(200, 5), mode="bar")["shape"] == [200], "within the limit every category stays, an empty one too"


def test_a_categorical_axis_over_the_level_limit_with_more_occupied_levels_is_a_named_stop():
    assert stop_name(lambda: counts_of(many(300, 250), mode="bar")) == "TooManyLevels"
    assert counts_of(many(300, 200), mode="bar")["shape"] == [200]


def test_the_reserved_levels_count_for_the_axis_limit_of_a_grouping_and_not_of_a_column():
    """The product's axis ids of a grouping are ``g:<key>``, so its @na / @small / "@na | ..." groups count; a column's @na / @zero do not."""
    assert MODULE._n_levels(["bin:0", "@zero", "@na"]) == 1 and MODULE._n_levels(["bin:0", "@zero", "@na"], grouping=False) == 1
    assert MODULE._n_levels(["g:a", "@na", "@small", "@na | g:b"], grouping=True) == 4
    levels = [f"g{i:03d}" for i in range(200)] + ["@na"]
    carried = {"codes": np.arange(201), "levels": levels}
    node = {"inputs": ["f"]}
    column = {"nodes": {"f": {"inputs": [], "steps": []}}}
    grouping = {"nodes": {"f": {"inputs": ["g"], "steps": []}, "g": {"inputs": [], "steps": [{"rule": "groups.build@1"}]}}}

    def count(spec):
        return U.call(FAMILY, "grid.counts@1", "cell_grid", R, None, {"rule": "grid.counts@1", "mode": "bar"}, [carried], aspects=["factor:x"],
                      node=node, spec=spec)
    assert count(column)["shape"] == [201], "a column of 200 levels and a @na stays within the 200"
    assert stop_name(lambda: count(grouping)) == "TooManyLevels", "a grouping of 200 groups and a @na group has 201"
    assert count({"nodes": {"f": {"inputs": ["g"], "steps": [{"rule": "bin.equal_width@1"}]}, "g": grouping["nodes"]["g"]}})["shape"] == [201], \
        "a binned column on a groups node's output is a column"


def test_the_split_of_a_2d_grid_takes_8_levels_and_a_1d_split_200():
    two = {"codes": np.arange(18) % 2, "levels": ["bin:0", "bin:1"], "edges": [0, 1, 2]}
    nine = categorical([f"k{i}" for i in range(9)] * 2, [f"k{i}" for i in range(9)])
    eight = categorical([f"k{i}" for i in range(8)] * 2 + ["k0", "k1"], [f"k{i}" for i in range(8)])
    assert stop_name(lambda: counts_of(two, two, nine, mode="hist2d")) == "TooManyLevels"
    assert counts_of(two, two, eight, mode="hist2d")["shape"] == [2, 2, 8]
    assert counts_of(two, nine, mode="histogram", labels=["x", "split"])["shape"] == [2, 9]


def test_a_float_category_has_the_level_id_the_page_writes():
    column = categorical([1e-05, 1.5e-07, 0.5, 2.0, 1e21], [1e-05, 1.5e-07, 0.5, 2.0, 1e21])
    assert factor_step(column)["levels"] == ["c:0.00001", "c:1.5e-7", "c:0.5", "c:2", "c:1e+21"]


def test_a_nullable_boolean_column_has_false_true_and_na():
    column = np.array([True, False, None, True, None], dtype=object)
    assert groups_of(column)["keys"] == [["c:false"], ["c:true"], ["@na"]]
    assert counts_of(column)["counts"].tolist() == [1, 2, 2]
    missing = np.array([True, False, type("NAType", (), {})(), True], dtype=object)
    assert counts_of(missing)["counts"].tolist() == [1, 2, 1]


def test_a_rest_the_product_refuses_is_a_named_stop():
    assert stop_name(lambda: groups_of(RAW_TEXT, rest="drop")) == "RestRefused"
    assert stop_name(lambda: counts_of(RAW_TEXT, rest="drop")) == "RestRefused"
    assert groups_of(RAW_TEXT, rest="exclude") is not None and counts_of(RAW_TEXT, rest="other") is not None


def test_a_visible_of_an_unknown_mode_is_dropped_as_the_page_does_and_every_group_is_on():
    got = groups_of(RAW_TEXT, visible={"mode": "hide", "keys": [["c:group_a"]]})
    assert U.same(got, groups_of(RAW_TEXT)) and all(got["shown"])
    assert not all(groups_of(RAW_TEXT, visible={"mode": "except", "keys": [["c:group_a"]]})["shown"])


def _with_limits(limits, *factors, **step):
    ctx = U.make_ctx(R, aspects=[f"factor:{k}" for k in "xyzw"[:len(factors)]])
    ctx["limits"] = limits
    return U.load(FAMILY).ADAPTERS["grid.counts@1"](ctx["refs"]["cell_grid"], None, {"rule": "grid.counts@1", **step}, list(factors), ctx)


def test_a_limit_a_site_set_replaces_the_default_and_a_limit_it_does_not_name_stays():
    text = np.array([f"t{i:02d}" for i in range(30)], dtype=object)
    assert _with_limits({}, text, mode="bar")["shape"] == [30]
    assert stop_name(lambda: _with_limits({"grid_categorical_levels": 20}, text, mode="bar")) == "TooManyLevels"
    assert _with_limits({"grid_1d_split": 20}, text, mode="bar")["shape"] == [30]


def test_a_text_axis_over_its_limit_and_a_binned_axis_over_its_bins_are_named_stops():
    text = np.array([f"t{i:03d}" for i in range(300)], dtype=object)
    assert stop_name(lambda: counts_of(text, mode="bar")) == "TooManyLevels"
    ctx = U.make_ctx(R, aspects=["factor:x", "factor:y", "factor:z"], node={"inputs": ["a", "b", "c"]},
                     spec={"nodes": {"c": {"steps": [{"rule": "bin.equal_width@1", "bins": 10}]}}})
    two = {"codes": np.arange(18) % 2, "levels": ["bin:0", "bin:1"], "edges": [0, 1, 2]}
    with pytest.raises(Exception) as caught:
        U.load(FAMILY).ADAPTERS["grid.counts@1"](ctx["refs"]["cell_grid"], None, {"rule": "grid.counts@1", "mode": "hist2d"}, [two, two, two], ctx)
    assert type(caught.value).__name__ == "TooManyBins"


# ------------------------------------------------------------------------------------------------ limits of every axis, thresholds

def _limit_ctx(**limits):
    return {"limits": limits}


def test_every_axis_is_held_to_the_groups_limit_the_third_one_and_a_lowered_site_limit_included():
    limit_of = MODULE._limit_of
    assert [limit_of(MODULE._axis_limits({}, "categorical"), n, {}) for n in range(3)] == [200, 200, 2000], "a third axis has the groups limit"
    assert [limit_of(MODULE._axis_limits({}, "2d"), n, {}) for n in range(3)] == [512, 512, 8]
    ctx = _limit_ctx(groups=100, grid_1d_bins=3000, grid_1d_split=150)
    assert [limit_of(MODULE._axis_limits(ctx, "1d"), n, ctx) for n in range(3)] == [100, 100, 100], "the smaller of the grid's and the groups limit"
    big = _limit_ctx(grid_categorical_levels=5000)
    assert limit_of(MODULE._axis_limits(big, "categorical"), 0, big) == 2000
    many, few = {"codes": np.arange(2001), "levels": [f"c:{i}" for i in range(2001)]}, {"codes": np.arange(2) % 2, "levels": ["c:a", "c:b"]}
    with pytest.raises(Exception) as caught:
        MODULE._axes([few, few, many], U.make_ctx(R, aspects=["factor:x", "factor:y", "factor:value"]), mode="categorical", page_mode="heatmap")
    assert type(caught.value).__name__ == "TooManyLevels"


def test_thresholds_are_distinct_as_doubles_and_a_non_number_is_left_to_the_bin_node():
    step = {"rule": "bin.manual@1", "thresholds": [float(i) for i in range(198)] + [2 ** 53, 2 ** 53 + 1]}
    MODULE._check_bins([step], 200)                      # 199 distinct doubles: 200 bins
    with pytest.raises(Exception) as caught:
        MODULE._check_bins([dict(step, thresholds=step["thresholds"] + [-1.0])], 200)
    assert type(caught.value).__name__ == "TooManyBins"
    for bad in ([[1.0], 2.0], [{"a": 1}, 2.0], [2 ** 2000, 1.0], ["3", 1.0]):
        MODULE._check_bins([{"rule": "bin.manual@1", "thresholds": bad}], 200)       # no TypeError, no OverflowError
