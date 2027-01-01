"""A Refresh over a file whose cells have other names: the page focuses another cell by itself, and that is no step of the user's."""
import numpy as np
import pytest

from annzarro.tests.browser.test_refresh_reads_disk import PID, _link, playwright, served  # noqa: F401
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

FOCUS = "async (cell) => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell(cell); }"
FOCUSED = "() => window.sessionManager.captureView().constants?.focusedCell || null"
AT = "() => (history.state || {}).azIdx || 0"
SIZE = "(id) => window.PanelManager.getPanel(id).getConfig().fontSize"
RESIZE = "([id, size]) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: size }); }"


CELL = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells()?.[0]"


def _names_anew(store):
    """Another program writes the file with other cell names."""
    import zarr
    root = zarr.open_group(store, mode="r+", use_consolidated=False)
    names = root["obs/_index"]
    names[:] = np.array([f"new_{i:04d}" for i in range(names.shape[0])], dtype=object if names.dtype == object else names.dtype)


@pytest.fixture(params=["chromium", "webkit", "firefox"])
def page(served, request):  # noqa: F811
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        page = browser.new_page(viewport={"width": 1400, "height": 950})
        page.goto(_link(*served))
        page.locator(f'.tile[data-tile-id="{PID}"] .js-plotly-plot').wait_for(timeout=60000)
        wait_until_settled(page)
        page.wait_for_function("() => /#view=/.test(location.hash) && !!(history.state || {}).azPage")
        expect_stays(lambda: page.evaluate(AT) == 0, "the case: the page follows its view", page=page, seconds=1)
        yield page
        browser.close()


def _refresh(page, store):
    _names_anew(store)
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(CELL) == "new_0000", "the case: the new names are there")
    _wait(page, lambda: page.evaluate(FOCUSED) == "new_0000", "the case: the page focuses the first cell")
    wait_until_settled(page)


def test_a_focus_the_page_sets_after_a_refresh_is_no_entry(page, served):  # noqa: F811
    before = page.evaluate("() => history.length"), page.evaluate(AT)
    _refresh(page, served[1])
    expect_stays(lambda: (page.evaluate("() => history.length"), page.evaluate(AT)) == before, "AT THE QUESTION: no entry", page=page, seconds=4)
    assert page.locator("#view-undo").is_disabled(), "AT THE QUESTION: nothing to undo"


def test_the_users_next_change_is_one_step_and_one_undo_takes_it_back_alone(page, served):  # noqa: F811
    _refresh(page, served[1])
    at = page.evaluate(AT)
    size = page.evaluate(SIZE, PID)
    page.evaluate(RESIZE, [PID, 21])
    _wait(page, lambda: page.evaluate(AT) == at + 1, "the change is an entry")
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(SIZE, PID) == size, "one Undo takes it back")
    wait_until_settled(page)
    assert page.evaluate(FOCUSED) == "new_0000", "AT THE QUESTION: the cell that is there stays focused"


def test_undo_to_a_step_whose_cell_is_gone_leaves_redo(page, served):  # noqa: F811
    """The user focused another cell before the Refresh; its name is gone, as is the one before it."""
    page.evaluate("() => document.dispatchEvent(new Event('change', { bubbles: true }))")      # a control's event comes first
    page.evaluate(FOCUS, "cell_0007")
    _wait(page, lambda: page.evaluate(AT) == 1, "the case: the user's focus is an entry")
    _refresh(page, served[1])
    entries = page.evaluate("() => history.length")
    expect_stays(lambda: page.evaluate(AT) == 1, "AT THE QUESTION: no entry of the page's own", page=page, seconds=4)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AT) == 0, "Undo leads to the step before")
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate("() => history.length") == entries and page.locator("#view-redo").is_enabled(), "AT THE QUESTION: no entry comes, Redo stays", page=page, seconds=4)
    assert page.locator(".notification.error").count() == 0, "no error"


def test_an_undo_keeps_the_cell_the_link_named(page, served):  # noqa: F811
    named = page.evaluate(FOCUSED)
    page.evaluate(FOCUS, "cell_0009")
    page.wait_for_function("() => history.state.azIdx === 1")
    link = page.url
    page.goto("about:blank")
    page.goto(link)
    page.locator(f'.tile[data-tile-id="{PID}"] .js-plotly-plot').wait_for(timeout=60000)
    wait_until_settled(page)
    page.wait_for_function("() => /#view=/.test(location.hash) && !!(history.state || {}).azPage")
    assert page.evaluate(FOCUSED) == "cell_0009" != named, "the case: the link's cell"
    at = page.evaluate(AT)
    page.evaluate(RESIZE, [PID, 21])
    _wait(page, lambda: page.evaluate(AT) == at + 1, "the case: the change is an entry")
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(SIZE, PID) != 21, "one Undo takes it back")
    wait_until_settled(page)
    assert page.evaluate(FOCUSED) == "cell_0009", "AT THE QUESTION: the link's cell stays"
