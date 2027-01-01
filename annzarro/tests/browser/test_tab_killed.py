"""A tab that crashed while it drew, reloaded at once: its view is not drawn again by itself, and no other tab is taken for it.

The renderer is really killed (killed_tab.py). A crash loses the tab's history state, which is how a reload knew the page before it; the
marker was then taken for that of another, live tab until it was 15 s old (last-sessions.js MARKER_LIVE_MS). The tab's own note of the page
that draws in it (session-marker.js) outlives the crash. It is believed only when the Web Lock of the window that wrote it is free; without
Web Locks (a plain http address) there is none, and a page does what it did before. Chromium only: the browser protocol of the other browsers has no such kill.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.killed_tab import (  # noqa: F401  (ctx, server: fixtures)
    A, FIRST, OTHER, QUIET, KilledTab, ctx, drawing, drawn, held_back, link_to, server)

NOTE = "() => (JSON.parse(sessionStorage.getItem('annzarro_drawing')) || {}).page || null"
#: init scripts: a browser without Web Locks, and one that never says which locks are held
NO_LOCKS = "Object.defineProperty(Navigator.prototype, 'locks', { get: () => undefined })"
NO_ANSWER = "LockManager.prototype.query = () => new Promise(() => {})"
#: init script: whether this page took the restore marker away (its owner writes it again at its next beat: what counts is that nobody takes it)
WATCH_MARKER = """(() => { const remove = Storage.prototype.removeItem;
  Storage.prototype.removeItem = function (k) { if (k === 'annzarro_restoring') window.tookTheMarker = true; return remove.call(this, k); }; })()"""
STARTED = """() => { if (window.annzarro && window.annzarro.ready && !window.waiting) { window.waiting = true; window.annzarro.ready.then(() => { window.started = true; }); }
  return !!window.started; }"""
MARKER_PAGE = "() => (JSON.parse(localStorage.getItem('annzarro_restoring') || '{}')).page || null"


def _page_id(page):
    return page.evaluate("() => window.sessionManager.restoreMarker().page")


def test_a_tab_killed_while_it_draws_is_held_back_at_once(ctx, server):
    tab = KilledTab(drawing(ctx, server))
    held_back(tab.reload())
    assert tab.value("localStorage.getItem('annzarro_restoring')") is None, "the marker is spent"
    held_back(tab.reload())


def _until(tab, what):
    """Until the expression `what` holds in the tab (playwright has given its page up)."""
    print("UNTIL", what, "|", tab.value("JSON.stringify([history.length, history.state && history.state.azIdx, location.search, location.hash.slice(0, 12)])"))
    tab.value(f"new Promise((done) => {{ const look = () => (({what}) ? done(true) : setTimeout(look, 50)); look(); }})")


def test_back_leads_to_the_view_that_killed_the_tab_after_another_dataset_was_opened(ctx, server):
    """The user sees the start page after the crash, opens another dataset there, and presses Back: the link's view has kept its own entry."""
    tab = KilledTab(drawing(ctx, server))
    held_back(tab.reload())
    entries = tab.value("history.length")
    tab.value(f"void window.annzarro.openDataset({json.dumps(str(server[1] / OTHER))})")
    _until(tab, f"window.annzarro.getDataset().status === 'open' && location.search.includes('{OTHER}')")
    assert tab.value("history.length") == entries + 1, "AT THE QUESTION: what was opened is an entry of its own"
    tab.value("history.back()")
    _until(tab, f"window.annzarro.getDataset().status === 'open' && location.search.includes('{FIRST}') && location.hash.startsWith('#view=')"
                f" && !!document.querySelector('.tile[data-tile-id=\"{A}\"] .js-plotly-plot .main-svg')")


def test_it_is_held_back_where_the_address_has_changed_since_the_draw_began(ctx, server):
    """The marker's link is the address as the draw began; a switch of dataset writes another one."""
    page = drawing(ctx, server)
    page.evaluate("(url) => history.replaceState(history.state, '', url)", link_to(server, OTHER))
    held_back(KilledTab(page).reload())


