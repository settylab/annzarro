"""The page does not scroll the Agents panel by itself once the user has gone on since their press (static/js/agents/panel-sight.js), and where it does scroll,
what gives something takes no press at once at its new place (press-guard.js). The agent routes are the mock's, whose answers are held.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time
import warnings

import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_press_guard import AT_ONCE, KINDS, MOVED, _drawing, server, world  # noqa: F401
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


def _wheel_up(page):
    """To the top, turn by turn (_wheel)."""
    for _ in range(40):
        page.mouse.wheel(0, -300)
        if page.evaluate(TOP) == 0:
            break
    page.wait_for_function(f"() => {ROOT}.scrollTop === 0", timeout=10000)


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


@pytest.mark.parametrize("after", [0, 100, 300, 500, 1000])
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


@pytest.mark.parametrize("after", [0, 100, 300, 500, 1000])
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
        world.refused(kind, card, MOVED)
    else:
        world.takes(kind, card)


#: three plots of 400,000 points each beside the panel, made here
LARGE_PLOTS = """async () => { const n = 400000, x = Float32Array.from({ length: n }, Math.random), y = Float32Array.from({ length: n }, Math.random);
    for (let i = 0; i < 3; i += 1) { const el = document.createElement('div'); el.className = 'large-plot'; el.style.cssText = `position: fixed; left: ${i * 330}px; top: 120px; width: 320px; height: 400px`; document.body.append(el);
        await window.Plotly.newPlot(el, [{ type: 'scattergl', mode: 'markers', x, y, marker: { size: 2 } }], {}, { staticPlot: true }); } }"""


@pytest.mark.parametrize("beside", ["a small view", "three large plots"])
def test_who_turns_the_wheel_to_the_last_card_and_presses_soon_is_heard_the_first_time(world, beside):  # noqa: F811
    """The every-day way: eight cards wait, the user goes to the last one, looks, and presses 0.8 s after the list stands."""
    page, kind = world.open(), KINDS["draw"]
    for n in range(1, 9):
        _drawing(world.mock, n, world.a)
    if beside != "a small view":
        page.evaluate(LARGE_PLOTS)
    page.set_viewport_size({"width": 1440, "height": 640})
    world.show()
    found = world.button(kind, "r8")
    found.wait_for(timeout=20000)
    around = page.locator("#agents-panel").bounding_box()
    page.mouse.move(around["x"] + around["width"] / 2, around["y"] + around["height"] / 2)
    page.evaluate(f"""() => {{ const root = {ROOT}; root.addEventListener('scroll', () => {{ window.__stands = performance.now(); }}, true);
        root.addEventListener('pointerdown', () => {{ window.__took = performance.now() - window.__stands; }}, true); }}""")
    _wheel(page, 3000)
    box = found.bounding_box()
    there = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert page.evaluate("([x, y]) => document.elementFromPoint(x, y).dataset.focusKey", list(there)) == found.get_attribute("data-focus-key"), "the case: the wheel alone brought it into sight"
    page.mouse.move(*there)
    page.wait_for_function("() => performance.now() - window.__stands >= 800", polling="raf")
    page.mouse.click(*there)
    took = page.evaluate("() => window.__took")
    assert 800 <= took < 1100, f"the case: some 0.8 s after the list stands, not {took:.0f} ms"
    world.takes(kind, "r8")
    assert page.locator(".agents-too-soon").inner_text() == "", "nothing was refused"


#: the first button that draws, where a finger can come down on it
A_DRAW = """() => { for (const b of document.querySelectorAll("#agents-pane-you [data-focus-key^='draw-']")) { const r = b.getBoundingClientRect(), y = r.top + r.height / 2; if (document.elementFromPoint(r.left + 15, y) === b) return [r.left + 15, y]; } return null; }"""


@pytest.mark.parametrize("when", ["while it glides", "as it has just come to stand"])
def test_a_finger_on_a_list_that_was_flung_gives_nothing_and_the_next_press_counts(world, when):  # noqa: F811
    """While the list glides the browser takes the finger to stop it, and makes no press of it: nothing is given, and there is nothing to say."""
    page = world.open()
    if page.context.browser.browser_type.name != "chromium":
        pytest.skip("this finger is Chromium's own tool")
    for n in range(1, 9):
        _drawing(world.mock, n, world.a)
    page.set_viewport_size({"width": 1440, "height": 640})
    world.show()
    world.button(KINDS["draw"], "r8").wait_for(timeout=20000)
    card_stood(page)
    finger, around = page.context.new_cdp_session(page), page.locator("#agents-panel").bounding_box()

    def touch(kind, *at):
        finger.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": at[0], "y": at[1]}] if at else []})

    def tap():
        at = page.evaluate(A_DRAW)
        assert at, "the case: a button lies free"
        touch("touchStart", *at)
        touch("touchEnd")

    def given():
        return len(world.mock.count("POST", "/consent"))
    page.evaluate(f"""() => {{ const root = {ROOT}; root.addEventListener('scroll', () => {{ window.__stands = performance.now(); }}, true);
        root.addEventListener('pointerdown', () => {{ window.__took = performance.now() - window.__stands; }}, true); }}""")
    x, y = around["x"] + around["width"] / 2, around["y"] + 500
    touch("touchStart", x, y)
    for step in range(1, 11):
        touch("touchMove", x, y - 30 * step)
    was = page.evaluate(TOP)
    touch("touchEnd")
    page.wait_for_function(f"(was) => {ROOT}.scrollTop > was + 20", arg=was, polling="raf", timeout=10000)      # it goes on by itself
    if when != "while it glides":
        page.wait_for_function("() => performance.now() - window.__stands > 200", polling="raf", timeout=20000)
        page.wait_for_function(f"() => {{ if (!({A_DRAW})()) {ROOT}.scrollTop += 40; return ({A_DRAW})() && performance.now() - window.__stands > 100; }}", polling="raf", timeout=10000)
    tap()
    took = page.evaluate("() => window.__took")
    assert took < (100 if when == "while it glides" else 600), f"the case: {when}, not {took:.0f} ms after"
    expect_stays(lambda: given() == 0, "nothing is given", page=page, seconds=0.6)
    if when != "while it glides":
        assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED
    card_stood(page)
    tap()
    expect_stays(lambda: True, "the request is on its way", page=page, seconds=0.5)
    assert given() == 1, "an honest press counts"


#: news of the first agent that nobody pressed for, and what its row says without it: it moves the rows below
NEWS = {
    "it asked, from an address": ({"last_used": "2026-12-11T14:00:09Z", "last_address": "10.0.0.9"}, {"last_used": None, "last_address": None}),
    "its page has gone": ({"page": "none"}, {"page": "here"}),
}


@pytest.mark.parametrize("after", [0, 300, 1000])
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


def test_a_row_above_the_sight_gets_shorter_and_longer_and_the_stop_under_the_hand_stands(panel):  # noqa: F811
    """Some browsers take the scrolling along by themselves then, others do not."""
    mock, page = _four(panel)
    row, stop = ".agents-row[data-grant=g1]", "[data-focus-key='pause-g3']"

    def reads(*names):
        mock.grants[0].update(datasets=list(names), scopes={name: {"images": "ask", "values": False} for name in names})
        mock.bump()
    reads("a.zarr", "b.zarr", "c.zarr")
    page.locator(row, has_text="c.zarr").wait_for(state="attached", timeout=20000)
    page.locator(stop).scroll_into_view_if_needed()
    card_stood(page)
    assert page.evaluate(f"(css) => document.querySelector(css).getBoundingClientRect().bottom < {ROOT}.getBoundingClientRect().top", row), "the case: above the sight"
    place, own = "(css) => document.querySelector(css).getBoundingClientRect().top", """(css) => { const row = document.querySelector(css), text = row.querySelector('.agents-row-text'), was = [row.style.minHeight, text.style.height];
        row.style.minHeight = text.style.height = ''; const high = row.offsetHeight; [row.style.minHeight, text.style.height] = was; return high; }"""
    x, y = _middle(page, stop)
    stood, high = page.evaluate(place, stop), page.evaluate(own, row)
    for turn, names in enumerate((["a.zarr"], ["a.zarr", "b.zarr", "c.zarr"], ["a.zarr"])):
        page.mouse.move(x + 1 + turn % 2, y)          # the hand is there
        reads(*names)
        page.locator(row, has_text="c.zarr").wait_for(state="attached" if len(names) == 3 else "detached", timeout=20000)
        now = page.evaluate(own, row)
        assert now > high - 2 if len(names) == 3 else now < high - 30, f"the case: {high} high, then {now}"
        assert abs(page.evaluate(place, stop) - stood) < 0.1, f"turn {turn + 1}"
        expect_stays(lambda: abs(page.evaluate(place, stop) - stood) < 0.1, "the stop stands under the hand", page=page)


def test_the_last_stop_of_twenty_stands_under_the_hand_as_news_comes(panel):  # noqa: F811
    """What each row above it loses adds up, where a row is no whole number of pixels high."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant(f"g{n}", name=f"Agent {n}") for n in range(1, 21)])
    page.set_viewport_size({"width": 1440, "height": 640})
    stop, place = "[data-focus-key='pause-g20']", "(css) => document.querySelector(css).getBoundingClientRect().top"
    part = page.evaluate("""() => { const css = new CSSStyleSheet(); css.replaceSync('.agents-row-text { padding-bottom: 0.4px; }'); document.adoptedStyleSheets = [...document.adoptedStyleSheets, css];
        return document.querySelector('.agents-row').getBoundingClientRect().height % 1; }""")
    assert 0.3 < part < 0.49, f"the case: {part}, which is lost as it is rounded"
    page.locator(stop).scroll_into_view_if_needed()
    card_stood(page)
    x, y = _middle(page, stop)
    page.mouse.move(x + 1, y)          # the hand is there
    stood = page.evaluate(place, stop)
    mock.grants[0].update(last_used="2026-12-11T14:00:09Z", last_address="10.0.0.9")
    mock.bump()
    page.locator(".agents-row[data-grant=g1]", has_text="10.0.0.9").wait_for(state="attached", timeout=20000)
    expect_stays(lambda: abs(page.evaluate(place, stop) - stood) < 0.5, "the stop stands under the hand", page=page)


