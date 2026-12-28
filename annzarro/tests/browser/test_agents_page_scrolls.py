"""The page does not scroll the Agents panel by itself once the user has gone on since their press (static/js/agents/panel-sight.js), and where it does scroll,
what gives something takes no press at once at its new place (press-guard.js). The agent routes are the mock's, whose answers are held.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_press_guard import AT_ONCE, KINDS, _drawing, server, world  # noqa: F401
from annzarro.tests.browser.test_agents_slow_answers import _hold, open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

ROOT = "document.getElementById('agents-panel')"
TOP = f"() => Math.round({ROOT}.scrollTop)"
#: what gives something in an agent's row -> where it is, and what a press of it asks of the server
GIVES = {
    "Resume": ("[data-focus-key='pause-g4']", "g4/resume"),
    "a tick": ("[id='agents-view-g4']", "g4/scope"),
    "Add this dataset": ("[data-focus-key='add-dataset-g4']", None),          # it asks first
    "a level's yes": (".agents-row[data-grant=g4] .session-card-ask .btn-primary", "g4/level"),
}
#: the page scrolls: in the frame of a drawing, or by itself with no change beside it
SCROLLS = {"as it draws": "document.getElementById('agents-pane-agents').classList.toggle('drawn'); bring(el);", "later": "bring(el);"}


@pytest.fixture(autouse=True)
def _with_a_finger_too(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    made = sync_api.Browser.new_context
    monkeypatch.setattr(sync_api.Browser, "new_context", lambda self, **how: made(self, **{"has_touch": True, **how}))


def _four(panel, **last):  # noqa: F811
    """Four agents in a panel that shows about one of their rows."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant(f"g{n}", name=f"Agent {n}", **(last if n == 4 else {})) for n in range(1, 5)])
    page.set_viewport_size({"width": 1440, "height": 640})
    page.wait_for_selector("[data-focus-key='pause-g4']")
    return mock, page


def _wheel(page, far):
    """As a hand turns it, step by step: Firefox goes less than a panel's height for one turn, however far that was. Then until it has run out, for WebKit's goes on for some frames."""
    for step in range(0, far, 300):
        page.mouse.wheel(0, min(300, far - step))
    page.evaluate(f"""() => new Promise((done) => {{ let was = -1, same = 0;
        const frame = () => {{ const now = {ROOT}.scrollTop; same = now === was ? same + 1 : 0; was = now; if (same < 15) requestAnimationFrame(frame); else done(); }}; frame(); }})""")


def _middle(page, css):
    box = page.locator(css).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


@pytest.mark.parametrize("by", ["wheel", "finger"])
def test_a_user_who_went_on_to_the_next_agent_is_not_brought_back(panel, by):  # noqa: F811
    mock, page = _four(panel)
    page.locator("[data-focus-key='pause-g1']").scroll_into_view_if_needed()
    card_stood(page)
    first = _middle(page, "[data-focus-key='pause-g1']")
    press = page.mouse.click if by == "wheel" else page.touchscreen.tap
    _hold(page, "/pause", lambda: press(*first))
    far = page.evaluate(f"() => {{ const el = document.querySelector(`[data-focus-key='pause-g4']`), root = {ROOT}; return Math.round(el.getBoundingClientRect().bottom - root.getBoundingClientRect().bottom + 120); }}")
    if by == "wheel":
        _wheel(page, far)
    else:
        page.evaluate(f"(far) => {{ {ROOT}.dispatchEvent(new Event('touchmove', {{ bubbles: true }})); {ROOT}.scrollTop += far; }}", far)
    page.wait_for_function(f"() => {{ const el = document.querySelector(`[data-focus-key='pause-g4']`).getBoundingClientRect(); return el.bottom < {ROOT}.getBoundingClientRect().bottom - 40; }}", timeout=10000)
    left, then = page.evaluate(TOP), _middle(page, "[data-focus-key='pause-g4']")
    under = "([x, y]) => { const el = document.elementFromPoint(x, y); return el.dataset.focusKey || el.className || el.tagName; }"
    assert page.evaluate(under, then) == "pause-g4", "the case: the next stop is under the hand"
    page.evaluate("() => { for (const go of window.__held.splice(0)) go(); return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))); }")
    page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-g1']`).textContent !== 'Pausing…'", timeout=10000)
    assert (page.evaluate(TOP), _middle(page, "[data-focus-key='pause-g4']"), page.evaluate(under, then)) == (left, then, "pause-g4"), "the next stop is where it was"
    press(*then)
    page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-g4']`).textContent === 'Resume'", timeout=10000)
    assert len(mock.count("POST", "g4/pause")) == 1
    expect_stays(lambda: page.evaluate(TOP) == left, "the list is where the user left it", page=page, seconds=2.5)


