"""The step out of a proposal's preview, on a slow machine, takes longer than the page waits for it.

After a reload the page then opens the user's own view, and nothing it saves, shares, exports or uploads holds the undecided proposal. After
Discard the proposal is on screen with its bar until the step has landed, and is not the user's view meanwhile.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    BREAK, CHANGED, FEWER, IDX, INTENT, MEND, ONE, OPENED, P1, P2, P3, SETTLED, STUCK, _card, _discard, _doc, _entry_written, _open, _open_in_uploads, _back_to, _intent_stays, _reloaded, _sharing, _start_filter_case, _tiles, _wait,
    _where, browser, server)
from annzarro.tests.browser.test_a_step_writes_nothing import CAN, HOLD, _harmless
from annzarro.tests.browser.test_back_while_a_change_is_written import HELD
from annzarro.tests.browser.test_what_will_change import plot
from annzarro.tests.browser.waits import card_stood, expect_stays
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open

#: the step out waits for the test
HELD_STEP = """const go = history.go.bind(history); history.go = (n) => { history.go = go; window.landTheStep = () => go(n); };"""
#: all that leaves the page as the user's view: the autosave and the last sessions, the set as saved and as a file, the address, the link, the plots an export finds
LEAVES = """async () => {
    const { SessionManager } = await import('/static/js/session-manager.js');
    const deep = await import('/static/js/utils/deeplink.js');
    const viewIn = async (href) => {
        const parts = href ? deep.parseDeepLinkLocation(new URL(href, location.href)) : null;
        return parts && parts.payload ? deep.decodeViewPayload(parts.payload) : null;
    };
    await SessionManager.saveToLocalStorage();
    const blobs = [];
    const make = URL.createObjectURL;
    URL.createObjectURL = (blob) => { blobs.push(blob); return make.call(URL, blob); };
    await SessionManager.downloadCurrentPanelSet('mine');
    URL.createObjectURL = make;
    return {
        stored: [{ ...localStorage }, { ...sessionStorage }],
        sessions: [SessionManager.autoRestoreCandidate(), SessionManager.lastSessions()],
        set: SessionManager.captureView(),
        file: await Promise.all(blobs.map((blob) => blob.text())),
        address: await viewIn(location.href),
        link: await viewIn(await window.annzarro.viewUrl()),
        plots: window.annzarroPlots(),
    };
}"""

#: what the page has written by itself: the address, and its autosave as stored
LEAVES_ALONE = """async () => { const deep = await import('/static/js/utils/deeplink.js'); const parts = deep.parseDeepLinkLocation(location);
    return { address: parts && parts.payload ? await deep.decodeViewPayload(parts.payload) : null,
        autosave: Object.keys(localStorage).filter((k) => k.startsWith('annzarro_autosave')).map((k) => localStorage.getItem(k)) }; }"""


def _holding(page):
    """What leaves the page with the proposal's panel in it, by name."""
    return [name for name, value in page.evaluate(LEAVES).items() if P3 in json.dumps(value)]


def _own_address(page):
    """Whether the entry on screen has the user's address: their panel alone is open, in the size they gave it. Read alone: `LEAVES` saves a file, and that is a click on the page."""
    view = page.evaluate(LEAVES_ALONE)["address"]
    if not view:
        return False
    shown = json.dumps(view["layout"]["hierarchy"])      # a closed panel has settings and no place in the layout
    return [pid for pid in (P1, P2, P3) if pid in shown] == [P1] and view["layout"]["panelConfigs"][P1]["pointSize"] == 3


