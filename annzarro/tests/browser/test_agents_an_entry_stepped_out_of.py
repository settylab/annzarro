"""The browser stands on the entry of a discarded proposal while the page's step out of it is on its way. Whatever still has a view to show then, a step
that was put off or one that came during another, shows nothing of that entry.

Every wait here is held and let go by hand: the page's step out, the reading of an address, the encoding of a write.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import re

import pytest

from annzarro.tests.browser.test_agents_late_step_out import HELD_STEP, LEAVES, _land, _resize, _saved_by_itself
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, CONFIGS, FEWER, IDX, ONE, P1, P2, P3, SETTLED, STUCK, _card, _discard, _doc, _entry_written, _open, _refuse_cells, _reloaded, _sharing, _wait, browser, server)
from annzarro.tests.browser.test_agents_stuck_proposal import ZS
from annzarro.tests.browser.test_what_will_change import plot
from annzarro.tests.browser.waits import card_stood, expect_stays

BAR = "#agents-preview-bar"
KINDS = {"a plot added": CHANGED, "only a size": {P1: plot(P1, pointSize=9.37, autoPointSize=False)}}
#: the proposal's plot, or its size: no part of a longer number, as the time of a save is (29.371)
THEIRS = re.compile(re.escape(P3) + r"|(?<!\d)9\.37(?!\d)")
MARK = "() => !!(history.state || {}).azPreview"
WHOSE = "async () => (await import('/static/js/app/preview-entry.js')).onUndecidedPreview()"
#: from here: every address written without a proposal's mark, the steps that land, and each view that is on screen, every 20 ms
RECORD = """() => { window.written = []; window.steps = 0; const seen = window.seen = new Set();
    addEventListener('popstate', () => { window.steps += 1; }, true);
    for (const name of ['pushState', 'replaceState']) { const write = history[name].bind(history);
        history[name] = (state, title, url) => { if (url && !(state && state.azPreview)) window.written.push(new URL(url, location.href).href); return write(state, title, url); }; }
    setInterval(() => seen.add(JSON.stringify(window.sessionManager.captureView().layout)), 20); }"""
#: what is encoded ('CompressionStream') or read ('DecompressionStream') from now waits for `letGo`
HOLD = """(name) => { const Own = window[name]; let open; const gate = new Promise((r) => { open = r; }); window.held = false;
    window.letGo = () => { window[name] = Own; open(); };
    window[name] = function (format) { window.held = true; const c = new Own(format);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""
CHANGE = """(opacity) => { window.PanelManager.getPanel('%s').updateConfig({ pointOpacity: opacity, autoPointOpacity: false });
    document.dispatchEvent(new Event('change', { bubbles: true })); }""" % P1
#: the entry on screen: its place, whether it is marked as a proposal's, and the view in its address, all of one moment
HERE = """async () => { const at = (history.state || {}).azIdx, marked = !!(history.state || {}).azPreview, href = location.href;
    const deep = await import('/static/js/utils/deeplink.js'), parts = deep.parseDeepLinkLocation(new URL(href));
    return { at, marked, view: parts && parts.payload ? await deep.decodeViewPayload(parts.payload) : null }; }"""
WRITTEN = """async () => { const deep = await import('/static/js/utils/deeplink.js'), views = [];
    for (const url of window.written || []) { const parts = deep.parseDeepLinkLocation(new URL(url)); views.push(parts && parts.payload ? await deep.decodeViewPayload(parts.payload) : null); }
    return views; }"""


def _discarded(server, browser, kind):  # noqa: F811
    """Entry 0, a plot closed by the user (1), a proposal (2) and its Discard, which has ended: the page is on 1 and the view is theirs."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)})
    page.click(f".tile[data-tile-id='{P2}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    row = mock.propose(_doc(KINDS[kind]), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    _wait(page, lambda: page.evaluate(MARK) and page.evaluate(IDX) == 2, "the proposal has its entry")
    _discard(page)
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(IDX) == 1, "the user's view is back")
    _entry_written(page)
    page.evaluate(RECORD)
    return ctx, page, mock


def _step(page, way):
    """A step by the browser's own button, as far as its landing."""
    steps = page.evaluate("() => window.steps")
    page.evaluate(f"() => history.{way}()")
    page.wait_for_function("(n) => window.steps > n", arg=steps)


def _onto_the_proposals_entry(page):
    """The browser's Forward: the page asks for its step out at once, and that is held."""
    page.evaluate(f"() => {{ {HELD_STEP} }}")
    page.evaluate("() => history.forward()")
    page.wait_for_function("() => window.landTheStep", timeout=20000)      # the page stops that landing: nobody else hears of it
    assert page.evaluate(MARK) and page.evaluate(IDX) == 2


def _a_step_during_another(page):
    """Back, whose address is slow to read, and Forward: that one is taken when the first has ended."""
    page.evaluate(HOLD, "DecompressionStream")
    _step(page, "back")
    page.wait_for_function("() => window.held")
    _step(page, "forward")


def _a_step_put_off(page):
    """Back twice over a change whose write is slow: each time the page steps forward again, and shows the entry once the write has ended."""
    page.evaluate(HOLD, "CompressionStream")
    page.evaluate(CHANGE, 0.41)
    page.wait_for_function("() => window.held")
    for _ in range(2):
        steps = page.evaluate("() => window.steps")
        page.evaluate("() => history.back()")
        page.wait_for_function("(n) => window.steps === n + 2", arg=steps)
    assert page.evaluate(IDX) == 1


def _theirs(page, mock, since):
    """Where the proposal is, or was, held or shown as the user's view."""
    places = [("on screen", [json.loads(view) for view in page.evaluate("() => [...(window.seen || [])]")]), *((name, held) for name, held in page.evaluate(LEAVES).items() if name != "address"),
              *(("an entry", view) for view in page.evaluate(WRITTEN)), *(("upload", view) for view in mock.views[since:])]
    here = page.evaluate(HERE)      # the mark and the address of one moment: the page may step on between two readings
    if not here["marked"]:      # else the entry is the proposal's still
        places.append((f"address (entry {here['at']})", here["view"]))
    return sorted({name for name, held in places if THEIRS.search(json.dumps(held))})


@pytest.mark.parametrize("still", [_a_step_during_another, _a_step_put_off], ids=["a step during another", "a step put off"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_view_still_to_be_shown_is_not_the_proposals(server, browser, kind, still):  # noqa: F811
    ctx, page, mock = _discarded(server, browser, kind)
    since = len(mock.views)
    still(page)
    _onto_the_proposals_entry(page)
    page.evaluate("() => window.letGo()")

    def none():
        found = _theirs(page, mock, since)
        assert not found, f"undecided: {page.evaluate(WHOSE)}, settled: {page.evaluate(SETTLED)}, the proposal is held as the user's: {found}"
        return True
    expect_stays(none, "nothing of the proposal is the user's", page=page, seconds=4.0)
    _land(page)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(IDX) == 1, "the user's view stands")
    assert not page.query_selector(f".tile[data-tile-id='{P2}']"), "it is the view of the entry"
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    assert _theirs(page, mock, since) == []
    _reloaded(page)
    _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
    assert _theirs(page, mock, since) == []
    ctx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_a_proposal_on_screen_is_not_written_onto_the_entry_of_another(server, browser, kind):  # noqa: F811
    """The first is discarded. While the next opens a Forward lands on the entry of the first, and the page's steps out are late: what is written there is still a proposal's."""
    _, a, _ = server
    ctx, page, mock = _discarded(server, browser, kind)
    since = len(mock.views)
    row = mock.propose(_doc(KINDS[kind]), dataset=a)
    page.wait_for_selector(f"{_card(page, row)} button:has-text('Preview')")
    card_stood(page)
    page.evaluate(HOLD, "CompressionStream")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_function("() => window.held", timeout=30000)      # its entry is about to be written
    _onto_the_proposals_entry(page)
    page.evaluate("() => window.letGo()")
    page.wait_for_function(f"() => ({IDX})() === 3", timeout=30000)
    page.wait_for_selector(f"{BAR} button:has-text('Keep')", timeout=60000)
    assert page.evaluate("() => history.state.azPreview.back") == 1, "the way back is to the user's entry"
    page.evaluate(f"() => {{ const land = window.landTheStep; {HELD_STEP} land(); }}")      # the step out: the first one's entry, and one more is asked for
    page.wait_for_function(f"() => ({IDX})() === 2", timeout=20000)
    page.evaluate(CHANGE, 0.41)      # in the proposal on screen
    page.wait_for_function(f"() => ({IDX})() === 3", timeout=20000)
    assert page.evaluate(MARK), "the change has an entry, and it is the proposal's"
    assert not THEIRS.search(json.dumps(page.evaluate(WRITTEN))), "no entry without its mark holds it"
    page.evaluate("() => window.landTheStep()")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(IDX) == 1, "the user's view stands")
    page.evaluate("() => window.seen.clear()")
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    assert _theirs(page, mock, since) == []
    _reloaded(page)
    _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
    assert _theirs(page, mock, since) == []
    ctx.close()


SIZE = "() => window.sessionManager.captureView().layout.panelConfigs['%s'].pointSize" % P1


def _previewed(page, mock, dataset, size, subset):
    row = mock.propose(_doc({P1: plot(P1, pointSize=size, autoPointSize=False)}, subset=subset), dataset=dataset)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    _wait(page, lambda: page.evaluate(SIZE) == size, "the proposal is on screen")
    _entry_written(page)


def test_a_change_in_a_proposal_that_could_not_be_left_is_not_the_users_on_the_entry_of_a_kept_one(server, browser):  # noqa: F811
    """The first is kept, and Undo goes back to its first entry, which has its mark still. The next is discarded there, and the view before does not load."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, {**ONE, P2: plot(P2)}, subset=ZS)
    page.click(f".tile[data-tile-id='{P2}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    _entry_written(page)
    _previewed(page, mock, a, 9.37, ZS)
    page.evaluate(CHANGE, 0.41)
    page.wait_for_function(f"() => ({IDX})() === 3", timeout=20000)
    _entry_written(page)
    page.click(f"{BAR} button:has-text('Keep')")
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED), "kept")
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(IDX) == 2, "Undo has ended")
    page.evaluate(RECORD)
    _previewed(page, mock, a, 7.77, FEWER)
    _refuse_cells(page)
    _discard(page)
    page.wait_for_selector(STUCK, timeout=30000)
    page.evaluate(CHANGE, 0.55)
    _wait(page, lambda: page.evaluate(CONFIGS)[P1].get("pointOpacity") == 0.55, "the change is on screen")
    page.wait_for_function(f"() => ({IDX})() === 3", timeout=20000)
    assert page.evaluate(MARK), "what is on screen is the proposal's, and so is its entry"
    assert not re.search(r"(?<!\d)7\.77(?!\d)", json.dumps(page.evaluate(WRITTEN))), "no entry without its mark holds it"
    page.unroute("**/api/v1/data/subset*")
    _reloaded(page)
    _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
    assert page.evaluate(SIZE) == 9.37 and page.query_selector(BAR) is None, "the user's view, with what they kept"
    ctx.close()
