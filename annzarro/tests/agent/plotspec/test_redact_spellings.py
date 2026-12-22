"""Without Values a cell's name stands in no answer in another spelling either: as a formula writes it in brackets, as a column's key has it,
and quoted for JSON, HTML, a plot's text or an address."""
import html
import json
import logging
from urllib.parse import quote

import numpy as np
import pytest

from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec import redact as rd
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.plotspec.elements import column_key
from annzarro.tests import zarr_compat
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st

NAME = 'QX]7(b) <&"5% \u00e9'
SPELLINGS = {
    "formula": NAME.replace("]", "]]"),
    "column key": column_key({"type": "t", "key": NAME})[len("t_"):-len("_main")],
    "column key of a formula": column_key({"type": "t", "key": NAME.replace("]", "]]")})[len("t_"):-len("_main")],
    "html": html.escape(NAME), "plot text": NAME.replace("&", "&amp;").replace("<", "&lt;"),
    "json": json.dumps(NAME)[1:-1], "json, not ascii": json.dumps(NAME, ensure_ascii=False)[1:-1],
    "address": quote(NAME, safe="!~*'()"),
}


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    path = str(st.make_store(tmp_path_factory.mktemp("spellings") / "plot.zarr"))
    obs = zarr_compat.open_group(path, mode="r+")["obs"]
    key = obs.attrs["_index"]
    names, attrs = [str(n) for n in obs[key][:]], dict(obs[key].attrs)
    names[7], names[8] = NAME, "s1.AAACCTG-1"
    del obs[key]
    zarr_compat.write_array(obs, key, np.asarray(names, dtype=object), chunks=(len(names),)).attrs.update(attrs)
    zarr_compat.consolidate(path)
    return path


@pytest.mark.parametrize("spelling", SPELLINGS)
@pytest.mark.parametrize("also_plain", [True, False], ids=["the name stands beside it", "only this spelling"])
def test_another_spelling_of_a_name_is_found_and_withheld(spelling, also_plain):
    document = {"text": f"a {SPELLINGS[spelling]} b", **({"column": NAME} if also_plain else {})}
    made = rd.redactor(rd.stored_table(document, {NAME}))(document)
    assert made["text"] == f"a {rd.CELL_LABEL} b"


def test_a_column_of_the_dataset_is_no_spelling_of_a_name():
    document = {"key": "cell_type", "text": "cell_type"}
    assert rd.stored_table(document, {"cell type"}, structure=frozenset(["cell_type"])) == {}


@pytest.mark.parametrize("plain", [True, False], ids=["read by the formula", "in its text and the filter alone"])
def test_a_formula_that_reads_a_cell_names_it_in_no_answer(path, plain):
    text = f"[L: {NAME.replace(']', ']]')}] * 2"
    formula = {"type": "derived", "key": text, "column": "", "formula": {"f": "$0 * 2", "text": text, "of": [{"type": "obsp", "key": "L", "column": NAME}] if plain else []}}
    criterion = {"condition": ">", "data": text, "origData": column_key(formula), "type": "num", "value": ["1"]}
    ref = st.store_set(path, cs.panel_set("p", {
        "cell-table-a": {"id": "cell-table-a", "columns": [formula], "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}},
        "cell-plot-c": {"id": "cell-plot-c", **cs.umap(), "tableFilter": "cell-table-a"}}))
    for answer in (plot_spec(path, ref, values=False), check_panel_set(path, ref, values=False).as_dict()):
        said = json.dumps(answer, ensure_ascii=False)
        assert "QX" not in said


@pytest.mark.parametrize("name", ["s1.AAACCTG-1", NAME])
def test_a_filter_on_a_cells_own_column_names_it_in_no_answer(path, name):
    column = {"type": "obsp", "key": "L", "column": name}
    criterion = {"condition": ">", "data": f"L: {name}", "origData": column_key(column), "type": "num", "value": ["1"]}
    ref = st.store_set(path, cs.panel_set("p", {
        "cell-table-a": {"id": "cell-table-a", "columns": [column], "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}},
        "cell-plot-c": {"id": "cell-plot-c", **cs.umap(), "tableFilter": "cell-table-a"}}))
    for answer in (plot_spec(path, ref, values=False), check_panel_set(path, ref, values=False).as_dict()):
        said = json.dumps(answer, ensure_ascii=False)
        assert "AAACC" not in said and "QX" not in said
