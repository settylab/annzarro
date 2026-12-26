"""What a change without a press tells of the panels the user has closed: a real server, page and agent (``get_view``, ``propose_view``). One that gets
other settings is named with them; one that comes back as it was is not, whatever its type and wherever the page keeps state of its own in it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy

import pytest

from annzarro.tests.browser import test_agents_levels as levels
from annzarro.tests.browser.test_agents_levels import EACH_TYPE, P1, _set_level, _size_is, browser, owner_server, plot  # noqa: F401
from annzarro.tests.browser.test_agents_table_filter import _lines, _view

Q = "cell-plot-Q"


@pytest.fixture
def shown(owner_server, browser, request, tmp_path, monkeypatch):  # noqa: F811
    """``(world, page)``: an agent that may see the view, and a page with the plot of the test and the panels of the parameter."""
    connected, link = levels.connected, levels.link
    monkeypatch.setattr(levels, "connected", lambda *given: connected(*given, see_view=True))
    monkeypatch.setattr(levels, "link", lambda root, store, panels, **more: link(root, store, {**panels, **request.param}, **more))
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path)
    page = world.page()
    for tile in request.param:
        page.wait_for_selector(f".tile[data-tile-id='{tile}']", timeout=60000)
    yield world, page
    world.close()


def _close(page, tile):
    page.click(f".tile[data-tile-id='{tile}'] .tile-close")
    page.wait_for_selector(f".tile[data-tile-id='{tile}']", state="detached", timeout=15000)


def _change(world, view, **panels):
    """The view as the agent got it, with larger points in the open plot and the settings of ``panels``; the notice's lines."""
    view = copy.deepcopy(view)
    view.pop("subset", None)
    for tile, more in {P1: {"pointSize": 9, "autoPointSize": False}, **panels}.items():
        view["layout"]["panelConfigs"][tile].update(more)
    made = world.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description="larger points", reason="to look")
    assert made.get("proposal"), made


@pytest.mark.parametrize("shown", [{Q: plot(Q, pointSize=5, autoPointSize=False, title="Mine")}], indirect=True, ids=["a-plot"])
def test_a_closed_panel_that_gets_other_settings_is_named_with_them(shown):
    world, page = shown
    _close(page, Q)
    view = _view(world, page)
    _set_level(world, page, "change")
    _change(world, view, **{Q: {"pointSize": 2}})
    _size_is(page, 9)
    assert "“Mine” (closed) Point size: 5 → 2" in _lines(page)


@pytest.mark.parametrize("shown", [{f"{kind}-X": {**config, "id": f"{kind}-X", "title": kind} for kind, config in EACH_TYPE.items()}], indirect=True, ids=["every-type"])
@pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
def test_a_panel_that_comes_back_as_it_was_is_not_named(shown, closed):
    world, page = shown
    if closed:
        for kind in EACH_TYPE:
            _close(page, f"{kind}-X")
    view = _view(world, page)
    assert {f"{kind}-X" for kind in EACH_TYPE} <= set(view["layout"]["panelConfigs"]), "the agent is told of all of them"
    _set_level(world, page, "change")
    _change(world, view)
    _size_is(page, 9)
    assert _lines(page) == [f"“{P1}” Point size: 3 → 9"]
