"""Without Values a set the dataset STORES is redacted by the names its own strings hold; a document the caller passes is not (ruling J4b-r2).
Replaces the cut-prefix and fragment probes of ``test_review_probe_tool67_names.py``, which wrote their documents as the caller's. Synthetic data only."""
import json
import logging
import pathlib

import pytest

from annzarro.agent.check import DatasetFacts, check_panel_set
from annzarro.agent.plotspec import redact as redact_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.plotspec.redact import redactor, stored_table, typed_to_find
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

ROOT = pathlib.Path(__file__).resolve().parents[4]

LONG = "SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1"      # a merged-dataset style name, longer than 30 characters
CONCAT = [f"AAACCTGAGAAAC{t}-1-0" for t in ("CAT", "CGC", "CTA", "GAG", "GCC", "GTG")]   # the scanpy concat form, 20 characters


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.WARNING)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("stored") / "plot.zarr")


@pytest.fixture
def more_names(monkeypatch):
    real = DatasetFacts.names

    def names(self, entity):
        found = real(self, entity)
        return None if found is None or entity != "cells" else set(found) | {LONG, *CONCAT}
    monkeypatch.setattr(DatasetFacts, "names", names)


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


def _unprotected(found):
    """What the check withholds of it: a word of the answer stays."""
    return {t for t in found if t and not redact_module.is_protected(t)}


def _texts(store, document):
    ref = store_module.store_set(store, document)
    return (json.dumps(plot_spec(store, ref, values=False), ensure_ascii=False),
            json.dumps(check_panel_set(store, ref, values=False).as_dict(), ensure_ascii=False))


def test_a_cell_name_cut_at_thirty_in_a_stored_subset_value_leaves_no_prefix(store, more_names):
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": [LONG]}]}
    answer, checked = _texts(store, doc)
    assert LONG[:20] not in checked, "check: the name's first 29 characters stand in subset_values_not_in_dataset"
    assert LONG[:20] not in answer, "plot_spec: the name's first 29 characters stand in subset_values_not_in_dataset"


def test_cell_names_joined_and_cut_at_the_value_limit_of_a_stored_set_leave_no_prefix(store, more_names):
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": CONCAT}]}
    answer, checked = _texts(store, doc)
    for text in (checked, answer):
        assert "AAACCTGAGAA" not in text, "a name cut at the 100-character limit of a finding's value stands as its prefix"


def test_a_cell_name_cut_at_the_value_limit_of_a_wrong_typed_value_in_a_stored_set_leaves_no_prefix(store, more_names):
    answer, checked = _texts(store, _doc(title=["x" * 80 + " " + LONG]))
    assert LONG[:15] not in checked and LONG[:15] not in answer


@pytest.mark.parametrize("where", ["searchText", "index_contains", "criteria"])
def test_a_fragment_of_a_cell_name_typed_to_find_cells_in_a_stored_set_is_withheld(store, more_names, where):
    """The part of a name a user typed to find cells (the sample and patient part) is repeated by neither the answer nor the check."""
    fragment = "SAMPLE03_PATIENT12"
    if where == "searchText":
        doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchText": fragment}})
    elif where == "criteria":
        group = {"logic": "AND", "criteria": [{"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": [fragment]}]}
        doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                                                  "searchBuilderConfig": group}})
    else:
        doc = _doc()
        doc["view"]["subset"] = {"where": [{"col": "_index", "op": "contains", "value": fragment}]}
    answer, checked = _texts(store, doc)
    assert fragment not in answer and fragment not in checked


#: a filter in forms this version does not write: another list, a criterion's field that is no plain text, a map in place of the list
OTHER_SHAPES = {"rows": {"logic": "AND", "rows": [{"column": "_index", "text": "%"}]},
                "field": {"logic": "AND", "criteria": [{"condition": {"is": "contains", "text": "%"}, "data": "Cell ID", "origData": "_index", "type": "string", "value": []}]},
                "map": {"criteria": {"0": {"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["%"]}}},
                "key": {"criteria": [{"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": {"%": 1}}]},
                "unknown-key": {"criteria": [], "%": 1},
                **{field: {"logic": "AND", "criteria": [{"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": [], field: "%"}]}
                   for field in ("condition", "data", "origData", "type", "logic")}}
#: a setting of a table that is no filter, holding what is not its kind, and one this version does not know, named by the text
OTHER_SETTINGS = {"yes-no": {"searchRegex": "%"}, "number": {"pageLength": "%"}, "name": {"%": 1}, "methods": {"methods": {"%": 1}}, "search-key": {"searchText": {"%": 1}}}


@pytest.mark.parametrize("shape", OTHER_SHAPES)
def test_an_agent_without_values_is_not_told_what_was_typed_into_a_filter(store, more_names, shape):
    fragment = "SAMPLE03_PATIENT12"
    doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}],
                                              "searchBuilderConfig": json.loads(json.dumps(OTHER_SHAPES[shape]).replace("%", fragment))}})
    answer, checked = _texts(store, doc)
    assert fragment not in answer and fragment not in checked


