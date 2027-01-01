"""A change made after a reload, before the first view stands, is there after another reload.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import pytest

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _choose, _held
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_no_step_is_lost import FONT, WRITTEN, _asked, _opened, _shows, _there, _wait_still
from annzarro.tests.browser.test_other_cells_that_did_not_come import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_plot_options import _menu
from annzarro.tests.ui_helpers import wait_until_settled

CHANGED = "(id) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: 18 }); }"
#: the view this window keeps, its size, and how many views are listed beside it
KEPT = """(id) => { const own = JSON.parse(localStorage.getItem('annzarro_autosave:' + sessionStorage.getItem('annzarro_window')) || 'null');
    return own && { view: JSON.stringify(own.view), font: own.view.layout.panelConfigs[id].fontSize, listed: window.sessionManager.lastSessions().length }; }"""


def _reloaded_and_still_reading(page, size=14):  # noqa: F811
    """The user reloads: the plot stands with its settings, its values are still read."""
    _, asked = _held(page, r"/data/(obsm|layer)")
    page.reload(wait_until="commit")
    _wait_still(page, lambda: asked and _asked(page, "(id) => !!(window.PanelManager && window.PanelManager.getPanel(id) && !document.querySelector('[data-axis-controls=\"loading\"]'))", C), "the case: the plot is there, its values are not")
    _wait_still(page, lambda: _asked(page, FONT, C) == size, f"the case: the plot has the size {size}")


@pytest.mark.parametrize("cells", [None, 100], ids=["all cells", "chosen cells"])
def test_a_change_made_after_a_reload_before_the_view_stands_outlasts_another_reload(page, server, cells):  # noqa: F811
    """The user reloads, changes the plot while its values are still read, and reloads again. The page opens the view, or offers it first on its start screen."""
    _opened(page, server)
    if cells:
        _choose(page, cells)
        _wait(page, lambda: page.evaluate(WRITTEN, C)["cells"] == cells, "the address has the cells")
        wait_until_settled(page)
    _menu(page, C, "text")
    _reloaded_and_still_reading(page)
    page.evaluate(CHANGED, C)
    page.reload(wait_until="commit")
    page.unroute_all(behavior="ignoreErrors")
    _there(page)
    _shows(page, 18, "AT THE QUESTION: the change is on the page")
    _wait(page, lambda: page.evaluate(WRITTEN, C)["font"] == 18, "the address has the change")
    assert page.evaluate(WRITTEN, C)["cells"] == cells, "and the cells the view had"


def test_a_page_reloaded_twice_without_a_change_opens_its_view_and_lists_no_other(page, server):  # noqa: F811
    """Nothing was changed while the values were read: the second reload saves nothing, so no view of before is put among the last sessions."""
    _opened(page, server)
    _reloaded_and_still_reading(page)
    before = page.evaluate(KEPT, C)
    assert before and before["font"] == 14, "the case: the page before the reload kept its view"
    _reloaded_and_still_reading(page)
    assert page.evaluate(KEPT, C) == before, "the kept view and the list are as they were"
    page.unroute_all(behavior="ignoreErrors")
    page.reload(wait_until="commit")
    _there(page)
    _shows(page, 14, "the view of the address")


def test_a_change_kept_over_the_address_stays_whole_through_further_reloads(page, server):  # noqa: F811
    """The view that is kept has a change the address does not have. Each reload while the values are read leaves it as it is, to the letter."""
    _opened(page, server)
    _reloaded_and_still_reading(page)
    page.evaluate(CHANGED, C)
    _reloaded_and_still_reading(page, size=18)
    view = page.evaluate(KEPT, C)["view"]
    for _ in range(2):
        _reloaded_and_still_reading(page, size=18)
        assert page.evaluate(KEPT, C)["view"] == view, "the kept view is the same, whole"
