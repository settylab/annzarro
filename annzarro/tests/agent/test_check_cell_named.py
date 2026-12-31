"""Without Values, a set an agent wrote names no single cell: the answer is one error, the same for a cell that is there and one that is not."""
import json

import pytest

from annzarro.agent.check import CELL_STANDIN, DatasetFacts, check_document, refusing
from annzarro.tests.agent.test_check import STORE, _with_slots, doc, plot

ABSENT = "PATIENT_ZZ_absent"


def _panel(ptype, **config):
    return doc({f"{ptype}-a": {"id": f"{ptype}-a", **config}})


def _view(document, **more):
    return {**document, "view": {**document["view"], **more}}


def _filter(**condition):
    return {"logic": "AND", "criteria": [{"logic": "OR", "criteria": [{"condition": "=", "type": "string", **condition}]}]}


WAYS = {
    "the focus": lambda name: _view(plot(), constants={"focusedCell": name}),
    "a locked layer": lambda name: _panel("gene-plot", color={"type": "layer", "key": "L", "column": name, "locked": True}),
    "a condition": lambda name: _view(plot(), subset={"where": [{"col": "_index", "op": "in", "values": [name]}]}),
    "a condition in a group": lambda name: _view(plot(), subset={"where": [{"any": [{"col": "_index", "op": "in", "values": [name]}]}]}),
    "a part of a name": lambda name: _view(plot(), subset={"where": [{"col": "_index", "op": "contains", "value": name}]}),
    "a table's filter": lambda name: _panel("cell-table", searchBuilderConfig=_filter(data="Cell ID", origData="_index", value=[name])),
    "a table's search": lambda name: _panel("cell-table", searchText=name),
    "a cell hidden in a legend": lambda name: _panel("cell-plot", color={"type": "obs", "key": "_index", "column": "", "hiddenLevels": [name]}),
    "a list of cells": lambda name: _panel("cell-table", filteredCells=[name]),
}


def _findings(document, values=False, stored=False):
    return check_document(document, _with_slots(layers="L"), values=values, stored=stored).as_dict()["findings"]


@pytest.mark.parametrize("way", WAYS)
def test_a_set_that_names_a_cell_is_refused_and_does_not_say_whether_the_cell_is_there(way):
    cell = sorted(DatasetFacts.read(STORE).names("cells"))[0]
    present, absent = (refusing(_findings(WAYS[way](name))) for name in (cell, ABSENT))
    assert [f["code"] for f in present] == ["cell_named"], present
    assert present == absent and cell not in json.dumps(present)


@pytest.mark.parametrize("way", WAYS)
def test_with_values_and_in_a_set_the_dataset_stores_a_cell_may_be_named(way):
    for how in ({"values": True}, {"stored": True}):
        assert "cell_named" not in [f["code"] for f in _findings(WAYS[way](ABSENT), **how)]


def test_the_stand_in_of_get_view_names_no_cell():
    for way in ("the focus", "a locked layer", "a condition", "a part of a name"):
        assert refusing(_findings(WAYS[way](CELL_STANDIN))) == [], way


def _facts_with_a_copy(categories=None):
    """The dataset with one more categorical column, ``barcode``: as many groups as cells, or ``categories``."""
    facts = _with_slots(layers="L")
    facts.structure["obs"]["columns"].append({"name": "barcode", "kind": "categorical", "categories": facts.n_obs if categories is None else categories})
    return facts


@pytest.mark.parametrize("more", [1, 1000])
def test_names_that_no_cell_has_any_more_do_not_free_a_column_of_names(more):
    facts = _facts_with_a_copy(DatasetFacts.read(STORE).n_obs + more)
    found = check_document(_panel("cell-plot", color={"type": "obs", "key": "barcode", "column": ""}), facts, values=False).as_dict()["findings"]
    assert [f["code"] for f in refusing(found)] == ["cell_named"], found


@pytest.mark.parametrize("key", ["_index", "barcode"])
def test_a_set_the_dataset_stores_may_be_proposed_with_its_names_and_the_answer_says_that_no_image_is_made(key):
    document = _panel("cell-plot", color={"type": "obs", "key": key, "column": ""})
    found = check_document(document, _facts_with_a_copy(), values=False, stored=True).as_dict()["findings"]
    assert [f["level"] for f in found if f["code"] == "cell_withheld"] == ["note"] and refusing(found) == [], found
    found = check_document(document, _facts_with_a_copy(), values=True, stored=True).as_dict()["findings"]
    assert "cell_withheld" not in [f["code"] for f in found]


@pytest.mark.parametrize("key", ["_index", "barcode"])
@pytest.mark.parametrize("place", ["x", "y", "color"])
def test_a_plot_is_not_drawn_by_the_cell_names(key, place):
    document = _panel("cell-plot", **{place: {"type": "obs", "key": key, "column": ""}})
    found = check_document(document, _facts_with_a_copy(), values=False).as_dict()["findings"]
    assert [f["code"] for f in refusing(found)] == ["cell_named"], found
    for how in ({"values": True}, {"values": False, "stored": True}):
        assert "cell_named" not in [f["code"] for f in check_document(document, _facts_with_a_copy(), **how).as_dict()["findings"]]


def test_the_cell_id_on_hover_and_a_column_of_groups_stay_free():
    hover = _panel("cell-plot", hoverInfo=[{"type": "obs", "key": "_index", "column": ""}])
    groups = _panel("cell-plot", color={"type": "obs", "key": "barcode", "column": ""})
    fewer = _facts_with_a_copy(DatasetFacts.read(STORE).n_obs - 1)
    for document in (hover, groups):
        assert "cell_named" not in [f["code"] for f in check_document(document, fewer, values=False).as_dict()["findings"]]


def test_a_gene_and_a_condition_on_a_column_stay_free():
    column = sorted(DatasetFacts.read(STORE).columns("obs"))[0]
    for document in (_panel("gene-table", searchText="GENE1"), _view(plot(), constants={"focusedGene": "GENE999"}),
                     _panel("cell-table", searchBuilderConfig=_filter(data=column, origData=column, value=["1"]))):
        assert "cell_named" not in [f["code"] for f in _findings(document)]
