"""After a pause the focus rests on the box of the agent's buttons, one Tab before Resume (static/js/agents/dom.js, focusBox), and a key on a button that is out
of sight brings it into sight first (press-guard.js). The agent routes are the mock's.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

ROOT = "document.getElementById('agents-panel')"
ONE, ALL = "[data-focus-key='pause-g1']", "[data-focus-key='pause-all']"
AGENT_1 = "The agent \u201cAgent 1\u201d, paused"
ON_THE_BOX = "(name) => document.activeElement.getAttribute('role') === 'group' && document.activeElement.getAttribute('aria-label') === name"
HAS_THE_FOCUS = "(css) => document.activeElement === document.querySelector(css) && document.activeElement.textContent"
SAYS_RESUME = "(css) => document.querySelector(css).textContent.startsWith('Resume')"
SAYS_PAUSE = "(css) => document.querySelector(css).textContent.startsWith('Pause')"
IN_SIGHT = """(css) => { const el = document.querySelector(css), box = el.getBoundingClientRect();
    return document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === el; }"""
#: Where a button stands as a key goes down, and what the page says to it within 3 s (null: nothing).
STOOD = f"""(css) => {{ const el = document.querySelector(css), box = el.getBoundingClientRect(), list = {ROOT}.getBoundingClientRect();
    return {{ top: Math.round(box.top - list.top), below: Math.round(box.bottom - list.bottom), scrolled: {ROOT}.scrollTop, focused: document.activeElement === el,
        shut: el.getAttribute('aria-disabled') }}; }}"""
TOLD = """async () => { for (let n = 0; n < 60; n += 1) { const text = document.querySelector('.agents-too-soon')?.innerText; if (text) return text;
    await new Promise((done) => setTimeout(done, 50)); }
    return null; }"""
UNSEEN = "This was out of sight, so the press did not count. Look at it, then press again."


def _four(panel, all_paused=False, **last):  # noqa: F811
    """Four agents in a panel that shows about one of their rows."""
    mock = AgentMock(policy={"values": True})
    mock.paused = all_paused
    page = panel(mock, [grant(f"g{n}", name=f"Agent {n}", **(last if n == 4 else {})) for n in range(1, 5)])
    page.set_viewport_size({"width": 1440, "height": 640})
    page.wait_for_selector("[data-focus-key='pause-g4']")
    return mock, page


def _pause(mock, page, css, by):
    page.locator(css).scroll_into_view_if_needed()
    if by == "mouse":
        box = page.locator(css).bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    else:
        page.focus(css)
        if by == "another tab":
            if css == ALL:
                mock.paused = True
            else:
                mock.grants[0]["paused"] = True
            mock.bump()
        else:
            page.keyboard.press(by)
    page.wait_for_function(SAYS_RESUME, arg=css, timeout=20000)


def _wheel_past(page, css):
    """Turns the wheel till `css` has left the panel by its upper edge. In Firefox one turn, however long, moves the list by less than the panel's height."""
    while not page.evaluate(f"(css) => document.querySelector(css).getBoundingClientRect().bottom < {ROOT}.getBoundingClientRect().top", css):
        was = page.evaluate(f"{ROOT}.scrollTop")
        page.mouse.wheel(0, 3000)
        page.wait_for_function(f"(was) => {ROOT}.scrollTop > was", arg=was, timeout=10000)


def _is_paused(mock, css):
    return mock.paused if css == ALL else mock.grants[0]["paused"]


@pytest.mark.parametrize("key", ["Space", "Enter"])
@pytest.mark.parametrize("where", ["in sight", "out of sight"])
@pytest.mark.parametrize("by", ["mouse", "Space", "Enter", "another tab"])
@pytest.mark.parametrize("css", [ONE, ALL], ids=["one", "all"])
def test_a_key_after_a_pause_resumes_nobody(panel, css, by, where, key):  # noqa: F811
    mock, page = _four(panel)
    _pause(mock, page, css, by)
    if where == "out of sight":
        box = page.locator("#agents-panel").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        _wheel_past(page, ONE)
        assert page.evaluate(IN_SIGHT, css) == (css == ALL), "the one for all stays, in the panel's head"
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    card_stood(page)
    page.keyboard.press(key)
    expect_stays(lambda: _is_paused(mock, css), "it stays paused", page=page, seconds=1)


