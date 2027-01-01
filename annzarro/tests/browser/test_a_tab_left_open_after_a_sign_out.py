"""After a sign-out in one tab the other tabs of the same browser cover their plots and say so.

Nothing is emptied or closed: the same user signed in again finds each tab as it was, a change not saved included. For
another user the tab loads anew. A covered tab writes no session. The first user's other tabs never blink for a new one.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import http.client
import json
from urllib.parse import urlsplit

import pytest

from annzarro.tests.browser.test_a_page_out_of_the_browsers_memory import ASK, FONT, LOGIN, NOTE, P, SET, _colours, _hidden, _open, alice, browser, served  # noqa: F401  (alice, browser, served: fixtures)
from annzarro.tests.browser.waits import expect_stays

PASSWORD = "pw-for-browser-tests"
SIGNED_OUT = ".page-return-note:has-text('Signed out')"
STORED = "() => JSON.stringify(Object.fromEntries(Object.entries(localStorage).sort()))"
SAVE = "() => window.sessionManager.saveToLocalStorage().then((r) => r.status)"
WATCH = """() => { window.__covered = 0; new MutationObserver(() => { if (document.documentElement.classList.contains('page-away')) window.__covered += 1; })
    .observe(document.documentElement, { attributes: true }); }"""


def _sign_in(page, base, username):
    if "/login" not in page.url:
        page.goto(f"{base}/login")
    page.fill("input[name=username]", username)
    page.fill("input[name=password]", PASSWORD)
    page.click("button[type=submit], input[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url)


@pytest.fixture
def two_tabs(alice):  # noqa: F811
    """The first user's two tabs: one with the plot and a change that no file holds, one to sign out in."""
    context, tab, base = alice
    tab.evaluate(SET, [P, 23])
    second = context.new_page()
    second.goto(base)
    second.wait_for_selector("#auth-indicator:visible")
    yield tab, second, base


def test_a_sign_out_covers_the_other_tab_and_the_same_user_finds_it_as_it_was(two_tabs):
    tab, second, base = two_tabs
    assert tab.evaluate(SAVE) == "success", "the case: this tab does write its session"
    second.click("#auth-indicator")
    second.wait_for_url(LOGIN)
    tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    assert _hidden(tab), "AT THE QUESTION: the plot is not seen"
    assert tab.locator(".page-return-note button").inner_text() == "Sign in"
    stored = json.loads(tab.evaluate(STORED))
    assert tab.evaluate(SAVE) == "skipped"
    assert json.loads(tab.evaluate(STORED)) == stored, "nothing emptied, nothing written"
    _sign_in(second, base, "alice")
    tab.wait_for_selector(SIGNED_OUT, state="detached", timeout=20000)
    assert _colours(tab) > 100, "the plot is there again"
    assert tab.evaluate("() => window.__same") is True and tab.evaluate(FONT, P) == 23, "as it was, the change with it"


@pytest.mark.parametrize("first", ["signed out", "ran out"])
def test_for_another_user_the_tab_loads_anew(two_tabs, first):
    tab, second, base = two_tabs
    if first == "signed out":
        second.click("#auth-indicator")
        second.wait_for_url(LOGIN)
        tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    else:
        second.context.clear_cookies()
    _sign_in(second, base, "bob")
    tab.wait_for_function("() => window.__same !== true && document.readyState === 'complete'", timeout=20000)
    tab.wait_for_function("() => window.annzarro && window.annzarro.getDataset")
    assert tab.evaluate("fetch('api/v1/auth/me').then(r => r.json()).then(m => m.username)") == "bob"


def test_a_covered_tab_stays_where_it_is_when_a_request_of_its_own_is_refused(two_tabs):
    """An open tab looks after its dataset every few seconds; refused, it used to go to the sign-in page by itself."""
    tab, second, base = two_tabs
    second.click("#auth-indicator")
    tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    assert tab.evaluate("() => window.fetch('/api/v1/auth/me').then((r) => r.status)") == 401, "the case: the tab is refused"
    expect_stays(lambda: "/login" not in tab.url and tab.locator(SIGNED_OUT).count() == 1,
                 "AT THE QUESTION: a tab that stays has no event to wait for", page=tab, seconds=3.0)
    _sign_in(second, base, "alice")
    tab.wait_for_selector(SIGNED_OUT, state="detached", timeout=20000)
    assert tab.evaluate("() => window.__same") is True and tab.evaluate(FONT, P) == 23


