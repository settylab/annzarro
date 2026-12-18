"""The adapters of the rows family (``annzarro/agent/plotspec/adapters/rows.py``) held to the reference called directly
(``annzarro/agent/plotspec/reference/rows.py``): the rules ``table.filter@2`` and ``cellgene.boxes@1``.

All names here are synthetic. A mutated copy of the adapter text is run through the same checks as the module, and each mutation must fail one.
"""
import pathlib

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference as package
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import adapter_util as util
from annzarro.tests.agent.plotspec.cases import CASES

ref = util.ref_module("rows")
ADAPTER = util.load("rows")
SOURCE = pathlib.Path(ADAPTER.__file__).read_text()

#: Reference functions of the module that no rule marks, so no adapter: with the reason.
NOT_ADAPTED = {"swarm_sample": "no rule yet: the server's sample, which no node of a specification holds"}
#: Step params the registry names that the adapter does not read, with the reason.
NOT_READ = {
    ("table.filter", "search"): "the live search text is DataTables' own; the reference does not compute it",
    ("table.filter", "regex"): "part of the live search text",
    ("table.filter", "smart"): "part of the live search text",
    ("table.filter", "case_insensitive"): "part of the live search text",
    ("table.filter", "remove"): "a plot's use of the rows (hide or grey the others), not a change of them",
    ("cellgene.boxes", "mode"): "what the page draws (box, violin, swarm, dots), not the record's arithmetic",
    ("cellgene.boxes", "boxes"): "over which items the boxes are drawn, not the record's arithmetic",
    ("cellgene.boxes", "cells"): "over which items the boxes are drawn, not the record's arithmetic",
}

POPULATION = np.array(["group_a", "group_b", "group_a", "group_c", "group_b", "group_b", "group_a", "group_c"], dtype=object)
SCORE = np.array([1.0, 2.5, np.nan, 4.0, 5.5, 0.5, 3.0, 6.0])
N = POPULATION.size
ROWS = np.array([10, 11, 12, 13, 14, 15, 16, 17], dtype=np.int64) * 3
FULL = {"view": {"subset": None}, "dataset": {"n_obs": N}}
SUBSET = {"view": {"subset": {"rule": "subset.rank@1", "n": 3}}, "dataset": {"n_obs": 100}}


def criterion(label, condition, value, kind="string"):
    return {"condition": condition, "data": label, "origData": f"obs_{label}_main", "type": kind, "value": value}


def group(*criteria, logic="AND"):
    return {"logic": logic, "criteria": list(criteria)}


IN_B = group(criterion("population", "=", ["group_b"]))
HIGH = group(criterion("score", ">", ["2"], "num"))
BOTH = group(criterion("population", "!=", ["group_a"]), criterion("score", ">", ["2"], "num"), logic="OR")
COLUMN_INPUTS = {"column:population": POPULATION, "column:score": SCORE}


def columns_for(config):
    """The ``columns`` argument the reference is given for the two columns above (keys as the specification writes them)."""
    return [{"key": "obs_population_main", "title": "population", "type": "string", "values": POPULATION.tolist()},
            {"key": "obs_score_main", "title": "score", "type": "num", "values": [None if v != v else v for v in SCORE.tolist()]}]


def step_of(**params):
    return {"rule": "table.filter@2", "conditions": None, "search": None, "regex": None, "smart": None, "case_insensitive": None, "remove": None,
            **params}


def run_filter(adapters, step, inputs, aspects, row_input=None, spec=FULL, node=None, value=None):
    ctx = util.make_ctx(ref, node=node or {}, aspects=aspects, flows=["filter"] * len(aspects), row_input=row_input, spec=spec)
    return adapters["table.filter@2"](ctx["refs"]["table_rows"], value, step, list(inputs), ctx)


def filter_node(config, **kw):
    aspects = list(COLUMN_INPUTS)
    return run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), list(COLUMN_INPUTS.values()), aspects, **kw)


def boxes_step(**params):
    return {"rule": "cellgene.boxes@1", "mode": None, "boxes": None, "cells": None, **params}


