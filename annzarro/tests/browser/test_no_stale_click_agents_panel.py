"""The Agents panel makes room beside the plots: they are resized as by the window, and take nothing from the pointer until they are fitted.

The steps are those of test_no_stale_click.py. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import urllib.parse

import pytest

from annzarro.tests.browser import test_agents_page as agents
from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_page import _open, browser  # noqa: F401  (fixture)
from annzarro.tests.browser.test_agents_panel_beside_a_zoom import _mouse_through_the_message
from annzarro.tests.browser.test_no_stale_click import CELL, GENE, HOLD, READY, data, nothing_from_the_pointer, view_link  # noqa: F401  (fixture)


@pytest.fixture(scope="module")
def served(tmp_path_factory, data):  # noqa: F811
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(agents, "DATA_DIR", data)
        for root, _ in agents._serve(tmp_path_factory.mktemp("home"), True):
            yield root, data + "/grid.zarr"


def _toggle(page, plot):
    page.evaluate("() => document.getElementById('btn-agents').click()")


@pytest.mark.parametrize("start", ["opens", "closes"])
@pytest.mark.parametrize("plot, field", [(CELL, "#focused-cell"), (GENE, "#focused-gene")], ids=["cell plot", "gene plot"])
def test_a_plot_takes_nothing_from_the_pointer_while_the_agents_panel_makes_room(served, browser, plot, field, start):  # noqa: F811
    root, store = served
    mock = AgentMock()
    mock.grants = [grant("g1", datasets=[store], scopes={store: {"images": "ask", "values": False}})]

    class Holding:
        def new_context(self, **kw):
            context = browser.new_context(**kw)
            context.add_init_script(HOLD)
            return context
    context, page = _open(Holding(), root, mock, path=f"/?dataset_path={urllib.parse.quote(store, safe='/')}#view={view_link()}")
    try:
        page.set_viewport_size({"width": 1400, "height": 900})
        page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
        page.wait_for_function(READY, arg=[CELL, GENE], timeout=60000)
        _mouse_through_the_message(page)
        if start == "closes":
            width = page.evaluate("(id) => window.__plot(id).clientWidth", plot)
            _toggle(page, plot)
            page.wait_for_function("([id, was]) => window.__plot(id).clientWidth < was - 20", arg=[plot, width], timeout=10000)
            page.wait_for_function(READY, arg=[CELL, GENE], timeout=30000)
        nothing_from_the_pointer(page, plot, field, _toggle)
    finally:
        context.close()