def _previewed(server, browser, autosaved=True, earlier=False, came_from=None):  # noqa: F811
    """A preview on screen, of a user whose own view was uploaded and, with `autosaved`, saved. `earlier`: they closed P2 first, one step."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock, panels={**ONE, P2: plot(P2)} if earlier else ONE, came_from=came_from)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    if earlier:
        page.click(f".tile[data-tile-id='{P2}'] .tile-close")
        page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    if autosaved:
        page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    return ctx, page, mock


PREVIEW = "(s) => [...document.querySelectorAll(s + ' button')].find((b) => b.textContent.includes('Preview')).click()"
#: what the page begins to write before __pressed waits for __let at its compression, what it begins later does not; `off`: it does not begin, for the page's
#: 0.4 s of quiet do not end
WRITE_WAITS = """(off) => { const Own = window.CompressionStream, later = window.setTimeout, gate = new Promise((r) => { window.__let = () => { window.CompressionStream = Own; window.setTimeout = later; r(); }; });
    window.setTimeout = (run, ms, ...more) => later.call(window, run, off && ms > 0 && ms <= 400 && /_syncUrl/.test(String(run)) ? 60000 : ms, ...more);
    window.CompressionStream = function (f) { window.__begun = true; const c = new Own(f);
        return window.__pressed ? c : { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""


def _close_then_preview(page, card, begun=True):
    """The user closes P1 and presses Preview as soon as it can be pressed. Their change is not written yet: a slow machine is still at it (`begun`), or something
    that changes all the time has put it off, for 3 s at the most. What is still at it ends 1.5 s after the press: by then the proposal is here, and its preview waits for that."""
    at = page.evaluate(f"() => ({IDX})()")
    page.evaluate(WRITE_WAITS, not begun)
    page.evaluate("(s) => document.querySelector(s).click()", f".tile[data-tile-id='{P1}'] .tile-close")
    if begun:
        page.wait_for_function("() => window.__begun", timeout=20000)
    card_stood(page)
    was = page.evaluate("(card) => { const was = [(" + IDX + ")(), !!window.__begun]; window.__pressed = true; (" + PREVIEW + ")(card); setTimeout(window.__let, 1500); return was; }", card)
    assert was == [at, begun], "the case: their change is not written yet"


OFF = "() => ['view-undo', 'view-redo'].every((id) => document.getElementById(id).getAttribute('aria-disabled') === 'true')"
RESIZED = {P1: plot(P1, pointSize=9.37, autoPointSize=False)}      # a proposal that brings no panel: only its size tells it from the user's
SIZE = f"() => window.sessionManager.captureView().layout.panelConfigs['{P1}'].pointSize"


def _resizing(server, browser):  # noqa: F811
    """A preview of `RESIZED`, of a user whose P1 has size 3."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    page.click(f"{_card(page, mock.propose(_doc(RESIZED), dataset=a))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_function(f"() => ({SIZE})() === 9.37")
    return ctx, page, mock


def _numbers(held, panel=None):
    """The numbers in what is `held`, JSON kept as text included; with `panel` those among its settings. Never looked for as text: a save has its time, and 23:05:09.371 holds "9.37"."""
    found = set()

    def walk(value, inside):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return
        if isinstance(value, (int, float)):
            found.update([value] if inside else [])
        for key, one in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
            walk(one, inside or key == panel)
    walk(held, panel is None)
    return found


def _size_left(page, mock, since):
    """Where the proposal's size left the page as the user's."""
    return [n for n, v in page.evaluate(LEAVES).items() if 9.37 in _numbers(v)] + ["upload" for v in mock.views[since:] if 9.37 in _numbers(v)]


def _resize(page, size):
    """A change of the user's: the point size of P1."""
    page.evaluate("(size) => { window.PanelManager.getPanel('" + P1 + "').updateConfig({ pointSize: size, autoPointSize: false });"
                  " document.dispatchEvent(new Event('change', { bubbles: true })); }", size)


def _saved_by_itself(page, mock, since, panel=P1):
    """The size 4.21 of `panel` reaches the address, the autosave and an upload, with nothing pressed."""
    for place in ("address", "autosave"):
        _wait(page, lambda: 4.21 in _numbers(page.evaluate(LEAVES_ALONE)[place], panel), f"the change is in the {place}", timeout=40)
    _wait(page, lambda: any(4.21 in _numbers(v, panel) for v in mock.views[since:]), "it is uploaded", timeout=40)


def _land(page):
    at = page.evaluate(IDX)
    page.evaluate("() => window.landTheStep()")
    page.wait_for_function(f"(at) => ({IDX})() < at", arg=at)


def _reload_with_the_step_held(page, land_while_opening=False):
    before = page.evaluate("() => history.state.azPage")
    page.add_init_script(HELD_STEP)
    held, released = [], []
    if land_while_opening:
        page.route("**/api/v1/datasets*", lambda route: route.continue_() if released else held.append(route))
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    # the page has gone on without the step: it has written itself into the entry on screen, the preview's
    page.wait_for_function("(old) => !window.beforeTheReload && window.landTheStep && history.state.azPage !== old", arg=before, timeout=60000)
    if land_while_opening:
        _wait(page, lambda: held, "the page asks for the datasets")
        _land(page)
        released.append(True)
        for route in held:
            route.continue_()
    page.wait_for_function("() => window.annzarro && window.annzarro.ready", timeout=60000)
    page.evaluate(OPENED)


@pytest.mark.parametrize("change", [False, True], ids=["untouched", "changed"])
@pytest.mark.parametrize("lands", ["while the page opens", "once it is open", "never"])
def test_a_late_step_out_never_makes_the_proposal_the_users_view(server, browser, lands, change):  # noqa: F811
    ctx, page, mock = _previewed(server, browser)
    since = len(mock.views)
    _reload_with_the_step_held(page, lands == "while the page opens")
    assert P3 not in _tiles(page), "the page opened the undecided proposal"
    _wait(page, lambda: _tiles(page) == [P1], "the user's own view is on screen")
    assert _holding(page) == []
    if change:
        page.click(f".tile[data-tile-id='{P1}'] .tile-close")
        page.wait_for_selector(f".tile[data-tile-id='{P1}']", state="detached")
        assert _holding(page) == []
    if lands == "once it is open":
        _land(page)
    end = [] if change and lands != "once it is open" else [P1]      # the step shows the view before the change
    _wait(page, lambda: _tiles(page) == end, "the user's view stands")
    expect_stays(lambda: _tiles(page) == end and not _open_in_uploads(mock, P3, since), "the proposal is not the user's view", page=page, seconds=6.0)
    assert _holding(page) == []
    assert _own_address(page) or not end
    _reloaded(page)
    _wait(page, lambda: _tiles(page) == end, "a second reload opens the same view")
    assert _holding(page) == [] and not _open_in_uploads(mock, P3, since)
    assert _own_address(page) or not end
    ctx.close()


def test_without_an_autosave_the_page_opens_nothing_until_the_step_lands(server, browser):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, autosaved=False)
    page.evaluate("() => localStorage.clear()")      # the autosave and the last sessions, which would be taken instead
    since = len(mock.views)
    _reload_with_the_step_held(page)
    assert _tiles(page) == [] and _holding(page) == []
    _land(page)
    _wait(page, lambda: _tiles(page) == [P1], "the view from before the preview")
    page.evaluate("() => history.forward()")      # the preview's entry is stepped out of, as after any reload
    expect_stays(lambda: P3 not in _tiles(page) and not _open_in_uploads(mock, P3, since), "the proposal does not come back", page=page, seconds=4.0)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 0, "the user's view is still there")
    assert _holding(page) == []
    ctx.close()


@pytest.mark.parametrize("lands", ["late", "never"])
def test_a_discard_whose_step_does_not_land_leaves_the_proposal_with_its_bar(server, browser, lands):  # noqa: F811
    ctx, page, mock = _previewed(server, browser)
    since = len(mock.views)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_function("() => window.landTheStep")
    page.wait_for_selector(STUCK, timeout=20000)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")      # a change of the user's makes it no more theirs
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", state="detached")
    expect_stays(lambda: page.evaluate(SETTLED) is False and page.query_selector(STUCK) and not _open_in_uploads(mock, P3, since),
                 "the proposal is not the user's view", page=page, seconds=6.0)
    assert "sessions" not in _holding(page)
    if lands == "late":
        page.evaluate("() => window.landTheStep()")
    else:
        _discard(page)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the view before is back")
    _wait(page, lambda: _own_address(page), "the address is the user's")
    assert _holding(page) == [] and not _open_in_uploads(mock, P3, since)
    ctx.close()


@pytest.mark.parametrize("lands", ["at once", "later", "never"])
def test_discard_pressed_twice_on_a_slow_step_goes_back_one_view_only(server, browser, lands):  # noqa: F811
    """The step the first press asked for lands after the second press: both together must not pass the view before the preview."""
    ctx, page, mock = _previewed(server, browser, earlier=True)
    since = len(mock.views)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    _discard(page)
    if lands == "at once":
        page.evaluate("() => window.landTheStep()")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the view before the preview is back")
    if lands == "later":
        page.evaluate("() => window.landTheStep()")
    expect_stays(lambda: _tiles(page) == [P1] and not _open_in_uploads(mock, P3, since), "one view back, not two", page=page, seconds=6.0)
    _wait(page, lambda: page.evaluate(SETTLED) and _own_address(page), "the address is the user's")
    assert _holding(page) == []
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")      # Undo and Redo go on as ever
    _wait(page, lambda: _tiles(page) == [] and not _own_address(page), "the user's change is a step")
    page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1], "Undo returns the panel")
    page.click("#view-redo")
    _wait(page, lambda: _tiles(page) == [], "Redo reaches the user's change")
    ctx.close()


