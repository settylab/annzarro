"""Whether the page that left a restore marker still lives is told by its window's Web Lock, not by the marker's age (last-sessions.js deadMarker).

A live tab was taken for a crashed one in two ways: a tab that slept refreshes its marker no more, and the next tab that started called it
gone after 15 s; a duplicated tab starts with a copy of the tab's storage and of its history entry, and called the page it was copied from
its own previous one. Both then took the marker, and the live tab's session was listed as one that did not finish. A crash is told as
before, and now also by a tab that is not the crashed one, however young the marker.

Playwright has no command to duplicate a tab: here the copy is a window opened from the page (the browser copies its sessionStorage), given
the page's history state before its scripts run, and reloaded.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import signal

import pytest

from annzarro.tests.browser.killed_tab import (  # noqa: F401  (server: a fixture)
    A, HOLD_READS, KilledTab, drawing, link_to, playwright, server)
from annzarro.tests.browser.test_crash_restore import until
from annzarro.tests.browser.test_tab_killed import MARKER_PAGE

#: init script: the pages whose markers this page took away (its own, when its draw ends, among them)
WATCH_MARKERS = """(() => { const remove = Storage.prototype.removeItem; window.tookMarkersOf = [];
  Storage.prototype.removeItem = function (k) { const was = k === 'annzarro_restoring' && this.getItem(k);
    if (was) window.tookMarkersOf.push(JSON.parse(was).page); return remove.call(this, k); }; })()"""
#: init script: the marker is written once and never refreshed, as in a tab whose timers the browser stopped
NO_BEAT = """(() => { const every = window.setInterval.bind(window);
  window.setInterval = (fn, ms, ...more) => (ms === 5000 ? 0 : every(fn, ms, ...more)); })()"""
MARKER = "() => JSON.parse(localStorage.getItem('annzarro_restoring'))"
AGED = """() => { const m = JSON.parse(localStorage.getItem('annzarro_restoring')); m.at = m.beat = Date.now() - 60000;
  localStorage.setItem('annzarro_restoring', JSON.stringify(m)); }"""
STATUS = """async () => { await window.annzarro.ready; return { status: window.annzarro.getDataset().status, took: window.tookMarkersOf }; }"""


@pytest.fixture(params=["chromium", "webkit"])
def tabs(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        try:
            context = browser.new_context(viewport={"width": 1600, "height": 1000})
            context.set_default_timeout(30000)
            for script in (HOLD_READS, WATCH_MARKERS, NO_BEAT):
                context.add_init_script(script)
            yield context
        finally:
            browser.close()


def _page_id(page):
    return page.evaluate("() => window.sessionManager.restoreMarker().page")


def _started(page):
    """What the page opened by itself, and whose markers it took away, once its start-up is over."""
    page.wait_for_function("() => window.annzarro && window.annzarro.ready")
    return page.evaluate(STATUS)


def _opened(tabs, url):
    page = tabs.new_page()
    page.goto(url)
    return page, _started(page)


def _asleep(tabs, page):
    """`page` goes to sleep for longer than a marker counts as young. Returns a plain page of the same site."""
    plain = tabs.new_page()
    plain.goto(page.url.split("?")[0] + "static/css/styles.css")
    if tabs.browser.browser_type.name == "chromium":
        tabs.new_cdp_session(page).send("Page.setWebLifecycleState", {"state": "frozen"})
    plain.evaluate(AGED)
    return plain


def test_a_tab_that_slept_keeps_its_marker_when_another_tab_opens_the_same_link(tabs, server):
    page = drawing(tabs, server)
    mine = _page_id(page)
    plain = _asleep(tabs, page)
    _, got = _opened(tabs, server[0] + "/")
    assert mine not in got["took"], "the marker of a tab that sleeps is not another's to take"
    assert plain.evaluate(MARKER_PAGE) == mine
    _, got = _opened(tabs, link_to(server))
    assert got["status"] == "open", "nothing crashed: the link opens in the second tab"


def test_a_duplicated_tab_leaves_the_marker_of_the_tab_it_was_copied_from(tabs, server):
    page = drawing(tabs, server)
    mine = _page_id(page)
    state = page.evaluate("() => JSON.stringify(history.state)")
    with tabs.expect_page() as opened:
        page.evaluate("(url) => { window.open(url); }", server[0] + "/static/css/styles.css")
    copy = opened.value
    copy.wait_for_load_state()
    assert copy.evaluate("() => !!sessionStorage.getItem('annzarro_drawing')"), "the copy has the tab's storage"
    copy.evaluate("() => sessionStorage.removeItem('test-hold')")
    copy.add_init_script(f"if (!(history.state || {{}}).azPage) history.replaceState({state}, '')")
    # the copy's first load runs no script of the app, so the reload below is the copy's first start
    home = link_to(server)
    copy.route("**/*", lambda route: route.fulfill(status=503, content_type="text/html", body="busy"))
    copy.goto(home)
    copy.unroute("**/*")
    assert copy.evaluate("() => history.state.azPage") == mine
    copy.reload()
    got = _started(copy)
    assert mine not in got["took"], "the marker of the tab it was copied from is not its own"
    assert got["status"] == "open", "the tab it was copied from lives: nothing is held back"
    assert page.evaluate("() => window.sessionManager.restoreMarker().page") == mine


def test_a_tab_that_finishes_leaves_the_marker_of_a_tab_still_drawing(tabs, server):
    """Two tabs on one dataset, and one marker for all tabs."""
    page = drawing(tabs, server)
    mine = _page_id(page)
    other, got = _opened(tabs, link_to(server))
    assert got["status"] == "open"
    other.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot .main-svg')
    other.evaluate("() => window.sessionManager.beginRestore('switch')")
    page.evaluate("() => window.sessionManager.beginRestore('switch')")     # writes its marker, as at every beat
    other.evaluate("() => window.sessionManager.endRestore()")
    other.wait_for_function("() => !window.sessionManager.restoreMarker()")
    assert other.evaluate(MARKER_PAGE) == mine


def test_a_tab_reloaded_while_it_draws_is_held_back(tabs, server):
    """Its own lock does not make the page before it a live one."""
    page = drawing(tabs, server)
    assert page.evaluate(MARKER)["wid"], "the marker names its window"
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    page.wait_for_function("() => !window.beforeTheReload")
    assert _started(page)["status"] != "open"


def test_a_page_that_was_left_while_it_drew_did_not_crash(tabs, server):
    """Its window's lock is free at once, but it went on purpose: another tab opens the link as before."""
    page = drawing(tabs, server)
    mine = _page_id(page)
    page.goto(server[0] + "/static/css/styles.css")
    left = page.evaluate(MARKER)
    assert left["page"] == mine and "wid" not in left
    _, got = _opened(tabs, link_to(server))
    assert got["status"] == "open"