def run_boxes(adapters, step, inputs, aspects):
    ctx = util.make_ctx(ref, aspects=aspects, flows=["rows"] * len(aspects))
    return adapters["cellgene.boxes@1"](ctx["refs"]["box_summary"], None, step, list(inputs), ctx)


VALUES = np.array([0.0, 1.0, 2.0, 2.5, 3.0, 4.0, 40.0, -30.0, np.nan, 7.0])
LEVELS = {"gene_01": VALUES, "gene_02": np.array([1.0, 1.0, 2.0, 9.0, 12.0])}


def mutated(old, new):
    """The adapter module's table of adapters from a copy of its text with ``old`` replaced by ``new`` (the text must hold ``old``)."""
    assert old in SOURCE, old
    namespace = {"__name__": "mutated_rows_adapter"}
    exec(compile(SOURCE.replace(old, new), "mutated_rows_adapter", "exec"), namespace)
    return namespace["ADAPTERS"]


# --- table.filter --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("config", [IN_B, HIGH, BOTH], ids=["text", "number", "either"])
def test_the_filter_equals_the_reference_called_with_the_columns_and_the_saved_config(config):
    got = filter_node(config)
    want = ref.table_rows(N, columns_for(config), config)
    assert util.same(got, want) and got.dtype == np.int64


def test_the_conditions_decide_the_rows_so_two_configs_differ():
    assert not util.same(filter_node(IN_B), filter_node(HIGH))


def test_a_step_that_sets_every_param_gives_the_rows_of_its_conditions_alone():
    every = step_of(conditions=BOTH, search="gene", regex=True, smart=False, case_insensitive=False, remove=True)
    got = run_filter(ADAPTER.ADAPTERS, every, list(COLUMN_INPUTS.values()), list(COLUMN_INPUTS))
    assert util.same(got, ref.table_rows(N, columns_for(BOTH), BOTH))
    assert not util.same(got, np.arange(N)), "the conditions must change the rows, or this test shows nothing"


def test_a_step_that_sets_nothing_keeps_every_row_as_the_reference_does_with_no_conditions():
    got = run_filter(ADAPTER.ADAPTERS, step_of(), [], [], spec={"view": {"subset": None}, "dataset": {"n_obs": 5}})
    assert util.same(got, ref.table_rows(5, [], None)) and list(got) == [0, 1, 2, 3, 4]


def test_a_result_is_mapped_through_the_rows_the_node_was_given():
    inputs, aspects = [ROWS, POPULATION], ["rows", "column:population"]
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=IN_B), inputs, aspects, row_input=0, spec=SUBSET)
    positions = ref.table_rows(N, [columns_for(IN_B)[0]], IN_B)
    assert util.same(got, ROWS[positions]) and list(positions) == [1, 4, 5] and got.dtype == np.int64


def test_a_rows_node_with_no_conditions_holds_the_rows_it_was_given():
    got = run_filter(ADAPTER.ADAPTERS, step_of(remove=False), [ROWS], ["filter"], row_input=0, spec=SUBSET)
    assert util.same(got, ROWS[ref.table_rows(N, [], None)]) and util.same(got, ROWS)


def test_a_rows_node_with_no_rows_given_is_the_whole_dataset_when_its_size_is_known_else_none():
    assert list(run_filter(ADAPTER.ADAPTERS, step_of(), [], [], spec={"dataset": {"n_obs": 4}, "view": {"subset": None}})) == [0, 1, 2, 3]
    assert run_filter(ADAPTER.ADAPTERS, step_of(), [], [], spec={"dataset": None, "view": {"subset": None}}) is None


def test_a_rows_node_that_reads_the_row_positions_as_a_source_filters_them():
    node = {"source": {"slot": "rows"}}
    got = run_filter(ADAPTER.ADAPTERS, step_of(), [], [], value=ROWS, node=node, spec=SUBSET)
    assert util.same(got, ROWS)


def test_a_table_over_a_subset_with_no_rows_input_is_not_computed_unless_it_is_the_whole_dataset():
    assert filter_node(IN_B, spec=SUBSET) is None
    assert list(filter_node(IN_B, spec={"view": {"subset": {"rule": "subset.rank@1"}}, "dataset": {"n_obs": N}})) == [1, 4, 5]