def test_an_older_set_and_a_style_hold_nothing_typed_unless_something_is():
    table = {"id": "cell-table-a", "title": "Cells", "columns": [{"type": "obs", "key": "population"}]}
    old = lambda **more: {"panelConfigs": {"cell-table-a": {"type": "cell-table", "config": {**table, **more}}}}
    assert _unprotected(typed_to_find(old())) == set()
    assert _unprotected(typed_to_find(old(filterBar="TYPED"))) == {"filterBar", "TYPED"}
    assert _unprotected(typed_to_find(old(searchRegex="TYPED"))) == {"TYPED"}
    listed = lambda **more: {"view": {"panels": [{"type": "cell-table", "title": "Cells", "config": {**table, **more}}]}}
    assert _unprotected(typed_to_find(listed())) == set()
    assert _unprotected(typed_to_find(listed(filterBar="TYPED"))) == {"filterBar", "TYPED"}
    assert _unprotected(typed_to_find({"view": {"sessionStyles": {"cell-table": {"font": {"family": "Arial"}}}}})) == set()


@pytest.mark.parametrize("setting", OTHER_SETTINGS)
def test_an_agent_without_values_is_not_told_a_text_in_another_setting_of_a_table(store, more_names, setting):
    fragment = "SAMPLE03/PATIENT12"                                                                  # a finding's path writes the slash in its own way
    doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}],
                                              **json.loads(json.dumps(OTHER_SETTINGS[setting]).replace("%", fragment))}})
    for text in _texts(store, doc):
        assert "PATIENT12" not in text


def test_a_filter_still_names_its_columns_and_conditions(store, more_names):
    crit = {"condition": "contains", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["TYPED"]}
    doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderConfig": {"logic": "AND", "criteria": [crit]}}})
    answer, _ = _texts(store, doc)
    assert json.dumps({**crit, "value": ["<cell name>"]})[1:-1] in answer


@pytest.mark.parametrize("filter_, said", [({"searchText": "TYPED"}, True), ({"searchBuilderConfig": {"rows": [{"text": "TYPED"}]}}, True), ({"filterBar": {"text": "TYPED"}}, True),
                                           ({"searchText": "", "searchBuilderConfig": {"criteria": []}}, False), ({}, False)],
                         ids=["search", "other-shape", "unknown-setting", "empty", "none"])
def test_the_answer_says_that_a_table_has_a_filter_it_withholds(store, more_names, filter_, said):
    doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], **filter_}})
    ref = store_module.store_set(store, doc)
    for answer in (plot_spec(store, ref, values=False), check_panel_set(store, ref, values=False).as_dict()):
        notes = [f for f in answer["findings"] if f["code"] == "typed_text_withheld"]
        assert [f["panel"] for f in notes] == (["cell-table-a"] if said else []) and "TYPED" not in json.dumps(answer)
    assert "typed_text_withheld" not in json.dumps(check_panel_set(store, ref, values=True).as_dict()), "with Values nothing is withheld"


