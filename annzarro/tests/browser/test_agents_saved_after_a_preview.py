"""While a proposal opens, what the user changes is not written yet (preview-entry.js, `notToBeWritten`). That ends with the proposal: a change made after it reaches the address, the autosave and the agent by itself, with nothing pressed.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_agents_late_step_out import _saved_by_itself
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, FEWER, IDX, ONE, P1, P3, SETTLED, STUCK, _card, _discard, _doc, _entry_written, _open, _reloaded, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_stuck_proposal import P4, _open_mine, _stands, _without_the_users_cells
from annzarro.tests.browser.test_agents_whose_view_stands import HANGS, Held
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import dataset_path, start_open_dataset

BAR = "#agents-preview-bar"
SIZE = "(id) => (window.sessionManager.captureView().layout.panelConfigs[id] || {}).pointSize"
RESIZE = """(id) => { window.PanelManager.getPanel(id).updateConfig({ pointSize: 4.21, autoPointSize: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }"""


def _a_change_is_saved(page, mock, store, panel):
    """A change made now is written without another act of the user's, and is there after a reload."""
    _entry_written(page)
    since = len(mock.views)
    page.evaluate(RESIZE, panel)
    _saved_by_itself(page, mock, since, panel)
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


#: the server says at once what of a proposal's filter this dataset takes
FILTER_KNOWN = """async () => { const { DataManager } = await import('/static/js/data-manager.js');
    DataManager.previewSubset = async (path, subset) => ({ subset }); DataManager.clearCache(); }"""


@pytest.mark.parametrize("how", ["switch", "link", "panel set"])
@pytest.mark.parametrize("hangs", ["the proposal's filter", "the proposal's cells", "every cell"])
def test_what_the_user_opens_does_not_wait_for_a_proposal_that_never_arrives(server, browser, hangs, how):  # noqa: F811
    """The server does not answer for the first dataset. The user hears at once that the page waits, their own choice opens after a few seconds, and an
    answer that comes after that changes nothing."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants[0]["datasets"] = [a, b]
    ctx, page = _open(browser, server, mock, ONE)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    _entry_written(page)
    if hangs != "the proposal's filter":
        page.evaluate(FILTER_KNOWN)
    cells = Held(page, HANGS)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the server is asked")
    assert P3 not in _tiles(page), "the case: the proposal is not on screen"
    if hangs == "the proposal's cells":
        page.route(HANGS, lambda route: route.continue_())      # what is asked from here on is answered; what was asked goes on waiting
    if how == "switch":
        start_open_dataset(page, b)
    else:
        _open_mine(page, how, b)
    page.wait_for_selector("text=A proposal is still opening", timeout=3000)
    assert dataset_path(page) == a, "said while the page waits"
    _wait(page, lambda: dataset_path(page) == b, "what the user chose opens", timeout=20)
    mine = P1 if how == "switch" else P4
    _stands(page, b, [mine], "the user's own view")
    cells.let_go()
    expect_stays(lambda: dataset_path(page) == b and _tiles(page) == [mine], "a late answer brings no proposal", page=page, seconds=2.0)
    assert not page.query_selector(BAR)
    _a_change_is_saved(page, mock, b, mine)
    ctx.close()


@pytest.mark.parametrize("how", ["switch", "link", "panel set"])
def test_a_discard_that_hangs_does_not_put_the_old_view_over_what_the_user_opens(server, browser, how):  # noqa: F811
    """What they changed while the proposal opened is brought back by Discard, but not once they have opened something else."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants[0]["datasets"] = [a, b]
    ctx, page = _open(browser, server, mock, ONE)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    _entry_written(page)
    page.evaluate(FILTER_KNOWN)
    cells = Held(page, HANGS)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the cells of the proposal are asked for")
    page.evaluate(RESIZE, P1)
    cells.let_go()
    page.wait_for_selector(f"{BAR} button:has-text('Discard'):not([disabled])", timeout=60000)
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    cells = Held(page, HANGS)
    _discard(page)
    _wait(page, lambda: cells.routes, "the user's own cells are asked for")
    if how == "switch":
        start_open_dataset(page, b)
    else:
        _open_mine(page, how, b)
    _wait(page, lambda: dataset_path(page) == b, "what the user chose opens", timeout=20)
    mine = P1 if how == "switch" else P4
    there = lambda: dataset_path(page) == b and _tiles(page) == [mine] and page.evaluate(SETTLED) and not page.query_selector(BAR)  # noqa: E731
    _wait(page, there, "the user's own view")
    cells.let_go()
    expect_stays(lambda: dataset_path(page) == b and _tiles(page) == [mine], "the view before does not come over it", page=page, seconds=2.0)
    ctx.close()