def test_twenty_drawings_at_the_end_of_the_list_take_and_add_no_part_of_a_pixel(panel):  # noqa: F811
    """The content is seldom a whole number of pixels high."""
    mock, page = _four(panel)
    part = page.evaluate("""() => { const box = document.querySelector('#agents-panel > .tab-content'), high = () => box.getBoundingClientRect().height;
        box.style.paddingTop = `${(1.3 - (high() % 1)) % 1}px`; return high() % 1; }""")
    assert 0.2 < part < 0.4, "the case: a height with a part of a pixel, which is lost as it is rounded"
    page.evaluate(f"() => {{ {ROOT}.scrollTop = {ROOT}.scrollHeight; }}")
    card_stood(page)
    state = f"() => [{ROOT}.scrollTop, document.querySelector('#agents-panel > .tab-content').getBoundingClientRect().height, document.querySelector(\"[data-focus-key='pause-g4']\").getBoundingClientRect().top]"
    for n in range(20):
        mock.grants[0].update(last_used=f"2026-12-11T14:{n:02d}:09Z", last_address=f"10.0.0.{n + 10}")
        mock.bump()
        page.locator(".agents-row[data-grant=g1]", has_text=f"10.0.0.{n + 10}").wait_for(state="attached", timeout=20000)
        if n == 0:
            first = page.evaluate(state)          # the first news makes that row a line longer
    now = page.evaluate(state)
    assert all(abs(a - b) < 0.1 for a, b in zip(first, now)), f"{first}, then {now}"
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    page.wait_for_function("() => !document.querySelector('#agents-panel > .tab-content').style.minHeight")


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


