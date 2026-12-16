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

def test_a_statistic_of_a_closed_grouping_or_table_is_not_a_closed_reference():
    """The page reads a grouping or a table that is closed (group-stat-source.js, table-stat-source.js): nothing is "not applied"."""
    assert closed(GROUP_STAT, "gene-plot-a") == [], "the page draws a statistic of a closed grouping: say nothing"
    assert closed(TABLE_STAT, "gene-plot-a") == [], "the page draws a statistic of a closed table: say nothing"


def test_a_filter_or_group_of_a_closed_panel_is_still_a_closed_reference():
    found = closed(CELL_GROUP, "cell-plot-a")
    assert [(f["level"], f["value"]) for f in found] == [("warning", "cell-grouping-b")]


def test_the_sources_that_read_closed_panels_are_the_schema_s():
    sources = sch.sources()
    assert {t for t, s in sources.items() if s.get("readsClosed")} == {"group-stat", "table-stat"}


def test_reads_closed_of_the_schema_decides(patched):
    def change(s):
        s["sources"]["cell-group"]["readsClosed"] = True
        s["sources"]["group-stat"].pop("readsClosed", None)
    patched(change)
    assert closed(CELL_GROUP, "cell-plot-a") == [], "a source that reads closed panels takes no closed-reference finding"
    assert len(closed(GROUP_STAT, "gene-plot-a")) == 1, "a source that does not says so"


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