def test_a_tab_refused_just_before_the_word_of_the_sign_out_is_covered_too(two_tabs):
    """The tab looks after its dataset at any moment: refused first and told after, it used to be gone to the sign-in page."""
    tab, second, base = two_tabs
    second.context.clear_cookies()
    tab.evaluate("""() => {
        const root = document.querySelector('meta[name="annzarro-root"]')?.content || '';
        const word = new BroadcastChannel('page-return ' + root);
        window.fetch(root + '/api/v1/auth/me').then((r) => { window.__refused = r.status; });
        setTimeout(() => word.postMessage('who'), 100);
    }""")
    tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    tab.wait_for_function("() => window.__refused === 401")      # the case, and the caller has its answer
    expect_stays(lambda: "/login" not in tab.url and tab.locator(SIGNED_OUT).count() == 1,
                 "AT THE QUESTION: a tab that stays has no event to wait for", page=tab, seconds=2.0)
    _sign_in(second, base, "alice")
    tab.wait_for_selector(SIGNED_OUT, state="detached", timeout=20000)
    assert tab.evaluate("() => window.__same") is True and tab.evaluate(FONT, P) == 23


def test_a_covered_tab_writes_no_session_past_its_autosave(two_tabs):
    """An open tab saves its session every ten seconds; what stands in the browser at the sign-out stays as it is."""
    tab, second, _ = two_tabs
    before = tab.evaluate(STORED)
    tab.wait_for_function("(before) => JSON.stringify(Object.fromEntries(Object.entries(localStorage).sort())) !== before", arg=before, timeout=30000)
    second.click("#auth-indicator")
    tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    stored = tab.evaluate(STORED)
    expect_stays(lambda: tab.evaluate(STORED) == stored, "AT THE QUESTION: a session not written has no event to wait for", page=tab, seconds=13.0, interval=1.0)


def test_a_tab_the_browser_has_put_to_sleep_is_covered_as_it_wakes(two_tabs):
    tab, second, _ = two_tabs
    if tab.context.browser.browser_type.name != "chromium":
        pytest.skip("NOT ASKED: only Chromium lets a test put a tab to sleep")
    control = tab.context.new_cdp_session(tab)
    control.send("Page.setWebLifecycleState", {"state": "frozen"})
    second.click("#auth-indicator")
    second.wait_for_url(LOGIN)
    control.send("Page.setWebLifecycleState", {"state": "active"})
    tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    assert _hidden(tab)


def test_sign_in_in_the_covered_tab_leads_there_and_back_to_the_view(two_tabs):
    tab, second, _ = two_tabs
    second.click("#auth-indicator")
    tab.wait_for_selector(SIGNED_OUT, timeout=10000)
    tab.click("button:text-is('Sign in')")
    tab.wait_for_url(LOGIN)
    _sign_in(tab, None, "alice")
    tab.wait_for_function("(id) => window.PanelManager && window.PanelManager.getPanel(id) && window.PanelManager.getPanel(id).getConfig().fontSize === 23", arg=P, timeout=60000)


@pytest.mark.parametrize("answer", ["no connection", "silence"])
def test_a_tab_told_of_a_sign_out_covers_itself_without_an_answer(two_tabs, answer):
    """Once the server answers again and the same user is signed in, the tab is as it was."""
    tab, second, base = two_tabs
    kept, down = [], [True]      # every request of the tab: one that is refused would lead it to the sign-in page
    tab.route("**/api/**", lambda route: route.continue_() if not down else route.abort() if answer == "no connection" else kept.append(route))
    second.click("#auth-indicator")
    tab.wait_for_selector(NOTE, timeout=20000)
    assert _hidden(tab), "AT THE QUESTION: the plot is not seen"
    assert tab.locator(".page-return-note button").inner_text() == "Reload"
    down.clear()
    for route in kept:
        route.continue_()
    _sign_in(second, base, "alice")
    tab.wait_for_function("() => !document.documentElement.classList.contains('page-away')", timeout=20000)
    assert _colours(tab) > 100, "the plot is there again"
    assert tab.evaluate("() => window.__same") is True and tab.evaluate(FONT, P) == 23, "as it was, the change with it"