def _paused(page, css="[data-focus-key='pause-g1']", by="mouse"):
    page.locator(css).scroll_into_view_if_needed()
    if by == "mouse":
        page.mouse.click(*_middle(page, css))
    else:
        page.focus(css)
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Tab")          # as a user comes there: not every browser shows a focus that a script gave as the keyboard's
        page.keyboard.press(by)
    page.wait_for_function("(css) => document.querySelector(css).textContent.startsWith('Resume')", arg=css, timeout=10000)


ON_THE_BOX = "(name) => document.activeElement.getAttribute('role') === 'group' && document.activeElement.getAttribute('aria-label') === name"


def test_the_box_is_not_given_the_focus_anew_for_each_request_of_the_agent(panel):  # noqa: F811
    """A screen reader would say its name each time."""
    mock, page = _four(panel)
    _paused(page, by="Enter")
    page.wait_for_function(ON_THE_BOX, arg="The agent \u201cAgent 1\u201d, paused")
    page.evaluate(f"() => {{ window.__box = document.activeElement; window.__came = 0; {ROOT}.addEventListener('focusin', () => {{ window.__came += 1; }}); }}")
    for n in range(3):
        mock.grants[0]["last_used"] = f"2026-12-11T14:0{n}:00Z"
        asked = len(mock.count("GET", "state"))
        mock.bump()
        for _ in range(400):
            if len(mock.count("GET", "state")) >= asked + 2:
                break
            page.evaluate("() => new Promise((done) => setTimeout(done, 25))")
    assert page.evaluate("() => [window.__came, document.activeElement === window.__box]") == [0, True]


