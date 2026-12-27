"""Back over a change not yet written, during a proposal: the page steps forward again, and the browser may take long for it. The proposal is not left
by that, Discard brings the user's view at once, and what was taken of the screen while the proposal was on it is not written once it has gone.

The browser's step and the encoding of a write are held here; the page's own patience with the step, 2 s, is its real one unless a test says otherwise.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import re
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.subset_menu_helpers import tick_levels
from annzarro.tests.browser.test_agents_late_step_out import HELD_STEP, LEAVES, _resize, _saved_by_itself
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, IDX, ONE, P1, P2, P3, SETTLED, STORAGE_KEY, STUCK, _card, _discard, _doc, _entry_written, _open, _reloaded, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_stuck_proposal import P4, _open_mine
from annzarro.tests.browser.test_back_while_a_change_is_written import SAVES
from annzarro.tests.browser.test_what_will_change import plot, view_of
from annzarro.tests.browser.waits import expect_stays

BAR = "#agents-preview-bar"
FINGERPRINT = "**/api/v1/data/fingerprint*"
MARK = "() => !!(history.state || {}).azPreview"
WHOSE = "async () => (await import('/static/js/app/preview-entry.js')).onUndecidedPreview()"
KINDS = {"a plot added": CHANGED, "only a size": {P1: plot(P1, pointSize=9.37, autoPointSize=False)}}

#: a change by a control, `begun`: with its write begun before Back, and Back; the page's step forward comes after `ms`, never (null), or at `landTheStep`
#: ('held'), and the page's patience with it, 2 s, then ends at `giveUp`. `written`: every address written without a proposal's mark, also one that the next
#: write replaces at once
BACK = """([ms, begun]) => { const Own = window.CompressionStream, later = window.setTimeout, real = history.forward.bind(history);
    window.written = [];
    for (const name of ['pushState', 'replaceState']) { const write = history[name].bind(history);
        history[name] = (state, title, url) => { if (url && !(state && state.azPreview)) window.written.push(new URL(url, location.href).href); return write(state, title, url); }; }
    let go, taken = false; const gate = new Promise((r) => { go = r; });
    window.CompressionStream = function (format) { taken = true; const c = new Own(format);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; };
    const land = () => { real(); window.landed = true; };
    if (ms === 'held') window.setTimeout = (fn, wait, ...rest) => { if (wait === 2000) window.giveUp = fn; return later(wait === 2000 ? () => {} : fn, wait, ...rest); };
    history.forward = () => { history.forward = real; window.setTimeout = later; window.asked = true; window.landTheStep = land; if (Number.isFinite(ms)) setTimeout(land, ms); };
    (CHANGE)(0.41);
    const back = () => { history.back(); later(() => { window.CompressionStream = Own; go(); }, 200); };
    if (!begun) { back(); return; }
    const look = setInterval(() => { if (taken) { clearInterval(look); back(); } }, 5); }"""
#: what is written from now waits for `letItWrite`
SLOW_WRITE = """() => { const Own = window.CompressionStream, gate = new Promise((r) => { window.letItWrite = () => { window.CompressionStream = Own; r(); }; });
    window.CompressionStream = function (format) { window.writing = true; const c = new Own(format);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""
#: a change on the plot of the user's, by a control
CHANGE = """(opacity) => { window.PanelManager.getPanel('%s').updateConfig({ pointOpacity: opacity, autoPointOpacity: false });
    document.dispatchEvent(new Event('change', { bubbles: true })); }""" % P1
OPACITY = f"() => window.sessionManager.captureView().layout.panelConfigs['{P1}'].pointOpacity"
LANDS = pytest.mark.parametrize("ms", [1500, None], ids=["late", "never"])
#: the proposal's plot, or its size: no part of a longer number, as the time of a save is (29.371)
THEIRS = re.compile(re.escape(P3) + r"|(?<!\d)9\.37(?!\d)")
STATE = "**/api/v1/agent/state*"
WRITTEN = """async () => { const deep = await import('/static/js/utils/deeplink.js'), views = [];
    for (const url of window.written || []) { const parts = deep.parseDeepLinkLocation(new URL(url)); views.push(parts && parts.payload ? await deep.decodeViewPayload(parts.payload) : null); }
    return views; }"""
#: far under the 15 s after which the page gives a view up
SOON = 8


def _previewed(server, browser, kind, closed=None):  # noqa: F811
    """`closed`: a plot the user closed before, a step of their own."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock, ONE if closed is None else {**ONE, closed: plot(closed)})
    if closed is not None:
        page.click(f".tile[data-tile-id='{closed}'] .tile-close")
        page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    row = mock.propose(_doc(KINDS[kind]), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    _wait(page, lambda: page.evaluate(MARK), "the proposal has its entry")
    _entry_written(page)
    return ctx, page, mock


def _of_the_proposal(page, mock, since):
    """Where the proposal is held as the user's view."""
    places = [*page.evaluate(LEAVES).items(), *(("an entry", view) for view in page.evaluate(WRITTEN)), *(("upload", view) for view in mock.views[since:])]
    texts = [(name, json.dumps(held)) for name, held in places]
    found = [(name, text, THEIRS.search(text)) for name, text in texts]
    return [f"{name}: {text[max(0, at.start() - 60):at.end() + 30]}" for name, text, at in found if at]


def _nothing_of_it(page, mock, since, seconds=4.0):
    def none():
        found = _of_the_proposal(page, mock, since)
        assert not page.evaluate(MARK) and not found, found
        return True
    expect_stays(none, "nothing of the proposal is the user's", page=page, seconds=seconds)


class Answers:
    """The page's requests of ``pattern`` wait until ``let_go``, which answers them; those after it go their way."""

    def __init__(self, page, pattern):
        self.held, self.holding = [], True
        page.route(pattern, lambda route: self.held.append(route) if self.holding else route.fallback())
        _wait(page, lambda: self.held, "the page asks")

    def let_go(self, how):
        self.holding = False
        for route in self.held:
            how(route)


def _back(page, ms, begun=True):
    page.evaluate(BACK.replace("CHANGE", CHANGE), [ms, begun])
    page.wait_for_function("() => window.asked")


def _gone(page):
    """The user's view is on screen, theirs, and soon."""
    _wait(page, lambda: not page.query_selector(BAR) and not page.evaluate(WHOSE) and not page.query_selector(f".tile[data-tile-id='{P3}']"),
          "the user's view stands", timeout=SOON)


def _is_the_users(page, mock, since):
    _wait(page, lambda: page.evaluate(SETTLED), "nothing is on its way")
    _nothing_of_it(page, mock, since)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    _reloaded(page)
    _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
    assert _of_the_proposal(page, mock, since) == []


@pytest.mark.parametrize("press", ["pointer", "key"])
@LANDS
@pytest.mark.parametrize("kind", KINDS)
def test_discard_while_the_pages_step_is_out(server, browser, kind, ms, press):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, kind)
    since = len(mock.views)
    _back(page, ms)
    if press == "pointer":
        _discard(page)
    else:
        page.focus(f"{BAR} button:has-text('Discard')")
        page.keyboard.press("Enter")
    _gone(page)
    if ms is not None:
        page.wait_for_function("() => window.landed")
    _is_the_users(page, mock, since)
    ctx.close()


@pytest.mark.parametrize("saves", [1, 2])
@pytest.mark.parametrize("kind", KINDS)
def test_a_save_while_the_pages_step_is_out_does_not_bring_back_what_back_took(server, browser, kind, saves):  # noqa: F811
    """The change goes, the proposal stays previewed on its own entry, and Discard brings the user's view."""
    ctx, page, mock = _previewed(server, browser, kind)
    since, entries = len(mock.views), "() => [navigation.entries().map((e) => e.url), navigation.currentEntry.index]"
    size = f"() => window.sessionManager.captureView().layout.panelConfigs['{P1}'].pointSize"
    before, was = page.evaluate(entries), page.evaluate(size)
    page.evaluate(SAVES, [saves, "lands", P1])
    page.wait_for_function("() => window.__forward === 'taken'")
    _wait(page, lambda: page.evaluate("() => navigation.currentEntry.index") == before[1] and page.evaluate(size) == was and page.evaluate(SETTLED), "Back took the change")
    expect_stays(lambda: page.evaluate(entries) == before and page.evaluate(MARK) and page.is_enabled(f"{BAR} button:has-text('Discard')"),
                 "the change is in no entry, and the proposal is previewed", page=page, seconds=3.0)
    _discard(page)
    _gone(page)
    _is_the_users(page, mock, since)
    ctx.close()


@LANDS
def test_a_second_change_does_not_leave_the_proposal(server, browser, ms):  # noqa: F811
    """Nor does any other act while the step is out: the bar keeps its buttons."""
    ctx, page, mock = _previewed(server, browser, "a plot added")
    since = len(mock.views)
    _back(page, ms, begun=False)
    page.evaluate(CHANGE, 0.43)
    assert page.is_enabled(f"{BAR} button:has-text('Discard')")
    # the write of that change begins 0.4 s after it, with the proposal on screen
    expect_stays(lambda: page.is_enabled(f"{BAR} button:has-text('Discard')"), "the proposal is still previewed", page=page, seconds=0.6)
    _discard(page)
    _gone(page)
    _is_the_users(page, mock, since)
    ctx.close()


def test_a_step_that_stays_out_leaves_the_proposal_on_screen_with_its_bar(server, browser):  # noqa: F811
    """Nothing took the proposal off the screen: once the page has given its step up, Discard works as before."""
    ctx, page, mock = _previewed(server, browser, "a plot added")
    since = len(mock.views)
    _back(page, None, begun=False)
    expect_stays(lambda: page.is_enabled(f"{BAR} button:has-text('Discard')"), "the proposal is still previewed", page=page, seconds=2.5)
    _discard(page)
    _gone(page)
    _is_the_users(page, mock, since)
    ctx.close()


@LANDS
@pytest.mark.parametrize("kind", KINDS)
def test_a_proposal_withdrawn_while_the_pages_step_is_out(server, browser, kind, ms):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, kind)
    state = Answers(page, STATE)
    since = len(mock.views)
    mock.end(mock.proposals[-1]["id"], "withdrawn", "The agent withdrew it.")
    _back(page, ms)
    state.let_go(lambda route: route.fallback())
    _gone(page)
    _wait(page, lambda: "The agent withdrew this proposal" in page.inner_text("#notification-container"), "the user is told why")
    assert not page.query_selector(STUCK)
    _is_the_users(page, mock, since)
    ctx.close()


