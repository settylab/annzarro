"""While a proposal opens, what the user changes is not written yet (preview-entry.js, `notToBeWritten`). That ends with the proposal: a change made after it reaches the address, the autosave and the agent by itself, with nothing pressed.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_agents_late_step_out import _saved_by_itself
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, FEWER, IDX, ONE, P1, P3, SETTLED, STUCK, _card, _doc, _entry_written, _open, _reloaded, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_stuck_proposal import P4, _open_mine, _stands, _without_the_users_cells
from annzarro.tests.ui_helpers import dataset_path

BAR = "#agents-preview-bar"
SIZE = "(id) => (window.sessionManager.captureView().layout.panelConfigs[id] || {}).pointSize"
RESIZE = """(id) => { window.PanelManager.getPanel(id).updateConfig({ pointSize: 4.21, autoPointSize: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }"""


def _a_change_is_saved(page, mock, store, panel):
    """A change made now is written without another act of the user's, and is there after a reload."""
    _entry_written(page)
    since = len(mock.views)
    page.evaluate(RESIZE, panel)
    _saved_by_itself(page, mock, since)
    _reloaded(page)
    _wait(page, lambda: dataset_path(page) == store and page.evaluate(SETTLED) and page.evaluate(SIZE, panel) == 4.21, "the change is there after a reload")
    assert P3 not in _tiles(page) and not page.query_selector(BAR)


@pytest.mark.parametrize("where", ["same dataset", "another dataset"])
@pytest.mark.parametrize("how", ["link", "panel set"])
def test_after_a_view_opened_over_a_proposal_that_could_not_be_left_changes_are_saved(server, browser, how, where):  # noqa: F811
    _, a, b = server
    ctx, page, mock, _ = _without_the_users_cells(server, browser)
    assert page.query_selector(STUCK), "the case: the proposal could not be left"
    store = a if where == "same dataset" else b
    page.unroute("**/api/v1/data/subset*")
    _open_mine(page, how, store)
    _stands(page, store, [P4], "the user's view opens")
    _a_change_is_saved(page, mock, store, P4)
    ctx.close()


def test_after_a_proposal_that_never_arrived_changes_are_saved(server, browser):  # noqa: F811
    """The server does not answer which cells the proposal shows, not even at the end."""
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    _entry_written(page)
    at = page.evaluate(IDX)
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js');
        DataManager.previewSubset = async (path, subset) => ({ subset }); DataManager.clearCache(); }""")
    held, holding = [], [True]
    page.route("**/api/v1/data/subset*", lambda route: held.append(route) if holding else route.fallback())
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: held, "the cells of the proposal are asked for")
    assert page.evaluate("() => !!(history.state || {}).azPreview"), "the case: it has its entry"
    assert P3 not in _tiles(page), "and is not on screen"
    holding.clear()
    page.go_back()
    _wait(page, lambda: page.evaluate(IDX) == at, "Back leaves its entry")
    _wait(page, lambda: dataset_path(page) == a and page.evaluate(SETTLED) and _tiles(page) == [P1], "the user's view stands")
    _a_change_is_saved(page, mock, a, P1)
    ctx.close()
