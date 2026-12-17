"""Review of lane sot-check (round 1): what the review asked, each test failing first on the lane's first head.

1. a source whose provider reads closed panels gets no ``reference_closed`` (an attribute of the source, not a literal);
3. every tier-1 finding is softened through one place, and a soft context survives a data reference inside it;
4. the allow-list reasons of ``check.py`` name what holds them;
6. a slot name is mapped to the entity it indexes by the slot table.
"""
import copy
from pathlib import Path

import pytest

from annzarro.agent import check as ck
from annzarro.agent import schema as sch
from annzarro.agent.check import check_document
from annzarro.tests.agent.test_check_tier12_schema import make_facts

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def patched(monkeypatch):
    def patch(change):
        changed = copy.deepcopy(sch._load())
        change(changed)
        monkeypatch.setattr(sch, "_load", lambda: changed)
        return changed
    return patch


def one_tile(configs, tile):
    """A set that opens ``tile`` only: the other panels are held and closed."""
    return {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": tile}], "controlState": {}, "panelConfigs": configs}}}


def closed(configs, tile):
    return [f for f in check_document(one_tile(configs, tile), make_facts()).findings if f["code"] == "reference_closed"]


GROUP_STAT = {"gene-plot-a": {"x": {"type": "group-stat", "key": "cell-grouping-b"}}, "cell-grouping-b": {}}
TABLE_STAT = {"gene-plot-a": {"x": {"type": "table-stat", "key": "cell-table-b"}}, "cell-table-b": {}}
CELL_GROUP = {"cell-plot-a": {"color": {"type": "cell-group", "key": "cell-grouping-b"}}, "cell-grouping-b": {}}


# ------------------------------------------------------------------------------------------------ 1: closed panels a provider reads

CLOSED_TABLE = "The table it points at is closed: the page builds it in the background when the set opens, and asks first or refuses when it is large."
GENE_SCORE = {"cell-plot-a": {"color": {"type": "gene-score", "key": "gene-signature-b"}}, "gene-signature-b": {}}
GENE_SCORE_TABLE = {"cell-plot-a": {"color": {"type": "gene-score", "key": "gene-table-b"}}, "gene-table-b": {}}
TABLE = {"cell-plot-a": {"color": {"type": "table", "key": "cell-table-b"}}, "cell-table-b": {}}
FILTER = {"cell-plot-a": {"tableFilter": "cell-table-b"}, "cell-table-b": {}}


def test_the_page_reads_a_closed_grouping_or_signature_through_every_provider_so_nothing_is_said():
    """The page reads a closed grouping or signature through cell-group, group-stat and gene-score (group-host.js, score sources): nothing is "not applied"."""
    for configs in (CELL_GROUP, GROUP_STAT, GENE_SCORE):
        assert closed(configs, "gene-plot-a" if configs is GROUP_STAT else "cell-plot-a") == []


def test_a_closed_table_is_one_finding_through_every_way_to_read_it():
    """A closed table keeps no rows in a set: it is built in the background, and a large one asks first or is refused (closed-table.js, table-resolver.js)."""
    for configs, tile in ((TABLE, "cell-plot-a"), (FILTER, "cell-plot-a"), (TABLE_STAT, "gene-plot-a"), (GENE_SCORE_TABLE, "cell-plot-a")):
        found = closed(configs, tile)
        assert [(f["level"], f["message"]) for f in found] == [("warning", CLOSED_TABLE)], configs


def test_an_open_table_is_no_finding():
    configs = {**TABLE}
    doc = one_tile(configs, "cell-plot-a")
    doc["view"]["layout"]["hierarchy"].append({"type": "tile", "id": "cell-table-b"})
    assert [f for f in check_document(doc, make_facts()).findings if f["code"] == "reference_closed"] == []


def test_the_sources_that_read_closed_panels_are_the_schema_s():
    sources = sch.sources()
    assert {t for t, s in sources.items() if s.get("readsClosed")} == {"cell-group", "table", "gene-score", "group-stat", "table-stat"}


def test_a_source_that_does_not_read_closed_panels_keeps_the_old_sentence(patched):
    patched(lambda s: s["sources"]["cell-group"].pop("readsClosed", None))
    found = closed(CELL_GROUP, "cell-plot-a")
    assert [(f["level"], f["message"]) for f in found] == [
        ("warning", "The panel it points at is closed; the page says the filter is not applied until it is reopened.")]


def test_the_types_that_are_tables_are_the_ones_whose_keys_hold_row_names(patched):
    def change(s):
        for key in s["panelTypes"]["cell-table"]["keys"].values():
            key.pop("holds", None)
    patched(change)
    assert closed(TABLE, "cell-plot-a") == [], "a type that keeps no rows when it closes is read as it was: change the descriptor, not check.py"


def test_the_docs_tutorials_that_keep_a_grouping_closed_raise_no_closed_reference():
    import json
    path = ROOT / "docs/_static/panelsets/tutorials/tut-gstat-diagonal.json"
    found = [f for f in check_document(json.loads(path.read_text(encoding="utf-8"))).findings if f["code"] == "reference_closed"]
    assert found == []


# ------------------------------------------------------------------------------------------------ 3: one softening, one context

def test_a_new_enumeration_key_of_a_data_reference_is_a_warning(patched):
    def change(s):
        s["dataRef"]["keys"]["stat"] = {"kind": "enum", "doc": "x", "values": ["mean"]}
    patched(change)
    found = check_document(one_tile({"cell-plot-a": {"color": {"type": "obs", "key": "ct", "stat": "zz"}}}, "cell-plot-a")).findings
    assert [(f["level"], f["code"]) for f in found] == [("warning", "value_not_allowed")], "a key read for the first time is a warning, whatever its kind"


def test_a_new_whole_number_key_of_a_data_reference_is_a_warning(patched):
    def change(s):
        s["dataRef"]["keys"]["logFloor"] = {"kind": "number", "doc": "x", "integer": True}
    patched(change)
    found = check_document(one_tile({"cell-plot-a": {"color": {"type": "obs", "key": "ct", "logFloor": 1.5}}}, "cell-plot-a")).findings
    assert [(f["level"], f["code"]) for f in found] == [("warning", "not_integer")]


def test_a_data_reference_inside_a_soft_context_leaves_it_as_it_was():
    schema = sch.panel_schema()
    walker = ck._Walker(schema, "cell-plot", "cell-plot-a", (), lambda item: None)
    outer = lambda code, parts, value, allowed: False    # noqa: E731
    walker._soft = outer
    walker.data_ref(schema["panelTypes"]["cell-plot"]["keys"]["x"], {"type": "obs", "key": "ct", "stat": "mean"}, ("x",), factor=False)
    assert walker._soft is outer, "data_ref must restore the context it found, not clear it"


# ------------------------------------------------------------------------------------------------ 4: the allow-list reasons

def test_the_allow_list_reasons_of_check_py_name_what_holds_them():
    lines = [ln for ln in (ROOT / "annzarro/tests/static/type_literals_allowlist.txt").read_text(encoding="utf-8").splitlines()
             if ln.startswith("annzarro/agent/check.py |")]
    assert lines, "the transitional table still names types"
    assert all("_READ_BEFORE" in ln for ln in lines), "say what the literal is for: the line goes with `_READ_BEFORE`, not with this lane"
    assert not any("lane C" in ln for ln in lines)


# ------------------------------------------------------------------------------------------------ 6: a slot name is an entity by the slot table

def test_the_entity_a_focused_name_is_looked_up_in_is_the_slot_table_s(patched):
    doc = {"name": "t", "view": {"v": 1, "constants": {"focusedGene": "g1"}, "layout": {"v": 1, "hierarchy": [], "controlState": {}, "panelConfigs": {}}}}
    assert [f["code"] for f in check_document(doc, make_facts()).findings if f["code"] == "focus_not_found"] == []

    def change(s):
        s["slots"]["var"]["axis"] = "cells"
    patched(change)
    assert [f["code"] for f in check_document(doc, make_facts()).findings if f["code"] == "focus_not_found"] == ["focus_not_found"], \
        "the gene of a focus is looked up among what the `var` slot indexes: change the slot table, not check.py"


def test_a_name_of_a_names_key_is_looked_up_where_its_slot_indexes(patched):
    configs = {"cell-gene-a": {"sections": [{"gene": "g1"}]}}
    before = [f["code"] for f in check_document(one_tile(configs, "cell-gene-a"), make_facts()).findings if f["code"] == "name_missing"]
    assert before == []

    def change(s):
        s["slots"]["var"]["axis"] = "cells"
    patched(change)
    after = [f["code"] for f in check_document(one_tile(configs, "cell-gene-a"), make_facts()).findings if f["code"] == "name_missing"]
    assert after == ["name_missing"]


# ------------------------------------------------------------------------------------------------ the nits of the second review

def test_only_a_code_registered_as_newly_read_is_softened(patched, monkeypatch):
    def change(s):
        s["dataRef"]["keys"]["stat"] = {"kind": "enum", "doc": "x", "values": ["mean"]}
    patched(change)
    monkeypatch.setattr(ck, "NEWLY_READ", {k: v for k, v in ck.NEWLY_READ.items() if k != "value_not_allowed"})
    found = check_document(one_tile({"cell-plot-a": {"color": {"type": "obs", "key": "ct", "stat": "zz"}}}, "cell-plot-a")).findings
    assert [(f["level"], f["code"]) for f in found] == [("error", "value_not_allowed")], "a code outside NEWLY_READ keeps its table level"


def test_a_factor_inside_a_soft_context_leaves_it_as_it_was():
    schema = sch.panel_schema()
    walker = ck._Walker(schema, "cell-count", "cell-count-a", (), lambda item: None)
    outer = lambda code, parts, value, allowed: False    # noqa: E731
    walker._soft = outer
    spec = schema["panelTypes"]["cell-count"]["keys"]["x"]
    walker._kind_factor(spec, {"source": {"type": "obs", "key": "ct"}, "locked": "x"}, ("x",), {})
    assert walker._soft is outer, "the factor loop must restore the context it found, not clear it"