@pytest.mark.parametrize("table", ["cell-table", "gene-table"])
def test_a_setting_of_a_table_that_is_not_known_counts_as_typed(table):
    panel = {"id": f"{table}-a", "title": "Shown", "columns": [{"type": "obs", "key": "population"}], "pageLength": 10, "filterBar": {"parts": [{"on": "_index", "text": "TYPED"}]}}
    assert {"filterBar", "TYPED"} <= _unprotected(typed_to_find(cm.panel_set("p", {f"{table}-a": panel}))) <= {"filterBar", "parts", "on", "_index", "text", "TYPED"}
    assert typed_to_find(cm.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", "filterBar": "TYPED"}})) == set(), "of a table only"


def test_every_setting_of_a_table_is_known_to_hold_typed_text_or_none():
    """A new setting is red here: list it in ``redact._TABLE_KEYS`` only if no text typed to find rows can stand in it, at any depth."""
    schema = json.loads((ROOT / "static/js/panels/panel-schema.json").read_text(encoding="utf-8"))
    keys = {k for table in redact_module._tables() for k in schema["panelTypes"][table]["keys"]} | set(schema["commonKeys"])
    assert keys - redact_module._TABLE_KEYS == {"searchText", "searchBuilderConfig", "methods"}
    words = json.loads((ROOT / "static/js/panels/panel-schema.words.json").read_text(encoding="utf-8"))
    paths = {p.partition(".")[2] for p in _keys(words) if p.startswith(("cell-table.columns[].", "gene-table.columns[]."))}
    assert paths == {"columns[]." + p for p in ("expr", "expr.m", "expr.x", "expr.y", "formula", "formula.f", "formula.of", "formula.of[]", "formula.of[].col", "formula.text", "name")}


def _keys(value):
    for k, v in value.items() if isinstance(value, dict) else ():
        yield k
        yield from _keys(v)


def test_a_document_the_caller_passes_is_not_redacted_and_no_name_is_read(store, monkeypatch):
    """The caller wrote it: echoing it tells nothing, and redacting it would answer whether a guess is a cell name. No name is read either."""
    reads = []
    original = DatasetFacts.names
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: reads.append(entity) or original(self, entity))
    doc = _doc(title=["cell_0042"])                                 # a wrong-typed title is echoed by the check, as its value
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": ["cell_9999"]}]}
    asked = plot_spec(store, doc, values=False)
    checked = check_panel_set(store, doc, values=False).as_dict()
    for answer in (asked, checked):
        text = json.dumps(answer)
        assert "cell_0042" in text and "cell_9999" in text and "<cell name>" not in text and "free_text_withheld" not in text
    assert reads == [] or "cells" not in reads, reads
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)          # names unreadable: still no free text withheld for the caller's own text
    assert "free_text_withheld" not in json.dumps(plot_spec(store, doc, values=False))


def test_the_default_set_and_a_named_set_are_stored_sets(store, more_names):
    doc = _doc(title=LONG)
    ref = store_module.store_set(store, doc)
    for ask in (None, ref):
        assert LONG not in json.dumps(check_panel_set(store, ask, values=False).as_dict())


def test_the_table_is_the_names_the_stored_document_holds_and_the_typed_text_not_all_the_names():
    names = {f"cell_{i:04d}" for i in range(2000)} | {LONG}
    doc = {"view": {"subset": {"where": [{"col": "_index", "op": "in", "values": ["cell_0042"]}]}}, "t": f"see {LONG} here", "q": "plain"}
    table = stored_table(doc, names)
    assert set(table) >= {"cell_0042", LONG} and "cell_0100" not in table and "plain" not in table and len(table) < 20


def test_the_text_typed_to_find_cells_is_the_search_the_criteria_and_the_conditions_on_the_index_at_any_depth():
    where = [{"any": [{"all": [{"col": "_index", "op": "in", "values": ["AAA"]}, {"col": "population", "op": "in", "values": ["keep1"]}]}]}]
    doc = {"a": {"searchText": "SEARCH"}, "b": {"searchBuilderConfig": {"logic": "AND", "criteria": [
        {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["CRIT"]},
        {"logic": "OR", "criteria": [{"condition": "=", "data": "Cell ID", "type": "string", "values": ["NESTED"]}]}]}},
        "view": {"subset": {"where": where}}, "ix": {"where": [{"col": "barcode", "op": "contains", "value": "OWN"}]}}
    found = _unprotected(typed_to_find(doc, ("_index", "barcode"), {"population"}))
    assert found == {"SEARCH", "CRIT", "NESTED", "AAA", "OWN"}
    assert "keep1" not in found and "population" not in found and "obs_population_main" not in found


def test_a_value_is_redacted_whole_before_it_is_joined_or_cut():
    """Round 9 (replaces test_a_name_cut_at_a_length_the_code_writes_loses_its_trailing_part, which tested the guessing of cut forms): the input
    side redacts a name wherever it stands in a value, in a container too, before anything cuts it; the output pass guesses no cut."""
    shown = redactor({LONG: "<cell name>"})
    out = shown(["x" * 30 + " " + LONG, {"k": [LONG, "zz"]}, 'q"' + LONG])
    assert LONG[:6] not in json.dumps(out) and out[0].endswith("<cell name>") and out[1] == {"k": ["<cell name>", "zz"]}
    assert redact_module.redact({"v": LONG[:12] + "…"}, {LONG: "<cell name>"}) == {"v": LONG[:12] + "…"}, "a cut copy is not guessed at"