def test_undo_before_discards_step_has_landed_goes_no_step_further(server, browser):  # noqa: F811
    """Undo is there only once the user's view is back: with both steps the tab would leave AnnZarro."""
    ctx, page, _ = _previewed(server, browser)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_function("() => window.landTheStep")
    at = page.evaluate(IDX)
    page.wait_for_function(OFF)
    page.click("#view-undo", force=True)
    page.keyboard.press("Control+z")
    page.evaluate("async () => { const { proposalHost } = await import('/static/js/app/proposal-host.js'); await proposalHost().written(); }")
    expect_stays(lambda: page.evaluate(IDX) == at, "Undo takes no step of its own", page=page, seconds=1.0)
    page.evaluate("() => window.landTheStep()")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the view before the preview")
    assert page.evaluate(IDX) == at - 1 and _own_address(page)
    ctx.close()


def test_undo_is_there_again_where_discards_step_never_lands(server, browser):  # noqa: F811
    """Held while the proposal is still on screen, its button off; the second Discard puts the user's view there and ends that.

    Known and not asked for here: no step has landed, so the preview's entry stays between the user's own. Once Undo has gone back past it, Redo is off
    and the browser's Forward is stepped back out: what the user did after the second Discard is in the tab's history and not reached again."""
    ctx, page, _ = _previewed(server, browser, earlier=True)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_function(OFF)
    page.wait_for_selector(STUCK, timeout=20000)
    assert page.evaluate(OFF), "Undo and Redo look off, also with the bar back: the step may still come"
    at = page.evaluate(IDX)
    page.click("#view-undo", force=True)
    page.keyboard.press("Control+z")
    expect_stays(lambda: page.evaluate(IDX) == at and P3 in _tiles(page), "they take no step", page=page, seconds=1.0)
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view is on screen")
    page.wait_for_function(CAN, arg="view-undo", timeout=20000)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    _wait(page, lambda: _tiles(page) == [] and not _own_address(page), "the user's change is a step")
    page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1], "Undo returns the panel")
    page.wait_for_function(CAN, arg="view-redo", timeout=20000)
    page.click("#view-redo")
    _wait(page, lambda: _tiles(page) == [], "Redo closes it again")
    ctx.close()