@pytest.mark.parametrize("how", ["script", "wheel"])
@pytest.mark.parametrize("key", ["Space", "Enter"])
def test_a_key_counts_at_once_on_a_button_that_has_had_the_focus_whatever_scrolled(panel, key, how):  # noqa: F811
    mock, page = _four(panel, paused=True)
    css = GIVES["Resume"][0]
    page.locator(css).scroll_into_view_if_needed()
    page.focus(css)
    page.mouse.move(*_middle(page, css))
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    card_stood(page)
    was = _middle(page, css)
    if how == "script":
        page.evaluate(f"() => {{ {ROOT}.scrollTop -= 40; }}")
    else:
        page.mouse.wheel(0, -40)
        page.wait_for_function("([css, y]) => { const box = document.querySelector(css).getBoundingClientRect(); return Math.abs(box.top + box.height / 2 - y) > 20; }", arg=[css, was[1]])
    page.keyboard.press(key)
    page.wait_for_function("(css) => document.querySelector(css).textContent === 'Pause'", arg=css, timeout=10000)
    assert len(mock.count("POST", "g4/resume")) == 1 and page.locator(".agents-too-soon").inner_text() == ""


def test_a_key_right_after_the_focus_came_and_scrolled_is_refused_once(panel):  # noqa: F811
    mock, page = _four(panel, paused=True)
    css = GIVES["Resume"][0]
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    card_stood(page)
    page.focus(css)          # the browser scrolls to it, as for the Tab key
    page.evaluate("() => new Promise((done) => setTimeout(done, 100))")
    page.keyboard.press("Enter")
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED
    expect_stays(lambda: mock.count("POST", "g4/resume") == [], "nothing is given", page=page, seconds=0.6)
    page.keyboard.press("Enter")
    page.wait_for_function("(css) => document.querySelector(css).textContent === 'Pause'", arg=css, timeout=10000)


@pytest.mark.parametrize("key", ["Space", "Enter"])
@pytest.mark.parametrize("where", ["brought into sight", "out of sight"])
def test_a_key_on_what_takes_away_counts_at_once_wherever_it_stands(panel, where, key):  # noqa: F811
    """What comes into sight is new to the eye, and only what gives something waits for that."""
    mock, page = _four(panel)
    css = "[data-focus-key='pause-g4']"
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    page.locator(css).evaluate("(el) => el.focus({ preventScroll: true })")
    card_stood(page)
    seen = f"(css) => document.querySelector(css).getBoundingClientRect().top < {ROOT}.getBoundingClientRect().bottom"
    assert not page.evaluate(seen, css), "the case: it has the focus and is out of sight"
    if where == "brought into sight":
        page.locator(css).evaluate("(el) => el.scrollIntoView({ block: 'nearest' })")
        assert page.evaluate(seen, css), "the case: the page has brought it into sight"
    page.keyboard.press(key)
    page.wait_for_function("(css) => document.querySelector(css).textContent === 'Resume'", arg=css, timeout=10000)
    assert len(mock.count("POST", "g4/pause")) == 1 and page.locator(".agents-too-soon").inner_text() == ""


TEXT = ".agents-row[data-grant=g1] .agents-row-text"
LAST = ".agents-row[data-grant=g1] [id$='-values']:checked"