def test_a_factor_column_is_read_by_its_levels():
    factor = {"codes": np.array([0, 1, 0, 2, 1, 1, 0, 2]), "levels": ["group_a", "group_b", "group_c"]}
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=IN_B), [factor], ["column:population"])
    assert util.same(got, ref.table_rows(N, [columns_for(IN_B)[0]], IN_B))
    missing = {"codes": np.array([0, -1, 0, 2, 1, 1, 0, 2]), "levels": ["group_a", "group_b", "group_c"]}
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=IN_B), [missing], ["column:population"])
    assert list(got) == [4, 5]


def test_a_column_the_conditions_name_but_no_input_holds_gives_none_not_the_rows_the_reference_would_keep():
    assert run_filter(ADAPTER.ADAPTERS, step_of(conditions=BOTH), [POPULATION], ["column:population"]) is None


def test_a_column_shared_by_two_references_is_found_by_its_full_key():
    config = group(criterion("population", "=", ["group_b"]))
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION], ["column:obs_population_main"])
    assert list(got) == [1, 4, 5]


def test_none_inputs_give_none():
    assert run_filter(ADAPTER.ADAPTERS, step_of(conditions=IN_B), [None], ["column:population"]) is None
    assert run_filter(ADAPTER.ADAPTERS, step_of(), [None], ["filter"], row_input=0) is None


def test_a_column_whose_title_is_not_its_key_inside_a_nested_group_is_found_by_its_key():
    """The criteria of a nested group name their column by ``origData`` as the top-level ones do (a title that differs from the key)."""
    inner = group({"condition": ">", "data": "Score (titled)", "origData": "obs_score_main", "type": "num", "value": ["2"]},
                  criterion("population", "=", ["group_c"]), logic="OR")
    config = group(criterion("population", "!=", ["group_a"]), inner)
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION, SCORE],
                     ["column:obs_population_main", "column:obs_score_main"])
    columns = columns_for(config)
    columns[1]["title"] = "Score (titled)"
    assert list(got) == ref.table_rows(N, columns, config).tolist() == [1, 3, 4, 7]


def equals_empty(column_type_kind, many):
    """An Equals saved with no value on a column of numbers 0, 1, ...: a typed box leaves it unfilled (every row passes); a list fills it."""
    config = group({"condition": "=", "data": "big", "origData": "obs_big_main", "type": "num", "value": [""]})
    n = 10001 if many else 50
    values = np.arange(n, dtype=np.float64)
    values[3] = np.nan                                             # an empty cell: a list then offers the empty value
    return run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [values], ["column:obs_big_main"], spec={"view": {"subset": None}, "dataset": {"n_obs": n}}), n


def test_a_number_column_with_more_than_the_list_maximum_of_distinct_values_is_typed_so_an_empty_equals_is_unfilled():
    got, n = equals_empty("num", many=True)
    assert got.size == n                                           # az-num: a typed box, no value typed, every row passes


def test_a_number_column_within_the_list_maximum_is_a_list_and_an_empty_equals_is_filled_and_reads_as_zero():
    got, n = equals_empty("num", many=False)
    assert got.tolist() == [0, 3]                                  # a list: the empty value is filled and reads as 0 (row 0, and the empty cell)


def test_a_text_column_with_more_than_the_list_maximum_is_typed_az_text():
    n = 10001
    labels = np.array([f"cell_{i}" for i in range(n)], dtype=object)
    config = group({"condition": "=", "data": "name", "origData": "obs_name_main", "type": "string", "value": [""]})
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [labels], ["column:obs_name_main"],
                     spec={"view": {"subset": None}, "dataset": {"n_obs": n}})
    assert got.size == n


def test_a_score_column_is_typed_and_a_categorical_one_is_not_computed():
    config = group({"condition": "=", "data": "sig", "origData": "gene-score_sig_up", "type": "num", "value": [""]})
    spec = {"view": {"subset": None}, "dataset": {"n_obs": 50}}
    numbers = np.arange(50, dtype=np.float64)
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [numbers], ["column:gene-score_sig_up"], spec=spec)
    assert got.size == 50                                          # a typed box, nothing typed: every row passes
    words = np.array(["a", "b"] * 25, dtype=object)
    assert run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [words], ["column:gene-score_sig_up"], spec=spec) is None


