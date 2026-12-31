"""A proposal previewed while a Back of the user's is on its way: the view they went back to wins, whichever they pressed first.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os
import time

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
#: the page's first write of its address waits until `write()`, for the reason the page itself has: panels that are still drawn. The history alone is told so.
#: Answers with the address
FIRST_WRITE_WAITS = """() => { const session = window.sessionManager, marker = session.restoreMarker, asks = () => new Error().stack.split('\\n')[3].includes('/view-history.js');
    session.restoreMarker = () => (asks() ? { ...(marker() || {}), hold: 1 } : marker()); window.write = () => { session.restoreMarker = marker; }; return location.href; }"""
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


#: the part of the cells by the box and by the address, and the cells that each plot has drawn, by their names: all read in one moment, the address decoded after it.
#: A proposal that names no cells has an entry without them until its load ends; an address read before the plots could be that of the entry before
PARTS = """async () => { const deep = await import('/static/js/utils/deeplink.js'), drawn = {};
    for (const tile of document.querySelectorAll('.tile[data-tile-id]')) { const plot = tile.querySelector('.js-plotly-plot'); if (!plot || !plot.data) continue;
        drawn[tile.dataset.tileId] = [...new Set(plot.data.flatMap((t) => Array.from(t.customdata || [])).map((c) => String(Array.isArray(c) ? c[0] : c)))].sort().join(); }
    const box = document.getElementById('subset-part-input').value, link = deep.parseDeepLinkLocation(new URL(location.href));
    const { subset } = await deep.decodeViewPayload(link.payload);
    return { box, address: subset ? subset.part || 0 : null, drawn }; }"""


def _part_stands(page, part, plots, cells, why):
    """Box, address and every plot are of one part of 40 cells: those drawn are ``cells``, or, where none are given, the same in all plots; returns them.
    A plot that stays is drawn anew some time after a step and is not there for a moment: that is no other cells, and at the end every plot is there. A red tells its last looks."""
    looks, stood, began = [], [], time.monotonic()

    def look():
        now = page.evaluate(PARTS)
        looks.append((round(time.monotonic() - began, 2), now["box"], now["address"], {k: (len(v.split(",")), v[:24]) for k, v in now["drawn"].items()}))
        return now, {v for v in now["drawn"].values() if v}

    def right(now, drawn):
        return len(drawn) <= 1 and all(len(one.split(",")) == 40 for one in drawn) and now["box"] == str(part + 1) and now["address"] == part and (cells is None or drawn <= {cells})

    def stands():
        now, drawn = look()
        stood[:] = drawn if sorted(now["drawn"]) == plots and all(now["drawn"].values()) and right(now, drawn) else []
        return bool(stood)
    try:
        _wait(page, stands, why, timeout=30.0)
        expect_stays(lambda: right(*look()), "nothing late puts other cells under it", page=page, seconds=1.5)
        _wait(page, stands, f"{why}, and every plot is there at the end", timeout=30.0)
    except AssertionError as error:
        raise AssertionError(f"{error}: the last looks (s, box, address, cells of each plot): {looks[-8:]}") from None
    return stood[0]      # of the last look that stood: a new one may meet a plot that is drawn anew


@pytest.mark.parametrize("cells", ["stand", "are asked for", "are still read"])
@pytest.mark.parametrize("how, leaves", [("Preview", "Undo"), ("Preview", "Discard"), ("Accept", "Undo")])
def test_a_proposal_that_waits_comes_on_the_cells_the_user_chose_last(server, browser, how, leaves, cells):  # noqa: F811
    """The page asks for the list of datasets before the proposal has an entry: on the open dataset with the same cells, nothing is waited for between that entry and
    its arrival. The user pressed for both: the next part of the cells, chosen meanwhile, has an entry of theirs, and the proposal comes behind it, on those cells."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE, subset={"n": 40, "seed": 0, "part": 0})
    page.wait_for_selector("#subset-part-next:not([disabled])", timeout=30000)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    _entry_written(page)
    at, first = page.evaluate(IDX), _part_stands(page, 0, [P1], None, "part 1")
    page.evaluate(MARKED)
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js'), own = DataManager.loadDatasets;
        const gate = new Promise((open) => { window.goOn = open; });
        DataManager.loadDatasets = async (...args) => { window.opening = true; await gate; return own(...args); }; }""")
    page.click(f"{card} button:has-text('{how}')")
    page.wait_for_function("() => window.opening", timeout=30000)
    assert page.evaluate(IDX) == at and not page.evaluate("() => window.marked.length"), "the case: the proposal has no entry yet"
    held, holding = [], [cells == "are still read"]
    page.route("**/api/v1/data/subset*", lambda route: held.append(route) if holding[0] else route.fallback())
    page.press("#subset-part-next", "Enter")
    theirs = _part_stands(page, 1, [P1], None, "their cells") if cells == "stand" else None
    if cells == "stand":
        assert theirs != first
    elif cells == "are still read":
        _wait(page, lambda: held, "their cells are read")
    page.evaluate("() => window.goOn()")
    if cells == "are still read":
        _wait(page, lambda: page.evaluate(IDX) == at + 2, "the proposal has its entry, behind theirs", timeout=30.0)
        holding[0] = False
        for route in held:
            route.fallback()
    if how == "Preview":
        page.wait_for_selector(KEEP, timeout=60000)
    second = _part_stands(page, 1, [P1, P3], theirs, "the proposal, on their cells")
    assert second != first and page.evaluate(IDX) == at + 2
    assert all(P3 in view["layout"]["panelConfigs"] for view in page.evaluate(MARKED_VIEWS)), "an entry with the proposal's mark holds the proposal"
    if how == "Accept":
        _entry_written(page)
        _reloaded(page)
        _part_stands(page, 1, [P1, P3], second, "the same after a reload")
    page.click("#view-undo" if leaves == "Undo" else f"{BAR} button:has-text('Discard')")
    _part_stands(page, 1, [P1], second, "their cells, without the proposal")
    assert page.query_selector(BAR) is None and page.evaluate(CONFIGS)[P1].get("pointSize") == 3 and page.evaluate(IDX) == at + 1
    _entry_written(page)
    _reloaded(page)
    _part_stands(page, 1, [P1], second, "the same after a reload")
    page.click("#view-undo")
    _part_stands(page, 0, [P1], first, "the cells from before")
    assert page.evaluate(CONFIGS)[P1].get("pointSize") == 3 and page.evaluate(IDX) == at
    page.click("#view-redo")
    _part_stands(page, 1, [P1], second, "Redo: their cells")
    if how == "Accept":
        page.click("#view-redo")
        _part_stands(page, 1, [P1, P3], second, "Redo again: the proposal on their cells")
        assert page.evaluate(CONFIGS)[P1].get("pointSize") == 9 and page.evaluate(IDX) == at + 2
    ctx.close()


#: the plots the address holds, a closed one too, and the size of the first
IN_ADDRESS = """async (id) => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(new URL(location.href));
    const { panelConfigs } = (await deep.decodeViewPayload(link.payload)).layout; return [Object.keys(panelConfigs).sort(), panelConfigs[id].pointSize]; }"""
MARKED_NOW = "() => !!(history.state || {}).azPreview"


@pytest.mark.parametrize("left", ["Undo", "Discard"])
@pytest.mark.parametrize("spelled", ["whole path", "name"])
def test_a_proposal_that_opens_before_the_first_write_has_its_own_entry(server, browser, spelled, left):  # noqa: F811
    """As on a slow computer. The entry the page opened with stays the user's, however the link names the dataset; the proposal's is behind it, and is nobody's once it is left."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)}, dataset=a if spelled == "whole path" else os.path.basename(a))
    address = page.evaluate(FIRST_WRITE_WAITS)
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    assert page.evaluate("() => location.href") == address, "the case: nothing was written before the preview"
    page.evaluate("() => window.write()")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    assert page.evaluate(MARKED_NOW) and page.evaluate(IN_ADDRESS, P1) == [[P1, P2, P3], 9], "the entry is the proposal's"
    page.evaluate(CHANGE, [P1, 0.41])
    page.wait_for_function(f"() => ({IDX})() === 2", timeout=20000)
    assert page.evaluate(MARKED_NOW)
    if left == "Undo":
        page.click("#view-undo")
        _wait(page, lambda: page.evaluate(IDX) == 1 and page.evaluate(CONFIGS)[P1].get("pointOpacity") != 0.41, "Undo takes the change back")
        assert _tiles(page) == [P1, P3] and page.evaluate(CONFIGS)[P1]["pointSize"] == 9 and page.query_selector(BAR) is not None and page.evaluate(WHOSE), "the proposal, under its bar"
    page.click("#view-undo" if left == "Undo" else f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(IDX) == 0 and _tiles(page) == [P1, P2] and page.evaluate(SETTLED), "the user's view is there again")
    assert not page.evaluate(MARKED_NOW) and page.evaluate(IN_ADDRESS, P1) == [[P1, P2], 3] and page.evaluate(CONFIGS)[P1]["pointSize"] == 3 and not page.evaluate(WHOSE)
    assert not mock.count("POST", "/accept") and row["status"] == "pending"
    for _ in range(2):      # the second time after a reload
        page.go_forward()
        expect_stays(lambda: P3 not in _tiles(page), "Forward shows nothing of the proposal", page=page, seconds=2.0)
        _wait(page, lambda: page.evaluate(IDX) == 0 and _tiles(page) == [P1, P2] and page.evaluate(SETTLED), "it is stepped out of")
        _reloaded(page)
    ctx.close()