def test_it_is_held_back_while_another_tab_draws_which_keeps_its_marker(ctx, server):
    """One marker for all tabs: the other tab's stands in its place, and stays."""
    page = drawing(ctx, server)
    other = drawing(ctx, server, OTHER)
    theirs = _page_id(other)
    # the other tab's marker is the one kept, whichever wrote last
    other.evaluate("() => window.sessionManager.beginRestore('switch')")
    tab = KilledTab(page)
    other.evaluate("() => window.sessionManager.beginRestore('switch')")
    held_back(tab.reload())
    assert other.evaluate(MARKER_PAGE) == theirs, "a live tab keeps its marker"


def test_a_tab_killed_when_it_was_quiet_opens_its_view_again(ctx, server):
    page = drawn(ctx, server)
    got = KilledTab(page).reload()
    assert got["status"] == "open" and got["tiles"] == [A], got


def test_it_is_held_back_when_reloaded_again_before_the_page_has_started(ctx, server):
    """The page in between goes without having read the note: it is not its own to take away."""
    tab = KilledTab(drawing(ctx, server), stop_next=True)
    tab.reload_stopped_in_its_start()
    held_back(tab.reload())


def _opened_from(ctx, page, url):
    with ctx.expect_page() as opened:
        page.evaluate("(url) => { window.open(url); }", url)
    return opened.value


def test_a_live_tab_keeps_its_marker_when_another_is_opened_from_it_or_reloaded(ctx, server):
    """A window opened from a page starts with a copy of the tab's storage, the note in it."""
    ctx.add_init_script(WATCH_MARKER)
    page = drawing(ctx, server)
    mine = _page_id(page)
    assert page.evaluate(NOTE) == mine
    child = _opened_from(ctx, page, server[0] + "/")
    for _ in range(2):
        child.wait_for_function(STARTED)
        assert child.evaluate("() => [!!window.tookTheMarker, sessionStorage.getItem('annzarro_drawing')]") == [False, None], \
            "the copy is dropped, and the live tab's marker is left alone"
        child.reload()
    assert page.evaluate(MARKER_PAGE) == mine


@pytest.mark.parametrize("browser_has", [None, NO_LOCKS, NO_ANSWER], ids=["locks", "no-locks", "no-answer"])
def test_a_live_tab_keeps_its_marker_when_a_window_opened_from_it_failed_to_load_and_is_reloaded(ctx, server, browser_has):
    """The server did not answer the window's first load, so nothing dropped its copy of the note: the reload finds it."""
    ctx.add_init_script(WATCH_MARKER)
    if browser_has:
        ctx.add_init_script(browser_has)
    page = drawing(ctx, server)
    mine = _page_id(page)
    home = server[0] + "/"
    ctx.route(home, lambda route: route.fulfill(status=503, content_type="text/html", body="busy"))
    child = _opened_from(ctx, page, home)
    child.wait_for_function("() => document.body && document.body.textContent === 'busy'")
    ctx.unroute(home)
    child.reload()
    child.wait_for_function(STARTED)
    assert not child.evaluate("() => !!window.tookTheMarker"), "the live tab's marker is left alone"
    assert page.evaluate(MARKER_PAGE) == mine


def test_without_web_locks_a_reload_after_a_crash_is_as_before(ctx, server):
    """No note is written where a copy of it could not be told: the marker's age decides, and a young one counts as a live tab's."""
    ctx.add_init_script(NO_LOCKS)
    page = drawing(ctx, server)
    assert page.evaluate("() => sessionStorage.getItem('annzarro_drawing')") is None
    assert KilledTab(page).reload()["status"] == "open"


def test_a_page_that_goes_while_it_draws_leaves_no_note(ctx, server):
    """It did not crash: the next page of the tab, reloaded before it has started, is not held back for it."""
    page = drawing(ctx, server)
    assert page.evaluate(NOTE) == _page_id(page)
    page.goto(server[0] + "/static/css/styles.css")
    assert page.evaluate(NOTE) is None


def test_without_session_storage_the_page_draws_as_before(ctx, server):
    ctx.add_init_script("Object.defineProperty(window, 'sessionStorage', { get() { throw new DOMException('off', 'SecurityError'); } })")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(link_to(server))
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot .main-svg')
    page.wait_for_function(QUIET)
    assert not errors, errors