@pytest.mark.parametrize("key", ["Space", "Enter"])
@pytest.mark.parametrize("css, name", [(ONE, AGENT_1), (ALL, "All agents, paused")], ids=["one", "all"])
def test_resume_is_one_tab_from_there_and_counts(panel, css, name, key):  # noqa: F811
    mock, page = _four(panel)
    _pause(mock, page, css, key)
    page.wait_for_function(ON_THE_BOX, arg=name, timeout=5000)
    page.keyboard.press("Tab")
    assert page.evaluate("(css) => document.activeElement === document.querySelector(css)", css)
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    card_stood(page)
    page.keyboard.press(key)
    page.wait_for_function(SAYS_PAUSE, arg=css, timeout=10000)
    assert not _is_paused(mock, css)


def test_from_a_paused_agent_the_next_stop_is_one_tab_more_and_no_further(panel):  # noqa: F811
    """However much the row says: its box stands right before its buttons."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant("g1", name="Agent 1", datasets=("a.zarr", "b.zarr", "c.zarr")), grant("g2", name="Agent 2")])
    page.wait_for_selector("[data-focus-key='pause-g2']")

    def tabs(to):
        for n in range(1, 60):
            page.keyboard.press("Tab")
            if page.evaluate("() => document.activeElement.dataset.focusKey") == to:
                return n
        raise AssertionError(f"no way to {to}")
    page.focus(ONE)
    before = [tabs("revoke-g1"), tabs("pause-g2")]
    _pause(mock, page, ONE, "Enter")
    assert [tabs("revoke-g1"), tabs("pause-g2")] == [before[0] + 1, before[1]]


def test_the_focus_on_an_agents_button_that_a_pause_of_all_switches_off_goes_to_its_box(panel):  # noqa: F811
    mock, page = _four(panel)
    page.focus(ONE)
    mock.paused = True          # in another tab
    mock.bump()
    page.wait_for_function(ON_THE_BOX, arg=AGENT_1, timeout=20000)


def test_a_pause_that_was_not_kept_leaves_the_focus_on_pause(panel):  # noqa: F811
    """And a second press counts while the button still says that it is pausing: here the page's next question for the state waits."""
    _, page = _four(panel)
    held, sent = [], []

    def refuse(route):
        sent.append(route.request.url)
        route.fulfill(status=503, content_type="application/json", body='{"error": "The change could not be kept."}')

    page.route("**/g1/pause*", refuse)
    page.route("**/agent/state*", lambda route: held.append(route))
    page.focus(ONE)
    page.keyboard.press("Enter")
    page.locator("#agents-panel .dialog-note").wait_for(timeout=10000)
    assert page.evaluate(HAS_THE_FOCUS, ONE) == "Pausing\u2026", "the focus is on the button, before its word is back"
    with page.expect_request("**/g1/pause*", timeout=5000):
        page.keyboard.press("Enter")
    page.unroute("**/agent/state*")
    for route in held:
        route.fallback()
    page.wait_for_function(f"(css) => ({HAS_THE_FOCUS})(css) === 'Pause'", arg=ONE, timeout=6000)
    assert len(sent) == 2, "each press was sent, once"


@pytest.mark.parametrize("key", ["Space", "Enter"])
def test_a_button_out_of_sight_takes_no_key_and_comes_into_sight(panel, key):  # noqa: F811
    mock, page = _four(panel, paused=True)
    css = "[data-focus-key='pause-g4']"
    page.focus(css)
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    card_stood(page)
    page.keyboard.press(key)
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == UNSEEN
    expect_stays(lambda: mock.count("POST", "g4/resume") == [], "nothing is given", page=page, seconds=0.6)
    page.wait_for_function(IN_SIGHT, arg=css)
    card_stood(page)
    page.keyboard.press(key)
    page.wait_for_function(SAYS_PAUSE, arg=css, timeout=10000)
    assert len(mock.count("POST", "g4/resume")) == 1