@pytest.mark.parametrize("ending", ["Revoke", "withdrawn", "Keep"])
def test_a_proposal_that_ended_is_called_closed_only_once_it_is_off_the_screen(server, browser, ending):  # noqa: F811
    """The step out of it never lands (held; a browser can lose one while the page writes its address): the proposal stays, and in no frame without its bar.
    Why it ended is said all the same, once: after a Keep that did not count above all."""
    ctx, page, mock = _previewed(server, browser, earlier=True)
    page.evaluate("() => { " + HELD_STEP + " }")
    page.evaluate(BREAK)      # nor does the view before load where the page tries again without that step, at the server's next state, whenever that comes
    page.evaluate("() => { window.__tries = 0; for (const k of Object.keys(window.whole)) { const own = window.PanelManager[k]; window.PanelManager[k] = (...args) => { window.__tries += 1; return own(...args); }; } }")
    page.evaluate("""(id) => { window.__bare = 0; window.__said = []; window.__why = window.__closed = 0; const look = () => { const on = !!document.querySelector(`.tile[data-tile-id="${id}"]`);
        if (on && !document.getElementById('agents-preview-bar')) window.__bare += 1;
        const told = [...document.querySelectorAll('.notification')].some((n) => n.textContent.includes('the preview was closed')); if (told && on) window.__said.push(on);
        requestAnimationFrame(look); }; look();
        new MutationObserver((all) => { for (const { addedNodes } of all) for (const n of addedNodes) if (n.nodeType === 1) {
                if (n.textContent.includes('The agent withdrew this proposal.')) window.__why += 1;
                if (n.textContent.includes('The agent withdrew this proposal, so the preview was closed.')) window.__closed += 1; } })
            .observe(document.body, { childList: true, subtree: true }); }""", P3)
    if ending == "Revoke":
        page.click("#btn-agents")
        show_part(page, "Agents")
        page.click(".agents-row button:has-text('Revoke')")
        page.click(".agents-row .session-card-ask button:has-text('Revoke')")
    if ending == "Keep":      # the page has not heard of it yet
        mock.proposals[-1].update(status="withdrawn", reviewing_until=None)
        page.click("#agents-preview-bar button:has-text('Keep')")
    else:
        mock.end(mock.proposals[-1]["id"], "withdrawn")
    page.wait_for_selector(STUCK, timeout=30000)
    _wait(page, lambda: page.evaluate("() => window.__why") == 1, "the user is told why")
    expect_stays(lambda: P3 in _tiles(page) and page.evaluate("() => [window.__bare, window.__said.length]") == [0, 0], "the bar stands, and nothing says that it was closed", page=page, seconds=2.0)
    if ending == "withdrawn":
        for _ in range(2):
            for shut in page.query_selector_all(".notification .notification-close"):      # one that still stands is not made anew by the same words
                shut.click()
            page.wait_for_selector(".notification", state="detached")
            tries = page.evaluate("() => window.__tries")
            mock.bump()
            _wait(page, lambda: page.evaluate("() => window.__tries") > tries, "the page tries again")
            page.wait_for_selector(f"{STUCK} button:has-text('Discard'):not([disabled])", timeout=30000)
    assert page.evaluate("() => [window.__why, window.__bare, window.__said.length]") == [1, 0, 0], "why it ended is told once, however often the page tries"
    page.evaluate(MEND)
    mock.bump()      # the page's next try gets the proposal off the screen, and then it is called closed. Discard would come too late in a browser that tries by itself
    _wait(page, lambda: page.evaluate("() => window.__closed") == 1, "the user is told that it was closed")
    assert P3 not in _tiles(page) and page.evaluate("() => window.__said.length") == 0, "said only once it is off the screen"
    expect_stays(lambda: page.evaluate("() => [window.__why, window.__closed]") == [1, 1], "each is told once", page=page, seconds=2.5)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view is on screen")
    assert page.evaluate("() => window.__bare") == 0
    ctx.close()


@pytest.mark.parametrize("earlier", [True, False], ids=["a change before the preview", "the preview is the first change"])
@pytest.mark.parametrize("order", ["lands, Undo", "Undo, lands", "a change, lands, Undo"])
def test_discards_step_lands_after_the_second_discard(server, browser, order, earlier):  # noqa: F811
    """The user's view is on screen without that step, and Undo is free. The late step counts from the entry on screen when it lands."""
    before = f"{server[0]}/static/css/agents.css"       # a tab's own empty page is no entry in every browser
    ctx, page, mock = _previewed(server, browser, earlier=earlier, came_from=before)
    since, first = len(mock.views), [P1, P2] if earlier else [P1]
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view is on screen")
    page.wait_for_function(CAN, arg="view-undo", timeout=20000)
    if order == "a change, lands, Undo":
        page.click(f".tile[data-tile-id='{P1}'] .tile-close")
        _wait(page, lambda: _tiles(page) == [] and not _own_address(page), "the user's change is a step")
        _land(page)
        _wait(page, lambda: _tiles(page) == [P1], "the late step takes it back")
        page.wait_for_function(CAN, arg="view-redo", timeout=20000)
        page.click("#view-redo")
        _wait(page, lambda: _tiles(page) == [], "Redo has it")
        page.click("#view-undo")
        _wait(page, lambda: _tiles(page) == [P1], "Undo takes it back, and no more")
    elif order == "lands, Undo":
        _land(page)
        _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "still the user's view")
        if earlier:
            page.click("#view-undo")
            _wait(page, lambda: _tiles(page) == first, "exactly one change back")
        else:
            page.wait_for_function(OFF)
    else:
        # known: the page cannot tell a step that never comes from a late one, so both steps count: one too far, and Redo or Forward has the way back
        at = page.evaluate(IDX)
        page.click("#view-undo")
        page.wait_for_function(f"(at) => ({IDX})() === at - 1", arg=at, timeout=20000)
        page.evaluate("() => setTimeout(window.landTheStep)")
        if earlier:
            _wait(page, lambda: _tiles(page) == first, "one change further back")
            page.wait_for_function(CAN, arg="view-redo", timeout=20000)
            page.click("#view-redo")
        else:
            page.wait_for_url(before, timeout=20000)
            page.go_forward()
            page.wait_for_function("() => window.annzarro && window.annzarro.ready", timeout=60000)
        _wait(page, lambda: _tiles(page) == [P1], "the way back")
    expect_stays(lambda: P3 not in _tiles(page) and not _open_in_uploads(mock, P3, since), "the proposal is not the user's view", page=page, seconds=4.0)
    assert _holding(page) == []
    ctx.close()


@pytest.mark.parametrize("shown", ["a panel more", "another size"])
def test_a_press_while_discard_draws_the_view_before_writes_nothing(server, browser, shown):  # noqa: F811
    """What is still there of the proposal is no change of the user's. Known and not asked for here: a press in the moment right after the landing, before
    the address knows that the proposal's closed panel is gone, can write the user's own view as one step more ("change the view")."""
    ctx, page, mock = (_previewed if shown == "a panel more" else _resizing)(server, browser)
    since, at, entries = len(mock.views), page.evaluate(IDX), page.evaluate("() => navigation.entries().length")
    page.evaluate(HOLD)
    _discard(page)
    page.wait_for_function("() => window.__drawn > 0", timeout=20000)
    _harmless(page)
    page.evaluate("() => window.__let()")
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(SIZE) == 3 and _tiles(page) == [P1], "the view before the preview")
    _wait(page, lambda: _own_address(page), "the address is the user's")
    expect_stays(lambda: [page.evaluate(IDX), page.evaluate("() => navigation.entries().length")] == [at - 1, entries], "no step is written for a press", page=page, seconds=5.0)
    assert _own_address(page)
    assert _holding(page) == [] and _size_left(page, mock, since) == [] and not _open_in_uploads(mock, P3, since)
    ctx.close()


