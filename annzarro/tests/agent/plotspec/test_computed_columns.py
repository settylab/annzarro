"""A table's computed columns and the user's own column names in the plot specification."""
import pytest

from annzarro.agent.plotspec import elements as el
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cs

MEASURE = {"type": "obs", "key": "measure", "column": ""}
FORMULA = {"type": "derived", "key": "measure * 2", "column": "", "formula": {"f": "$0 * 2", "of": [MEASURE], "text": "measure * 3"}}
LINE = {"type": "derived", "key": "a - 2·b", "column": "", "expr": {"y": MEASURE, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "m": 2}}


@pytest.mark.parametrize("column,title", [
    ({**MEASURE, "name": "M"}, "M"), ({**FORMULA, "name": "Twice"}, "Twice"), (FORMULA, "measure * 3"), (LINE, "a - 2·b"),
    ({"type": "gene-score", "key": "gene-signature-a", "name": "Mine"}, "Mine"), ({**MEASURE, "name": ""}, "measure")])
def test_a_column_has_the_title_the_page_gives_it(column, title):
    assert el.column_title(column) == title


def spec(column, **condition):
    table = {"id": "cell-table-a", "columns": [column]}
    if condition:
        table["searchBuilderConfig"] = {"logic": "AND", "criteria": [{"condition": ">", "type": "num", "value": ["1"], **condition}]}
    return build(cs.panel_set("t", {"cell-table-a": table}))["nodes"]


def criteria(nodes):
    return [c for s in nodes["cell-table-a#filter"]["steps"] for c in s.get("criteria") or []]


def test_a_filter_finds_a_renamed_column_by_its_new_name_alone():
    assert [c["is"] for c in criteria(spec({**MEASURE, "name": "M"}, data="M"))] == ["bound"]
    assert [c["is"] for c in criteria(spec({**MEASURE, "name": "M"}, data="measure"))] == ["skipped"]


@pytest.mark.parametrize("column", [FORMULA, LINE])
def test_a_filter_on_a_computed_column_says_why_it_is_not_evaluated(column):
    [c] = criteria(spec(column, data=el.column_title(column), origData=el.column_key(column)))
    assert (c["is"], c["why"]) == ("undecided", "a filter on a computed column is not evaluated")


def told(*columns):
    nodes = build(cs.panel_set("t", {"cell-table-a": {"id": "cell-table-a", "columns": list(columns)}}))["nodes"]
    return [v for k, v in nodes.items() if k.startswith("cell-table-a#column")]


def test_the_element_of_a_computed_column_says_what_the_page_computes():
    [formula] = told(FORMULA)
    assert formula["sources"] == [{"slot": "derived", "key": "measure * 2", "axis": None, "formula": "$0 * 2", "text": "measure * 3"},
                                  {"slot": "obs", "key": "measure", "axis": "cells", "operand": "$0"}]
    [line] = told(LINE)
    assert line["sources"] == [{"slot": "derived", "key": "a - 2·b", "axis": None, "formula": "y - m * x", "m": 2},
                               {"slot": "obs", "key": "measure", "axis": "cells", "operand": "y"},
                               {"slot": "obsm", "key": "X_umap", "axis": "cells", "column": "0", "operand": "x"}]


def test_an_operand_that_is_a_column_of_the_table_is_told_by_its_key_and_a_column_by_the_users_name():
    ratio = {"type": "derived", "key": "M / signed", "column": "", "formula": {
        "f": "$0 / $1", "of": [{"col": "obs_measure_main"}, {"type": "obs", "key": "signed", "column": ""}], "text": "M / signed"}}
    renamed, formula = told({**MEASURE, "name": "M"}, ratio)
    assert renamed["name"] == "M" and "name" not in formula
    assert [(s["slot"], s["key"], s.get("operand")) for s in formula["sources"]] == [
        ("derived", "M / signed", None), ("column", "obs_measure_main", "$0"), ("obs", "signed", "$1")]