def _locked(ctx, page, door):
    """Nothing is pressed in this page: Lock in another tab, or the server's next answer says that the unlock is over, or that agents are off."""
    if door == "another tab":
        other = ctx.new_page()
        other.goto(page.url.split("/?")[0] + "/static/js/utils/settle-bus.js")
        token = other.evaluate("(key) => { const held = localStorage.getItem(key); localStorage.removeItem(key); return held; }", STORAGE_KEY)
        page.bring_to_front()
        return lambda: other.evaluate("([key, held]) => localStorage.setItem(key, held)", [STORAGE_KEY, token])
    status, error = (403, "locked") if door == "the unlock is over" else (503, "state_unreadable")
    Answers(page, STATE).let_go(lambda route: route.fulfill(status=status, content_type="application/json", body=json.dumps({"error": error})))


@pytest.mark.parametrize("ends", ["the step lands", "the page gives it up"])
@pytest.mark.parametrize("kind, door", [("a plot added", "another tab"), ("only a size", "another tab"), ("a plot added", "the unlock is over"), ("a plot added", "agents are off")])
def test_a_write_that_waits_as_agents_go(server, browser, kind, door, ends):  # noqa: F811
    """The user's view comes back without a step, and it stands before the write goes on: the page's 2 s are stretched so that it does on every machine."""
    ctx, page, mock = _previewed(server, browser, kind)
    since = len(mock.views)
    _back(page, "held")
    _locked(ctx, page, door)
    _gone(page)
    page.evaluate("() => window.landTheStep()" if ends == "the step lands" else "() => window.giveUp()")
    _wait(page, lambda: page.evaluate(SETTLED), "nothing is on its way", timeout=40)
    _nothing_of_it(page, mock, since)
    _reloaded(page)
    _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
    assert _of_the_proposal(page, mock, since) == []
    ctx.close()


