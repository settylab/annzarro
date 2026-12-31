"""Without Values a cell's name stands in no answer in another spelling either: as a formula writes it in brackets, as a column's key has it,
and quoted for JSON, HTML, a plot's text or an address."""
import html
import json
import logging
from urllib.parse import quote, quote_plus

import pytest

from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec import redact as rd
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.plotspec.elements import column_key
from annzarro.server.agent import told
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
    zarr_compat.write_strings(obs, key, names, chunks=(len(names),)).attrs.update(attrs)
    zarr_compat.consolidate(path)
    return path


@pytest.mark.parametrize("spelling", SPELLINGS)
@pytest.mark.parametrize("also_plain", [True, False], ids=["the name stands beside it", "only this spelling"])
def test_another_spelling_of_a_name_is_found_and_withheld(spelling, also_plain):
    document = {"text": f"a {SPELLINGS[spelling]} b", **({"column": NAME} if also_plain else {})}
    made = rd.redactor(rd.stored_table(document, {NAME}))(document)
    assert made["text"] == f"a {rd.CELL_LABEL} b"


def _quoted(text, times):
    """The text of a formula that reads the formula ``text``, that of one that reads this one, and so on, as the page quotes an operand."""
    for _ in range(times):
        text = f"[{text.replace(']', ']]')}] * 2"
    return text


ESCAPED = "".join(f"\\u{ord(c):04x}" for c in NAME)
UNLISTED = {
    **{f"formula of a formula, {n} deep": _quoted(f"L: {NAME}", n) for n in (2, 3, 6)},
    **{f"key of a formula of a formula, {n} deep": column_key({"type": "derived", "key": _quoted(f"L: {NAME}", n)}) for n in (2, 6)},
    "address of a form": quote_plus(NAME), "address in small letters": quote(NAME, safe="").lower().replace("qx", "QX"),
    "html by number": "".join(f"&#{ord(c)};" for c in NAME), "html by hexadecimal number": "".join(f"&#x{ord(c):x};" for c in NAME),
    "html, the quotes as they are": html.escape(NAME, quote=False), "json, every letter": ESCAPED, "json in json": json.dumps(json.dumps(NAME)),
    "address of a form in an address": quote(quote_plus(NAME)),
    "a piece of json": json.dumps({"cell": NAME}), "html in json": json.dumps(html.escape(NAME)), "an address in html": html.escape(quote(NAME)),
}


@pytest.mark.parametrize("spelling", UNLISTED)
@pytest.mark.parametrize("also_plain", [True, False], ids=["the name stands beside it", "only this spelling"])
def test_a_text_that_still_says_a_name_is_withheld_whole(spelling, also_plain):
    document = {"text": f"a {UNLISTED[spelling]} b", "other": "a [L] * 2 + 1 b", **({"column": NAME} if also_plain else {})}
    made = rd.redactor(rd.stored_table(document, {NAME}))(document)
    assert made["text"] in (rd.CELL_LABEL, f"a {rd.CELL_LABEL} b") or made["text"].startswith(f'a {{"cell": "{rd.CELL_LABEL}')
    assert made["other"] == document["other"]


def test_a_text_written_over_more_often_than_is_read_back_is_withheld_whole():
    deep = NAME
    for _ in range(12):
        deep = html.escape(deep)
    document = {"text": deep, "other": "plain"}
    assert rd.redactor(rd.stored_table(document, {NAME}))(document) == {"text": rd.CELL_LABEL, "other": "plain"}


def test_a_short_name_is_known_where_a_text_is_nothing_else():
    document = {"text": "a&#93;", "other": "a&#93; b"}
    assert rd.redactor(rd.stored_table(document, {"a]"}))(document) == {"text": rd.CELL_LABEL, "other": "a&#93; b"}


def test_a_column_is_not_withheld_for_a_cell_that_is_only_called_like_it():
    document = {"key": "T_cell", "title": "T_cell_marker plot"}
    assert rd.stored_table(document, {"T cell"}, structure=frozenset(["T_cell"])) == {}


@pytest.mark.parametrize("cell,column,beside", [
    ("T cell", "T_cell_type", "obs_T_cell_type_main"), ("CD4 T", "CD4_T_score", "mean CD4_T_score"), ("CD4 T", "CD4+T", "CD4+T cells"),
    ("CD4 T", "CD4%20T", "mean CD4%20T")])
def test_a_column_whose_name_only_reads_like_a_cells_stays(cell, column, beside):
    document = {"key": column, "title": beside}
    assert rd.redactor(rd.stored_table(document, {cell}, structure=frozenset([column, "other"])))(document) == document
    document["cell"] = cell                                               # where the name itself stands, it is withheld as ever
    assert rd.redactor(rd.stored_table(document, {cell}, structure=frozenset([column, "other"])))(document)["cell"] == rd.CELL_LABEL


def test_two_columns_side_by_side_or_a_longer_one_are_no_reason_to_show_a_name():
    columns = frozenset(["QXY", "ZW", "a_b_c"])
    for cell, text in (("QXY\nZW", "QXY&#10;ZW"), ("ZW\nQXY", "ZW&#10;QXY"), ("b]c", "b&#93;c"), ("b c", "b%20c")):
        assert rd.redactor(rd.stored_table({"t": text}, {cell}, structure=columns))({"t": text}) == {"t": rd.CELL_LABEL}, cell


def test_a_label_says_no_name():
    document = {"title": "QXYZ cell * 2", "column": "QXYZ", "other": "name"}
    assert rd.redactor(rd.stored_table(document, {"QXYZ", "name"}))(document)["title"] == f"{rd.CELL_LABEL} cell * 2"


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


@pytest.mark.parametrize("name", ["s1.AAACCTG-1", NAME])
def test_a_formula_that_reads_a_formula_names_the_cell_in_no_answer(path, name):
    inner = _quoted(f"L: {name}", 1)
    outer = _quoted(inner, 1)
    column = {"type": "obsp", "key": "L", "column": name}
    formulas = [{"type": "derived", "key": inner, "column": "", "formula": {"f": "$0 * 2", "text": inner, "of": [column]}}]
    formulas.append({"type": "derived", "key": outer, "column": "", "formula": {"f": "$0 * 2", "text": outer, "of": [{"col": column_key(formulas[0])}]}})
    criterion = {"condition": ">", "data": outer, "origData": column_key(formulas[1]), "type": "num", "value": ["1"]}
    ref = st.store_set(path, cs.panel_set("p", {
        "cell-table-a": {"id": "cell-table-a", "columns": formulas, "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}},
        "cell-plot-c": {"id": "cell-plot-c", **cs.umap(), "tableFilter": "cell-table-a"}}))
    checked = check_panel_set(path, ref, values=False)
    notice = told.teller(told.make(checked.document, checked.shown)["pairs"])(f"'{outer}' was stopped.")
    for answer in (plot_spec(path, ref, values=False), checked.as_dict(), notice):
        said = json.dumps(answer, ensure_ascii=False)
        assert "AAACC" not in said and "QX" not in said