def test_who_scrolls_on_with_the_space_bar_presses_nothing_that_comes_into_sight(panel):  # noqa: F811
    mock, page = _four(panel, paused=True)
    css = "[data-focus-key='pause-g4']"
    page.focus(css)
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    card_stood(page)
    page.evaluate("() => { window.__at = []; addEventListener('keydown', () => window.__at.push(performance.now()), true); }")
    page.keyboard.press("Space")
    page.keyboard.press("Space")
    first, second = page.evaluate("() => window.__at")
    assert second - first < 500, f"the case: two presses in a row, not {second - first:.0f} ms apart"
    expect_stays(lambda: mock.count("POST", "g4/resume") == [], "nothing is given", page=page, seconds=0.6)


@pytest.mark.parametrize("key", ["Space", "Enter"])
@pytest.mark.parametrize("what", ["the view", "Values"])
def test_a_tick_that_was_taken_away_is_not_set_by_a_key_out_of_sight(panel, what, key):  # noqa: F811
    """No browser takes Enter for a press on a tick: that half guards what may come."""
    mock, page = _four(panel)
    first = mock.grants[0]
    if what == "the view":
        css = "[id='agents-view-g1']"
        mock.elsewhere("grants/g1/scope", {"see_view": True})
    else:
        css = ".agents-row[data-grant=g1] [id$='-values']"
        page.locator(".agents-row[data-grant=g1] .agents-one-dataset summary").first.click()
        mock.elsewhere("grants/g1/scope", {"dataset": first["datasets"][0], "values": True})
    page.wait_for_function("(css) => document.querySelector(css).checked", arg=css, timeout=20000)
    page.locator(css).scroll_into_view_if_needed()
    box = page.locator(css).bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_function("(css) => !document.querySelector(css).checked", arg=css, timeout=10000)
    _wheel_past(page, css)
    card_stood(page)
    asked = len(mock.count("POST", "g1/scope"))
    page.keyboard.press(key)
    expect_stays(lambda: len(mock.count("POST", "g1/scope")) == asked == 1 and not page.is_checked(css), "it stays taken away", page=page, seconds=1)


def test_the_rows_go_on_telling_of_the_other_agents_after_a_pause_by_mouse(panel):  # noqa: F811
    mock, page = _four(panel)
    _pause(mock, page, ONE, "mouse")
    page.wait_for_function(ON_THE_BOX, arg=AGENT_1, timeout=5000)
    page.mouse.move(5, 5)
    mock.grants[1].update(last_used="2026-12-11T14:00:09Z", last_address="10.0.0.9")
    mock.bump()
    page.locator(".agents-row[data-grant=g2]", has_text="10.0.0.9").wait_for(timeout=20000)
    assert page.evaluate(ON_THE_BOX, AGENT_1)


@pytest.mark.parametrize("key", ["Space", "Enter"])
@pytest.mark.parametrize("width, height", [(1000, 380), (320, 480)])
def test_in_a_low_window_a_key_out_of_sight_counts_in_the_end(panel, width, height, key):  # noqa: F811
    """The page's own sentence may need the room in which the button had just come into sight."""
    mock, page = _four(panel, paused=True)
    page.set_viewport_size({"width": width, "height": height})
    css = "[data-focus-key='pause-g4']"
    page.focus(css)
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    card_stood(page)
    stood = page.evaluate(STOOD, css)
    page.keyboard.press(key)
    told = page.evaluate(TOLD)
    if told != UNSEEN:
        page.evaluate("() => new Promise((done) => setTimeout(done, 500))")          # a press that counted has been sent by then
        pytest.fail(f"the page said {told!r}; sent {len(mock.count('POST', 'g4/resume'))}; before the key {stood}")
    for _ in range(2):
        card_stood(page)
        page.keyboard.press(key)
        page.evaluate("() => new Promise((done) => setTimeout(done, 300))")
        if mock.count("POST", "g4/resume"):
            break
    assert len(mock.count("POST", "g4/resume")) == 1, "at the latest the third key counts"