@pytest.mark.parametrize("begun", [True, False], ids=["a write waits", "no write"])
def test_a_step_that_lands_after_the_page_gave_it_up(server, browser, begun):  # noqa: F811
    """Nobody presses anything: the proposal is on screen with its bar, whatever the step brings, and Keep keeps what is on screen."""
    ctx, page, mock = _previewed(server, browser, "only a size")
    _back(page, 3000, begun=begun)
    page.wait_for_function("() => window.landed", timeout=20000)
    expect_stays(lambda: page.evaluate(WHOSE) and page.query_selector(BAR), "the proposal is still previewed", page=page, seconds=2.0)
    _wait(page, lambda: page.is_enabled(f"{BAR} button:has-text('Keep')"), "it can be kept")
    on_screen = page.evaluate(OPACITY)
    assert (on_screen == 0.41) == begun, on_screen
    page.click(f"{BAR} button:has-text('Keep')")
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    _wait(page, lambda: "9.37" in json.dumps(page.evaluate(LEAVES)["address"]) and not page.evaluate(MARK), "what was kept is in the address")
    assert page.evaluate(OPACITY) == on_screen
    ctx.close()


def test_discard_before_a_step_that_lands_after_the_page_gave_it_up(server, browser):  # noqa: F811
    """The step comes onto the proposal's own entry when the user's view stands already: it is stepped out of, and what they changed since is there."""
    ctx, page, mock = _previewed(server, browser, "a plot added")
    since = len(mock.views)
    _back(page, 4500, begun=False)
    expect_stays(lambda: page.is_enabled(f"{BAR} button:has-text('Discard')"), "the proposal is still previewed", page=page, seconds=2.5)
    _discard(page)
    _gone(page)
    assert not page.evaluate("() => !!window.landed"), "the step is still out"
    _resize(page, 4.21)
    page.wait_for_function("() => window.landed", timeout=20000)
    expect_stays(lambda: not page.query_selector(f".tile[data-tile-id='{P3}']"), "the proposal does not come back", page=page, seconds=3.0)
    _saved_by_itself(page, mock, since)
    assert _of_the_proposal(page, mock, since) == []
    ctx.close()


