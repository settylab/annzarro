"""Tier 1 (the walker) and tier 2 (the dataset) of ``check`` read the generated schema; they keep no list of their own (design-0100-one-source.md,
section 4 and appendix A.1, rows C1 and C3 to C10, C15 to C22 and C25).

Part 1, the PINS: what ``check_document`` says today of one configuration at a time, down to the word, so that reading the schema changes
nothing a person or an agent reads. Part 2, the AGREEMENT tests: for each fact the walker derives, the schema is patched (a deep copy,
restored after) and the walker must follow. A test of part 2 says what to do when it fails: change the descriptor, not the walker.
Part 3, the NEW findings of 0.10.0 (Q44): each is a warning unless the page refuses the value, and is registered in ``check.NEWLY_READ``.
"""
import copy
import re
from pathlib import Path

import pytest

from annzarro.agent import check as ck
from annzarro.agent import schema as sch
from annzarro.agent.check import DatasetFacts, check_document

ROOT = Path(__file__).resolve().parents[3]
BASE = "/view/layout/panelConfigs/"


def make_facts(**changes):
    """A dataset made by hand: one big categorical, a small one, a float, an integer and a string column; one entry in each matrix slot."""
    structure = {
        "n_obs": 50, "n_vars": 6,
        "obs": {"columns": [{"name": "ct", "kind": "categorical", "categories": 300, "labels": []},
                            {"name": "small", "kind": "categorical", "categories": 3, "labels": ["a", "b", "c"]},
                            {"name": "score", "kind": "float"}, {"name": "count", "kind": "integer"}, {"name": "txt", "kind": "string"}], "total": 5},
        "var": {"columns": [{"name": "symbol", "kind": "string"}, {"name": "mt", "kind": "bool"}], "total": 2},
        "obsm": {"items": [{"name": "X_umap", "shape": [50, 2]}], "total": 1},
        "varm": {"items": [{"name": "V", "shape": [6, 3]}], "total": 1},
        "obsp": {"items": [{"name": "graph", "shape": [50, 50]}], "total": 1},
        "varp": {"items": [{"name": "vgraph", "shape": [6, 6]}], "total": 1},
        "layers": {"items": [{"name": "counts", "shape": [50, 6]}], "total": 1},
        "caps": {},
    }
    structure.update(changes)
    return DatasetFacts("p", structure, 50, 6, _names={"cells": {"c1", "c2"}, "genes": {"g1", "g2"}})


def document(configs):
    return {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k} for k in configs], "controlState": {},
                                                     "panelConfigs": configs}}}


def run(configs, facts="default", **kw):
    return check_document(document(configs), make_facts() if facts == "default" else facts, **kw).findings


def codes(configs, facts="default"):
    return [(f["level"], f["code"], f["path"].replace(BASE, "")) for f in run(configs, facts)]


def F(level, code, panel, path, message, hint="", **extra):
    """One finding in full; ``path`` is relative to the panel configurations."""
    return {"level": level, "code": code, "panel": panel, "path": BASE + path, "message": message, "hint": hint, **extra}


CT = {"type": "obs", "key": "ct"}
SCORE = {"type": "obs", "key": "score"}
CELL_SLOTS = ["none", "obs", "obsm", "obsp", "layer", "table", "cell-group", "gene-score"]
NUMERIC_HINT = "Add `binning` to the input, or use a categorical column."
NUMERIC_MSG = "A numeric column groups cells by value only when it is binned."
SLOT_HINT = "`allowed` lists the entries of this slot."
COLUMN_HINT = "The dataset's own column list is in its structure (the Structure tab of the dataset's details)."


# ================================================================================================ part 1: the pins