def _cut(panel):  # noqa: F811
    """The hand rests on the first row while news makes its text longer than the height that is held: the last tick, which is set, lies below the edge."""
    mock, page = _four(panel)

    def reads(*names):
        mock.grants[0].update(datasets=list(names), scopes={name: {"images": "ask", "values": name == "last.zarr"} for name in names})
        mock.bump()
    reads("last.zarr")
    fold = page.locator(".agents-row[data-grant=g1] .agents-one-dataset", has_text="last")
    fold.locator("summary").click()
    page.wait_for_selector(LAST)
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    x, y = page.evaluate("(css) => { const box = document.querySelector(css).getBoundingClientRect(); return [box.right - 12, box.top + 12]; }", TEXT)
    page.mouse.move(x, y)
    page.wait_for_function("(css) => !document.querySelector(css).style.height", arg=TEXT, timeout=15000)
    page.mouse.move(x, y + 3)
    reads(*(f"n{n}.zarr" for n in range(10)), "last.zarr")
    page.wait_for_selector(f"{TEXT}[data-cut]", timeout=20000)
    below = "([text, tick]) => document.querySelector(tick).getBoundingClientRect().top > document.querySelector(text).getBoundingClientRect().bottom"
    assert page.evaluate(below, [TEXT, LAST]), "the case: the tick lies below the edge"
    return mock, page, (x, y + 3)


def _taken(mock, page):
    page.wait_for_function("(css) => !document.querySelector(css)", arg=LAST, timeout=10000)
    assert len(mock.count("POST", "g1/scope")) == 1 and page.locator(".agents-too-soon").inner_text() == "", "it counted at once"


def test_a_pointer_that_rests_while_the_list_is_scrolled_under_it_has_not_moved(panel):  # noqa: F811
    """Some browsers tell of a move then, at the same place. The hand goes after its time all the same, and the row says all it has to say."""
    _, page, _ = _cut(panel)
    page.evaluate(f"""() => {{ window.__from = performance.now(); let n = 0; window.__rolls = setInterval(() => {{ n += 1; {ROOT}.scrollTop += n % 2 ? 6 : -6; }}, 300); }}""")
    page.wait_for_function("(css) => !document.querySelector(css).hasAttribute('data-cut')", arg=TEXT, timeout=20000)
    took = page.evaluate("() => { clearInterval(window.__rolls); return performance.now() - window.__from; }")
    assert 5000 < took < 13000, f"the hand was there for {took:.0f} ms"


def test_the_first_turn_of_the_wheel_over_a_row_whose_text_is_cut_scrolls_the_list(panel):  # noqa: F811
    _, page, _ = _cut(panel)
    text = "(css) => document.querySelector(css).scrollTop"
    top, was = page.evaluate(TOP), page.evaluate(text, TEXT)
    page.mouse.wheel(0, 200)
    page.wait_for_function(f"(top) => {ROOT}.scrollTop > top + 50", arg=top, timeout=3000)
    assert page.evaluate(text, TEXT) == was, "its own text stays"


def test_one_click_in_a_text_that_is_cut_shows_all_of_it_and_what_takes_away_there(panel):  # noqa: F811
    mock, page, at = _cut(panel)
    page.mouse.click(*at)
    assert page.evaluate("(css) => { const el = document.querySelector(css); return el.scrollHeight <= el.clientHeight + 1 && !el.hasAttribute('data-cut'); }", TEXT), "all of it at once"
    page.locator(LAST).scroll_into_view_if_needed()
    page.mouse.click(*_middle(page, LAST))
    _taken(mock, page)