@pytest.mark.parametrize("then", ["looks on", "pauses another"])
@pytest.mark.parametrize("stop, answer", [("Pause", "not kept"), ("Pause", "none"), ("Pause all", "not kept"), ("Pause all", "none"), ("Revoke all", "not kept")])
def test_a_stop_that_was_not_kept_is_said_in_sight_of_who_went_on(panel, stop, answer, then):  # noqa: F811
    """Its place, in the row that was pressed, is far up by now: the sentence stands at the panel's lower end, names that agent or all, and the list stays."""
    _, page = _four(panel)
    held = []
    css, url, whom = {"Pause": ("[data-focus-key='pause-g1']", "**/g1/pause*", "Agent 1"), "Pause all": ("[data-focus-key='pause-all']", "**/pause-all*", "All agents: "),
                      "Revoke all": ("[data-focus-key='revoke-all']", "**/revoke-all*", "All agents: ")}[stop]
    page.route(url, lambda route: held.append(route))
    page.locator(css).scroll_into_view_if_needed()
    page.mouse.click(*_middle(page, css))
    if stop == "Revoke all":
        page.locator(".agents-foot .session-card-ask .btn-danger").click()
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent")
    _wheel(page, 2000)
    page.wait_for_function(f"() => {{ const row = document.querySelector('.agents-row[data-grant=g1]').getBoundingClientRect(); return row.bottom < {ROOT}.getBoundingClientRect().top; }}", timeout=10000)
    card_stood(page)
    if then == "pauses another":          # answered at once, and the hand rests there
        page.locator("[data-focus-key='pause-g4']").scroll_into_view_if_needed()
        page.mouse.click(*_middle(page, "[data-focus-key='pause-g4']"))
        page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-g4']`).textContent === 'Resume'", timeout=10000)
    left = _middle(page, "[data-focus-key='pause-g4']")          # not the scroll place: that changes where the browser makes up for what grew above
    assert held, "the case: its answer is still to come"
    if answer == "not kept":
        held[0].fulfill(status=503, content_type="application/json", body='{"error": "The change could not be kept."}')
    else:
        page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Pausing… no answer yet'", timeout=6000)          # soon in the head
    note = page.locator("#agents-panel .dialog-note")
    note.wait_for(timeout=30000)          # ten seconds more where the pointer rests on a stop it would cover
    assert whom in note.inner_text(), "not the agent whose row is before the user's eyes"
    expect_stays(lambda: note.count() == 1 and note.inner_text() and note.evaluate("(el) => { const box = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(box.x + 5, box.y + box.height / 2)); }")
                 and abs(_middle(page, "[data-focus-key='pause-g4']")[1] - left[1]) < 1.5, "one sentence, in sight, and the list where the user left it", page=page, seconds=2.5)


def test_the_list_slides_in_no_frame_while_pause_all_has_no_answer(panel):  # noqa: F811
    """From the user's place in the list until the sentence about it stands."""
    _, page = _four(panel)
    page.route("**/pause-all*", lambda route: None)
    page.locator("[data-focus-key='pause-all']").scroll_into_view_if_needed()
    page.mouse.click(*_middle(page, "[data-focus-key='pause-all']"))
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent")
    _wheel(page, 2000)
    page.evaluate("""() => { const tops = window.__tops = [];
        const frame = () => { const stop = document.querySelector("[data-focus-key='pause-g4']"); if (stop) tops.push(stop.getBoundingClientRect().top); requestAnimationFrame(frame); }; frame(); }""")
    page.locator("#agents-panel .dialog-note").wait_for(timeout=30000)
    expect_stays(lambda: page.evaluate("() => Math.max(...window.__tops) - Math.min(...window.__tops)") < 1.5, "the list is where the user left it in every frame", page=page, seconds=1.5)


