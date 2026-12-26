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

GENES, T = "gene-plot-g", "cell-table-t"
DATA = "(await import('/static/js/data-manager.js')).DataManager"
CELLS = f"async () => {{ const d = {DATA}; return [d.getCells()[7], d.getCells()[11]]; }}"
HAS = f"""async () => {{ const config = (id) => window.PanelManager.getPanel(id).getConfig(); const {{ x }} = config('{GENES}');
    return {{ focus: {DATA}.getFocusedCell(), locked: [x.type, x.key, x.column, x.locked], search: config('{T}').searchText, title: config('{GENES}').title }}; }}"""


@pytest.fixture
def seen(owner_server, browser, request, tmp_path, monkeypatch):  # noqa: F811
    """``(world, page, cell, other)``: ``cell`` is locked on an axis and searched for in a table, ``other`` is the focused cell."""
    connected, link = levels.connected, levels.link
    monkeypatch.setattr(levels, "connected", lambda *given: connected(*given, see_view=True))
    monkeypatch.setattr(levels, "link", lambda root, store, panels, **more: link(root, store, {
        **panels, GENES: {"id": GENES, "title": "Genes"}, T: {"id": T, "title": "Cells", "columns": [{"type": "obs", "key": "A", "column": ""}]}}, **more))
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path)
    page = world.page()
    cell, other = page.evaluate(CELLS)
    page.evaluate(f"""async ([cell, other]) => {{
        const d = {DATA};
        d.setFocusedCell(other);
        const genes = window.PanelManager.getPanel('{GENES}'), table = window.PanelManager.getPanel('{T}');
        genes.updateConfig({{ title: `Counts in ${{cell}}`, x: {{ type: 'layer', key: 'X', column: cell, locked: true }} }});
        table.updateConfig({{ searchText: cell }});
    }}""", [cell, other])
    yield world, page, cell, other
    world.close()


def test_a_view_sent_back_names_no_cell_and_leaves_the_users_cells(seen):
    world, page, cell, other = seen
    before = page.evaluate(HAS)
    assert before == {"focus": other, "locked": ["layer", "X", cell, True], "search": cell, "title": f"Counts in {cell}"}
    view = _view(world, page)
    assert view["constants"]["focusedCell"] == "<cell name>" and view["layout"]["panelConfigs"][GENES]["x"]["column"] == "<cell name>", view
    assert cell not in json.dumps(view) and other not in json.dumps(view)
    back = copy.deepcopy(view)
    back.pop("subset", None)
    back["layout"]["panelConfigs"][P1].update(pointSize=9, autoPointSize=False)
    made = world.tool("propose_view", dataset=world.a, set={"view": back}, mode="replace", description="larger points", reason="to look")
    _open_panel(page, "For you")
    page.click("button:has-text('Accept')", timeout=45000)
    _size_is(page, 9)
    assert page.evaluate(HAS) == before
    assert world.status(made)["applied"] == "by_user"