# --- table.filter@2: dates by day, and a filter the page cannot build -----------------------------------------------------------

DAYS = np.array(["2024-01-05", "2024-01-20T23:30:00", "2024-02-10", "2024-02-10T08:00:00", "2024-03-01", "", "2024-02-29", "2024-04-19 08:30"], dtype=object)
DAY_SPEC = FULL


def date_filter(condition, value, cells=DAYS, **kw):
    config = group({"condition": condition, "data": "sampled", "origData": "obs_sampled_main", "type": "date", "value": value})
    return run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [cells], ["column:obs_sampled_main"], **kw)


def test_a_date_column_is_compared_by_day_and_a_time_part_does_not_make_a_day_earlier():
    """The page types a column of ISO dates ``date`` and compares days: the cell with a time part on the day is neither before nor after it."""
    assert date_filter("<", ["2024-02-10"]).tolist() == [0, 1]
    assert date_filter(">", ["2024-02-10"]).tolist() == [4, 6, 7]
    assert date_filter("=", ["2024-02-10"]).tolist() == [2, 3]
    assert date_filter("between", ["2024-01-20", "2024-02-10"]).tolist() == [1, 2, 3]
    assert date_filter("between", ["2024-02-10", "2024-01-20"]).tolist() == [1, 2, 3]       # the bounds in either order
    assert date_filter("!=", ["2024-02-10"]).tolist() == [0, 1, 4, 6, 7]                    # an empty cell has no day and matches none, Not included


def test_a_date_condition_on_a_text_column_that_is_not_dates_is_not_a_date_condition():
    words = np.array(["a", "b", "c", "d", "e", "f", "g", "h"], dtype=object)
    assert date_filter("<", ["2024-02-10"], cells=words).tolist() == list(range(8))        # a text column has no such condition: skipped, every row


def test_a_date_condition_is_mapped_through_the_rows_it_was_given():
    config = group({"condition": "<", "data": "sampled", "origData": "obs_sampled_main", "type": "date", "value": ["2024-02-10"]})
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [DAYS, ROWS], ["column:obs_sampled_main", "rows"], row_input=1)
    assert got.tolist() == (ROWS[[0, 1]]).tolist()


def test_a_column_whose_type_the_page_may_read_as_a_date_is_not_computed():
    """A shape DataTables may type ``date`` whose parse is not known here (a two-digit year): the type, so the numbers, are unknown."""
    odd = np.array(["24-01-05", "24-02-10", "24-03-01", "", "", "", "", ""], dtype=object)
    assert date_filter("<", ["2024-02-10"], cells=odd) is None


def test_a_date_column_the_conditions_do_not_name_needs_no_type():
    config = group(criterion("population", "=", ["group_b"]))
    odd = np.array(["24-01-05"] * 8, dtype=object)
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION, odd], ["column:obs_population_main", "column:obs_other_main"])
    assert got.tolist() == [1, 4, 5]


BUILD_FAILS = [
    ("none", {"condition": "<", "data": "sampled", "origData": "obs_sampled_main", "type": "date", "value": None}),
    ("text", {"condition": "between", "data": "sampled", "origData": "obs_sampled_main", "type": "date", "value": "x"}),
]


@pytest.mark.parametrize("bad", [b for _, b in BUILD_FAILS], ids=[i for i, _ in BUILD_FAILS])
def test_a_saved_filter_the_page_cannot_build_passes_every_row_whatever_else_it_asks(bad):
    config = group(criterion("population", "=", ["group_c"]), bad)
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION, DAYS], ["column:obs_population_main", "column:obs_sampled_main"])
    assert got.tolist() == list(range(N))                                                    # not the rows of group_c
    inner = group(group(bad), criterion("population", "=", ["group_c"]))
    assert run_filter(ADAPTER.ADAPTERS, step_of(conditions=inner), [POPULATION, DAYS],
                      ["column:obs_population_main", "column:obs_sampled_main"]).tolist() == list(range(N))
    mapped = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION, DAYS, ROWS], ["column:obs_population_main", "column:obs_sampled_main", "rows"], row_input=2)
    assert mapped.tolist() == ROWS.tolist()


