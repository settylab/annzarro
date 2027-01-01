"""A link put in the address while a reloaded page still opens shows the view the link names, not the change that the page before the reload kept.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import pytest

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _held, _view
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_no_step_is_lost import FONT, PLOT, WRITTEN, _asked, _shows, _there, _wait_still
from annzarro.tests.browser.test_other_cells_that_did_not_come import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_plot_options import _menu

HERE = "() => location.href"
#: the address the kept view says it goes beyond
BEYOND = "() => (JSON.parse(localStorage.getItem('annzarro_autosave:' + sessionStorage.getItem('annzarro_window')) || 'null') || {}).beyond || null"

#: the size an address holds for a plot
SIZE_IN = """async ([address, id]) => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(new URL(address));
    return link && link.payload ? ((await deep.decodeViewPayload(link.payload)).layout.panelConfigs[id] || {}).fontSize ?? null : null; }"""


def _linked(page, server):  # noqa: F811
    """A link opened and settled, its address written by the page, the plot's text settings open: the size the plot has."""
    _view(page, server, {C: PLOT})
    _wait(page, lambda: page.evaluate("() => !!(history.state && history.state.azPage)"), "the page has written the link in its own words")
    _menu(page, C, "text")
    return page.evaluate(FONT, C)


def _type(page, size):  # noqa: F811
    """The user types a size and leaves the field."""
    page.fill(f"#font-size-{C}", str(size))
    page.press(f"#font-size-{C}", "Tab")


def _written(page, size):  # noqa: F811
    _wait(page, lambda: (page.evaluate(WRITTEN, C) or {}).get("font") == size, f"the address has the size {size}")


def _without_the_change(page, address, before, size):  # noqa: F811
    """The case: `address` is still the one from before the change to `size`. WebKit types so slowly that the page may have written the change by then."""
    if address and address != before and page.context.browser.browser_type.name == "webkit" and page.evaluate(SIZE_IN, [address, C]) == size:
        pytest.skip("the case did not come about: WebKit was so slow this time that the address had the change")
    assert address == before, "the case: the address does not have the change"


def _reloaded_and_opening(page, before, size):  # noqa: F811
    """The user reloads while the address is still `before`, the one without the change to `size`: the change is kept, and the dataset of the reloaded page is still
    being read. Returns what lets it be read."""
    release, asked = _held(page, r"/data/dataset_structure")
    page.reload(wait_until="commit")
    _wait_still(page, lambda: bool(asked), "the case: the dataset is being read")
    _without_the_change(page, page.evaluate(HERE), before, size)
    assert page.evaluate(BEYOND), "the case: the kept view says that it goes beyond the address"
    return release


def _put_in(page, address, release):  # noqa: F811
    page.evaluate("(address) => { window.testBefore = true; location.href = address; }", address)
    _wait_still(page, lambda: _asked(page, "() => !window.testBefore") is True, "the page loads again for the link")
    print("THE BROWSER CALLS IT", _asked(page, "() => performance.getEntriesByType('navigation')[0].type"), "AT THE ADDRESS PUT IN", _asked(page, HERE) == address)
    release()
    _there(page)


def test_the_address_shown_put_in_again_shows_its_view(page, server):  # noqa: F811
    size = _linked(page, server)
    here = page.evaluate(HERE)
    _type(page, size + 5)
    _put_in(page, here, _reloaded_and_opening(page, here, size + 5))
    _shows(page, size, "AT THE QUESTION: the view the address names")


def test_the_browsers_back_while_a_reload_opens_shows_the_entry_before(page, server):  # noqa: F811
    """From the entry of the first size Back leads to the one before it, whose view is shown; the second size, not yet in the address, is not laid over it."""
    size = _linked(page, server)
    _type(page, size + 5)
    _written(page, size + 5)
    page.click(f"details[data-panel='{C}'][data-section='text'] summary")      # the next size is a step of its own
    here = page.evaluate(HERE)
    page.evaluate("(id) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: 30 }); }", C)
    release = _reloaded_and_opening(page, here, 30)
    page.evaluate("() => history.back()")
    release()
    _shows(page, size, "the view of the entry before")
    print("LAST SESSIONS", page.evaluate("(id) => window.sessionManager.lastSessions().map(({ session }) => (((session.view || {}).layout || {}).panelConfigs || {})[id]?.fontSize)", C),
          "REDO", page.evaluate("() => !document.getElementById('view-redo').disabled"))
    page.evaluate("() => history.forward()")
    _wait_still(page, lambda: _asked(page, "() => history.state.azIdx") == 1 and _asked(page, FONT, C) not in (None, "no plot", size), "Forward leads to the entry of the first size")
    print("FORWARD SHOWS", _asked(page, FONT, C))