def test_a_panel_that_cannot_be_taken_away_does_not_stop_the_saving(server, browser):  # noqa: F811
    """The user's view is on screen after Discard, and what they change then is saved, whatever became of the proposal's panel."""
    ctx, page, mock = _previewed(server, browser)
    page.evaluate("() => { window.PanelManager.deletePanel = () => { window.__threw = true; throw new Error('test'); }; }")
    _discard(page)
    page.wait_for_function("() => window.__threw", timeout=20000)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SIZE) == 3 and page.evaluate(SETTLED), "the user's view, and theirs again")
    since = len(mock.views)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    ctx.close()


#: the page's next step forward comes after `ms` (null: never); what the page writes into the address waits for __open
SLOW_FORWARD = """(ms) => { const real = history.forward.bind(history);
    history.forward = () => { window.__forward = 'asked'; history.forward = real; if (ms !== null) setTimeout(() => { real(); window.__forward = 'taken'; }, ms); };
    const Own = window.CompressionStream, gate = new Promise((r) => { window.__open = r; });
    window.CompressionStream = function (f) { window.__writing = true; const c = new Own(f);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""
#: for each entry of the tab whether its address holds the panel
ENTRIES_WITH = """async (id) => { const deep = await import('/static/js/utils/deeplink.js');
    return Promise.all(navigation.entries().filter((e) => e.url.includes('#view=')).map(async (e) =>
        JSON.stringify(await deep.decodeViewPayload(deep.parseDeepLinkLocation(new URL(e.url)).payload)).includes(id))); }"""


@pytest.mark.parametrize("ms", [3000, None], ids=["late", "never"])
def test_back_while_a_change_to_the_preview_is_written_leaves_the_users_entry(server, browser, ms):  # noqa: F811
    """Back on a change not yet written steps forward again. Where that step is slow the write goes on, and what it writes is still the proposal."""
    ctx, page, mock = _previewed(server, browser)
    page.wait_for_function("() => (history.state || {}).azPreview")
    _entry_written(page)
    since, at = len(mock.views), page.evaluate(IDX)
    page.evaluate(SLOW_FORWARD, ms)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    page.wait_for_function("() => window.__writing", timeout=20000)
    page.evaluate("() => { history.back(); setTimeout(window.__open, 200); }")
    page.wait_for_function("() => window.__forward === 'asked'", timeout=20000)
    if ms is not None:
        page.wait_for_function("() => window.__forward === 'taken'", timeout=20000)
    expect_stays(lambda: page.evaluate(ENTRIES_WITH, P3)[:at] == [False] * at and not _open_in_uploads(mock, P3, since),
                 "the user's entry holds the user's view", page=page, seconds=6.0)
    assert P3 not in _tiles(page) or (page.query_selector("#agents-preview-bar") and page.evaluate("() => !!history.state.azPreview"))
    assert "sessions" not in _holding(page)
    _reloaded(page)
    _wait(page, lambda: _tiles(page) == [P1], "a reload opens the user's own view")
    assert _holding(page) == [] and _own_address(page) and not _open_in_uploads(mock, P3, since)
    ctx.close()


def test_a_switch_of_dataset_whose_step_back_does_not_land_leaves_the_proposal_behind(server, browser):  # noqa: F811
    _, _, b = server
    ctx, page, mock = _previewed(server, browser)
    since = len(mock.views)
    page.evaluate("() => { " + HELD_STEP + " }")
    start_open_dataset(page, b)
    wait_for_open(page, b)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: P3 not in _tiles(page) and page.evaluate(SETTLED), "the user's panels on the other dataset")
    expect_stays(lambda: P3 not in _tiles(page) and not _open_in_uploads(mock, P3, since), "the proposal is not the user's view", page=page, seconds=6.0)
    assert _holding(page) == []
    ctx.close()


@pytest.mark.parametrize("way", ["reload", "reload, step held", "Discard", "Discard, step held", "Back"])
def test_a_proposal_that_only_changes_a_panel_is_not_the_users_view_either(server, browser, way):  # noqa: F811
    ctx, page, mock = _resizing(server, browser)
    since = len(mock.views)
    if way == "reload":
        _reloaded(page)
    elif way == "reload, step held":
        _reload_with_the_step_held(page)
    elif way == "Back":
        page.go_back()
    else:
        if way != "Discard":
            page.evaluate("() => { " + HELD_STEP + " }")
        _discard(page)
        if way != "Discard":
            page.wait_for_selector(STUCK, timeout=20000)
            assert page.evaluate(SETTLED) is False and "sessions" not in _size_left(page, mock, since)
            _discard(page)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(SIZE) == 3 and _own_address(page), "the user's size is back")
    expect_stays(lambda: page.evaluate(SIZE) == 3, "no late step brings the proposal's size back", page=page, seconds=4.0)
    assert _size_left(page, mock, since) == []
    ctx.close()


def test_the_time_of_a_save_is_no_size(server, browser):  # noqa: F811
    """The clock holds the characters of both sizes these tests look for, the proposal's and the user's next."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    for time, size in (("23:11:39.372", 9.37), ("23:11:34.213", 4.21)):
        page.evaluate("(time) => { Date.prototype.toISOString = () => `2026-01-01T${time}Z`; }", time)
        assert _size_left(page, mock, 0) == []
        saved = page.evaluate(LEAVES_ALONE)["autosave"]
        assert str(size) in json.dumps(saved) and size not in _numbers(saved) and 3 in _numbers(saved, P1), "the case: the time has it, and no panel"
    _resize(page, 4.21)
    _saved_by_itself(page, mock, 0)
    ctx.close()