def test_a_criterion_with_no_value_or_a_condition_its_column_lacks_is_still_skipped_not_a_failed_build():
    no_value = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string"}
    lacks = {"condition": "between", "data": "population", "origData": "obs_population_main", "type": "string", "value": None}
    for node in (no_value, lacks):
        config = group(criterion("score", ">", ["2"], "num"), node)
        got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION, SCORE], ["column:obs_population_main", "column:obs_score_main"])
        assert got.tolist() == ref.table_rows(N, columns_for(config), config).tolist() == [1, 3, 4, 6, 7]


def test_a_failed_build_beside_a_column_that_is_not_an_input_is_not_computed():
    """Whether the missing column is the table's (then its own bad value would also pass every row) or not is unknown here: no number."""
    bad = {"condition": "<", "data": "sampled", "origData": "obs_sampled_main", "type": "date", "value": None}
    config = group(criterion("population", "=", ["group_c"]), bad)
    assert run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [POPULATION], ["column:obs_population_main"]) is None


def test_the_filter_result_can_be_written_as_json():
    assert util.encodable(filter_node(BOTH))


# --- the type the page's DataTables gives a column of text (job 14297573 for text, 14297288 for dates: Chromium and WebKit agree on each) ----

def typed(cells):
    return ADAPTER._typed("obs_x_main", list(cells), "string")


@pytest.mark.parametrize("day", ["2024-02-30", "2024-02-31", "2023-02-29", "2024-04-31", "2100-02-29"])
def test_an_impossible_calendar_day_is_a_stop_because_the_engines_type_it_differently(day):
    """Chromium reads such a day as a date (``Date.parse`` rolls it over) and WebKit does not: the page's type depends on the browser, so no number."""
    cells = ["2024-01-05", day, "", "2024-03-01"]
    assert typed(cells) is None
    assert date_filter("<", ["2024-02-10"], cells=np.array(cells, dtype=object)) is None


@pytest.mark.parametrize("day", ["2024-02-29", "2000-02-29", "2024-01-31", "2024-04-30", "2024-01-05 10:30", "2024-01-05T10:30:59"])
def test_a_real_calendar_day_is_a_date_in_both_engines(day):
    assert typed(["2024-01-05", day, ""]) == "date"


NUMBER_COLUMNS = [
    (["0", "1", "2", "3"], "num"), (["0", "1", "2", ""], "num"), (["", "1", "2", "3"], "num"), (["0", None, "2", "3"], "num"),
    (["-1", "2.5", "0", "10"], "num"), ([" 5", "6", "7", "8"], "num"), (["1e3", "2", "3", "4"], "num"), (["1.", ".5", "+5", "007"], "num"),
    (["5", "", "", ""], "num"), (["", "", "", "5"], "num"),
    (["", "", "", ""], "num"), ([None, None, None, None], "num"), (["", None, "", None], "num"),
    (["a", "b", "c", "d"], "string"), (["a", "b", "c", ""], "html"), (["a", "b", "c", None], "html"), (["", "b", "c", "d"], "string"),
    (["a", "", "", ""], "html"), (["", "", "", "a"], "string"), (["gene1", "gene2", "b3", "b4"], "string"), (["gene1", "gene2", "b3", ""], "html"),
    (["<b>a</b>", "b", "c", "d"], "html"), (["a", "<b>x</b>", "c", "d"], "html"),
    (["a", "1", "2", "3"], "string"), (["1", "2", "3", "a"], "string"), (["1", "a", "2", ""], "html"),
    (["5px", "6", "7", "8"], "string"), (["Infinity", "1", "2", "3"], "string"), (["NaN", "1", "2", "3"], "string"),
    (["5", "2024-01-05", "6", "7"], "string"), (["2024-01-05", "2024-01-06", "2024-01-07", "5"], "string"),
]