PINS = {
    "bad_source_type: a slot this panel does not take": (
        {"cell-plot-a": {"x": {"type": "zzz", "key": "a"}}},
        [F("error", "bad_source_type", "cell-plot-a", "cell-plot-a/x/type", "This panel does not take that data slot here.", allowed=CELL_SLOTS, value="zzz")]),
    "bad_source_type: a type that is no text": (
        {"cell-plot-a": {"x": {"type": 3, "key": "a"}}},
        [F("error", "bad_source_type", "cell-plot-a", "cell-plot-a/x/type", "A data reference names its slot in `type`.", allowed=CELL_SLOTS, value=3)]),
    "bad_source_type: a gene plot takes no obs": (
        {"gene-plot-a": {"x": {"type": "obs", "key": "ct"}}},
        [F("error", "bad_source_type", "gene-plot-a", "gene-plot-a/x/type", "This panel does not take that data slot here.",
           allowed=["none", "var", "varm", "varp", "layer", "group-stat", "table-stat"], value="obs")]),
    "missing_key": (
        {"cell-plot-a": {"x": {"type": "obs"}}},
        [F("error", "missing_key", "cell-plot-a", "cell-plot-a/x/key", "A data reference names its key in `key`.", value=None)]),
    "field_missing: an obs column": (
        {"cell-plot-a": {"x": {"type": "obs", "key": "nope"}}},
        [F("error", "field_missing", "cell-plot-a", "cell-plot-a/x/key", "This dataset has no such cell annotation column.", COLUMN_HINT, value="nope")]),
    "field_missing: a var column": (
        {"gene-plot-a": {"x": {"type": "var", "key": "nope"}}},
        [F("error", "field_missing", "gene-plot-a", "gene-plot-a/x/key", "This dataset has no such gene annotation column.", COLUMN_HINT, value="nope")]),
    "field_missing: an obsm entry": (
        {"cell-plot-a": {"color": {"type": "obsm", "key": "nope"}}},
        [F("error", "field_missing", "cell-plot-a", "cell-plot-a/color/key", "This dataset has no such `obsm` entry.", SLOT_HINT, allowed=["X_umap"], value="nope")]),
    "field_missing: a varm entry": (
        {"gene-plot-a": {"color": {"type": "varm", "key": "nope"}}},
        [F("error", "field_missing", "gene-plot-a", "gene-plot-a/color/key", "This dataset has no such `varm` entry.", SLOT_HINT, allowed=["V"], value="nope")]),
    "field_missing: an obsp entry": (
        {"cell-plot-a": {"color": {"type": "obsp", "key": "nope"}}},
        [F("error", "field_missing", "cell-plot-a", "cell-plot-a/color/key", "This dataset has no such `obsp` entry.", SLOT_HINT, allowed=["graph"], value="nope")]),
    "field_missing: a varp entry": (
        {"gene-plot-a": {"color": {"type": "varp", "key": "nope"}}},
        [F("error", "field_missing", "gene-plot-a", "gene-plot-a/color/key", "This dataset has no such `varp` entry.", SLOT_HINT, allowed=["vgraph"], value="nope")]),
    "field_missing: a layer": (
        {"cell-plot-a": {"z": {"type": "layer", "key": "nope"}}},
        [F("error", "field_missing", "cell-plot-a", "cell-plot-a/z/key", "This dataset has no such `layer` entry.", SLOT_HINT, allowed=["counts"], value="nope")]),
    "field_missing: the layer of a Cell-Gene statistic": (
        {"cell-gene-a": {"color": {"stat": "mean", "layer": "zz"}, "size": {"stat": "count", "layer": "zz"}}},
        [F("error", "field_missing", "cell-gene-a", "cell-gene-a/color/layer", "This dataset has no such `layer` entry.", SLOT_HINT, allowed=["counts"], value="zz")]),
    "the layer X and the index of a table always exist": (
        {"cell-plot-a": {"x": {"type": "layer", "key": "X", "column": "g1"}, "y": {"type": "obs", "key": "_index"}}}, []),
    "dimension_missing: a number and digits as text; a name is a note": (
        {"cell-plot-a": {"x": {"type": "obsm", "key": "X_umap", "column": 5}, "y": {"type": "obsm", "key": "X_umap", "column": "7"},
                         "color": {"type": "obsm", "key": "X_umap", "column": "name"}}},
        [F("error", "dimension_missing", "cell-plot-a", "cell-plot-a/x/column", "The entry has 2 dimensions, counted from 0.", value=5),
         F("error", "dimension_missing", "cell-plot-a", "cell-plot-a/y/column", "The entry has 2 dimensions, counted from 0.", value="7"),
         F("note", "column_name_not_checked", "cell-plot-a", "cell-plot-a/color/column",
           "A column of this entry given by name is not looked up (only a position is checked).", "Look at the render to see whether the page found it.", value="name"),
         F("note", "equal_aspect_unset", "cell-plot-a", "cell-plot-a",
           "The axes are one embedding and `equalAspect` is not written, so the plot opens with Equal aspect off.",
           "Write `equalAspect: true` for a plot that keeps the embedding's proportions; the chooser's plots do.")]),
    "dimension_missing: a varm entry of a gene plot": (
        {"gene-plot-a": {"x": {"type": "varm", "key": "V", "column": 3}}},
        [F("error", "dimension_missing", "gene-plot-a", "gene-plot-a/x/column", "The entry has 3 dimensions, counted from 0.", value=3)]),
    "name_missing: a locked gene of a layer and a locked cell of a graph, in a plot of cells": (
        {"cell-plot-a": {"x": {"type": "layer", "key": "counts", "column": "zz", "locked": True},
                         "y": {"type": "obsp", "key": "graph", "column": "zz", "locked": True},
                         "z": {"type": "layer", "key": "X", "column": "zz", "locked": False}}},
        [F("error", "name_missing", "cell-plot-a", "cell-plot-a/x/column", "A locked reference names a gene this dataset does not have.", value="zz"),
         F("error", "name_missing", "cell-plot-a", "cell-plot-a/y/column", "A locked reference names a cell this dataset does not have.", value="zz")]),
    "name_missing: a layer and a varp of a plot of genes read the other axis": (
        {"gene-plot-a": {"x": {"type": "layer", "key": "counts", "column": "zz", "locked": True},
                         "y": {"type": "varp", "key": "vgraph", "column": "zz", "locked": True}}},
        [F("error", "name_missing", "gene-plot-a", "gene-plot-a/x/column", "A locked reference names a cell this dataset does not have.", value="zz"),
         F("error", "name_missing", "gene-plot-a", "gene-plot-a/y/column", "A locked reference names a gene this dataset does not have.", value="zz")]),
    "name_missing: a gene of a section": (
        {"cell-gene-a": {"sections": [{"gene": "g1"}, {"gene": "nope"}, {"gene": ""}]}},
        [F("error", "name_missing", "cell-gene-a", "cell-gene-a/sections/1/gene", "A section names a gene this dataset does not have.", value="nope")]),
    "many_levels: a Cell Count input; a Cell-Gene cell axis is not counted": (
        {"cell-count-a": {"x": {"source": CT}}, "cell-gene-a": {"cellAxis": CT}},
        [F("warning", "many_levels", "cell-count-a", "cell-count-a/x/source/key", "The column has more than 200 levels; this plot type draws at most that many.",
           "It has 300 levels; bin it or pick another column.", value="ct")]),
    "numeric_without_binning: x, y and split of a bar": (
        {"cell-count-a": {"x": {"source": SCORE}, "y": {"source": {"type": "obs", "key": "count"}}, "split": {"source": SCORE}}},
        [F("warning", "numeric_without_binning", "cell-count-a", f"cell-count-a/{k}/source/key", NUMERIC_MSG, NUMERIC_HINT, value=v)
         for k, v in (("x", "score"), ("y", "count"), ("split", "score"))]),
    "numeric_without_binning: a histogram reads x as numbers, the split is levels": (
        {"cell-count-a": {"mode": "histogram", "x": {"source": SCORE}, "split": {"source": SCORE}}},
        [F("warning", "numeric_without_binning", "cell-count-a", "cell-count-a/split/source/key", NUMERIC_MSG, NUMERIC_HINT, value="score")]),
    "numeric_without_binning: none in hist2d and density2d for x and y": (
        {"cell-count-a": {"mode": "hist2d", "x": {"source": SCORE}, "y": {"source": SCORE}}}, []),
    "numeric_without_binning: none with a binning, none for a text column": (
        {"cell-count-a": {"x": {"source": SCORE, "binning": {"method": "equal_width"}}, "y": {"source": {"type": "obs", "key": "txt"}}}}, []),
    "equal_aspect_unset: not when equalAspect is written, true or false": (
        {"cell-plot-a": {"x": {"type": "obsm", "key": "X_umap", "column": 0}, "y": {"type": "obsm", "key": "X_umap", "column": 1}, "equalAspect": False},
         "cell-plot-b": {"x": {"type": "obsm", "key": "X_umap", "column": 0}, "y": {"type": "obsm", "key": "X_umap", "column": 1}, "equalAspect": True}}, []),
    "equal_aspect_unset: not for a gene plot": (
        {"gene-plot-a": {"x": {"type": "varm", "key": "V", "column": 0}, "y": {"type": "varm", "key": "V", "column": 1}}}, []),
    "reference_missing and reference_wrong_type through a table filter, a cell group, a table": (
        {"cell-plot-a": {"tableFilter": "cell-table-b", "color": {"type": "cell-group", "key": "cell-grouping-zz"}, "x": {"type": "table", "key": "cell-plot-q"}},
         "cell-plot-q": {}, "cell-table-b": {}},
        [F("error", "reference_missing", "cell-plot-a", "cell-plot-a/color/key", "This Cell Plot points at a panel the set does not hold.", value="cell-grouping-zz"),
         F("error", "reference_wrong_type", "cell-plot-a", "cell-plot-a/x/key", "This reference needs a panel of another type.",
           "`allowed` lists the panel types it may name.", allowed=["cell-table"], value="cell-plot-q")]),
    "reference_wrong_type: a gene score names a gene signature or a gene table": (
        {"cell-plot-a": {"color": {"type": "gene-score", "key": "gene-set-b"}}, "gene-set-b": {}},
        [F("error", "reference_wrong_type", "cell-plot-a", "cell-plot-a/color/key", "This reference needs a panel of another type.",
           "`allowed` lists the panel types it may name.", allowed=["gene-signature", "gene-table"], value="gene-set-b")]),
    "reference_closed: the table is held and has no tile": (
        {"cell-plot-a": {"color": {"type": "table", "key": "cell-table-b"}}}, None),   # filled below (a hierarchy of its own)
    "the empty values of a panel reference: none and the empty text": (
        {"cell-plot-a": {"tableFilter": "none"}, "cell-plot-b": {"tableFilter": ""}, "cell-plot-c": {"tableFilter": "zzz"}},
        [F("error", "reference_missing", "cell-plot-c", "cell-plot-c/tableFilter", "This Cell Plot points at a panel the set does not hold.", value="zzz")]),
    "key_required": (
        {"cell-count-a": {"value": {"kind": "top_level"}}},
        [F("error", "key_required", "cell-count-a", "cell-count-a/value/factor", "When kind is \"top_level\", the key `factor` is needed.")]),
    "bad_format": (
        {"cell-count-a": {"height": "nonsense"}},
        [F("error", "bad_format", "cell-count-a", "cell-count-a/height", "The text is not in the format this key reads (see the key's description in the schema).",
           "The format is the expression ^(count|share:(all|x|split|row|column|total)|stat:(mean|fraction_of_cells|mean_expressing|sum|sd|fraction_of_total|zscore))$",
           value="nonsense")]),
    "too_long": (
        {"cell-plot-a": {"scaleBarUnit": "x" * 30}},
        [F("warning", "too_long", "cell-plot-a", "cell-plot-a/scaleBarUnit", "Longer than 20 characters.")]),
    "wrong_type: a text for a number and for a boolean (a number does not take digits as text)": (
        {"cell-plot-a": {"colorMin": "1.5", "equalAspect": "yes"}},
        [F("error", "wrong_type", "cell-plot-a", "cell-plot-a/colorMin", "This key holds number.", "Found a value of type string.", value="1.5"),
         F("error", "wrong_type", "cell-plot-a", "cell-plot-a/equalAspect", "This key holds true or false.", "Found a value of type string.", value="yes")]),
    "bad_color, a margin that is no number and an unlinked key that is no boolean": (
        {"cell-plot-a": {"textColor": "red", "margins": {"t": "x", "l": 1}, "marginsUnlinked": "no"}},
        [F("warning", "bad_color", "cell-plot-a", "cell-plot-a/textColor", "A color is written #rgb, #rrggbb or #rrggbbaa; anything else is ignored.", value="red"),
         F("error", "wrong_type", "cell-plot-a", "cell-plot-a/margins/t", "A margin is a number of pixels.", value="x"),
         F("error", "wrong_type", "cell-plot-a", "cell-plot-a/marginsUnlinked", "This key holds true or false.", "Found a value of type string.", value="no")]),
    "value_not_allowed and out_of_range and not_integer": (
        {"cell-count-a": {"mode": "zz", "version": 0}, "cell-gene-a": {"version": 1.5}},
        [F("error", "value_not_allowed", "cell-count-a", "cell-count-a/mode", "The value is not one of the allowed ones.",
           allowed=["bar", "histogram", "hist2d", "density", "density2d", "pie", "heatmap", "venn", "upset"], value="zz"),
         F("error", "out_of_range", "cell-count-a", "cell-count-a/version", "The number is outside the allowed range.",
           "`allowed` is [least, greatest]; null is no bound.", allowed=[1, None], value=0),
         F("error", "not_integer", "cell-gene-a", "cell-gene-a/version", "A whole number is needed.", value=1.5)]),
    "a null passes for a key the schema says is nullable, or whose default is null": (
        {"cell-plot-a": {"colorMin": None, "z": None, "tableFilter": None, "subsettedCells": None, "viewport2D": None}, "cell-gene-a": {"center": None}}, []),
}