@pytest.mark.parametrize("after", [0, 100, 300, 500, 800])
@pytest.mark.parametrize("by", ["mouse", "finger", "key"])
@pytest.mark.parametrize("scrolls", SCROLLS)
@pytest.mark.parametrize("name", GIVES)
def test_what_the_page_scrolls_under_the_hand_gives_nothing_at_once(panel, name, scrolls, by, after):  # noqa: F811
    css, tail = GIVES[name]
    mock, page = _four(panel, paused=name == "Resume", **({"datasets": ["other.zarr"]} if name == "Add this dataset" else {}))

    def given():
        return len(mock.count("POST", tail)) if tail else page.locator(".agents-row[data-grant=g4] .session-card-ask").count()
    if name == "a level's yes":
        page.click("[data-focus-key='level-add-g4']")
        page.wait_for_selector(css)
    page.evaluate(f"""async (css) => {{ const {{ bring }} = await import('/static/js/agents/panel-sight.js'); const root = {ROOT};
        window.__scroll = () => {{ const el = document.querySelector(css); window.__began = performance.now(); {SCROLLS[scrolls]} }};
        for (const type of ['pointerdown', 'keydown']) root.addEventListener(type, () => {{ window.__took = performance.now() - window.__began; }}, true);
        root.scrollTop = 0; }}""", css)
    page.evaluate("() => window.__scroll()")
    there, far = _middle(page, css), page.evaluate(TOP)
    assert far > 50, "the case: the list has to be scrolled to it"
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    page.mouse.move(*there)
    page.locator(css).evaluate("(el) => el.focus({ preventScroll: true })")
    card_stood(page)
    card_stood(page)      # its word has stood as well, which Resume asks for
    page.evaluate("""(ms) => new Promise((done) => { window.__scroll(); setTimeout(done, ms); })""", after)
    if by == "key":
        page.keyboard.press("Enter" if name != "a tick" else "Space")
    else:
        (page.mouse.click if by == "mouse" else page.touchscreen.tap)(*there)
    took = page.evaluate("() => window.__took")
    if after < 600:
        assert took < 600, f"the press came too late for the case: {took:.0f} ms"
        assert page.locator(".agents-too-soon").inner_text(timeout=3000), "the page says why"
        expect_stays(lambda: given() == 0, "nothing is given", page=page, seconds=0.6)
    else:
        page.wait_for_function("() => !document.querySelector('.agents-too-soon').textContent")
        expect_stays(lambda: True, "the request is on its way", page=page, seconds=0.3)
        assert given() == 1, "an honest press counts"


@pytest.mark.parametrize("after", [0, 100, 300, 500, 800])
@pytest.mark.parametrize("scrolls", SCROLLS)
@pytest.mark.parametrize("name", [name for name in KINDS if name not in AT_ONCE])
def test_a_card_that_the_page_scrolls_under_the_finger_gives_nothing_at_once(world, name, scrolls, after):  # noqa: F811
    page, kind = world.open(), KINDS[name]
    for n in range(1, 7):
        (kind.make if name == "review a request" else _drawing)(world.mock, n, world.a)          # requests stand before all else
    card = kind.make(world.mock, 9, world.a)
    page.set_viewport_size({"width": 1440, "height": 640})
    world.show()
    found = world.button(kind, card)
    found.wait_for(timeout=20000)
    moved = SCROLLS[scrolls].replace("agents-pane-agents", "agents-pane-you")
    found.evaluate(f"""async (el) => {{ const {{ bring }} = await import('/static/js/agents/panel-sight.js'); const root = {ROOT};
        window.__scroll = () => {{ window.__began = performance.now(); {moved} }};
        root.addEventListener('pointerdown', () => {{ window.__took = performance.now() - window.__began; }}, true);
        root.scrollTop = 0; window.__scroll(); }}""")
    box, far = found.bounding_box(), page.evaluate(TOP)
    there = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert far > 50, "the case: the list has to be scrolled to it"
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    page.mouse.move(*there)
    card_stood(page)
    page.evaluate("(ms) => new Promise((done) => { window.__scroll(); setTimeout(done, ms); })", after)
    page.mouse.click(*there)
    if after < 600:
        took = page.evaluate("() => window.__took")
        assert took < 600, f"the press came too late for the case: {took:.0f} ms"
        world.refused(kind, card)
    else:
        world.takes(kind, card)


#: news of the first agent that nobody pressed for, and what its row says without it: it moves the rows below
NEWS = {
    "it asked, from an address": ({"last_used": "2026-12-11T14:00:09Z", "last_address": "10.0.0.9"}, {"last_used": None, "last_address": None}),
    "its page has gone": ({"page": "none"}, {"page": "here"}),
}