@pytest.mark.parametrize("cells,expected", NUMBER_COLUMNS, ids=[f"{i}" for i in range(len(NUMBER_COLUMNS))])
def test_the_type_of_a_text_column_is_the_one_the_page_reads_in_both_engines(cells, expected):
    assert typed(cells) == expected


@pytest.mark.parametrize("cells", [["1,000", "2", "3", "4"], ["$5", "6", "7", "8"], ["1k", "2", "3", "4"], ["<b>5</b>", "6", "7", "8"],
                                   ["<i>5</i>", "6", "7", "8"], ["0x10", "2", "3", "4"], ["0b11", "2", "3", "4"], ["-", "1", "2", "3"],
                                   ["-", "-", "-", "-"], ["1e400", "1", "2", "3"], ["5%", "6", "7", "8"]])
def test_a_column_a_formatted_number_or_tag_detector_may_take_is_a_stop(cells):
    """The page types these ``num-fmt``, ``html-num`` or ``num``, which the adapter does not decide shape by shape: not computed."""
    assert typed(cells) is None


@pytest.mark.parametrize("cells", [["0xa", "1"], ["0xA"], ["0xc", "0xd"], ["1", "0xdead"], ["0xa,", "1"], ["0b1", "0o7"], [" 0xa\n", "1"]])
def test_a_column_of_hex_binary_or_octal_cells_is_a_stop_because_the_page_reads_it_as_numbers(cells):
    """JS ``Number("0xa")`` is 10, so DataTables types the column ``num`` or ``num-fmt`` in both engines, whatever the letters after ``0x``."""
    assert typed(cells) is None


def test_a_column_of_labels_with_letters_and_digits_is_still_a_string_column():
    assert typed(["cd4", "ab1"]) == "string"


def leiden():
    codes = np.array([0, 3, 5, 7, 9, 2, 6, 1])
    return {"codes": codes, "levels": [str(i) for i in range(10)]}


@pytest.mark.parametrize("condition,value", [(">", ["5"]), ("between", ["2", "6"]), ("contains", ["1"]), ("<", ["3"]), ("=", ["3"])])
def test_a_categorical_column_of_numeric_labels_is_a_number_column_as_the_page_types_it(condition, value):
    config = group({"condition": condition, "data": "leiden", "origData": "obs_leiden_main", "type": "string", "value": value})
    got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [leiden()], ["column:obs_leiden_main"])
    levels = [str(c) for c in leiden()["codes"]]
    want = ref.table_rows(N, [{"key": "obs_leiden_main", "title": "leiden", "type": "num", "values": levels}], config)
    assert got.tolist() == want.tolist()
    if condition == ">":
        assert got.tolist() == [3, 4, 6]
    if condition == "between":
        assert got.tolist() == [1, 2, 5, 6]
    if condition == "contains":
        assert got.tolist() == list(range(N))                  # a number column has no ``contains``: skipped


def test_a_text_column_of_only_empty_cells_is_a_number_column():
    cells = np.array([None, "", None, "", None, "", None, ""], dtype=object)
    for condition, value, expected in ((">", ["1"], []), ("<", ["-1"], [])):
        config = group({"condition": condition, "data": "label", "origData": "obs_label_main", "type": "string", "value": value})
        got = run_filter(ADAPTER.ADAPTERS, step_of(conditions=config), [cells], ["column:obs_label_main"])
        assert got.tolist() == expected


# --- cellgene.boxes ------------------------------------------------------------------------------------------------

def test_a_box_over_one_input_of_values_equals_the_reference():
    got = run_boxes(ADAPTER.ADAPTERS, boxes_step(), [VALUES], ["values"])
    assert util.same(got, ref.box_summary(VALUES)) and got["n"] == 9 and got["n_no_value"] == 1


def test_a_box_for_each_level_is_a_record_for_each_in_the_order_given():
    got = run_boxes(ADAPTER.ADAPTERS, boxes_step(), [LEVELS], ["values"])
    assert list(got) == ["gene_01", "gene_02"]
    assert all(util.same(got[k], ref.box_summary(v)) for k, v in LEVELS.items())
    as_list = run_boxes(ADAPTER.ADAPTERS, boxes_step(), [list(LEVELS.values())], ["values"])
    assert util.same(as_list, [ref.box_summary(v) for v in LEVELS.values()])