def _closed_reference():
    configs = {"cell-plot-a": {"color": {"type": "table", "key": "cell-table-b"}}, "cell-table-b": {}}
    doc = document(configs)
    doc["view"]["layout"]["hierarchy"] = [{"type": "tile", "id": "cell-plot-a"}]
    return doc, [F("warning", "reference_closed", "cell-plot-a", "cell-plot-a/color/key",
                   "The table it points at is closed: the page builds it in the background when the set opens, and asks first or refuses when it is large.",
                   "Give the table a tile to have it read when the set opens.", value="cell-table-b")]


@pytest.mark.parametrize("name", [n for n in PINS if PINS[n][1] is not None])
def test_pin(name):
    configs, expected = PINS[name]
    assert run(configs) == expected


def test_pin_reference_closed():
    doc, expected = _closed_reference()
    assert check_document(doc, make_facts()).findings == expected


def test_pin_a_locked_cell_with_values_off_is_refused_and_a_gene_is_still_looked_up():
    configs = {"cell-plot-a": {"x": {"type": "obsp", "key": "graph", "column": "zz", "locked": True},
                               "y": {"type": "layer", "key": "counts", "column": "zz", "locked": True}}}
    assert run(configs, values=False) == [
        F("error", "cell_named", "cell-plot-a", "cell-plot-a/x/column",
          "This names a single cell, or reads the cell names. That needs Values, whether the cell is there or not.",
          "Leave it out: the user's own focused and locked cells stay. Choose cells by a column, or ask the user to turn Values on."),
        F("error", "name_missing", "cell-plot-a", "cell-plot-a/y/column", "A locked reference names a gene this dataset does not have.", value="zz")]