def test_a_size_that_is_kept_is_in_each_place(server, browser):  # noqa: F811
    ctx, page, mock = _resizing(server, browser)
    since = len(mock.views)
    page.click("#agents-preview-bar button:has-text('Keep')")
    want = {"stored", "sessions", "set", "file", "address", "link", "upload"}
    _wait(page, lambda: want <= set(_size_left(page, mock, since)), "each place holds the kept size", timeout=40)
    ctx.close()


@pytest.mark.parametrize("way", ["Discard", "Back", "reload"])
def test_the_users_change_just_before_preview_is_theirs(server, browser, way):  # noqa: F811
    """It is not written yet when Preview is pressed, and an earlier preview on the dataset has been left: it is written as the user's own step."""
    ctx, page, mock = _previewed(server, browser, earlier=True)
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the first preview is over")
    row = mock.propose(_doc(CHANGED), dataset=server[1])
    card = _card(page, row)
    card_stood(page)
    _close_then_preview(page, card)
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    if way == "Discard":
        _discard(page)
    elif way == "Back":
        page.go_back()
    else:
        _reloaded(page)
    _wait(page, lambda: _tiles(page) == [] and page.evaluate(SETTLED), "the user's change stands")
    assert _holding(page) == []
    page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1], "Undo takes that change back, and no more")
    ctx.close()


#: the size a plot has, on screen or closed, and whether its panel is open
SIZE_OF = "(id) => { const p = window.PanelManager.getPanel(id); return p ? [p.getConfig().pointSize, window.PanelManager.getActivePanels().includes(p)] : null; }"


@pytest.mark.parametrize("way", ["Discard", "Back", "a stop"])
@pytest.mark.parametrize("when", ["at once", "later", "at once after a reload"])
@pytest.mark.parametrize("had, theirs, subset", [([P1], {}, {}), ([P1, P2], {}, {}), ([P1], {"subset": {"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["z"]}]}}, {}), ([P1], {}, {"subset": FEWER})],
                         ids=["the only plot", "one of two", "the only plot, with a filter", "the only plot, the proposal has cells of its own"])
def test_a_plot_closed_before_preview_is_one_entry_and_stays_closed_as_the_user_had_it(server, browser, had, theirs, subset, when, way):  # noqa: F811
    """The proposal opens that very plot in another size. However it is left, the user's own size is the closed plot's, also after a reload."""
    a = server[1]
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a], see_view=True)]
    ctx, page = _open(browser, server, mock, panels={pid: {**ONE, P2: plot(P2)}[pid] for pid in had}, **theirs)
    _wait(page, lambda: len(mock.views) > 0 and _tiles(page) == had and page.evaluate(SETTLED), "the user's own view stands")
    _entry_written(page)
    first = page.evaluate(f"() => ({IDX})()")
    row = mock.propose(_doc(CHANGED, **subset), dataset=a)
    if when == "at once after a reload":      # the page has made no entry itself yet
        _reloaded(page)
        _wait(page, lambda: _tiles(page) == had and page.evaluate(SETTLED) and page.evaluate("async () => (await import('/static/js/app/proposal-host.js')).proposalHost().recorded()"), "the page is open again")
        assert page.evaluate(f"() => ({IDX})()") == first
    card = _card(page, row)
    card_stood(page)
    if when == "later":
        page.evaluate("(s) => document.querySelector(s).click()", f".tile[data-tile-id='{P1}'] .tile-close")
        _wait(page, lambda: page.evaluate(f"() => ({IDX})()") == first + 1 and page.evaluate(SETTLED), "it has its entry")
        card_stood(page)
        page.evaluate(PREVIEW, card)
    else:
        _close_then_preview(page, card, begun=when != "at once")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    if way == "Back":
        page.go_back()
    elif way == "Discard":
        _discard(page)
    else:
        if not page.query_selector("#agents-panel:not([hidden])"):
            page.click("#btn-agents")
        show_part(page, "Agents")
        page.click(".agents-row button:has-text('Revoke')")
        page.click(".agents-row .session-card-ask button:has-text('Revoke')")
        mock.end(row["id"], "withdrawn")
    rest = [pid for pid in had if pid != P1]
    _wait(page, lambda: _tiles(page) == rest and page.evaluate(SETTLED), "the user's change stands")
    expect_stays(lambda: page.evaluate(f"() => ({IDX})()") == first + 1 and page.evaluate(SIZE_OF, P1) == [3, False], "one entry, and the closed plot is the user's", page=page, seconds=2.0)
    assert page.evaluate(LEAVES_ALONE)["address"]["layout"]["panelConfigs"][P1]["pointSize"] == 3, "in its entry as well"
    page.go_back()
    _wait(page, lambda: _tiles(page) == had and page.evaluate(SETTLED), "to")
    page.go_forward()
    _wait(page, lambda: _tiles(page) == rest and page.evaluate(SETTLED), "and fro")
    expect_stays(lambda: page.evaluate(SIZE_OF, P1) == [3, False] and page.evaluate(LEAVES_ALONE)["address"]["layout"]["panelConfigs"][P1]["pointSize"] == 3, "still theirs", page=page, seconds=2.0)
    page.keyboard.press("Shift")      # an act of theirs: what changes without one just after a step is part of that step
    page.evaluate("(id) => window.PanelManager.reopenClosedPanel(id)", P1)
    _wait(page, lambda: page.evaluate(SIZE_OF, P1) == [3, True] and page.evaluate(f"() => ({IDX})()") == first + 2, "opened again it is as they had it")
    page.go_back()
    _wait(page, lambda: _tiles(page) == rest and page.evaluate(f"() => ({IDX})()") == first + 1, "closed")
    page.go_back()
    _wait(page, lambda: _tiles(page) == had and page.evaluate(SIZE_OF, P1) == [3, True] and page.evaluate(f"() => ({IDX})()") == first, "one step brings it back")
    ctx.close()


@pytest.mark.parametrize("way", ["Discard", "Back"])
def test_a_size_changed_before_preview_is_one_entry_and_one_undo(server, browser, way):  # noqa: F811
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, panels=ONE)
    _wait(page, lambda: len(mock.views) > 0 and page.evaluate(SETTLED), "the user's own view stands")
    _entry_written(page)
    first = page.evaluate(f"() => ({IDX})()")
    _resize(page, 4.21)
    _wait(page, lambda: page.evaluate(f"() => ({IDX})()") == first + 1 and page.evaluate(SETTLED), "it has its entry")
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a))
    card_stood(page)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    page.wait_for_selector("#agents-preview-bar")
    if way == "Back":
        page.go_back()
    else:
        _discard(page)
    try:
        _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view stands")
    except AssertionError as error:      # seen once in WebKit: the browser's Back had not moved at all
        seen = page.evaluate("""() => ({ state: history.state, length: history.length, bar: (document.getElementById('agents-preview-bar') || {}).innerText || null,
            entries: window.navigation ? [navigation.currentEntry.index, navigation.entries().length] : null })""")
        raise AssertionError(f"{error}: {_tiles(page)}, settled {page.evaluate(SETTLED)}, {seen}") from None
    expect_stays(lambda: page.evaluate(f"() => ({IDX})()") == first + 1 and page.evaluate(SIZE_OF, P1) == [4.21, True], "one entry, in the user's size", page=page, seconds=2.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(f"() => ({IDX})()") == first and page.evaluate(SIZE_OF, P1) == [3, True], "one Undo takes it back")
    ctx.close()


