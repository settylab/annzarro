"""A page that the browser brings back whole from its memory shows nothing until it is known who is signed in.

The same user finds it as it was, a change not saved included. For another user, or nobody, it loads anew. Without an
answer a sentence with "Reload" stands in its place. With sign-in off nothing is asked.

The browsers of the tests keep no such page (Playwright switches it off in Chromium, and the page is no-store), so the
rows send the browser's two events themselves; the last one goes Back for real and says what it met.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io
import pathlib
import re
import tempfile

import pytest

from annzarro.tests.browser.loading_helpers import make_link
from annzarro.tests.browser.test_restricted_collaborator import browser, served, sign_in  # noqa: F401  (browser, served: fixtures)
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

Image = pytest.importorskip("PIL.Image")
ImageChops = pytest.importorskip("PIL.ImageChops")

P = "cell-plot-A"
FONT = "(id) => window.PanelManager.getPanel(id).getConfig().fontSize"
SET = "([id, size]) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: size }); }"
DRAWN = "(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!(gd && gd.data && gd.data.length && gd._fullLayout); }"
AWAY = "() => window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }))"
BACK = "() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))"
ASK = "**/api/v1/auth/me*"
LOGIN = re.compile("/login")
NOTE = "text=This page stays hidden until it is known who is signed in"


def _colours(page):
    """How many strongly coloured pixels the window shows: the points of the plot, coloured by cell type."""
    image = Image.open(io.BytesIO(page.screenshot(animations="disabled"))).convert("HSV").crop((0, 150, 1400, 1000))
    return sum(1 for h, s, v in image.getdata() if s > 120 and v > 90 and not 140 <= h <= 165)     # not the blue of a button


def _hidden(page):
    """Nothing of the page is seen, not faintly either: the window looks as it does with the sentence alone, the page's own things made invisible in their places."""
    while True:
        said = page.locator(".page-return-note").count()
        seen = page.screenshot(animations="disabled")
        style = page.add_style_tag(content="body, body * { visibility: hidden !important; }")
        alone = page.screenshot(animations="disabled")
        style.evaluate("(el) => el.remove()")
        if page.locator(".page-return-note").count() == said:      # else the sentence came between the two pictures
            break
    differs = ImageChops.difference(*(Image.open(io.BytesIO(picture)).convert("RGB") for picture in (seen, alone)))
    if differs.getbbox() is None:
        return True
    kept = pathlib.Path(tempfile.mkdtemp(prefix="seen-"))
    (kept / "window.png").write_bytes(seen)
    (kept / "sentence-alone.png").write_bytes(alone)
    print("SEEN OF THE PAGE:", sum(1 for pixel in differs.getdata() if any(pixel)), "pixels within", differs.getbbox(), kept)
    return False


def _open(page, link):
    page.goto(link)
    page.wait_for_function(DRAWN, arg=P, timeout=60000)
    page.wait_for_function("() => /#view=/.test(location.hash) && !!(history.state || {}).azPage")
    wait_until_settled(page)
    page.evaluate("() => { window.__same = true; }")
    assert _colours(page) > 100, "the case: the plot is on screen"


def _held(page):
    """Hold the question who is signed in: (what was asked, release)."""
    asked, kept, state = [], [], {"open": False}

    def handler(route):
        asked.append(route.request.url)
        if state["open"]:
            route.continue_()
        else:
            kept.append(route)

    def release():
        state["open"] = True
        while kept:
            kept.pop(0).continue_()
    page.route(ASK, handler)
    return asked, release


@pytest.fixture
def alice(browser, served):  # noqa: F811
    _, base, data = served
    context, page, errors = sign_in(browser, base, "alice")
    _open(page, make_link(base, f"{data}/in.zarr", ids=(P,)))
    yield context, page, base
    context.close()
    left = [e for e in errors if "due to access control checks" not in e]      # WebKit's own line as a page is left while it reads
    assert not left, left


def test_the_same_user_finds_the_page_as_it_was(alice):
    _, page, _ = alice
    page.evaluate(SET, [P, 23])
    asked, release = _held(page)
    before = page.evaluate("() => [history.length, (history.state || {}).azIdx || 0]")
    page.evaluate(AWAY)
    page.evaluate(BACK)
    assert _hidden(page), "AT THE QUESTION: nothing is seen before the answer"
    page.keyboard.press("Control+z")
    assert len(asked) == 1
    release()
    page.wait_for_function("() => getComputedStyle(document.body).opacity === '1'")
    assert _colours(page) > 100, "the plot is there again"
    assert page.evaluate("() => window.__same") is True, "the page did not load anew"
    assert page.evaluate(FONT, P) == 23, "the change is still there: no key reached the covered page"
    after = page.evaluate("() => [history.length, (history.state || {}).azIdx || 0]")
    assert after[0] - before[0] == after[1] - before[1] <= 1, "no step but the change's own"