def test_pin_the_focused_gene_and_cell_of_the_view():
    doc = document({"cell-plot-a": {}})
    doc["view"]["constants"] = {"focusedGene": "nope", "focusedCell": "nope"}
    got = [(f["level"], f["code"], f["path"], f["message"]) for f in check_document(doc, make_facts()).findings if f["code"] == "focus_not_found"]
    assert got == [("warning", "focus_not_found", "/view/constants/focusedGene", "The gene named in `constants.focusedGene` is not in this dataset."),
                   ("warning", "focus_not_found", "/view/constants/focusedCell", "The cell named in `constants.focusedCell` is not in this dataset.")]
    got = [(f["level"], f["code"], f["path"]) for f in check_document(doc, make_facts(), values=False).findings if f["code"].startswith("focus_") or f["code"] == "cell_named"]
    assert got == [("warning", "focus_not_found", "/view/constants/focusedGene"), ("error", "cell_named", "/view/constants/focusedCell")]


def test_pin_a_panel_without_facts_is_read_by_tier_1_alone():
    assert [f["code"] for f in check_document(document({"cell-plot-a": {"x": {"type": "obs", "key": "nope"}}})).findings] == []


# ================================================================================================ part 2: agreement with the schema

@pytest.fixture
def patched(monkeypatch):
    """``patch(fn)`` hands ``fn`` a deep copy of the schema to change; ``check`` reads the changed copy until the test ends."""
    def patch(change):
        changed = copy.deepcopy(sch._load())
        change(changed)
        monkeypatch.setattr(sch, "_load", lambda: changed)
        return changed
    return patch


