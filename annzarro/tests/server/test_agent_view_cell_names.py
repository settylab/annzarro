"""Without Values, ``get_view`` tells no cell's name, and the view it tells is accepted when it is sent back."""
import json

import pytest

from annzarro.agent.check import CELL_STANDIN, refusing
from annzarro.agent.check import check_document
from annzarro.server.agent import view_form

CELL, OTHER = "CELL_A007", "CELL_B9"
VIEW = {"v": 1, "constants": {"focusedCell": CELL, "focusedGene": "GENE1"},
        "subset": {"where": [{"col": "_index", "op": "in", "values": [CELL, OTHER]}, {"col": "grp", "op": "in", "values": ["a"]}]},
        "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "gene-plot-a"}, {"type": "tile", "id": "cell-table-a"}],
                   "panelConfigs": {"gene-plot-a": {"id": "gene-plot-a", "title": f"Counts in {CELL}",
                                                    "color": {"type": "layer", "key": "L", "column": CELL, "locked": True}},
                                    "cell-table-a": {"id": "cell-table-a", "searchText": OTHER}}}}
PANELS = {"gene-plot-a": {"state": "error", "message": f"{CELL} is not among the cells shown", "notices": [{"kind": "k", "text": f"No row for {OTHER}."}]}}


def test_no_cell_is_named_and_everything_else_stays():
    view, panels = view_form.normal(VIEW, PANELS)
    out, records = view_form.without_cells(view, panels)
    assert CELL in json.dumps([view, panels]) and CELL not in json.dumps([out, records]) and OTHER not in json.dumps([out, records])
    assert out["constants"] == {"focusedCell": CELL_STANDIN, "focusedGene": "GENE1"}
    assert out["subset"]["where"] == [{"col": "_index", "op": "in", "values": [CELL_STANDIN]}, view["subset"]["where"][1]]
    plot = out["layout"]["panelConfigs"]["gene-plot-a"]
    assert plot["title"] == f"Counts in {CELL_STANDIN}" and plot["color"] == {**view["layout"]["panelConfigs"]["gene-plot-a"]["color"], "column": CELL_STANDIN}
    assert out["layout"]["hierarchy"] == view["layout"]["hierarchy"]
    assert records["gene-plot-a"]["message"] == f"{CELL_STANDIN} is not among the cells shown"


def test_the_view_it_tells_is_not_refused_when_it_comes_back():
    from annzarro.tests.agent.test_check import _with_slots
    out, _ = view_form.without_cells(*view_form.normal({**VIEW, "subset": {"where": VIEW["subset"]["where"][:1]}}, PANELS))
    findings = check_document({"name": "back", "view": out}, _with_slots(layers="L"), values=False).as_dict()["findings"]
    assert refusing(findings) == [], refusing(findings)


@pytest.mark.parametrize("name", ["1", "a"])
def test_a_short_name_changes_no_other_text(name):
    view, _ = view_form.normal({**VIEW, "constants": {"focusedCell": name}, "subset": None}, None)
    view["layout"]["panelConfigs"]["cell-table-a"]["title"] = "Layer L1 and gate 10"
    view["layout"]["panelConfigs"]["gene-plot-a"]["color"].pop("locked")
    out, _ = view_form.without_cells(view, None)
    assert out["layout"]["panelConfigs"]["cell-table-a"]["title"] == "Layer L1 and gate 10" and out["layout"]["hierarchy"] == view["layout"]["hierarchy"]
