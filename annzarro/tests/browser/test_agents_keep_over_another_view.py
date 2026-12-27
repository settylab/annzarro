"""Keep is a yes to what is on screen. Where the user's own view stands under the bar of a proposal, it keeps nothing and the server hears of no yes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CHANGED, ONE, P3, SETTLED, _card, _doc, _open, _sharing, _tiles, _wait, browser, server)

BAR = "#agents-preview-bar"
KEEP = f"{BAR} button:has-text('Keep'):not([disabled])"
WHOSE = "async () => (await import('/static/js/app/preview-entry.js')).onUndecidedPreview()"
#: the address of a step is read once `letGo` is called
SLOW_ADDRESS = """() => { const Own = window.DecompressionStream; let open; const gate = new Promise((r) => { open = r; }); window.held = false;
    window.letGo = () => { window.DecompressionStream = Own; open(); };
    window.DecompressionStream = function (format) { window.held = true; const c = new Own(format);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""


def test_keep_over_the_users_own_view_is_no_yes(server, browser):  # noqa: F811
    """No way to such a bar is known, so the page is told by hand that a view of the user's stands, as a step says it."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    row = mock.propose(_doc(CHANGED), dataset=a)
    preview = f"{_card(page, row)} button:has-text('Preview')"
    page.click(preview)
    page.wait_for_selector(KEEP, timeout=60000)
    page.evaluate("async () => (await import('/static/js/app/preview-entry.js')).usersViewStands()")
    page.click(KEEP)
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    page.wait_for_selector("#notification-container :text('Not kept: your own view was on screen')", timeout=20000)
    assert not mock.count("POST", "/accept"), "the server is told of no yes"
    _wait(page, lambda: page.evaluate(SETTLED) and not page.evaluate(WHOSE), "the view is the user's, and is saved again")
    # the proposal still waits: previewed again, Keep is a yes
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    page.click(KEEP)
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    assert len(mock.count("POST", "/accept")) == 1 and P3 in _tiles(page)
    ctx.close()