def test_a_covered_page_is_reached_by_no_key_and_gives_the_cursor_back(alice):
    """What is not seen is not read out either: Tab finds nothing in it, a screen reader neither."""
    _, page, _ = alice
    page.evaluate("""() => { const field = [...document.querySelectorAll('input[type=text], input[type=search], input[type=number], input:not([type])')]
        .find((el) => el.offsetParent && !el.disabled && !el.closest('[inert]')); field.focus(); window.__field = field; }""")
    assert page.evaluate("() => document.activeElement === window.__field"), "the case: the cursor is in a field"
    value = page.evaluate("() => window.__field.value")
    _, release = _held(page)
    page.evaluate(AWAY)
    page.evaluate(BACK)
    for _ in range(3):
        page.keyboard.press("Tab")
        assert page.evaluate("() => document.body.contains(document.activeElement) && document.activeElement !== document.body") is False, "AT THE QUESTION: no key reaches it"
    release()
    page.wait_for_function("() => !document.documentElement.classList.contains('page-away')")
    assert page.evaluate("() => document.activeElement === window.__field"), "the cursor is where it was"
    assert page.evaluate("() => window.__field.value") == value and page.evaluate("() => window.__same") is True


@pytest.mark.parametrize("who", ["another user", "nobody"])
def test_for_anybody_else_the_page_loads_anew(alice, browser, who):  # noqa: F811
    context, page, base = alice
    login = []
    if who == "another user":
        elsewhere, _, _ = sign_in(browser, base, "bob")
        login = elsewhere.cookies()
        elsewhere.close()
    asked, release = _held(page)
    page.evaluate(AWAY)
    # a page in the memory sleeps, this one does not: it must not meet a moment without a login and leave by itself
    if login:
        context.add_cookies(login)
    else:
        context.clear_cookies()
    page.evaluate(BACK)
    expect_stays(lambda: _hidden(page), "AT THE QUESTION: nothing is seen before the answer", page=page)
    release()
    page.wait_for_function("() => window.__same !== true && document.readyState === 'complete'", timeout=30000)
    if who == "nobody":
        assert "/login" in page.url
    else:
        page.wait_for_function("() => window.annzarro && window.annzarro.getDataset")
        assert page.evaluate("fetch('api/v1/auth/me').then(r => r.json()).then(m => m.username)") == "bob"
        assert not page.evaluate("() => document.documentElement.classList.contains('page-away')")


@pytest.mark.parametrize("answer", ["an error", "no connection", "silence"])
def test_without_an_answer_the_page_says_so(alice, answer):
    _, page, _ = alice
    asked = []
    page.route(ASK, lambda route: route.fulfill(status=503, body="busy") if answer == "an error"
               else route.abort() if answer == "no connection" else asked.append(route))
    page.evaluate(AWAY)
    page.evaluate(BACK)
    assert _hidden(page), "AT THE QUESTION: nothing is seen before the answer"
    page.wait_for_selector(NOTE, timeout=20000)
    expect_stays(lambda: _hidden(page), "AT THE QUESTION: the sentence stands, the plot does not", page=page, seconds=1.0)
    page.click("button:text-is('Reload')")
    page.wait_for_function("() => window.__same !== true", timeout=30000)
    page.unroute(ASK)
    page.wait_for_function(DRAWN, arg=P, timeout=60000)
    assert page.locator(NOTE).count() == 0


def test_back_after_signing_out_shows_no_plot(alice):
    context, page, base = alice
    page.click("#auth-indicator")
    page.wait_for_url(LOGIN)
    _, release = _held(page)      # a page brought back whole stays where it is while the two pictures are taken
    page.go_back()
    print("BROUGHT BACK WHOLE", page.evaluate("() => window.__same === true"), page.url.split("#")[0][-20:])
    assert page.locator(".js-plotly-plot").count() == 0 or _hidden(page)
    release()
    page.wait_for_url(LOGIN)
    assert page.locator(".js-plotly-plot").count() == 0


def test_with_sign_in_off_nothing_is_asked(browser, tmp_path_factory):  # noqa: F811
    from annzarro.tests.browser.loading_helpers import start_server
    base, proc, data = start_server(tmp_path_factory)
    try:
        page = browser.new_context(viewport={"width": 1400, "height": 1000}).new_page()
        _open(page, make_link(base, data / "fixture_small.zarr", ids=(P,)))
        asked = []
        page.on("request", lambda r: asked.append(r.url) if "/auth/me" in r.url else None)
        page.evaluate(AWAY)
        assert _colours(page) > 100, "not covered"
        page.evaluate(BACK)
        assert _colours(page) > 100, "nor for a moment"
        expect_stays(lambda: not asked, "a question not asked has no event to wait for", page=page)
        assert page.evaluate("() => window.__same") is True
        page.context.close()
    finally:
        proc.terminate()
        proc.wait(15)


def test_a_page_that_shows_faintly_beside_the_sentence_is_not_hidden(alice):
    """What the rows above rest on: the sentence stands, and a page that is almost covered is told from one that is."""
    _, page, _ = alice
    page.route(ASK, lambda route: route.abort())
    page.evaluate(AWAY)
    page.evaluate(BACK)
    page.wait_for_selector(NOTE, timeout=20000)
    assert _hidden(page), "the case: the page is covered"
    page.evaluate("() => document.body.style.setProperty('opacity', '0.05', 'important')")
    assert not _hidden(page) and page.locator(NOTE).count() == 1