CHANGE_DATASET = ".notification-ask button[data-action='change']"


def _opened_with_other_names(server, browser):  # noqa: F811
    """A view saved with other cells; the names of its store are known, and compared, once `opening` is empty."""
    root, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    with urllib.request.urlopen(f"{root}/api/v1/data/fingerprint?dataset_path={urllib.parse.quote(a)}&wait=10") as answer:
        now = json.load(answer)

    opening = [True]

    def early(route):
        if opening:
            route.fulfill(json={**now, "status": "pending", "fingerprint": {**now["fingerprint"], "data": None}})
        else:
            route.continue_()
    page.goto("about:blank")
    page.route(FINGERPRINT, early)
    view = view_of(ONE, store={"path": a, "fp": {**now["fingerprint"], "data": "0" * 16, "cells": "0" * 16}})
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(a)}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}")
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    return ctx, page, mock, opening


def test_change_dataset_of_a_notice_waits_for_the_decision(server, browser):  # noqa: F811
    """The names of a large store are compared some seconds after it opened, and the notice then takes the view on screen to another dataset."""
    ctx, page, mock, opening = _opened_with_other_names(server, browser)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=server[1]))} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Discard'):not([disabled])", timeout=60000)
    opening.clear()      # from now the names are known
    page.wait_for_selector(CHANGE_DATASET, timeout=60000)
    page.click(CHANGE_DATASET)
    page.wait_for_selector(".notification-ask:has-text('Keep or discard the proposal first.')")
    assert not page.is_visible("#dataset-browser") and page.inner_text(".notification-ask button[data-action='keep']") == "Keep this dataset"
    _discard(page)
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    _wait(page, lambda: page.evaluate(SETTLED), "the user's view is back")
    page.click(CHANGE_DATASET)
    page.locator("#dataset-browser").wait_for(state="visible")
    ctx.close()


@LANDS
def test_keep_while_the_pages_step_is_out(server, browser, ms):  # noqa: F811
    """What was kept is the user's: the write goes on."""
    ctx, page, mock = _previewed(server, browser, "only a size")
    _back(page, ms)
    page.click(f"{BAR} button:has-text('Keep')")
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    _wait(page, lambda: page.evaluate(SETTLED), "nothing is on its way", timeout=40)
    for word in ("9.37", "0.41"):
        _wait(page, lambda: word in json.dumps(page.evaluate(LEAVES)["address"]), f"the address holds {word}")
    assert not page.evaluate(MARK)
    ctx.close()