def test_a_page_back_from_the_cache_names_its_window_no_more(tabs, server):
    """The browser's events, sent by the test (no headless browser here keeps a page in its back/forward cache): the page may have lost its
    lock there, and goes on drawing. Its marker is told by its age, so a tab that starts now leaves it alone."""
    page = drawing(tabs, server)
    mine = _page_id(page)
    page.evaluate("""() => { for (const type of ['pagehide', 'pageshow']) window.dispatchEvent(new PageTransitionEvent(type, { persisted: true }));
        window.sessionManager.beginRestore('switch'); }""")
    kept = page.evaluate(MARKER)
    assert kept["page"] == mine and "wid" not in kept
    _, got = _opened(tabs, link_to(server))
    assert got["status"] == "open" and mine not in got["took"]


def _web_processes():
    """The WebKit page processes below this test process."""
    if not os.path.isdir("/proc"):
        pytest.skip("on macOS launchd starts WebKit's page processes: nothing tells this test's from those of another browser, which must not be ended")
    parent, name = {}, {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat") as f:
                head, rest = f.read().rsplit(")", 1)
        except OSError:
            continue        # it ended meanwhile
        name[int(pid)], parent[int(pid)] = head.split("(", 1)[1], int(rest.split()[1])

    def mine(pid):
        while pid in parent:
            pid = parent[pid]
            if pid == os.getpid():
                return True
        return False
    return [pid for pid in parent if "WebProcess" in name[pid] and mine(pid)]


def _kill(page):
    """End the renderer of `page`, the only page of its browser."""
    if page.context.browser.browser_type.name == "chromium":
        KilledTab(page)
        return
    with page.expect_event("crash", timeout=20000):
        for pid in _web_processes():
            os.kill(pid, signal.SIGKILL)


def test_a_crashed_tab_is_told_by_another_tab_at_once(tabs, server):
    """The renderer is really killed, and its marker is seconds old."""
    page = drawing(tabs, server)
    crashed = _page_id(page)
    _kill(page)
    other, got = _opened(tabs, link_to(server))
    assert got["status"] != "open", "the view that crashed a tab is not drawn by itself"
    assert crashed in got["took"] and other.evaluate(MARKER_PAGE) is None, "the marker is spent"


NOTICE = ".notification:has-text('View not opened')"


def test_a_link_held_back_in_another_tab_says_why_and_is_opened_from_the_list(tabs, server):
    """The crashed tab had saved nothing yet, so without the link itself the welcome page would be empty."""
    _kill(drawing(tabs, server))
    other, got = _opened(tabs, link_to(server))
    assert got["status"] != "open"
    assert other.locator("#tile-container").get_by_text("Link not opened").count() == 1, "the link is in the list"
    assert "load it from the list on this page" in other.locator(NOTICE).inner_text()
    other.locator("#tile-container button:visible", has_text="Load").last.click()
    other.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot .main-svg')


def test_a_link_held_back_where_nothing_is_kept_says_to_open_it_again(tabs, server):
    """With the autosave off there is no list: the notice must not name one, and what it says works."""
    def autosave_off(route):
        reply = route.fetch()
        config = reply.json()
        config["ui"]["autosave"]["enabled"] = False
        route.fulfill(response=reply, json=config)
    tabs.route("**/api/v1/config", autosave_off)
    _kill(drawing(tabs, server))
    other, got = _opened(tabs, link_to(server))
    assert got["status"] != "open"
    assert other.locator(NOTICE).count() == 1, "the page says why it is empty"
    assert "open the link again" in other.locator(NOTICE).inner_text()
    assert _opened(tabs, link_to(server))[1]["status"] == "open"


@pytest.mark.parametrize("ends", ["window.annzarro.leave()", "window.quitting()"], ids=["window closed", "app quit"])
def test_a_window_the_desktop_app_ends_did_not_crash(tabs, server, ends):
    """The app asks the page to save, then destroys the window or exits: the page is sent no pagehide. The killed renderer stands in for that."""
    tabs.add_init_script("window.api = { onWillQuit: (last) => { window.quitting = last; } }")
    page = drawing(tabs, server)
    page.evaluate(f"() => {ends}")
    _kill(page)
    _, got = _opened(tabs, link_to(server))
    assert got["status"] == "open", "the next window opens the view"


#: init script: the browser is asked about a marker's window (its second question; the first is the sweep's), and answers when the test says so
ANSWER_LATER = """(() => { const query = LockManager.prototype.query, later = window.setTimeout.bind(window); let asked = 0;
  window.setTimeout = (fn, ms, ...more) => (more[0] instanceof Error ? 0 : later(fn, ms, ...more));
  LockManager.prototype.query = async function () {
    if (++asked === 2) { window.asking = true; await new Promise((answer) => { window.answer = answer; }); }
    return query.call(this); }; })()"""


def test_a_page_left_while_another_tab_asks_about_it_did_not_crash(tabs, server):
    page = drawing(tabs, server)
    window_id = page.evaluate(MARKER)["wid"]
    other = tabs.new_page()
    other.add_init_script(ANSWER_LATER)
    other.goto(link_to(server))
    other.wait_for_function("() => window.asking")
    page.goto(server[0] + "/static/css/styles.css")
    # the answer is "free": the browser has let go of the lock of the page that was left
    until(page, "async (id) => !(await navigator.locks.query()).held.some((lock) => lock.name.endsWith(id))", window_id)
    other.evaluate("() => window.answer()")
    assert _started(other)["status"] == "open"