@pytest.mark.parametrize("way", ["Keep", "Discard", "Discard, step held", "Back", "reload", "reload, step held"])
def test_the_users_next_change_is_saved_without_another_press(server, browser, way):  # noqa: F811
    """The view is the user's again: what they do then is in the address, the autosave and the upload by itself."""
    ctx, page, mock = _previewed(server, browser, earlier=True)
    if way == "Keep":
        page.click("#agents-preview-bar button:has-text('Keep')")
    elif way == "Back":
        page.go_back()
    elif way == "reload":
        _reloaded(page)
    elif way == "reload, step held":
        _reload_with_the_step_held(page)
    else:
        if way != "Discard":
            page.evaluate("() => { " + HELD_STEP + " }")
        _discard(page)
        if way != "Discard":
            page.wait_for_selector(STUCK, timeout=20000)
            _discard(page)
    if not way.startswith("reload"):
        page.wait_for_selector("#agents-preview-bar", state="detached")
    if way != "Keep":
        # not before their own plot is there: until then it is the proposal's, and goes with it
        _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SIZE) == 3, "the user's view")
    since = len(mock.views)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    ctx.close()


PUSH_OUT = "() => sessionStorage.setItem('annzarro.previewsKept', JSON.stringify(Array.from({ length: 20 }, (_, i) => 'other-' + i)))"
BLOCKED = "() => { Storage.prototype.setItem = new Proxy(Storage.prototype.setItem, { apply(real, area, args) { if (area === sessionStorage) throw new Error('blocked'); return Reflect.apply(real, area, args); } }); }"


@pytest.mark.parametrize("then", ["reload", "change, reload, Undo", "storage blocked, reload"])
def test_a_kept_view_is_the_users_whatever_the_tab_remembers(server, browser, then):  # noqa: F811
    """The entry itself says so: the tab's list of kept proposals is short, and a browser may block it."""
    ctx, page, _ = _previewed(server, browser)
    if then.startswith("storage"):
        page.evaluate(BLOCKED)
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_function("() => !history.state.azPreview")
    if not then.startswith("storage"):
        page.evaluate(PUSH_OUT)
    _entry_written(page)
    at = page.evaluate(IDX)
    if then.startswith("change"):
        page.click(f".tile[data-tile-id='{P1}'] .tile-close")
        page.wait_for_function(f"(at) => ({IDX})() === at + 1", arg=at)
    _reloaded(page)
    if then.startswith("change"):
        _wait(page, lambda: _tiles(page) == [P3], "the view after the change")
        page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1, P3] and page.evaluate(IDX) == at, "the kept view")
    ctx.close()


def test_a_change_during_the_preview_is_saved_with_keep(server, browser):  # noqa: F811
    ctx, page, mock = _previewed(server, browser)
    assert "Nothing is saved until you press Keep." in page.inner_text("#agents-preview-bar")
    since = len(mock.views)
    _resize(page, 4.21)
    page.click("#agents-preview-bar button:has-text('Keep')")
    _saved_by_itself(page, mock, since)
    ctx.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_the_bar_says_what_is_not_saved_and_stays_within_the_window(server, browser, width):  # noqa: F811
    ctx, page, _ = _previewed(server, browser)
    page.set_viewport_size({"width": width, "height": 844})
    page.evaluate("() => { " + HELD_STEP + " }")
    for words in ("Nothing is saved until you press Keep.", "What you change now is not saved."):
        page.wait_for_selector(f"#agents-preview-bar:has-text('{words}')", timeout=20000)
        box = page.locator("#agents-preview-bar").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["height"] < 200, box
        for button in page.query_selector_all("#agents-preview-bar button"):
            inner = button.bounding_box()
            assert inner["x"] >= box["x"] and inner["x"] + inner["width"] <= box["x"] + box["width"], inner
        if words.startswith("Nothing"):
            _discard(page)
    ctx.close()