def entry_key(schema, ptype, key):
    return schema["panelTypes"][ptype]["keys"][key]


def test_C1_a_reference_through_every_source_type_is_checked_against_the_panel_types_the_schema_names():
    """``sources()[type]['panelTypes']`` names the panels a source's `key` may name. Every source type is checked, the two the old table left
    out too (``table-stat`` names a Cell Table, ``group-stat`` a Cell Grouping): fix the descriptor (the provider's `registerSource` call),
    not ``check.py``."""
    for source, entry in sch.sources().items():
        consumer = "cell-plot" if "cell-plot" in entry["consumers"] else "gene-plot"
        slot = {"x": {"type": source, "key": "plot-missing"}}
        got = check_document(document({f"{consumer}-a": slot}), None).findings
        assert [(f["code"], f["panel"]) for f in got if f["code"].startswith("reference_")] == [("reference_missing", f"{consumer}-a")], source
        wrong = "gene-plot-w" if consumer == "cell-plot" else "cell-plot-w"
        slot = {"x": {"type": source, "key": wrong}}
        got = check_document(document({f"{consumer}-a": slot, wrong: {}}), None).findings
        mine = [f for f in got if f["code"].startswith("reference_")]
        assert [(f["code"], f["allowed"]) for f in mine] == [("reference_wrong_type", entry["panelTypes"])], source


def test_C1_a_source_type_changed_in_the_schema_changes_what_check_accepts(patched):
    patched(lambda s: s["sources"]["table"].update(panelTypes=["cell-grouping"]))
    got = check_document(document({"cell-plot-a": {"x": {"type": "table", "key": "cell-table-b"}}, "cell-table-b": {}}), None).findings
    assert [(f["code"], f["allowed"]) for f in got] == [("reference_wrong_type", ["cell-grouping"])]


def test_C3_the_entity_of_the_type_says_whether_a_layer_column_names_a_gene_or_a_cell(patched):
    configs = {"cell-grouping-a": {"partitionings": [{"source": {"type": "layer", "key": "counts", "column": "zz", "locked": True}}]}}
    assert [f["message"] for f in run(configs)] == ["A locked reference names a gene this dataset does not have."]
    patched(lambda s: s["panelTypes"]["cell-grouping"].update(entity="genes"))
    assert [f["message"] for f in run(configs)] == ["A locked reference names a cell this dataset does not have."]


def test_C4_the_modes_that_read_numbers_are_the_numeric_fact_of_the_mode_key(patched):
    configs = {"cell-count-a": {"mode": "bar", "x": {"source": SCORE}}}
    assert [f["code"] for f in run(configs)] == ["numeric_without_binning"]
    patched(lambda s: entry_key(s, "cell-count", "mode")["numeric"].update(bar=["x"]))
    assert run(configs) == []


def test_C4_a_numeric_input_a_mode_does_not_read_is_not_excused():
    """The page reads `x` of a histogram and nothing of `y`: a numeric `y` there is a numeric input without a binning (the old rule excused it)."""
    got = run({"cell-count-a": {"mode": "histogram", "y": {"source": SCORE}}})
    assert [(f["code"], f["path"].replace(BASE, "")) for f in got] == [("numeric_without_binning", "cell-count-a/y/source/key")]


def test_C4_the_level_limit_is_for_the_factors_of_a_plot_and_follows_the_plot_attribute(patched):
    configs = {"cell-count-a": {"x": {"source": CT}}}
    assert [f["code"] for f in run(configs)] == ["many_levels"]
    patched(lambda s: s["panelTypes"]["cell-count"].update(plot=False))
    assert run(configs) == []


def test_C5_the_numeric_column_kinds_are_the_ones_the_store_reader_writes():
    """``"numeric"`` and ``"number"`` were in the old list and nothing writes them: the reader writes `integer` and `float` for a number."""
    for kind in ("numeric", "number"):
        facts = make_facts(obs={"columns": [{"name": "n", "kind": kind}], "total": 1})
        assert run({"cell-count-a": {"x": {"source": {"type": "obs", "key": "n"}}}}, facts) == [], kind
    from annzarro.core import store_details
    import numpy as np
    written = {store_details._kind_of_dtype(np.dtype(c)) for c in ("i1", "u2", "i8", "f4", "f8", "?", "U5", "O", "M8[ns]", "m8[ns]", "V4")}
    assert set(store_details.NUMERIC_KINDS) == {"integer", "float"}
    assert written >= set(store_details.NUMERIC_KINDS) and not written & {"numeric", "number"}
    for kind in store_details.NUMERIC_KINDS:
        facts = make_facts(obs={"columns": [{"name": "n", "kind": kind}], "total": 1})
        assert [f["code"] for f in run({"cell-count-a": {"x": {"source": {"type": "obs", "key": "n"}}}}, facts)] == ["numeric_without_binning"]


