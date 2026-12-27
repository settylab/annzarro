"""Keep is a yes to what is on screen. Where the user's own view stands under the bar of a proposal, it keeps nothing and the server hears of no yes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CHANGED, IDX, ONE, P2, P3, SETTLED, _card, _doc, _open, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_what_will_change import plot

BAR = "#agents-preview-bar"
KEEP = f"{BAR} button:has-text('Keep'):not([disabled])"
WHOSE = "async () => (await import('/static/js/app/preview-entry.js')).onUndecidedPreview()"
#: the address of a step is read once `letGo` is called
SLOW_ADDRESS = """() => { const Own = window.DecompressionStream; let open; const gate = new Promise((r) => { open = r; }); window.held = false;
    window.letGo = () => { window.DecompressionStream = Own; open(); };
    window.DecompressionStream = function (format) { window.held = true; const c = new Own(format);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""


def test_keep_over_the_users_own_view_is_no_yes(server, browser):  # noqa: F811
    """A proposal previewed while a Back is still read: it opens at once, and then the view of that Back comes on screen in its place."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)})
    page.click(f".tile[data-tile-id='{P2}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    row = mock.propose(_doc(CHANGED), dataset=a)
    preview = f"{_card(page, row)} button:has-text('Preview')"
    page.wait_for_selector(preview)
    page.evaluate(SLOW_ADDRESS)
    page.evaluate("() => history.back()")
    page.wait_for_function("() => window.held", timeout=20000)
    page.click(preview)
    page.wait_for_selector(KEEP, timeout=60000)
    page.evaluate("() => window.letGo()")
    _wait(page, lambda: P2 in _tiles(page) and P3 not in _tiles(page), "the view the Back asked for is on screen")
    pressed = page.query_selector(KEEP) is not None
    if pressed:
        page.click(KEEP)
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    assert not mock.count("POST", "/accept"), "the server is told of no yes"
    if pressed:
        page.wait_for_selector("#notification-container :text('Not kept: your own view was on screen')", timeout=20000)
    _wait(page, lambda: page.evaluate(SETTLED) and not page.evaluate(WHOSE), "the view is the user's, and is saved again")
    assert P2 in _tiles(page) and P3 not in _tiles(page)
    # the proposal still waits: previewed again it is on screen, and Keep is a yes
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    assert P3 in _tiles(page)
    page.click(KEEP)
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    assert len(mock.count("POST", "/accept")) == 1 and P3 in _tiles(page)
    ctx.close()