def test_a_tab_told_of_a_new_page_alone_stays_as_it_is_without_an_answer(two_tabs):
    tab, second, base = two_tabs
    tab.evaluate(WATCH)
    asked = []
    tab.route(ASK, lambda route: (asked.append(1), route.abort()))
    second.goto(base)
    second.wait_for_selector("#auth-indicator:visible")
    expect_stays(lambda: tab.evaluate("() => window.__covered") == 0, "a tab that is not covered has no event to wait for", page=tab)
    assert asked, "the case: the tab has asked"
    assert tab.evaluate("() => window.__same") is True


def test_a_new_tab_of_the_same_user_covers_nothing(two_tabs):
    tab, second, base = two_tabs
    tab.evaluate(WATCH)
    for path in ("/", "/login"):
        with tab.expect_response(lambda r: "/auth/me" in r.url, timeout=10000):      # the tab has asked
            second.goto(base + path)
    expect_stays(lambda: tab.evaluate("() => window.__covered") == 0, "a tab that is not covered has no event to wait for", page=tab)
    assert tab.evaluate("() => window.__same") is True


def _elsewhere(route):
    """The server's own refusal, as behind a reverse proxy it is not told about: the browser's address is not the one it sees."""
    route.fulfill(response=route.fetch(headers={**route.request.headers, "origin": "https://datasets.example.org"}, max_redirects=0))


def _carried_out_and_lost(route):
    """The server signs out and its answer never arrives: asked beside the browser, which so keeps the cookie it had."""
    url = urlsplit(route.request.url)
    cookies = "; ".join(f"{c['name']}={c['value']}" for c in route.request.frame.page.context.cookies())
    server = http.client.HTTPConnection(url.hostname, url.port, timeout=20)
    server.request("POST", url.path, headers={**{k: v for k, v in route.request.headers.items() if k != "content-length"}, "cookie": cookies})
    reply = server.getresponse()
    assert reply.status == 302 and "session=;" in (reply.getheader("Set-Cookie") or ""), (reply.status, reply.getheaders())
    server.close()
    route.abort("connectionreset")


@pytest.mark.parametrize("answer, said", [
    (_elsewhere, "set server.proxy_count"),
    (lambda route: route.fulfill(status=502, body="Bad gateway"), "Server answered 502."),
    (lambda route: route.abort("connectionrefused"), "The server did not answer."),
    (lambda route: None, "The server did not answer."),
    (_carried_out_and_lost, "The server did not answer."),
], ids=["refused", "an error", "no connection", "silence", "an answer that is lost"])
def test_a_sign_out_that_did_not_happen_is_not_shown_as_one(two_tabs, answer, said):
    tab, second, base = two_tabs
    tab.evaluate("""() => { window.__told = []; const root = document.querySelector('meta[name="annzarro-root"]').content;
        new BroadcastChannel('page-return ' + root).onmessage = (event) => window.__told.push(event.data); }""")
    second.wait_for_function("() => document.getElementById('auth-indicator').dataset.signOut")
    second.route("**/logout", answer)
    second.click("#auth-indicator")
    second.wait_for_function("() => document.querySelector('.notification-error') || location.pathname.endsWith('/login')", timeout=20000)
    assert "/login" not in second.url, "AT THE QUESTION: the sign-in page is not shown to somebody still signed in"
    words = second.locator(".notification-error").inner_text()
    assert "Not signed out" in words and "You are still signed in." in words and said in words, words
    assert tab.evaluate("() => window.__told") == [], "no word of a sign-out to the other tab"
    again = second.context.new_page()
    again.goto(base)
    again.wait_for_selector("#auth-indicator:visible")      # the words are true
    second.unroute("**/logout")
    second.click("#auth-indicator")      # a second press works, with the notice still there
    second.wait_for_url(LOGIN)
    again.goto(base)
    assert "/login" in again.url, "the case: this is what a sign-out looks like"