def test_C6_a_key_that_names_a_layer_is_looked_up_wherever_the_schema_says_so(patched):
    """The `names` attribute of a key spec, on any type and at any depth, not Cell-Gene's `color` and `size` by name."""
    configs = {"cell-plot-a": {"look": 1, "subsettedCells": []}, "gene-set-a": {"title": "nope"}}
    assert [f["code"] for f in run(configs) if f["code"] == "field_missing"] == []

    def change(s):
        s["panelTypes"]["gene-set"]["keys"]["title"]["names"] = "layer"
    patched(change)
    got = [(f["code"], f["panel"], f["path"].replace(BASE, ""), f["value"]) for f in run(configs) if f["code"] == "field_missing"]
    assert got == [("field_missing", "gene-set-a", "gene-set-a/title", "nope")]


def test_C6_the_height_of_a_cell_gene_plot_names_a_layer_too():
    got = run({"cell-gene-a": {"height": {"stat": "mean", "layer": "zz"}}})
    assert [(f["code"], f["path"].replace(BASE, "")) for f in got] == [("field_missing", "cell-gene-a/height/layer")]


def test_C6_a_gene_or_a_cell_named_by_a_key_of_another_type_is_looked_up_and_is_a_warning(patched):
    configs = {"gene-set-a": {"title": "nope"}}
    patched(lambda s: s["panelTypes"]["gene-set"]["keys"]["title"].update(names="var"))
    got = [(f["level"], f["code"], f["path"].replace(BASE, ""), f["value"]) for f in run(configs)]
    assert got == [("warning", "name_missing", "gene-set-a/title", "nope")]
    patched(lambda s: s["panelTypes"]["gene-set"]["keys"]["title"].update(names="obs"))
    assert [(f["level"], f["code"]) for f in run(configs)] == [("warning", "name_missing")]
    assert [(f["level"], f["code"]) for f in run(configs, values=False)] == [("error", "cell_named")]


def test_C21_a_gene_and_a_cell_named_in_the_constants_come_from_the_names_attribute(patched):
    doc = document({"cell-plot-a": {}})
    doc["view"]["constants"] = {"focusedGene": "nope", "focusedCell": "nope"}

    def change(s):
        keys = s["document"]["view"]["keys"]["constants"]["keys"]
        keys["focusedGene"]["names"], keys["focusedCell"]["names"] = "obs", "var"
    patched(change)
    got = [(f["path"], f["message"]) for f in check_document(doc, make_facts()).findings if f["code"] == "focus_not_found"]
    assert got == [("/view/constants/focusedGene", "The cell named in `constants.focusedGene` is not in this dataset."),
                   ("/view/constants/focusedCell", "The gene named in `constants.focusedCell` is not in this dataset.")]


def test_C8_every_key_of_a_data_reference_is_read_from_the_schema(patched):
    configs = {"cell-plot-a": {"color": {"type": "obs", "key": "ct", "logFloor": "x", "stat": 1}}}
    assert {f["path"].replace(BASE, "") for f in run(configs)} == {"cell-plot-a/color/logFloor", "cell-plot-a/color/stat"}
    patched(lambda s: s["dataRef"]["keys"]["logFloor"].update(kind="enum", values=["a"]))
    got = [(f["code"], f["path"].replace(BASE, "")) for f in run(configs)]
    assert ("value_not_allowed", "cell-plot-a/color/logFloor") in got


def test_C9_the_empty_value_of_a_panel_reference_is_the_none_value_of_its_spec(patched):
    configs = {"cell-plot-a": {"tableFilter": "void"}}
    assert [f["code"] for f in run(configs)] == ["reference_missing"]
    patched(lambda s: entry_key(s, "cell-plot", "tableFilter").update(noneValue="void"))
    assert run(configs) == []
    assert [f["code"] for f in run({"cell-plot-a": {"tableFilter": "none"}})] == ["reference_missing"]


def test_C10_the_colour_pattern_is_the_pattern_of_the_page():
    """The schema carries no pattern for `format: color` (it names the format only), so the pattern is held to the page's own: the regex of
    ``options-schema.js``. When it changes there, change ``check._COLOR``."""
    text = (ROOT / "static" / "js" / "panels" / "plot-utilities" / "options-schema.js").read_text()
    found = re.search(r"^const COLOR = /(.+)/([a-z]*);$", text, re.M)
    assert found, "the page's colour pattern is not `const COLOR = /.../flags;` any more"
    assert found.group(1) == ck._COLOR.pattern and found.group(2) == "i" and ck._COLOR.flags & re.I