def _apply_other_cells(page):
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    page.click("#subset-add-condition")
    page.locator("#subset-conditions .subset-condition").first.locator(".subset-col").select_option("A")
    tick_levels(page, 0, on=["z"])
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")
    page.wait_for_selector("#subset-apply", state="hidden")


@pytest.mark.parametrize("ends", ["the step lands", "the page gives it up"])
@pytest.mark.parametrize("kind", KINDS)
def test_undo_after_a_lock_never_reaches_the_proposal(server, browser, kind, ends):  # noqa: F811
    """Locked and unlocked in another tab, and the user goes on: their next change is an action of its own, saved, with nothing of the proposal behind it."""
    ctx, page, mock = _previewed(server, browser, kind)
    since = len(mock.views)
    _back(page, "held")
    unlock = _locked(ctx, page, "another tab")
    _gone(page)
    unlock()
    _resize(page, 4.21)
    page.evaluate("() => window.landTheStep()" if ends == "the step lands" else "() => window.giveUp()")
    _wait(page, lambda: page.evaluate(SETTLED), "nothing is on its way", timeout=40)
    _resize(page, 5.32)
    _wait(page, lambda: "5.32" in json.dumps(page.evaluate(LEAVES)["address"]), "the next change is written")
    assert _of_the_proposal(page, mock, since) == []
    while page.get_attribute("#view-undo", "aria-disabled") != "true":
        at = page.evaluate("() => (history.state || {}).azIdx || 0")
        page.click("#view-undo")
        page.wait_for_function("(at) => ((history.state || {}).azIdx || 0) < at", arg=at, timeout=20000)
        _wait(page, lambda: page.evaluate(SETTLED), "the step is over")
        assert not page.evaluate(MARK) and _of_the_proposal(page, mock, since) == []
    ctx.close()


def test_an_entry_for_other_cells_that_outlasts_the_proposal(server, browser):  # noqa: F811
    """No order of a user's: the page's 2 s are stretched, so that the entry waits until the user's view stands."""
    ctx, page, mock = _previewed(server, browser, "a plot added")
    since = len(mock.views)
    _back(page, "held", begun=False)
    _apply_other_cells(page)
    _discard(page)
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: not page.evaluate(WHOSE), "the user's view stands")
    page.evaluate("() => window.landTheStep()")
    _is_the_users(page, mock, since)
    ctx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_a_link_opened_while_a_change_of_the_proposal_is_being_encoded(server, browser, kind):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, kind)
    since = len(mock.views)
    page.evaluate(SLOW_WRITE)
    page.evaluate(CHANGE, 0.43)
    page.wait_for_function("() => window.writing")
    _open_mine(page, "link", server[1], panel=P4)
    page.evaluate("() => { setTimeout(window.letItWrite, 1000); }")
    _gone(page)
    page.wait_for_selector(f".tile[data-tile-id='{P4}']", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED), "nothing is on its way")
    _nothing_of_it(page, mock, since)
    ctx.close()