def test_a_flat_list_of_numbers_is_one_box():
    assert util.same(run_boxes(ADAPTER.ADAPTERS, boxes_step(), [[1.0, 2.0, 3.0]], ["values"]), ref.box_summary([1.0, 2.0, 3.0]))


def test_the_whisker_bins_and_extremes_a_step_carries_go_to_the_reference():
    every = boxes_step(mode="violin", boxes="gene_groups", cells="all", whisker="range", bins=8, extremes=3)
    got = run_boxes(ADAPTER.ADAPTERS, every, [VALUES], ["values"])
    assert util.same(got, ref.box_summary(VALUES, whisker="range", bins=8, extremes=3))
    assert not util.same(got, ref.box_summary(VALUES)), "the options must change the record"
    for one in ({"whisker": 0.5}, {"bins": 4}, {"extremes": 2}):
        assert util.same(run_boxes(ADAPTER.ADAPTERS, boxes_step(**one), [VALUES], ["values"]), ref.box_summary(VALUES, **one))
        assert not util.same(ref.box_summary(VALUES, **one), ref.box_summary(VALUES))


def test_a_step_that_sets_nothing_uses_the_references_defaults():
    got = run_boxes(ADAPTER.ADAPTERS, boxes_step(), [VALUES], ["values"])
    assert util.same(got, ref.box_summary(VALUES, whisker=1.5, bins=256, extremes=20))


def test_a_box_with_no_input_of_values_is_not_computed():
    assert run_boxes(ADAPTER.ADAPTERS, boxes_step(), [], []) is None
    assert run_boxes(ADAPTER.ADAPTERS, boxes_step(), [["gene_01"]], ["order"]) is None
    assert run_boxes(ADAPTER.ADAPTERS, boxes_step(), [None], ["values"]) is None


def test_the_record_of_a_box_can_be_written_as_json():
    assert util.encodable(run_boxes(ADAPTER.ADAPTERS, boxes_step(), [LEVELS], ["values"]))


def test_a_box_node_as_the_builder_makes_it_has_no_values_and_so_needs_one_that_is_missing():
    node_needs = ADAPTER.NEEDS["cellgene.boxes@1"]
    assert node_needs == ("values",)
    document = next(c for c in CASES if c["name"] == "dots_signature")["document"]
    nodes = build(document)["nodes"]
    boxes = [n for n in nodes.values() if any(s["rule"] == "cellgene.boxes@1" for s in n["steps"])]
    assert boxes
    for node in boxes:
        have = {nodes[i]["aspect"].split(":")[0] for i in node["inputs"]}
        assert not set(node_needs) <= have


# --- the module's own consistency -------------------------------------------------------------------------------------

def test_the_needs_and_the_adapters_name_the_same_rules():
    assert set(ADAPTER.NEEDS) == set(ADAPTER.ADAPTERS) == {"table.filter@2", "cellgene.boxes@1"}
    assert all(isinstance(v, tuple) for v in ADAPTER.NEEDS.values())


def test_every_rule_of_the_reference_module_has_an_adapter_and_each_other_function_is_listed_as_not_adapted():
    marked = {f"{rule}@{version}": function for rule, (version, function) in package.REFERENCES.items() if function.__module__ == ref.__name__}
    assert set(marked) == set(ADAPTER.ADAPTERS)
    unmarked = {n for n, f in util.refs_of(ref).items() if f not in marked.values() and not n.startswith("_")}
    public_helpers = {n for n in unmarked if n in NOT_ADAPTED}
    assert public_helpers == set(NOT_ADAPTED) and NOT_ADAPTED["swarm_sample"]


def test_every_param_the_registry_names_is_read_by_the_adapter_or_listed_with_a_reason():
    rules = facts.rules()
    for rule_id in ("table.filter", "cellgene.boxes"):
        for param in rules[rule_id]["params"]:
            if (rule_id, param) in NOT_READ:
                assert NOT_READ[(rule_id, param)], param
            else:
                assert f'"{param}"' in SOURCE, f"{rule_id}: {param} is neither read nor listed"
    assert {k for k in NOT_READ} <= {(r, p) for r in ("table.filter", "cellgene.boxes") for p in rules[r]["params"]}