def test_C15_the_sides_of_a_margin_are_the_keys_of_the_option(patched):
    margins = next(o for o in sch.panel_schema("cell-plot")["panelTypes"]["cell-plot"]["look"]["options"] if o["key"] == "margins")
    assert margins["keys"] == ["t", "r", "b", "l", "pad"] and margins["unlinkedKey"] == "marginsUnlinked"
    for side in margins["keys"]:
        got = run({"cell-plot-a": {"margins": {side: "x"}}}, None)
        assert [f["code"] for f in got] == ["wrong_type"], side

    def change(s):
        next(o for o in s["panelTypes"]["cell-plot"]["look"]["options"] if o["key"] == "margins")["keys"] = ["t", "gap"]
    patched(change)
    assert [f["code"] for f in run({"cell-plot-a": {"margins": {"gap": "x", "l": "x"}}}, None)] == ["wrong_type"]


def test_C16_an_unlinked_key_is_a_boolean_whatever_option_names_it(patched):
    def change(s):
        next(o for o in s["panelTypes"]["cell-plot"]["look"]["options"] if o["key"] == "margins")["unlinkedKey"] = "marginsFree"
    patched(change)
    assert [f["path"].replace(BASE, "") for f in run({"cell-plot-a": {"marginsFree": 3, "marginsUnlinked": 3}}, None)
            if f["code"] == "wrong_type"] == ["cell-plot-a/marginsFree"]


def test_C17_a_null_is_taken_where_the_spec_says_nullable_and_a_default_of_null_is_a_nullable_key(patched):
    spec = {"cell-count-a": {"mode": None}}
    assert [(f["level"], f["code"]) for f in run(spec, None)] == [("warning", "wrong_type")]
    assert run({"cell-plot-a": {"colorMin": None}}, None) == []                # `colorMin` says nullable
    assert [(f["level"], f["code"], f["path"].replace(BASE, "")) for f in run({"cell-plot-a": {"x": None}}, None)] == \
        [("warning", "wrong_type", "cell-plot-a/x")]                           # `x` says `nullable: false`
    patched(lambda s: entry_key(s, "cell-count", "mode").update(nullable=True))
    assert run(spec, None) == []


def test_C18_the_index_and_the_implicit_keys_come_from_the_slot_table(patched):
    configs = {"cell-plot-a": {"x": {"type": "obs", "key": "_index"}, "y": {"type": "layer", "key": "X"}, "z": {"type": "obsm", "key": "_index"}}}
    assert [f["path"].replace(BASE, "") for f in run(configs)] == ["cell-plot-a/z/key"]

    def change(s):
        s["slots"]["obs"]["indexKey"] = False
        s["slots"]["layer"]["implicit"] = []
    patched(change)
    assert sorted(f["path"].replace(BASE, "") for f in run(configs)) == ["cell-plot-a/x/key", "cell-plot-a/y/key", "cell-plot-a/z/key"]


def test_C19_what_a_column_means_is_the_column_of_the_slot_table(patched):
    configs = {"cell-plot-a": {"x": {"type": "obsm", "key": "X_umap", "column": 5}}}
    assert [f["code"] for f in run(configs)] == ["dimension_missing"]
    patched(lambda s: s["slots"]["obsm"].update(column="name"))        # a name now: nothing counts dimensions, a name is looked up when locked
    assert [f["code"] for f in run(configs)] == []


def test_C20_the_value_the_page_fills_at_open_is_the_filledAtOpen_attribute_of_a_key(patched):
    configs = {"cell-plot-a": {"x": {"type": "obsm", "key": "X_umap", "column": 0}, "y": {"type": "obsm", "key": "X_umap", "column": 1}}}
    assert [f["code"] for f in run(configs)] == ["equal_aspect_unset"]
    patched(lambda s: entry_key(s, "cell-plot", "equalAspect").pop("filledAtOpen"))
    assert run(configs) == []


def test_C22_the_types_that_have_a_large_plot_mode_are_the_largeMode_types(patched):
    facts = make_facts()
    facts.n_obs = 2_000_000
    doc = document({"cell-plot-a": {}, "gene-plot-a": {}})
    doc["view"]["subset"] = None
    assert "large_plot_mode" in {f["code"] for f in check_document(doc, facts).findings}
    patched(lambda s: s["panelTypes"]["cell-plot"].pop("largeMode"))
    assert "large_plot_mode" not in {f["code"] for f in check_document(doc, facts).findings}
    patched(lambda s: s["panelTypes"]["gene-plot"].update(largeMode=True))
    assert "large_plot_mode" in {f["code"] for f in check_document(doc, facts).findings}


def test_C25_the_walker_handles_every_kind_of_the_schema_and_refuses_one_it_does_not(patched):
    spec = {"kind": "color", "doc": "a new kind"}
    patched(lambda s: s["panelTypes"]["cell-plot"]["keys"].update(brand=spec))
    with pytest.raises(sch.SchemaError, match="color"):
        check_document(document({"cell-plot-a": {"brand": 1}}), None)
    assert set(sch.panel_schema()["vocabulary"]) == set(ck._Walker.KINDS)
    assert all(callable(getattr(ck._Walker, "_kind_" + k, None)) for k in ck._Walker.KINDS)


