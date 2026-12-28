"""A proposal previewed while a Back of the user's is on its way: the view they went back to wins, whichever they pressed first.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_agents_keep_over_another_view import BAR, KEEP, SLOW_ADDRESS, WHOSE
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CELLS, CHANGED, CONFIGS, FEWER, IDX, ONE, P1, P2, P3, SETTLED, _card, _doc, _entry_written, _open, _reloaded, _results, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_what_will_change import plot
from annzarro.tests.browser.waits import card_stood, expect_stays

CHANGE = """([id, value]) => { window.PanelManager.getPanel(id).updateConfig({ pointOpacity: value, autoPointOpacity: false });
    document.dispatchEvent(new Event('change', { bubbles: true })); }"""
#: the opacity of a plot in the address, where that is no proposal's
WRITTEN = """async (id) => { const { parseDeepLinkLocation, decodeViewPayload } = await import('/static/js/utils/deeplink.js'), link = parseDeepLinkLocation(new URL(location.href));
    const marked = !!(history.state || {}).azPreview, view = link && link.payload ? await decodeViewPayload(link.payload) : null;
    return marked || !view ? null : (view.layout.panelConfigs[id] || {}).pointOpacity; }"""
#: presses Preview by script, on a card that has stood (`card_stood`): conftest.py gives such a press no second try, and a refused one would open nothing
PRESS = """[...document.querySelectorAll(card + ' button')].find((b) => b.textContent.trim() === 'Preview').click();
    if ((document.querySelector('.agents-too-soon') || {}).textContent) throw new Error('the press came too soon');"""
#: presses Preview, and Back `gap` ms later, in the page's own time
PREVIEW_THEN_BACK = """([card, gap]) => { PRESS
    setTimeout(() => history.back(), gap); }""".replace("PRESS", PRESS)
#: each view encoded from now waits for its own `open`; counted once its bytes come, for the page also makes streams only to see that it can
EACH_HELD = """() => { const Own = window.CompressionStream; window.streams = []; window.allFree = () => { window.CompressionStream = Own; };
    window.CompressionStream = function (format) { const c = new Own(format); let gate = null;
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) {
            gate = gate || new Promise((open) => { window.streams.push(open); }); await gate; to.enqueue(chunk); } })) }; }; }"""
#: the addresses written with a proposal's mark, and the views they hold
MARKED = """() => { window.marked = []; for (const name of ['pushState', 'replaceState']) { const write = history[name].bind(history);
    history[name] = (state, title, url) => { if (url && state && state.azPreview) window.marked.push(new URL(url, location.href).href); return write(state, title, url); }; } }"""
OPACITY_IN_ADDRESS = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(new URL(location.href));
    return link && link.payload ? (await deep.decodeViewPayload(link.payload)).layout.panelConfigs['%s'].pointOpacity : null; }""" % P1
MARKED_VIEWS = """async () => { const deep = await import('/static/js/utils/deeplink.js');
    return Promise.all(window.marked.map((url) => deep.decodeViewPayload(deep.parseDeepLinkLocation(new URL(url)).payload))); }"""


def _two_views(server, browser):
    """Entry 0 with P1 and P2, entry 1 with P2 closed, and a proposal that waits."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)})
    page.click(f".tile[data-tile-id='{P2}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    row = mock.propose(_doc(CHANGED), dataset=a)
    return ctx, page, mock, row, _card(page, row)


#: the user's own entries, and what is on screen there
ENTRIES = {0: [P1, P2], 1: [P1]}


def _changed(page, value):
    """After a reload the plot has `value`."""
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_function("() => window.PanelManager.isReady()", timeout=60000)
    _wait(page, lambda: page.evaluate(CONFIGS).get(P1, {}).get("pointOpacity") == value, "the change is there after a reload")


def _the_users(page, mock, row, at=(0,)):
    """The view gone back to, entry `at`, is on screen and is the user's: no bar, the proposal waits, and their next change is there after a reload."""
    _wait(page, lambda: page.evaluate(IDX) in at and _tiles(page) == ENTRIES[page.evaluate(IDX)], "the view the Back asked for is on screen")
    _wait(page, lambda: page.evaluate(SETTLED) and not page.evaluate(WHOSE), "it is the user's")
    assert page.query_selector(BAR) is None, "no bar stands over a view of the user's own"
    assert page.evaluate(IDX) in at and _tiles(page) == ENTRIES[page.evaluate(IDX)]
    _wait(page, lambda: _results(mock)[-1:] in ([], ["discarded"]), "the agent is not left with a preview nobody looks at")
    assert not mock.count("POST", "/accept") and row["status"] == "pending"
    page.evaluate(CHANGE, [P1, 0.41])
    _wait(page, lambda: page.evaluate(WRITTEN, P1) == 0.41, "the change is in the address, as the user's", timeout=20.0)      # a step that lands now moves the address too
    _changed(page, 0.41)
    assert P3 not in _tiles(page)


