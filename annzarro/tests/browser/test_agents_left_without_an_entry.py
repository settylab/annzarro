"""A proposal that is left takes its own plots with it, and a closed plot of the user's gets its settings back. That is the page's doing: a key pressed
meanwhile, which changes nothing, makes no entry of it, and Redo stays. A change the user does make has one entry.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, IDX, ONE, P1, P3, SETTLED, _card, _doc, _entry_written, _open, _sharing, _tiles, _wait, browser, plot, server)
from annzarro.tests.browser.test_agents_saved_after_a_preview import BAR, RESIZE, SIZE
from annzarro.tests.browser.test_agents_stopped_while_opening import QUESTION_WAITS
from annzarro.tests.browser.test_agents_stuck_proposal import _open_mine
from annzarro.tests.browser.waits import expect_stays

#: A key pressed as the step back lands, while its view is still applied, and another just after the page has set its panels right; `size`: a change with it.
KEYS = """async ([id, size]) => {
    const { viewSettled } = await import('/static/js/app/preview-entry.js');
    const press = () => { for (const name of ['keydown', 'keyup']) document.dispatchEvent(new KeyboardEvent(name, { key: 'Shift', bubbles: true })); window.presses += 1; };
    window.presses = 0;
    const then = () => {
        if (!viewSettled()) { setTimeout(then, 10); return; }
        press();
        if (size) { window.PanelManager.getPanel(id).updateConfig({ pointSize: size, autoPointSize: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }
    };
    addEventListener('popstate', () => setTimeout(() => { press(); then(); }), { once: true });
}"""
CLOSED = {P1: ONE[P1], P3: plot(P3, pointSize=5, autoPointSize=False)}


def _previewed(server, browser, closed=False):  # noqa: F811
    """A view of the user's with an entry behind it, and a proposal on screen over it."""
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, CLOSED if closed else ONE)
    _entry_written(page)
    if closed:
        page.evaluate("(id) => window.PanelManager.closePanel(id)", P3)
        page.keyboard.press("Shift")
        _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 1, "their plot is closed, in an entry")
    else:
        page.evaluate(RESIZE, P1)
        _wait(page, lambda: page.evaluate(IDX) == 1, "their size has an entry")
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a))
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    _wait(page, lambda: sorted(_tiles(page)) == [P1, P3], "the proposal is on screen")
    return ctx, page, a


def _left(page, leaves, a, size=None):
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])      # the link is not opened in this test: it waits
    page.evaluate(KEYS, [P1, size])
    if leaves == "a link":
        _open_mine(page, "link", a)
    else:
        page.click(f"{BAR} button:has-text('Discard')")
    _wait(page, lambda: page.evaluate("() => window.presses") == 2, "both keys are pressed", timeout=30)
    _wait(page, lambda: not page.query_selector(BAR) and _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view is back")


@pytest.mark.parametrize("leaves", ["Discard", "a link"])
def test_a_key_as_a_proposal_is_left_makes_no_entry(server, browser, leaves):  # noqa: F811
    ctx, page, a = _previewed(server, browser)
    _left(page, leaves, a)
    expect_stays(lambda: page.evaluate(IDX) == 1 and page.evaluate(SIZE, P1) == 4.21, "the page stands on the entry of their view", page=page, seconds=4.0)
    ctx.close()


@pytest.mark.parametrize("leaves", ["Discard", "a link"])
def test_a_change_as_a_proposal_is_left_has_one_entry(server, browser, leaves):  # noqa: F811
    ctx, page, a = _previewed(server, browser)
    _left(page, leaves, a, 5.43)
    _wait(page, lambda: page.evaluate(IDX) == 2, "the change has an entry")
    expect_stays(lambda: page.evaluate(IDX) == 2 and page.evaluate(SIZE, P1) == 5.43, "and no other", page=page, seconds=4.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(IDX) == 1 and page.evaluate(SIZE, P1) == 4.21, "one Undo brings the view before it")
    ctx.close()


def test_a_closed_plot_with_its_own_settings_back_is_no_entry(server, browser):  # noqa: F811
    """The proposal opens it in another size. Holds what is right already: it is green without the note taken anew as well."""
    ctx, page, a = _previewed(server, browser, closed=True)
    _left(page, "Discard", a)
    expect_stays(lambda: page.evaluate(IDX) == 1 and page.evaluate(SIZE, P3) == 5, "their closed plot has their size, and nothing got an entry", page=page, seconds=4.0)
    ctx.close()