@pytest.mark.parametrize("after", [0, 300, 800])
@pytest.mark.parametrize("by", ["mouse", "finger"])
@pytest.mark.parametrize("news", NEWS)
@pytest.mark.parametrize("name", [name for name in GIVES if name != "a level's yes"])
def test_what_news_brings_under_the_hand_gives_nothing_at_once(panel, name, news, by, after):  # noqa: F811
    """Nobody has pressed before, and the hand comes to the list with this press: the rows may have moved, but what gives takes no press yet."""
    css, tail = GIVES[name]
    mock, page = _four(panel, paused=name == "Resume", **({"datasets": ["other.zarr"]} if name == "Add this dataset" else {}))
    page.set_viewport_size({"width": 320, "height": 1000})
    page.locator(css).scroll_into_view_if_needed()
    page.evaluate("""(css) => { window.__top = () => Math.round(document.querySelector(css).getBoundingClientRect().top); window.__began = 0;
        document.getElementById('agents-panel').addEventListener('pointerdown', () => { window.__took = performance.now() - window.__began; }, true); }""", css)
    come, gone = NEWS[news]

    def told(says):
        before = page.evaluate("() => window.__was = window.__top()")
        mock.grants[0].update(says)
        mock.bump()
        page.wait_for_function("() => window.__top() !== window.__was && (window.__began = performance.now())", timeout=20000)
        return before
    told(come)
    there = _middle(page, css)
    told(gone)
    card_stood(page)
    card_stood(page)
    told(come)
    page.evaluate("(ms) => new Promise((done) => setTimeout(done, ms))", after)
    (page.mouse.click if by == "mouse" else page.touchscreen.tap)(*there)

    def given():
        return len(mock.count("POST", tail)) if tail else page.locator(".agents-row[data-grant=g4] .session-card-ask").count()
    if after < 600:
        took = page.evaluate("() => window.__took")
        assert took < 600, f"the press came too late for the case: {took:.0f} ms"
        assert page.locator(".agents-too-soon").inner_text(timeout=3000), "the page says why"
        expect_stays(lambda: given() == 0, "nothing is given", page=page, seconds=0.6)
    else:
        page.wait_for_function("() => !document.querySelector('.agents-too-soon').textContent")
        expect_stays(lambda: True, "the request is on its way", page=page, seconds=0.3)
        assert given() == 1, "an honest press counts"


#: the page draws for seven seconds, as it does with many plots, and takes in nothing meanwhile
STANDS_STILL = """() => { window.__said = []; window.__awake = 0;
    new MutationObserver(() => { for (const el of document.querySelectorAll('#agents-panel .dialog-note, .agents-not-yet:not([hidden])')) if (el.textContent) window.__said.push(el.textContent); })
        .observe(document.getElementById('agents-panel'), { subtree: true, childList: true, characterData: true, attributes: true });
    setTimeout(() => { const end = performance.now() + 7000; while (performance.now() < end); window.__awake = performance.now(); }, 300); }"""


@pytest.mark.parametrize("answer", ["there as it wakes", "never"])
def test_the_page_does_not_count_the_time_it_stood_still_as_no_answer(panel, answer):  # noqa: F811
    """What came meanwhile is taken in first: no sentence, and no row moves just as the user goes on to the next stop."""
    mock, page = _four(panel)
    held = []
    page.route("**/g1/pause*", lambda route: held.append(route))
    css = "[data-focus-key='pause-g1']"
    page.locator(css).scroll_into_view_if_needed()
    page.mouse.click(*_middle(page, css))
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent")
    at, tops = page.evaluate(TOP), "() => [...document.querySelectorAll('[data-focus-key^=\"pause-g\"]')].map((el) => Math.round(el.getBoundingClientRect().top))"
    stood = page.evaluate(tops)
    assert held, "the case: the server has been asked"
    page.evaluate(STANDS_STILL)
    if answer == "never":
        page.wait_for_function("() => window.__awake && window.__said.some((text) => text.includes('may not be paused'))", timeout=20000)
        assert page.evaluate("() => performance.now() - window.__awake") < 6500
        assert "Agent 1" in page.locator(".agents-aside .dialog-note").inner_text()
    else:
        held[0].fallback()          # it arrives while the page stands still
        page.wait_for_function("(css) => window.__awake && document.querySelector(css).textContent === 'Resume'", arg=css, timeout=20000)
        expect_stays(lambda: page.evaluate("() => window.__said") == [], "nothing is said of a stop that was kept", page=page, seconds=3)
        assert len(mock.count("POST", "g1/pause")) == 1
    assert (page.evaluate(TOP), page.evaluate(tops)) == (at, stood), "no stop has moved"


def _wheel_up(page):
    """To the top, turn by turn (_wheel)."""
    for _ in range(40):
        page.mouse.wheel(0, -300)
        if page.evaluate(TOP) == 0:
            break
    page.wait_for_function(f"() => {ROOT}.scrollTop === 0", timeout=10000)