def test_a_preview_pressed_while_a_back_is_read_does_not_open(server, browser):  # noqa: F811
    ctx, page, mock, row, card = _two_views(server, browser)
    page.evaluate(SLOW_ADDRESS)
    page.evaluate("() => history.back()")
    page.wait_for_function("() => window.held", timeout=20000)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#notification-container :text('Try again in a moment')", timeout=20000)
    page.evaluate("() => window.letGo()")
    _the_users(page, mock, row)
    # pressed again it opens, with an entry of its own, and Discard brings the view it was pressed on
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    assert P3 in _tiles(page) and page.evaluate("() => !!history.state.azPreview")
    page.click(f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    assert P2 in _tiles(page) and P3 not in _tiles(page)
    ctx.close()


@pytest.mark.parametrize("gap", [0, 50, 200])
def test_a_back_right_after_preview_ends_it(server, browser, gap):  # noqa: F811
    ctx, page, mock, row, card = _two_views(server, browser)
    card_stood(page)
    page.evaluate(PREVIEW_THEN_BACK, [card, gap])
    # a preview that had opened by then has an entry of its own, and the Back leaves that one alone
    _the_users(page, mock, row, at=(0, 1))
    ctx.close()


@pytest.mark.parametrize("gap", [0, 50, 200])
def test_a_back_right_after_the_opening_ends_it(server, browser, gap):  # noqa: F811
    """The bar is there; the entry before the preview is the user's, with P2 closed, so the step goes over two."""
    ctx, page, mock, row, card = _two_views(server, browser)
    page.evaluate("""([keep, gap]) => { const look = () => { const b = [...document.querySelectorAll(keep + ' button')].find((x) => x.textContent === 'Keep');
        if (b && !b.disabled) setTimeout(() => history.go(-2), gap); else setTimeout(look, 5); }; look(); }""", [BAR, gap])
    page.click(f"{card} button:has-text('Preview')")
    _the_users(page, mock, row)
    ctx.close()


def test_a_change_made_while_a_preview_opens_is_the_users(server, browser):  # noqa: F811
    ctx, page, mock, row, card = _two_views(server, browser)
    card_stood(page)
    page.evaluate("""([card, id]) => { PRESS
        window.PanelManager.getPanel(id).updateConfig({ pointOpacity: 0.37, autoPointOpacity: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }""".replace("PRESS", PRESS), [card, P1])
    page.wait_for_selector(KEEP, timeout=60000)
    page.click(f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    assert page.evaluate(CONFIGS)[P1].get("pointOpacity") == 0.37 and P3 not in _tiles(page)
    _changed(page, 0.37)
    ctx.close()


def test_undo_inside_a_preview_still_shows_the_proposal_and_keep_is_a_yes(server, browser):  # noqa: F811
    """The step ends on the preview's own entry: what it shows is the proposal, not a view of the user's."""
    ctx, page, mock, row, card = _two_views(server, browser)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    _entry_written(page)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 3 && history.state.azPreview", timeout=20000)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(IDX) == 2 and _tiles(page) == [P1, P3], "Undo shows the proposal again")
    page.click(KEEP)
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    assert len(mock.count("POST", "/accept")) == 1 and P3 in _tiles(page) and not page.evaluate(WHOSE)
    ctx.close()


def _discarded_with_the_change(page):
    page.click(f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED), "the user's view stands")
    assert page.evaluate(CONFIGS)[P1].get("pointOpacity") == 0.37 and P3 not in _tiles(page), "Discard brings the view from before, with their change"
    _wait(page, lambda: page.evaluate(OPACITY_IN_ADDRESS) == 0.37, "and it is written")
    _changed(page, 0.37)
    assert P3 not in _tiles(page)


def test_a_change_whose_write_outlives_the_opening_is_never_the_content_of_the_proposals_entry(server, browser):  # noqa: F811
    """The user changes a plot after Preview was pressed, before the proposal is on screen. Their view is not written under its mark, and Discard brings it back."""
    ctx, page, mock, row, card = _two_views(server, browser)
    _entry_written(page)
    page.evaluate(MARKED)
    page.evaluate(EACH_HELD)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_function("() => window.streams.length === 1", timeout=30000)      # the entry of the proposal
    page.evaluate(CHANGE, [P1, 0.37])
    page.wait_for_function("() => window.streams.length === 2", timeout=30000)      # the user's change
    page.evaluate("() => { window.allFree(); window.streams[0](); }")
    page.wait_for_selector(KEEP, timeout=60000)
    assert P3 in _tiles(page)
    page.evaluate("() => window.streams[1]()")
    _entry_written(page)
    held = page.evaluate(MARKED_VIEWS)
    assert held and all(P3 in view["layout"]["panelConfigs"] for view in held), "an entry with the proposal's mark holds the proposal"
    _discarded_with_the_change(page)
    ctx.close()


@pytest.mark.parametrize("loads", [True, False], ids=["they come", "they do not"])
def test_a_change_made_while_the_cells_of_a_proposal_load_is_kept(server, browser, loads):  # noqa: F811
    ctx, page, mock, _, _ = _two_views(server, browser)
    row = mock.propose(_doc(CHANGED, subset=FEWER), dataset=server[1])
    card = _card(page, row)
    _entry_written(page)
    cells = page.evaluate(CELLS)
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js');
        DataManager.previewSubset = async (path, subset) => ({ subset }); DataManager.clearCache(); }""")
    held, holding = [], [True]
    page.route("**/api/v1/data/subset*", lambda route: held.append(route) if holding else route.fallback())
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: held, "the cells are asked for")
    page.evaluate(CHANGE, [P1, 0.37])
    holding.clear()
    for route in held:
        route.fallback() if loads else route.fulfill(status=500, content_type="application/json", body='{"error": "test"}')
    if loads:
        page.wait_for_selector(KEEP, timeout=60000)
        _discarded_with_the_change(page)
    else:
        page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('Proposal not opened')", timeout=30000)
        _wait(page, lambda: page.evaluate(SETTLED), "the user's view stands")
        assert page.query_selector(BAR) is None and page.evaluate(CONFIGS)[P1].get("pointOpacity") == 0.37
        _wait(page, lambda: page.evaluate(OPACITY_IN_ADDRESS) == 0.37 and not page.evaluate("() => (history.state || {}).azPreview"), "their change is written, on an entry of theirs")
        _changed(page, 0.37)
    assert page.evaluate(CELLS) == cells
    ctx.close()


@pytest.mark.parametrize("at_once", [False, True], ids=["it hangs", "it goes on at once"])
def test_other_cells_chosen_while_a_proposal_opens_end_its_opening(server, browser, at_once):  # noqa: F811
    """The proposal has its entry and is not on screen yet; the user asks for the next part of the cells. That view is theirs, and no entry of the proposal's holds it."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE, subset={"n": 40, "seed": 0, "part": 0})
    page.wait_for_selector("#subset-part-next:not([disabled])", timeout=30000)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    _entry_written(page)
    at = page.evaluate(IDX)
    page.evaluate(MARKED)
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js'), own = DataManager.loadDatasets;
        const gate = new Promise((open) => { window.goOn = open; });
        DataManager.loadDatasets = async (...args) => { if ((history.state || {}).azPreview) { window.opening = true; await gate; } return own(...args); }; }""")
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_function("() => window.opening", timeout=30000)
    page.evaluate("(now) => { document.getElementById('subset-part-next').click(); if (now) window.goOn(); }", at_once)
    page.wait_for_function("() => document.getElementById('subset-part-input').value === '2'", timeout=30000)
    expect_stays(lambda: all(P3 in view["layout"]["panelConfigs"] for view in page.evaluate(MARKED_VIEWS)),
                 "an entry with the proposal's mark holds the proposal", page=page, seconds=1.5)
    page.evaluate("() => window.goOn()")
    _wait(page, lambda: page.evaluate("() => !(history.state || {}).azPreview"), "the entry is the user's")
    _wait(page, lambda: page.evaluate(SETTLED), "the user's view stands")
    assert page.query_selector(BAR) is None and P3 not in _tiles(page) and page.evaluate(IDX) > at
    _entry_written(page)
    _reloaded(page)
    page.wait_for_function("() => document.getElementById('subset-part-input').value === '2'", timeout=60000)
    assert P3 not in _tiles(page)
    ctx.close()
