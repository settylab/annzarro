"""The cells the user's view names, there and back: a real server, page and agent without Values. ``get_view`` names none of them, and the view sent
back as a proposal leaves the user's focused cell, locked cell and search as they are.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy
import json

import pytest

from annzarro.tests.browser import test_agents_levels as levels
from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _size_is, browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_table_filter import _view

GENES, T, CELL, OTHER = "gene-plot-g", "cell-table-t", "c7", "c11"
WHERE = [{"col": "_index", "op": "in", "values": [CELL, OTHER, "c3"]}]
DATA = "(await import('/static/js/data-manager.js')).DataManager"
HAS = f"""async () => {{ const config = (id) => window.PanelManager.getPanel(id).getConfig(); const {{ x }} = config('{GENES}');
    return {{ focus: {DATA}.getFocusedCell(), locked: [x.type, x.key, x.column, x.locked], search: config('{T}').searchText, title: config('{GENES}').title,
        cells: {DATA}.getCells().length }}; }}"""


@pytest.fixture
def seen(owner_server, browser, request, tmp_path, monkeypatch):  # noqa: F811
    """``(world, page)``: ``CELL`` is locked on an axis and searched for in a table, ``OTHER`` is the focused cell."""
    connected, link = levels.connected, levels.link
    monkeypatch.setattr(levels, "connected", lambda *given: connected(*given, see_view=True))
    monkeypatch.setattr(levels, "link", lambda root, store, panels, **more: link(root, store, {
        **panels, GENES: {"id": GENES, "title": f"Counts in {CELL}", "x": {"type": "layer", "key": "X", "column": CELL, "locked": True}},
        T: {"id": T, "title": "Cells", "searchText": CELL, "columns": [{"type": "obs", "key": "A", "column": ""}]}}, **more,
        **getattr(request, "param", {})))
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path)
    page = world.page()
    page.evaluate(f"async (name) => {{ {DATA}.setFocusedCell(name); }}", OTHER)
    yield world, page
    world.close()


def _before(cells):
    return {"focus": OTHER, "locked": ["layer", "X", CELL, True], "search": CELL, "title": f"Counts in {CELL}", "cells": cells}


def _sent_back(world, page):
    """The view as the agent is told it, with larger points, proposed; the user's panel is open at it."""
    view = _view(world, page)
    assert view["constants"]["focusedCell"] == "<cell name>" and view["layout"]["panelConfigs"][GENES]["x"]["column"] == "<cell name>", view
    assert f'"{CELL}"' not in json.dumps(view) and f"in {CELL}" not in json.dumps(view) and OTHER not in json.dumps(view)
    back = copy.deepcopy(view)
    back["layout"]["panelConfigs"][P1].update(pointSize=9, autoPointSize=False)
    made = world.tool("propose_view", dataset=world.a, set={"view": back}, mode="replace", description="larger points", reason="to look")
    _open_panel(page, "For you")
    return view, made


@pytest.mark.parametrize("seen, cells", [({}, 200), ({"subset": {"where": WHERE}}, 3)], indirect=["seen"], ids=["every cell", "cells by name"])
def test_a_view_sent_back_names_no_cell_and_leaves_the_users_cells(seen, cells):
    world, page = seen
    page.evaluate(f"async () => {{ window._data = {DATA}; }}")
    page.wait_for_function("(n) => window._data.getCells().length === n", arg=cells, timeout=45000)
    assert page.evaluate(HAS) == _before(cells)
    view, made = _sent_back(world, page)
    if cells == 3:
        assert view["subset"]["where"][0]["values"] == ["<cell name>"]
    page.click("button:has-text('Accept')", timeout=45000)
    _size_is(page, 9)
    assert page.evaluate(HAS) == _before(cells)
    assert world.status(made)["applied"] == "by_user"


def test_a_preview_shows_the_users_cells_and_discard_and_keep_leave_them(seen):
    world, page = seen
    _sent_back(world, page)
    for button, size in (("Discard", 3), ("Keep", 9)):
        _open_panel(page, "For you")
        page.click("#agents-panel button:has-text('Preview')", timeout=45000)
        _size_is(page, 9)
        page.wait_for_selector("#agents-preview-bar button:has-text('Keep')", timeout=45000)
        assert page.evaluate(HAS) == _before(200), "the preview"
        page.click(f"#agents-preview-bar button:has-text('{button}')")
        page.wait_for_selector("#agents-preview-bar button:has-text('Keep')", state="hidden", timeout=45000)
        _size_is(page, size)
        assert page.evaluate(HAS) == _before(200), button
