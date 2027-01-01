"""A change made just before a reload is kept where the browser reloads the address as it was before the page last rewrote it.

A browser does that by itself when the page is left just after it wrote its address (seen in Chromium, WebKit and Firefox). A test cannot ask for that
moment, so the address of before is put back as the reloaded page begins, ahead of the page's own program.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
from annzarro.tests.browser.test_a_link_put_in_while_a_reload_opens import C, HERE, _linked, _put_in, _reloaded_and_opening, _type, _without_the_change, _written
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_no_step_is_lost import FONT, _shows, _there
from annzarro.tests.browser.test_other_cells_that_did_not_come import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.waits import expect_stays

#: keeps the address a page was opened at and the one it was left at; a reload for which the test named an address begins there
BEFORE = """(() => { const back = sessionStorage.getItem('test_back');
    if (back) { sessionStorage.removeItem('test_back'); history.replaceState(null, '', back); sessionStorage.setItem('test_begun', location.href); }
    else sessionStorage.setItem('test_opened', location.href);
    addEventListener('pagehide', () => sessionStorage.setItem('test_left', location.href)); })()"""
AT = "() => (history.state || {}).azIdx || 0"


def _link(page, server):  # noqa: F811
    """A link opened, settled, and its address rewritten by the page: the link, and the size the plot has."""
    page.add_init_script(BEFORE)
    size = _linked(page, server)
    link = page.evaluate("() => sessionStorage.getItem('test_opened')")
    assert link and page.evaluate(HERE) != link, "the case: the page has rewritten the link"
    return link, size


def _reload_at(page, address, unwritten=None, size=None):  # noqa: F811
    """A reload that begins at `address`. `unwritten`: the address before the last change, to `size`, which the page must still have as it is left."""
    here = page.evaluate(HERE)
    page.evaluate("(back) => sessionStorage.setItem('test_back', back)", address)
    page.reload(wait_until="commit")
    assert page.evaluate("() => sessionStorage.getItem('test_begun')") == address != here, "the case: the reload began at the address of before"
    if unwritten:
        _without_the_change(page, page.evaluate("() => sessionStorage.getItem('test_left')"), unwritten, size)
        assert here == unwritten, "the case: the address did not have the last change as the reload was asked for"
    _there(page)


def test_a_change_just_before_a_reload_is_kept_at_the_address_of_before(page, server):  # noqa: F811
    link, size = _link(page, server)
    here = page.evaluate(HERE)
    _type(page, size + 5)
    _reload_at(page, link, unwritten=here, size=size + 5)
    _shows(page, size + 5, "AT THE QUESTION: the change is on the page")


def test_the_same_link_opened_anew_shows_the_view_of_the_link(page, server):  # noqa: F811
    link, size = _link(page, server)
    _type(page, size + 5)
    page.goto("about:blank")
    page.goto(link)
    _there(page)
    _shows(page, size, "the view the link names")


def test_the_address_of_before_put_in_while_a_reload_opens_shows_its_view(page, server):  # noqa: F811
    """The user copied the address after the first of two sizes, which are one step, and opens it in the same tab."""
    size = _linked(page, server)
    _type(page, size + 5)
    _written(page, size + 5)
    copied, at = page.evaluate(HERE), page.evaluate(AT)
    _type(page, size + 7)
    _written(page, size + 7)
    assert page.evaluate(AT) == at and page.evaluate(HERE) != copied, "the case: both sizes are one step, its address rewritten"
    before = page.evaluate(HERE)
    _type(page, size + 9)
    _put_in(page, copied, _reloaded_and_opening(page, before, size + 9))
    _shows(page, size + 5, "AT THE QUESTION: the view the copied address names")


def test_a_change_taken_back_by_undo_does_not_come_back_with_a_reload(page, server):  # noqa: F811
    link, size = _link(page, server)
    _type(page, size + 5)
    _written(page, size + 5)
    at = page.evaluate(AT)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AT) == at - 1 and page.evaluate(FONT, C) == size, "Undo shows the view of before")
    expect_stays(lambda: page.evaluate(FONT, C) == size, "Undo has landed and nothing follows it", page=page)
    _reload_at(page, link)
    _shows(page, size, "the change that was undone stays undone")


def test_a_change_undone_at_once_does_not_come_back_with_a_reload(page, server):  # noqa: F811
    """Undo is pressed before the address has the change."""
    link, size = _link(page, server)
    _type(page, size + 5)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(FONT, C) == size, "Undo takes the change back")
    _reload_at(page, link)
    _shows(page, size, "the change that was undone stays undone")


def test_a_change_the_user_took_back_by_hand_is_not_brought_back(page, server):  # noqa: F811
    """Two sizes typed one after the other are one step, whose address is rewritten; the reload begins at the first of them."""
    _, size = _link(page, server)
    _type(page, size + 5)
    _written(page, size + 5)
    first, at = page.evaluate(HERE), page.evaluate(AT)
    _type(page, size + 7)
    _written(page, size + 7)
    assert page.evaluate(AT) == at and page.evaluate(HERE) != first, "the case: both sizes are one step, its address rewritten"
    here = page.evaluate(HERE)
    _type(page, size)
    _reload_at(page, first, unwritten=here, size=size)
    _shows(page, size, "what the user saw last")
