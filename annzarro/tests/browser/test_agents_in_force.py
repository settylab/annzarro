"""What the notice says of a point size the page works out itself (a real server, page and agent): it was automatic, never the number a new plot starts from.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy

import pytest

from annzarro.tests.browser import test_agents_levels as levels
from annzarro.tests.browser.test_agents_levels import P1, _set_level, _size, _size_is, browser, owner_server, plot  # noqa: F401
from annzarro.tests.browser.test_agents_table_filter import _lines, _view


@pytest.fixture
def automatic(owner_server, browser, request, tmp_path):  # noqa: F811
    """``(world, page)``: an agent that may see and change the view, and a plot whose size and opacity follow its points."""
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path, see_view=True)
    page = world.page(panels={P1: plot(P1, autoPointSize=True, autoPointOpacity=True)})
    yield world, page
    world.close()


def _change(world, view, **settings):
    """The plot with ``settings``, from the view as the agent got it."""
    view = copy.deepcopy(view)
    view.pop("subset", None)
    view["layout"]["panelConfigs"][P1].update(settings)
    made = world.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description="a change", reason="to look")
    assert made.get("proposal"), made


def _about_size(page):
    return [line for line in _lines(page) if "size" in line.lower()]


@pytest.mark.parametrize("first", [False, True], ids=["the-size-alone", "another-change-first"])
def test_a_size_that_was_automatic_is_told_so_after_any_number_of_changes(automatic, first):
    world, page = automatic
    view, more = _view(world, page), {}
    was = _size(page)
    _set_level(world, page, "change")
    if first:
        more = {"hideOutliers": True}
        _change(world, view, **more)
        page.wait_for_function(f"() => window.PanelManager.getPanel('{P1}').getConfig().hideOutliers === true", timeout=45000)
    for n, size in enumerate((9, 8)):
        _change(world, view, pointSize=size, autoPointSize=False, **more)
        _size_is(page, size)
        page.wait_for_function("(size) => [...document.querySelectorAll('li')].some((li) => li.textContent.includes(`Point size: `) && li.textContent.endsWith(`→ ${size}`))", arg=size, timeout=15000)
        # a change that stands alone is told as the page saw it, with the size there was
        assert _about_size(page) == [f"“{P1}” Point size: automatic{f' ({was:g})' if not first and n == 0 else ''} → {size}"]