def test_a_list_that_gets_shorter_does_not_slide_under_who_reads_its_end(panel):  # noqa: F811
    """The browser would cut the scrolling back to the new end, and every row would slide."""
    many = ["a.zarr", "b.zarr", "c.zarr"]
    mock, page = _four(panel, datasets=many)
    page.set_viewport_size({"width": 1440, "height": 1400})
    page.locator(".agents-row[data-grant=g4]", has_text="c.zarr").wait_for()
    page.evaluate(f"() => {{ {ROOT}.scrollTop = {ROOT}.scrollHeight; }}")
    card_stood(page)
    assert page.evaluate(f"() => {ROOT}.scrollTop > 100 && document.querySelector('.agents-row[data-grant=g4]').getBoundingClientRect().top > {ROOT}.getBoundingClientRect().top"), "the case: the whole last row in sight"
    at, top = page.evaluate(TOP), "() => Math.round(document.querySelector('.agents-row[data-grant=g4]').getBoundingClientRect().top)"
    stood = page.evaluate(top)
    need = f"() => {{ const box = document.querySelector('#agents-panel > .tab-content'), kept = box.style.minHeight; box.style.minHeight = ''; const most = {ROOT}.scrollHeight - {ROOT}.clientHeight; box.style.minHeight = kept; return most; }}"
    mock.grants[3].update(datasets=many[:1], scopes={many[0]: {"images": "ask", "values": False}})
    mock.bump()
    page.locator(".agents-row[data-grant=g4]", has_text="c.zarr").wait_for(state="detached", timeout=20000)
    expect_stays(lambda: (page.evaluate(TOP), page.evaluate(top)) == (at, stood), "the last row stands where it stood", page=page)
    assert page.evaluate(need) < at - 20, "the case: without the end that is kept, the list is too short for that place"
    page.mouse.move(*_middle(page, "[data-focus-key='pause-g4']"))
    _wheel_up(page)
    page.wait_for_function("() => !document.querySelector('#agents-panel > .tab-content').style.minHeight")


def test_a_drawing_does_not_cut_the_scrolling_back_while_a_stop_has_the_focus(panel):  # noqa: F811
    """As the row with the focus is taken out, a browser may lay out what is left of the list, which is short then."""
    mock, page = _four(panel)
    page.evaluate(f"() => {{ document.querySelector(\"[data-focus-key='pause-g3']\").focus({{ preventScroll: true }}); {ROOT}.scrollTop = {ROOT}.scrollHeight; }}")
    card_stood(page)
    at = page.evaluate(TOP)
    assert at > 300, "the case: far down the list"
    mock.grants[2]["paused"] = True          # another tab: the row says one line more
    mock.bump()
    page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-g3']`).textContent === 'Resume'", timeout=20000)
    assert page.evaluate(TOP) >= at, "the list slid away from what the user was looking at"
    mock.grants[0].update(last_used="2026-12-11T14:00:09Z", last_address="10.0.0.9")
    mock.bump()
    page.locator(".agents-row[data-grant=g1]", has_text="10.0.0.9").wait_for(state="attached", timeout=20000)
    assert page.evaluate(TOP) >= at


def test_ten_drawings_leave_the_scrolling_where_it_was(panel):  # noqa: F811
    """A little lost with each drawing adds up, and the next stop stands beside the hand."""
    mock, page = _four(panel)
    page.locator("[data-focus-key='pause-g2']").scroll_into_view_if_needed()
    page.mouse.click(*_middle(page, "[data-focus-key='pause-g2']"))
    page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-g2']`).textContent === 'Resume'", timeout=10000)
    at, stop = page.evaluate(f"() => {ROOT}.scrollTop"), _middle(page, "[data-focus-key='pause-g2']")
    assert at > 100, "the case: in the middle of the list"
    for n in range(10):
        page.evaluate("() => { window.__row = document.querySelector('.agents-row[data-grant=g1]'); }")
        mock.grants[0].update(last_used=f"2026-12-11T14:00:{10 + n}Z", last_address=f"10.0.0.{n}", paused=n % 2 == 0)
        page.mouse.move(stop[0] + n % 2, stop[1])          # the hand is there
        mock.bump()
        page.wait_for_function("() => document.querySelector('.agents-row[data-grant=g1]') !== window.__row", timeout=20000)
        assert (page.evaluate(f"() => {ROOT}.scrollTop"), _middle(page, "[data-focus-key='pause-g2']")) == (at, stop), f"after drawing {n + 1}"