@pytest.mark.parametrize("left", ["Back", "Discard"])
@pytest.mark.parametrize("opened", ["a link with a view", "the dataset alone"])
def test_the_view_the_page_opened_with_is_never_taken_from_a_proposal(server, browser, opened, left):  # noqa: F811
    """Preview is pressed while a panel is still built, or there is none, so the page has not seen the view it opened with; the next thing the user does is in the proposal."""
    _, a, _ = server
    mock = _sharing(a)
    name, mine = os.path.basename(a), [P1, P2] if opened == "a link with a view" else []
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)} if mine else {}, dataset=name)
    page.evaluate(FIRST_WRITE_WAITS)
    page.evaluate("() => { const row = document.createElement('i'); row.id = 'built'; row.dataset.axisControls = 'loading'; document.body.append(row); }")
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    page.evaluate("() => document.getElementById('built').remove()")
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")      # a press, which the page notes before what it changes
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", state="detached")
    page.evaluate("() => window.write()")
    page.wait_for_function(f"() => ({IDX})() > 0", timeout=20000)
    assert page.evaluate(MARKED_NOW) and page.evaluate(WHOSE)
    if left == "Back":
        page.evaluate(f"() => history.go(-({IDX})())")
    else:
        page.click(f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    for _ in range(2):      # the second time after a reload
        _wait(page, lambda: page.evaluate(IDX) == 0 and _tiles(page) == mine and page.evaluate(SETTLED), "the first entry shows what the page opened with")
        assert not page.evaluate(MARKED_NOW) and not page.evaluate(WHOSE) and P3 not in page.evaluate(CONFIGS)
        _reloaded(page)
    ctx.close()


def test_a_preview_pressed_while_the_page_loads_is_refused_with_a_word(server, browser):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    page.evaluate(FIRST_WRITE_WAITS.replace("asks()", "true"))      # panels are still drawn, and the whole page knows
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#notification-container :text('The page is still loading')", timeout=20000)
    assert page.query_selector(BAR) is None and _tiles(page) == [P1] and not page.evaluate(WHOSE)
    page.evaluate("() => window.write()")
    page.wait_for_function("() => (history.state || {}).azPage", timeout=20000)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    assert P3 in _tiles(page) and page.evaluate(MARKED_NOW)
    ctx.close()


def test_a_preview_keeps_its_entry_when_the_dataset_gets_another_name(server, browser):  # noqa: F811
    """The address names a dataset by the listing, which is read again while the preview is on screen."""
    ctx, page, _, _, card = _two_views(server, browser)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    _entry_written(page)

    def listing(route):
        answer = route.fetch()
        rows = answer.json()
        for one in rows if isinstance(rows, list) else rows["datasets"]:
            one["rel_path"] = "renamed/" + os.path.basename(one["path"])
        route.fulfill(response=answer, json=rows)
    page.route("**/api/v1/datasets", listing)
    page.route("**/api/v1/datasets?*", listing)
    page.evaluate("() => document.getElementById('refresh-dataset').click()")
    page.wait_for_function("() => decodeURIComponent(location.search).includes('renamed/')", timeout=60000)
    page.evaluate(CHANGE, [P1, 0.41])
    _wait(page, lambda: page.evaluate(OPACITY_IN_ADDRESS) == 0.41, "the change is written", timeout=20.0)
    assert page.evaluate(MARKED_NOW) and page.evaluate(WHOSE) and page.query_selector(BAR) is not None
    page.click(f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view stands")
    assert not page.evaluate(MARKED_NOW) and not page.evaluate(WHOSE) and P3 not in page.evaluate(CONFIGS)
    ctx.close()


@pytest.mark.parametrize("undos", [1, 2])
def test_undo_between_the_users_changes_in_a_proposal_that_is_the_view_on_screen(server, browser, undos):  # noqa: F811
    """Such a preview has no entry of its own where it opens before the page has written its address for the first time, as on a slow computer; what the user
    changes in it has. One Undo stays inside it, and Keep is a yes; two leave it."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)})
    address = page.evaluate(FIRST_WRITE_WAITS)
    row = mock.propose({"view": page.evaluate("async () => (await import('/static/js/session-manager.js')).SessionManager.captureView()")}, dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    assert page.evaluate("() => location.href") == address, "the case: nothing was written before the preview"
    # released, looked at and changed in one go: the page writes within half a second of the release, and then the preview has an entry of its own first
    at = page.evaluate("""([id, value]) => { window.write(); const at = [(history.state || {}).azIdx || 0, !!(history.state || {}).azPreview]; (CHANGE)([id, value]); return at; }""".replace("CHANGE", CHANGE), [P1, 0.41])
    assert at == [0, False], "no entry of its own"
    page.wait_for_function(f"() => ({IDX})() === 1 && history.state.azPreview", timeout=20000)
    page.click(f".tile[data-tile-id='{P2}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 2 && history.state.azPreview", timeout=20000)
    for at in range(1, undos + 1):
        page.click("#view-undo")
        _wait(page, lambda: page.evaluate(IDX) == 2 - at and _tiles(page) == [P1, P2], "Undo has landed")  # noqa: B023
    if undos == 1:
        expect_stays(lambda: page.query_selector(KEEP) is not None, "the proposal is still on screen", page=page, seconds=1.0)
        page.click(KEEP)
        page.wait_for_selector(BAR, state="detached", timeout=30000)
        assert len(mock.count("POST", "/accept")) == 1 and page.evaluate(CONFIGS)[P1].get("pointOpacity") == 0.41
    else:
        page.wait_for_selector(BAR, state="detached", timeout=30000)
        assert not mock.count("POST", "/accept") and row["status"] == "pending" and page.evaluate(CONFIGS)[P1].get("pointOpacity") != 0.41
    ctx.close()


def test_a_step_that_lands_elsewhere_while_the_page_steps_out_is_shown(server, browser):  # noqa: F811
    """Forward meets the entry of a discarded proposal, and the user goes back two entries before the step out lands: each entry reached from there on shows its own view."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)})
    _entry_written(page)
    page.evaluate(CHANGE, [P1, 0.3])
    _wait(page, lambda: page.evaluate(IDX) == 1 and page.evaluate(WRITTEN, P1) == 0.3, "a change in an entry of its own")
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=a))} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    page.wait_for_function(f"() => ({IDX})() === 2", timeout=20000)
    page.click(f"{BAR} button:has-text('Discard')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(IDX) == 1 and _tiles(page) == [P1, P2] and page.evaluate(SETTLED), "the user's view is there again")
    page.evaluate("""() => { const { go } = history, at = navigation.currentEntry.index, { key } = navigation.entries()[at], first = navigation.entries()[at - 1].key;
        history.go = () => { window.land = () => { history.go = go; navigation.traverseTo(key); }; };
        window.toTheFirst = () => { navigation.traverseTo(first); }; }""")
    page.go_forward()
    page.wait_for_function("() => window.land", timeout=20000)

    def shown(at, why):
        _wait(page, lambda: page.evaluate(IDX) == at and page.evaluate(SETTLED) and _tiles(page) == [P1, P2]
              and (page.evaluate(CONFIGS)[P1].get("pointOpacity") == 0.3) == (at == 1), why)

    page.evaluate("() => window.toTheFirst()")
    shown(0, "the entry the user went to")
    page.evaluate("() => window.land()")
    shown(1, "the entry the step out lands on")
    page.click("#view-undo")
    shown(0, "and the next step as any other")
    ctx.close()