def test_during_a_preview_no_set_file_or_link_is_made(server, browser):  # noqa: F811
    ctx, page, _ = _previewed(server, browser)
    words = "Keep or discard the proposal first."
    for made in ("saveSession('mine')", "downloadCurrentPanelSet('mine')", "buildPanelSet('mine')"):
        assert page.evaluate("() => window.sessionManager." + made)["message"] == words
    assert page.evaluate("() => window.annzarro.viewUrl()") is None
    for title in ("No link", "Share link failed"):      # the desktop app's way, then the button: the later notice takes the place of the one before
        if title != "No link":
            page.click("#btn-share-link")
        page.wait_for_selector(f"#notification-container .notification:has-text('{title}'):has-text('{words}')")
    assert page.evaluate("async () => await window.annzarro.leave() === location.href") is False, "a window that leaves names the user's view, not the proposal's"
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: page.evaluate("async () => (await window.annzarro.viewUrl() || '').includes('#view=')"), "kept, it can be shared")
    ctx.close()


def test_what_leaves_the_page_holds_a_proposal_once_it_is_kept(server, browser):  # noqa: F811
    """The other tests look in the right places: Keep makes the proposal the user's, and each place has it."""
    ctx, page, _ = _previewed(server, browser)
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: {"stored", "sessions", "set", "file", "address", "link", "plots"} == set(_holding(page)), "each place holds the kept view")
    ctx.close()


@pytest.mark.parametrize("way", ["Discard", "Undo", "Discard pressed before too"])
def test_back_while_a_change_to_a_preview_is_written_leaves_a_way_out(server, browser, way):  # noqa: F811
    """The step forward again takes too long, and the change gets an entry of its own, the preview's: the preview goes on, with the bar it had. Where Discard
    was pressed before, the user's view is back at once, for the page stood on its entry."""
    ctx, page, mock = _resizing(server, browser)
    _entry_written(page)
    since = len(mock.views)
    page.evaluate(HELD, None)
    _resize(page, 7.77)
    page.wait_for_function("() => window.__writing", timeout=20000)
    page.evaluate("() => { history.back(); setTimeout(window.__open, 200); }")
    page.wait_for_function("() => window.__forward === 'asked'", timeout=20000)
    discard = page.locator("#agents-preview-bar button:has-text('Discard')")
    if way == "Discard pressed before too":
        discard.click()
    else:
        page.wait_for_function("() => !!(history.state || {}).azPreview", timeout=12000)      # not after the half minute a step is waited for
        assert "Nothing is saved until you press Keep." in page.inner_text("#agents-preview-bar") and discard.is_enabled() and _size_left(page, mock, since) == []
        page.locator("#view-undo:not([aria-disabled='true'])").click(timeout=5000) if way == "Undo" else discard.click()
    page.wait_for_function(f"() => ({SIZE})() === 3", timeout=30000)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    assert _size_left(page, mock, since) == [] and 7.77 not in _numbers(mock.views[since:])
    ctx.close()


def test_back_while_a_change_to_a_kept_proposal_is_written_leaves_its_filter(server, browser):  # noqa: F811
    """The step forward again never comes: the page stands on the change's own entry, not on the one the Back reached, and the kept filter goes with it."""
    ctx, page, mock, row = _start_filter_case(server, browser)
    before = page.evaluate(INTENT)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: "C" in _where(page), "Keep writes the merged filter")
    _wait(page, lambda: page.evaluate(SETTLED), "the kept view stands")
    _entry_written(page)
    merged, at = page.evaluate(INTENT), page.evaluate(IDX)
    page.evaluate(HELD, None)
    _resize(page, 7.77)
    page.wait_for_function("() => window.__writing", timeout=20000)
    page.evaluate("() => { history.back(); setTimeout(window.__open, 200); }")
    page.wait_for_function("() => window.__forward === 'asked'", timeout=20000)
    page.wait_for_function(f"(at) => ({IDX})() === at", arg=at, timeout=12000)
    _intent_stays(page, merged, "the change's own entry")
    _back_to(page, at - 1)
    _wait(page, lambda: page.evaluate(INTENT) == before, "a step back gives the filter from before the proposal")
    ctx.close()


@pytest.mark.parametrize("after", [100, 1000, 4000])
def test_after_a_plot_was_closed_the_first_press_on_preview_counts_once_it_can_be_seen(server, browser, after):  # noqa: F811
    """Closing it writes the card anew and moves Preview; where the plots move too, no press reaches the page meanwhile. Its time begins as it stands there and is free, not at the press."""
    ctx, page = _open(browser, server, mock := _sharing(server[1]), panels=ONE)
    _wait(page, lambda: len(mock.views) > 0 and _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's own view stands")
    _entry_written(page)
    preview = page.locator(f"{_card(page, mock.propose(_doc(CHANGED), dataset=server[1]))} button:has-text('Preview')")
    preview.scroll_into_view_if_needed()
    card_stood(page)
    page.evaluate("""() => { window.__free = window.__last = window.__took = 0; addEventListener('pointerdown', (e) => { if (!e.target.closest('.tile')) window.__took = performance.now() - window.__free; }, true);
        const frame = () => { const b = [...document.querySelectorAll('#agents-panel button')].find((n) => n.textContent.includes('Preview')), r = b && b.getBoundingClientRect();
            const free = r && document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b, top = r && r.top; if (!free || top !== window.__last) window.__free = performance.now(); window.__last = top;
            requestAnimationFrame(frame); }; frame(); }""")
    close = page.locator(f".tile[data-tile-id='{P1}'] .tile-close").bounding_box()
    page.mouse.click(close["x"] + close["width"] / 2, close["y"] + close["height"] / 2)
    page.wait_for_function("(ms) => !document.querySelector('.tile-container .tile[data-tile-id]') && performance.now() - window.__free >= ms", arg=after, polling="raf", timeout=20000)
    box = preview.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    if after < 600:
        assert page.evaluate("() => window.__took") < 600, "the case: too soon"
        assert page.locator(".agents-too-soon").inner_text(timeout=3000), "the page says why"
        expect_stays(lambda: page.locator("#agents-preview-bar").count() == 0, "no preview opens by it", page=page)
    else:
        page.wait_for_selector("#agents-preview-bar", timeout=15000)
    ctx.close()