@pytest.mark.parametrize("news", [False, True], ids=["alone", "news"])
def test_the_tab_key_reaches_what_takes_away_below_the_edge_and_the_text_goes_back_to_its_first_line(panel, news):  # noqa: F811
    mock, page, _ = _cut(panel)
    page.locator(".agents-row[data-grant=g1] .agents-one-dataset", has_text="last").locator("summary").evaluate("(el) => el.focus({ preventScroll: true })")
    for _ in range(6):
        page.keyboard.press("Tab")
        if page.evaluate("(css) => document.activeElement === document.querySelector(css)", LAST):
            break
    in_sight = """([text, tick]) => { const el = document.querySelector(tick), box = el.getBoundingClientRect(), all = document.querySelector(text);
        return document.activeElement === el && all.scrollTop > 0 && document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === el; }"""
    assert page.evaluate(in_sight, [TEXT, LAST]), "the browser brings it into sight"
    if news:          # the row is built anew, and the focus is given back
        page.evaluate("(css) => { window.__was = document.querySelector(css); }", LAST)
        mock.grants[0].update(last_used="2026-12-11T14:00:09Z", last_address="10.0.0.9")
        mock.bump()
        page.wait_for_function("(css) => document.querySelector(css) !== window.__was", arg=LAST, timeout=20000)
        assert page.evaluate("(css) => document.querySelector(css).hasAttribute('data-cut')", TEXT), "the case: the text is still cut"
        assert page.evaluate(in_sight, [TEXT, LAST]), "no key falls on what nobody sees"
    page.keyboard.press("Space")
    _taken(mock, page)
    page.mouse.move(5, 5)
    page.wait_for_function("(css) => { const el = document.querySelector(css); return !el.style.height && el.scrollTop === 0 && !el.hasAttribute('data-cut'); }", arg=TEXT, timeout=15000)


SLOW = """() => { const spin = () => { const until = performance.now() + 480; while (performance.now() < until); requestAnimationFrame(spin); }; requestAnimationFrame(spin); }"""


#: how many frames may be painted after the list has moved before a press for what gives counts: one sees the move, one shows the button, one begins its time,
#: and that is three more, for no frame counts for more than 200 ms of the 600. One is left over
FRAMES = 7


@pytest.mark.parametrize("pace", ["twice a second", "as ever"])
@pytest.mark.parametrize("what", ["Resume", "Pause"])
def test_a_page_that_paints_twice_a_second_takes_a_press_all_the_same(panel, what, pace):  # noqa: F811
    """As with a large plot and no graphics card: what gives counts after a few frames, what takes away at once. At the ordinary pace what gives counts within three seconds."""
    mock, page = _four(panel, paused=what == "Resume")
    css, tail = GIVES["Resume"][0], "g4/resume" if what == "Resume" else "g4/pause"
    page.locator(css).scroll_into_view_if_needed()
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    card_stood(page)
    page.evaluate("""(css) => { window.__moved = 0; window.__downs = []; window.__took = []; window.__frames = [];
        const each = () => { window.__frames.push(performance.now()); requestAnimationFrame(each); }; requestAnimationFrame(each);
        addEventListener('pointerdown', () => { window.__downs.push(performance.now()); }, true);
        addEventListener('click', (event) => { if (event.target.matches(css)) window.__took.push(performance.now()); }); }""", css)
    if pace == "twice a second":
        page.evaluate(SLOW)
    page.evaluate(f"() => {{ {ROOT}.scrollTop -= 40; window.__moved = performance.now(); }}")
    now = _middle(page, css)
    until = time.monotonic() + 15
    while time.monotonic() < until:
        page.mouse.click(*now)
        if what == "Pause" or page.evaluate("() => window.__took.length"):
            break
    for _ in range(40):
        if mock.count("POST", tail):
            break
        page.evaluate("() => new Promise((done) => setTimeout(done, 50))")
    downs, took = page.evaluate("() => [window.__downs, window.__took]")
    before = page.evaluate("() => window.__downs.map((at) => window.__frames.filter((it) => it > window.__moved && it <= at).length)")          # each press: the frames painted since the move
    said = f"{what}, {pace}: the presses after {before} frames, at {[round(at - downs[0]) for at in downs]} ms from the first one; it counted {[round(at - downs[0]) for at in took]} ms after that"
    warnings.warn(said)
    assert len(mock.count("POST", tail)) == 1 and len(took) == 1, f"it counted once; {said}"
    assert what == "Resume" or len(downs) == 1, f"a stop counts by its first press; {said}"
    assert what == "Pause" or took[0] - page.evaluate("() => window.__moved") > 600, f"too soon after the move; {said}"
    after = took[0] - downs[0]          # of the first press: until that is there, each step of the test waits for a frame in some browsers
    if what == "Pause":
        assert after < 1500, said
    elif pace == "as ever":
        assert after < 3000, said
    else:
        assert all(frames < FRAMES for frames in before[:-1]), f"a press after {FRAMES} frames was refused; {said}"
        assert after < 10000, said


