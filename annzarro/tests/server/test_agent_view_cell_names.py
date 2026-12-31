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


@pytest.mark.parametrize("focus", [{"focusedCell": CELL}, {"focusedCell": None}, {}])
def test_whether_a_cell_is_focused_is_not_told(focus):
    view, _ = view_form.normal({**VIEW, "constants": focus}, None)
    assert view_form.without_cells(view, None)[0]["constants"] == {"focusedCell": CELL_STANDIN}


@pytest.mark.parametrize("op", ["contains", "starts_with", "ends_with"])
def test_a_part_of_a_name_is_not_told_and_comes_back(op):
    from annzarro.tests.agent.test_check import _with_slots
    view, _ = view_form.normal({**VIEW, "subset": {"where": [{"any": [{"col": "_index", "op": op, "value": CELL}, {"col": "grp", "op": op, "value": "a"}]}]}}, None)
    out, _ = view_form.without_cells(view, None)
    assert out["subset"]["where"] == [{"any": [{"col": "_index", "op": op, "value": CELL_STANDIN}, {"col": "grp", "op": op, "value": "a"}]}]
    assert "cell_named" not in [f["code"] for f in check_document({"view": out}, _with_slots(layers="L"), values=False).as_dict()["findings"]]


def test_the_page_knows_the_same_stand_in():
    from pathlib import Path
    import annzarro
    assert f"const CELL_STANDIN = '{CELL_STANDIN}';" in (Path(annzarro.__file__).parents[1] / "static/js/agents/users-cells.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["1", "a"])
def test_a_short_name_changes_no_other_text(name):
    view, _ = view_form.normal({**VIEW, "constants": {"focusedCell": name}, "subset": None}, None)
    view["layout"]["panelConfigs"]["cell-table-a"]["title"] = "Layer L1 and gate 10"
    view["layout"]["panelConfigs"]["gene-plot-a"]["color"].pop("locked")
    out, _ = view_form.without_cells(view, None)
    assert out["layout"]["panelConfigs"]["cell-table-a"]["title"] == "Layer L1 and gate 10" and out["layout"]["hierarchy"] == view["layout"]["hierarchy"]


def _asked(tmp_path, tool, view):
    from annzarro.tests.server.agent_helpers import Page, make_world
    from annzarro.tests.server.test_agent_mcp import allowed, call
    app = make_world(tmp_path, agent={"connections": True, "values": True})
    token, _ = allowed(Page(app))
    more = {"mode": "replace", "description": "One plot.", "reason": "To see."} if tool == "propose_view" else {}
    return json.dumps(call(app.test_client(), token, tool, {"dataset": "a.zarr", "set": {"name": "s", "view": view}, **more})[0])


FOCUS = {"v": 1, "constants": {"focusedCell": CELL_STANDIN}, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-table-a"}],
                                                                        "panelConfigs": {"cell-table-a": {"id": "cell-table-a"}}}}
SEARCH = {**FOCUS, "constants": {}, "layout": {**FOCUS["layout"], "panelConfigs": {"cell-table-a": {"id": "cell-table-a", "searchText": CELL_STANDIN}}}}


@pytest.mark.parametrize("tool", ["render", "propose_view", "check_panel_set"])
@pytest.mark.parametrize("name", [CELL, "NO_SUCH_CELL"])
def test_each_tool_refuses_a_cells_name_alike(tmp_path, tool, name):
    assert "cell_named" in _asked(tmp_path, tool, {**FOCUS, "constants": {"focusedCell": name}})


def test_a_drawing_is_not_made_of_a_withheld_search_and_the_withheld_focus_is_left_out(tmp_path):
    from annzarro.server.agent import tools
    said = _asked(tmp_path / "a", "render", SEARCH)
    assert "cell_withheld" in said and "leave this locked cell, condition or search out" in said
    assert "cell_" not in _asked(tmp_path / "b", "render", FOCUS).replace("cell_plot", "")
    assert tools.resolve_set(None, None, None, {"view": FOCUS})["view"]["constants"] == {}


def test_a_proposal_may_hold_what_was_withheld(tmp_path):
    from annzarro.tests.server.test_agent_proposals import World, doc
    world = World(tmp_path)
    made = doc()
    made["view"] = {**made["view"], "constants": {"focusedCell": CELL_STANDIN}, "subset": {"where": [{"col": "_index", "op": "in", "values": [CELL_STANDIN]}]}}
    told = world.ok(set=made)
    assert "cell_withheld" in [f["code"] for f in told["findings"]] and "cell_named" not in json.dumps(told)
