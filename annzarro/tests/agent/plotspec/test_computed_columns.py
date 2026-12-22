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


def test_the_element_of_a_computed_column_names_its_formula_and_what_it_reads():
    [formula] = [v for k, v in spec(FORMULA).items() if k.startswith("cell-table-a#column")]
    assert formula["sources"] == [{"slot": "derived", "key": "measure * 2", "axis": None, "formula": "measure * 3"},
                                  {"slot": "obs", "key": "measure", "axis": "cells"}]
    [line] = [v for k, v in spec(LINE).items() if k.startswith("cell-table-a#column")]
    assert [(s["slot"], s["key"]) for s in line["sources"]] == [("derived", "a - 2·b"), ("obs", "measure"), ("obsm", "X_umap")]