def test_a_set_saved_as_a_proposal_comes_does_not_hold_it(server, browser):  # noqa: F811
    """A set waits for the store's fingerprint before it takes the view: whose view that is, is asked after the wait as well."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    held = []

    def fingerprint(route):
        if "wait=0" not in route.request.url:
            held.append(route) if not held else route.continue_()
            return
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "status": "pending", "fingerprint": None})
    page.route(FINGERPRINT, fingerprint)
    _reloaded(page)
    row = mock.propose(_doc(CHANGED), dataset=a)
    preview = f"{_card(page, row)} button:has-text('Preview')"
    page.evaluate("() => { window.sessionManager.downloadCurrentPanelSet('mine').then((done) => { window.saved = done; }); }")
    _wait(page, lambda: held, "the set asks for the fingerprint")
    page.click(preview)
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", timeout=30000)
    assert page.evaluate("() => window.saved") is None
    held[0].continue_()
    page.wait_for_function("() => window.saved", timeout=30000)
    assert page.evaluate("() => window.saved.status") == "error" and "Keep or discard" in page.evaluate("() => window.saved.message")
    ctx.close()


@LANDS
@pytest.mark.parametrize("begun", [True, False], ids=["a write waits", "no write"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_second_back_while_the_pages_step_is_out_keeps_the_users_own_steps(server, browser, kind, begun, ms):  # noqa: F811
    """It leaves the proposal, with nothing pressed, and what the user did before the proposal is still an entry: on screen, or one Redo away."""
    ctx, page, mock = _previewed(server, browser, kind, closed=P2)
    since = len(mock.views)
    _back(page, ms, begun=begun)
    page.evaluate("() => { history.back(); }")
    page.wait_for_function(f"() => ({IDX})() === 0", timeout=20000)
    if ms is not None:
        page.wait_for_function("() => window.landed", timeout=20000)
    _gone(page)
    _wait(page, lambda: page.evaluate(SETTLED), "nothing is on its way")
    _nothing_of_it(page, mock, since)
    if ms is None:
        assert _tiles(page) == sorted([P1, P2])
        page.click("#view-redo")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 1, "the plot is closed again")
    _reloaded(page)
    _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
    assert _tiles(page) == [P1] and _of_the_proposal(page, mock, since) == []
    ctx.close()


#: every address written without a mark is noted, and the page's step over a discarded preview waits for `landTheStep`
STEP_OVER = """() => { window.written = [];
    for (const name of ['pushState', 'replaceState']) { const write = history[name].bind(history);
        history[name] = (state, title, url) => { if (url && !(state && state.azPreview)) window.written.push(new URL(url, location.href).href); return write(state, title, url); }; }
    const go = history.go.bind(history);
    history.go = (n) => { if (n < 2) return go(n); window.asked = n; window.landTheStep = () => { history.go = go; go(n); }; }; }"""


@pytest.mark.parametrize("begun", [True, False], ids=["a write waits", "no write"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_pages_step_after_a_second_back_ends_on_a_discarded_preview(server, browser, kind, begun):  # noqa: F811
    """The step over the preview was reckoned from the entry before it, and a second Back came first: it ends on the preview's own entry. It is stepped out of."""
    ctx, page, mock = _previewed(server, browser, kind, closed=P2)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    _discard(page)
    _gone(page)
    _wait(page, lambda: page.evaluate(IDX) == 3 and not page.evaluate(MARK) and page.evaluate(SETTLED), "the user's view has an entry behind the preview's")
    _entry_written(page)
    since = len(mock.views)
    page.evaluate(STEP_OVER)
    if begun:
        page.evaluate(SLOW_WRITE)
    page.evaluate(CHANGE, 0.41)
    if begun:
        page.wait_for_function("() => window.writing")
    page.evaluate("() => { history.back(); }")
    page.wait_for_function("() => window.asked === 2", timeout=20000)
    page.evaluate("() => { history.back(); }")
    page.wait_for_function(f"() => ({IDX})() === 0", timeout=20000)
    if begun:
        page.evaluate("() => window.letItWrite()")
    # asked of the browser: the page steps out before anything else hears of it
    page.evaluate("""() => { window.reached = []; navigation.addEventListener('currententrychange', () => window.reached.push([history.state.azIdx, !!history.state.azPreview]));
        window.landTheStep(); }""")
    page.wait_for_function("() => window.reached.length > 1", timeout=20000)
    assert page.evaluate("() => window.reached[0]") == [2, True], "the step ended on the preview's entry"
    _wait(page, lambda: not page.evaluate(MARK) and page.evaluate(SETTLED), "it is stepped out of")
    _nothing_of_it(page, mock, since)
    assert not page.evaluate(WHOSE) and P3 not in _tiles(page) and page.evaluate(OPACITY) != 0.41
    while page.get_attribute("#view-redo", "aria-disabled") != "true":
        at = page.evaluate(IDX)
        page.click("#view-redo")
        page.wait_for_function(f"(at) => ({IDX})() > at", arg=at, timeout=20000)
        _wait(page, lambda: page.evaluate(SETTLED), "the step is over")
        assert not page.evaluate(MARK) and _of_the_proposal(page, mock, since) == []
    assert page.evaluate(IDX) == 3 and _tiles(page) == [P1], "the user's last entry is there"
    ctx.close()