def test_a_page_that_stands_still_gives_the_focus_that_came_no_time(panel):  # noqa: F811
    """The focus brought the button into sight, and nobody can have seen that before the page painted it."""
    mock, page = _four(panel, paused=True)
    css = GIVES["Resume"][0]
    page.evaluate(f"() => {{ {ROOT}.scrollTop = 0; }}")
    page.wait_for_selector(f"{css}:not([aria-disabled])", state="attached")
    card_stood(page)
    page.evaluate("(css) => { document.querySelector(css).focus(); const until = performance.now() + 2000; while (performance.now() < until); }", css)
    page.keyboard.press("Enter")
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED
    expect_stays(lambda: mock.count("POST", "g4/resume") == [], "nothing is given", page=page, seconds=0.6)
    card_stood(page)
    page.keyboard.press("Enter")
    page.wait_for_function("(css) => document.querySelector(css).textContent === 'Pause'", arg=css, timeout=10000)
    assert len(mock.count("POST", "g4/resume")) == 1


@pytest.mark.parametrize("after", [0, 300, 1000])
def test_what_moves_in_a_box_that_scrolls_by_itself_has_its_time_from_then(panel, after):  # noqa: F811
    mock, page = _four(panel)
    css = GIVES["a tick"][0]
    page.locator(css).scroll_into_view_if_needed()
    page.evaluate("""(css) => { const box = document.querySelector(css).closest('.agents-row-text'); box.style.maxHeight = `${box.offsetHeight - 30}px`; box.style.overflowY = 'auto'; window.__box = box; }""", css)
    page.locator(css).scroll_into_view_if_needed()
    card_stood(page)
    was = _middle(page, css)
    page.evaluate("(ms) => { window.__box.scrollTop += window.__box.scrollTop > 10 ? -20 : 20; return new Promise((done) => setTimeout(done, ms)); }", after)
    now = _middle(page, css)
    assert abs(now[1] - was[1]) > 8, "the case: it moved within the box"
    page.mouse.click(*now)
    if after < 600:
        assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED
        expect_stays(lambda: mock.count("POST", "g4/scope") == [], "nothing is given", page=page, seconds=0.6)
    else:
        page.wait_for_function("(css) => document.querySelector(css).checked", arg=css)
        expect_stays(lambda: len(mock.count("POST", "g4/scope")) <= 1, "one press gives it once", page=page, seconds=0.3)
        assert len(mock.count("POST", "g4/scope")) == 1


@pytest.mark.parametrize("what", ["Resume", "Pause"])
def test_a_page_that_stands_still_gives_what_moved_no_time(panel, what):  # noqa: F811
    """Nobody can have seen the button at its new place meanwhile. What takes away counts at once all the same."""
    mock, page = _four(panel, paused=what == "Resume")
    css, tail = GIVES["Resume"][0], "g4/resume" if what == "Resume" else "g4/pause"
    page.locator(css).scroll_into_view_if_needed()
    page.wait_for_selector(f"{css}:not([aria-disabled])")
    card_stood(page)
    was = _middle(page, css)
    page.evaluate(f"""(css) => new Promise((done) => requestAnimationFrame(() => {{ {ROOT}.scrollTop -= 40; const until = performance.now() + 2000;
        setTimeout(() => {{ while (performance.now() < until); done(); }}, 0); }}))""", css)
    now = _middle(page, css)
    assert abs(now[1] - was[1]) > 20, "the case: it moved"
    page.mouse.click(*now)
    if what == "Pause":
        page.wait_for_function("(css) => document.querySelector(css).textContent === 'Resume'", arg=css, timeout=10000)
        assert len(mock.count("POST", tail)) == 1
        return
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED
    expect_stays(lambda: mock.count("POST", tail) == [], "nothing is given", page=page, seconds=0.6)
    card_stood(page)
    page.mouse.click(*now)
    page.wait_for_function("(css) => document.querySelector(css).textContent === 'Pause'", arg=css, timeout=10000)
    assert len(mock.count("POST", tail)) == 1