def test_C7_a_factor_is_walked_by_its_keys_binning_included(patched):
    bad = {"cell-count-a": {"x": {"source": {"type": "obs", "key": "small"}, "binning": {"method": "nope", "bins": 1.5, "thresholds": "x"},
                                  "rest": "zz", "fixed": "no", "colors": {"start": 99}, "unticked": "a"}}}
    got = {(f["code"], f["path"].replace(BASE + "cell-count-a/x/", "")) for f in run(bad, None)}
    assert got == {("value_not_allowed", "binning/method"), ("not_integer", "binning/bins"), ("wrong_type", "binning/thresholds"),
                   ("value_not_allowed", "rest"), ("wrong_type", "fixed"), ("out_of_range", "colors/start"), ("wrong_type", "unticked")}
    patched(lambda s: entry_key(s, "cell-count", "x")["keys"]["binning"]["keys"]["method"].update(values=["nope"]))
    assert ("value_not_allowed", "binning/method") not in {(f["code"], f["path"].replace(BASE + "cell-count-a/x/", "")) for f in run(bad, None)}


# ================================================================================================ part 3: the new findings

def test_every_code_raised_at_another_level_than_its_table_is_registered_as_newly_read():
    assert {"wrong_type", "out_of_range", "field_missing", "name_missing", "reference_missing", "reference_wrong_type",
            "value_not_allowed", "not_integer", "key_required", "bad_format"} >= set(ck.NEWLY_READ)
    assert ck.NEWLY_READ, "this lane reads keys the walker did not read: its warnings are registered"
    for code, example in ck.NEWLY_READ.items():
        assert ck.level_of(code) == "error" and example


NEW = {
    "a null for a key that is not nullable": ({"cell-count-a": {"mode": None}}, "warning", "wrong_type", "cell-count-a/mode"),
    "the pad of a margin": ({"cell-plot-a": {"margins": {"pad": "x"}}}, "warning", "wrong_type", "cell-plot-a/margins/pad"),
    "a key of a data reference that was not read": ({"cell-plot-a": {"color": {"type": "obs", "key": "ct", "logFloor": -1}}}, "warning", "out_of_range",
                                                    "cell-plot-a/color/logFloor"),
    "the layer of the height of a Cell-Gene plot": ({"cell-gene-a": {"height": {"stat": "mean", "layer": "zz"}}}, "warning", "field_missing",
                                                     "cell-gene-a/height/layer"),
    "a deleted panel named through a table statistic": ({"gene-plot-a": {"x": {"type": "table-stat", "key": "cell-table-gone"}}}, "warning",
                                                         "reference_missing", "gene-plot-a/x/key"),
    "a wrong panel named through a group statistic": ({"gene-plot-a": {"x": {"type": "group-stat", "key": "cell-plot-b"}}, "cell-plot-b": {}}, "warning",
                                                       "reference_wrong_type", "gene-plot-a/x/key"),
    "the bins of an input beyond the page's grid": (
        {"cell-count-a": {"x": {"source": {"type": "obs", "key": "small"}, "binning": {"method": "equal_width", "bins": 2001}}}}, "warning", "out_of_range",
        "cell-count-a/x/binning/bins"),
}


@pytest.mark.parametrize("name", list(NEW))
def test_a_finding_new_in_0_10_0_is_a_warning_and_registered(name):
    configs, level, code, path = NEW[name]
    got = [(f["level"], f["code"], f["path"].replace(BASE, "")) for f in run(configs) if (f["level"], f["code"]) != ("note", "equal_aspect_unset")]
    assert got == [(level, code, path)]
    assert code in ck.NEWLY_READ


def test_a_value_the_page_refuses_stays_an_error():
    """The binning of a Cell Count input: the page's normaliser reports a method it does not know (``normalizeBinning``: `bad_method`)."""
    got = run({"cell-count-a": {"x": {"source": {"type": "obs", "key": "small"}, "binning": {"method": "nope"}}}})
    assert [(f["level"], f["code"]) for f in got] == [("error", "value_not_allowed")]


def test_a_group_statistic_reference_names_its_group_as_a_list_of_level_names():
    """The page stores `groupWas` as one name for each level (utils/group-reference.js); a descriptor that said `string` made 34 sets of the docs warn."""
    found = run({"gene-plot-a": {"x": {"type": "group-stat", "key": "cell-grouping-a", "stat": "mean", "groupWas": ["T cell"]}},
                 "cell-grouping-a": {}})
    assert [f for f in found if f["path"].endswith("groupWas")] == []


def test_the_bins_of_an_input_up_to_the_page_grid_are_not_a_finding():
    """The schema bound for the bins of a count input is the page's grid (2000), so 1001 to 2000 raise nothing."""
    for bins in (1001, 1500, 2000):
        configs = {"cell-count-a": {"x": {"source": {"type": "obs", "key": "small"}, "binning": {"method": "equal_width", "bins": bins}}}}
        assert [f["code"] for f in run(configs) if f["code"] == "out_of_range"] == [], bins


def test_a_condition_of_the_subset_may_read_texts_as_numbers():
    group = sch.panel_schema()["document"]["view"]["keys"]["subset"]["keys"]["where"]["items"]
    for logic in ("any", "all"):
        assert group["keys"][logic]["items"]["keys"]["as"]["values"] == ["number"]