def test_the_module_imports_only_numpy_and_the_standard_library_and_never_names_the_product():
    import ast
    tree = ast.parse(SOURCE)
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported == {"math", "re", "numpy"}
    assert "annzarro" not in SOURCE.lower()


def test_every_step_of_every_case_in_this_family_is_accepted_on_synthetic_inputs_of_the_right_format():
    seen = 0
    for case in CASES:
        specification = build(case["document"])
        nodes = specification["nodes"]
        for node_id, node in nodes.items():
            for step in node["steps"]:
                if step["rule"] not in ADAPTER.ADAPTERS:
                    continue
                seen += 1
                names = node["inputs"]
                aspects = [nodes[i]["aspect"] if i in nodes else "subset" for i in names]
                inputs = [ROWS if a.split(":")[0] in ("subset", "rows", "filter") else POPULATION for a in aspects]
                row_input = next((k for k, a in reversed(list(enumerate(aspects))) if a.split(":")[0] in ("subset", "rows", "filter")), None)
                function = ref.table_rows if step["rule"] == "table.filter@2" else ref.box_summary
                ctx = util.make_ctx(ref, node=node, aspects=aspects, flows=["rows"] * len(aspects), row_input=row_input, spec=specification)
                result = ADAPTER.ADAPTERS[step["rule"]](function, None, step, inputs, ctx)
                assert result is None or util.encodable(result)
    assert seen >= 4


# --- mutations: each must fail a check above --------------------------------------------------------------------------

def filter_checks_hold(adapters):
    """The equality checks of the filter, run against a table of adapters: True when all hold."""
    for config in (IN_B, HIGH, BOTH):
        got = run_filter(adapters, step_of(conditions=config), list(COLUMN_INPUTS.values()), list(COLUMN_INPUTS), spec=FULL)
        if not util.same(got, ref.table_rows(N, columns_for(config), config)):
            return False
    got = run_filter(adapters, step_of(conditions=IN_B), [ROWS, POPULATION], ["rows", "column:population"], row_input=0, spec=SUBSET)
    return util.same(got, ROWS[ref.table_rows(N, [columns_for(IN_B)[0]], IN_B)])


def boxes_checks_hold(adapters):
    every = boxes_step(whisker="range", bins=8, extremes=3)
    got = run_boxes(adapters, every, [VALUES], ["values"])
    return util.same(got, ref.box_summary(VALUES, whisker="range", bins=8, extremes=3))


def test_the_unmutated_adapters_pass_the_checks_the_mutations_must_fail():
    assert filter_checks_hold(ADAPTER.ADAPTERS) and boxes_checks_hold(ADAPTER.ADAPTERS)


MUTATIONS = {
    "the conditions dropped": ("config = step.get(\"conditions\")", "config = None", filter_checks_hold),
    "every column read as text": ("return cells, \"num\"", "return cells, \"string\"", filter_checks_hold),
    "the incoming rows not applied": ("return rows[np.asarray(passing, dtype=np.int64)].astype(np.int64)",
                                      "return np.asarray(passing, dtype=np.int64)", filter_checks_hold),
    "the columns picked by the wrong aspect": ("if _base(aspect) != \"column\":", "if _base(aspect) != \"values\":", filter_checks_hold),
    "the whisker dropped": ("for k in (\"whisker\", \"bins\", \"extremes\")", "for k in (\"bins\", \"extremes\")", boxes_checks_hold),
    "the values taken from the wrong aspect": ("if _base(a) == \"values\"", "if _base(a) == \"order\"", boxes_checks_hold),
    "the bins and extremes swapped": ("step[k] for k in", "step[{'bins': 'extremes', 'extremes': 'bins'}.get(k, k)] for k in", boxes_checks_hold),
}


@pytest.mark.parametrize("name", list(MUTATIONS))
def test_a_mutation_of_the_adapter_fails_the_equality_checks(name):
    old, new, check = MUTATIONS[name]
    assert not check(mutated(old, new)), name
