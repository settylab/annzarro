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


def test_a_gene_and_a_condition_on_a_column_stay_free():
    column = sorted(DatasetFacts.read(STORE).columns("obs"))[0]
    for document in (_panel("gene-table", searchText="GENE1"), _view(plot(), constants={"focusedGene": "GENE999"}),
                     _panel("cell-table", searchBuilderConfig=_filter(data=column, origData=column, value=["1"]))):
        assert "cell_named" not in [f["code"] for f in _findings(document)]
