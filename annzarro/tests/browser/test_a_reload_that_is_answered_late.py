"""A change made just before a reload is kept where the server answers the reload late: the page still writes its address meanwhile.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import pytest

from annzarro.tests.browser.test_a_link_put_in_while_a_reload_opens import C, HERE, _linked, _type, _written
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_no_step_is_lost import FONT, _asked, _shows, _there, _wait_still
from annzarro.tests.browser.test_other_cells_that_did_not_come import server  # noqa: F401  (a fixture)


def test_a_change_just_before_a_reload_that_is_answered_late_is_kept(page, server):  # noqa: F811
    """The user types a size and reloads at once. The answer comes after the old page has written the size to the address."""
    if page.context.browser.browser_type.name == "webkit":
        pytest.skip("the case does not come about in WebKit: the address of a page that is being reloaded stays as it was")
    size = _linked(page, server)
    held, told = [], []
    page.route("**/*", lambda route: held.append(route) if route.request.resource_type == "document" and not held else route.continue_())
    before = page.evaluate(HERE)

    def written(message):
        """The old page tells its address by itself: a page that is being left need not answer."""
        if held and message.text.startswith("ADDRESS "):
            told.append(message.text[8:])
        return bool(told) and told[-1] != before
    _type(page, size + 5)
    with page.expect_event("console", written):
        page.evaluate("() => { window.testBefore = true; setInterval(() => console.log('ADDRESS ' + location.href), 20); setTimeout(() => location.reload(), 0); }")
    assert told[0] == before, "the case: the address does not have the change as the page goes, and has it before the answer"
    held[0].continue_()
    _wait_still(page, lambda: _asked(page, "() => !window.testBefore") is True, "the page is loaded again")
    print("IT BEGAN AT THE ADDRESS OF BEFORE", _asked(page, HERE) == before)
    _there(page)
    _shows(page, size + 5, "AT THE QUESTION: the change is on the page")


def test_a_leaving_that_is_canceled_does_not_bring_a_change_back(page, server):  # noqa: F811
    """The page was about to go and stays; its address takes the change. After Back, a reload shows the entry's own view."""
    size = _linked(page, server)
    _type(page, size + 5)
    page.evaluate("() => { window.dispatchEvent(new Event('beforeunload', { cancelable: true })); }")
    _written(page, size + 5)
    page.evaluate("() => history.back()")
    _wait(page, lambda: page.evaluate(FONT, C) == size, "Back shows the view of before")
    page.reload(wait_until="commit")
    _there(page)
    _shows(page, size, "the view of the entry")
