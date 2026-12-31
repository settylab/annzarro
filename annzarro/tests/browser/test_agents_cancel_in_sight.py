"""The Cancel of a drawing at the Agents panel's lower end (static/css/agents.css, static/js/agents/panel-below.js): it is in sight in a small window too, whatever else
stands there, and it stays at its place. Beside a sentence about a stop the drawing says whose it is, and both are in sight.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_page import _render
from annzarro.tests.browser.test_agents_press_guard import KINDS, _wait, server, world  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

NAMES = ["Analysis of the third floor, one", "Analysis of the third floor, two", "Analysis of the third floor, three"]
SMALL = [(320, 640, 100), (390, 844, 100), (720, 450, 100), (390, 844, 200)]          # width, height, letters in per cent
CASES = {"argvalues": SMALL, "ids": lambda s: f"{s[0]}x{s[1]}-{s[2]}"}
#: what of the lower end is in sight
SEES = """() => { const foot = document.querySelector('.agents-below'), f = foot.getBoundingClientRect(), line = foot.querySelector('.agents-drawing'), l = line.parentNode.getBoundingClientRect();
    const said = [...foot.querySelectorAll('.agents-not-yet, .agents-aside > *')].find((n) => n.offsetHeight), s = said && said.getBoundingClientRect();
    return { foot: f.height, line: l.height, scrolled: foot.scrollTop, full: foot.scrollHeight - foot.clientHeight,
        cancels: [...line.querySelectorAll('button')].map((b) => { const r = b.getBoundingClientRect(), x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2; return { x, y, met: document.elementFromPoint(x, y) === b }; }),
        names: [...line.querySelectorAll('.agents-frame-inline')].map((n) => { const r = n.getBoundingClientRect(); return r.top >= l.top && r.bottom <= l.bottom && r.right <= l.right && n.scrollWidth <= n.clientWidth + 1; }),
        said: s && { begins: s.top - f.top, lines: (Math.min(s.bottom, l.top) - s.top) / parseFloat(getComputedStyle(said).lineHeight) } }; }"""


@pytest.fixture(scope="module")
def browser(request):
    """With its scroll bars shown, as people have them: a bar takes some of the width. The Firefox of the tests has none that does, by no setting."""
    ways = {"chromium": {"ignore_default_args": ["--hide-scrollbars"]}}
    with sync_playwright() as p:
        b = p.chromium.launch(**ways.get(request.config.getoption("--engine"), {}))
        yield b
        b.close()


def _draws(world, size, agents=1):  # noqa: F811
    """A small window with a drawing that waits, for each of so many agents."""
    page, mock = world.open(), world.mock
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("(size) => { document.documentElement.style.fontSize = `${size}%`; }", size[2])
    mock.renders += [_render(f"d{n}", status="queued", agent=name, dataset=world.a) for n, name in enumerate(NAMES[:agents], 1)]
    mock.bump()
    world.show()
    show_part(page, "Agents")
    page.wait_for_function("(n) => document.querySelectorAll('.agents-drawing button').length === n", arg=agents, timeout=20000)
    card_stood(page)
    return page, mock


def _asks(world, page):  # noqa: F811
    card = KINDS["draw"].make(world.mock, 1, world.a)
    world.mock.bump()
    page.wait_for_function("() => document.querySelector('.agents-waits').offsetHeight > 0", timeout=20000)
    return card


@pytest.mark.parametrize("how", ["no answer", "the connection breaks", "no answer, and the lines were scrolled"])
@pytest.mark.parametrize("size", **CASES)
def test_a_cancel_without_an_answer_and_what_is_said_of_it_are_both_in_sight(world, size, how):  # noqa: F811
    page, mock = _draws(world, size)
    _asks(world, page)
    tried = []
    page.route("**/renders/*/cancel*", lambda route: (tried.append(route.request.url), route.abort() if how == "the connection breaks" else None))
    if "scrolled" in how:
        page.evaluate("() => { document.querySelector('.agents-below').scrollTop = 1000; }")
    before = page.evaluate(SEES)
    assert before["cancels"][0]["met"], f"in sight as it comes: {before}"
    page.mouse.click(before["cancels"][0]["x"], before["cancels"][0]["y"])
    page.wait_for_function("() => [...document.querySelectorAll('.agents-below .agents-not-yet, .agents-below .agents-aside > *')].some((n) => n.offsetHeight)", timeout=20000)
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    after = page.evaluate(SEES)
    assert after["cancels"][0]["met"] and abs(after["cancels"][0]["y"] - before["cancels"][0]["y"]) <= 1, f"the same place: {before} {after}"
    assert after["said"]["begins"] >= 0 and after["said"]["lines"] >= 2, f"the sentence begins in sight: {after}"
    assert after["names"] == [size[2] == 100], f"whose drawing it is, whole; with very large letters its beginning: {after}"
    assert after["line"] <= after["foot"] / 2, f"the sentence has the greater part: {after}"
    page.mouse.click(after["cancels"][0]["x"], after["cancels"][0]["y"])
    _wait(page, lambda: len(tried) == 2, "the second press is one more")


@pytest.mark.parametrize("size", **CASES)
def test_a_line_that_comes_and_goes_above_it_leaves_the_cancel_under_a_held_press(world, size):  # noqa: F811
    page, mock = _draws(world, size)
    at = page.evaluate(SEES)["cancels"][0]
    page.mouse.move(at["x"], at["y"])
    page.mouse.down()
    card = _asks(world, page)
    came = page.evaluate(SEES)["cancels"][0]
    world.forget(card)
    page.wait_for_function("() => document.querySelector('.agents-waits').offsetHeight === 0", timeout=20000)
    went = page.evaluate(SEES)["cancels"][0]
    page.mouse.up()
    assert came["met"] and went["met"] and abs(came["y"] - at["y"]) <= 1 and abs(went["y"] - at["y"]) <= 1, f"the same place: {at} {came} {went}"
    page.wait_for_selector(".agents-drawing", state="detached", timeout=10000)
    assert len(mock.count("POST", "d1/cancel")) == 1, "the press counted"


def test_two_agents_whose_names_differ_at_their_end_are_told_apart_beside_a_sentence(world):  # noqa: F811
    page, mock = _draws(world, SMALL[1], agents=2)
    page.route("**/renders/*/cancel*", lambda route: None)
    page.locator(".agents-drawing button").first.click()
    page.wait_for_function("() => document.querySelector('.agents-below .agents-not-yet').offsetHeight", timeout=20000)
    seen = page.evaluate(SEES)
    assert [c["met"] for c in seen["cancels"]] == [True, True] and seen["names"] == [True, True], f"{seen}"
    read = page.locator(".agents-drawing").text_content()          # a screen reader has all the words
    assert read.count("Waiting to draw 2 plots") == 2 and all(name in read for name in NAMES[:2])


REACH = """(n) => { const foot = document.querySelector('.agents-below'), all = foot.querySelector('.agents-drawing').parentNode, b = all.querySelectorAll('button')[n];
    all.scrollTop += b.getBoundingClientRect().bottom - all.getBoundingClientRect().bottom + 12;
    const r = b.getBoundingClientRect(), x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2; return { x, y, met: document.elementFromPoint(x, y) === b }; }"""


LYING = [(568, 320, 200), (844, 390, 200)]          # a phone held sideways


#: whether each Cancel is whole in sight within the foot and within the drawings' own part, and Pause all agents
WHOLE = """() => { const foot = document.querySelector('.agents-below'), part = foot.querySelector('.agents-drawing').parentNode, f = foot.getBoundingClientRect(), p = part.getBoundingClientRect();
    const seen = (b) => { const r = b.getBoundingClientRect(), x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2; return { x, y, met: document.elementFromPoint(x, y) === b, r }; };
    return { part: part.clientHeight, cancels: [...part.querySelectorAll('button')].map((b) => { const s = seen(b); return { x: s.x, y: s.y, whole: s.met && s.r.top >= Math.max(f.top, p.top) - 1 && s.r.bottom <= Math.min(f.bottom, p.bottom) + 1 }; }),
        pause: seen([...document.querySelectorAll('#agents-panel button')].find((b) => b.textContent.trim() === 'Pause all agents')).met }; }"""


#: a button of the panel above its lower end, by its word, and whether a press at its middle meets it
ABOVE = """(word) => { const b = [...document.querySelectorAll('#agents-panel button')].find((n) => n.getClientRects().length && !n.closest('.agents-below') && n.textContent.trim().startsWith(word) && (word !== 'Pause' || n.closest('.agents-row')));
    if (!b) return null; const r = b.getBoundingClientRect(), x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2; return { x, y, met: document.elementFromPoint(x, y) === b, focus: document.activeElement === b }; }"""


@pytest.mark.parametrize("hand", ["wheel", "Tab"])
@pytest.mark.parametrize("word,part", [("Review", "For you"), ("Pause", "Agents"), ("Pause all", "Agents"), ("Agents", "For you")], ids=["a question", "an agent's own Pause", "Pause all agents", "a part's name"])
@pytest.mark.parametrize("size", LYING, ids=lambda s: f"{s[0]}x{s[1]}")
def test_beside_a_drawing_in_a_very_low_window_with_very_large_letters_what_stands_above_is_come_to_and_pressed(world, size, word, part, hand):  # noqa: F811
    page, mock = _draws(world, size, agents=2)
    KINDS["review a request"].make(mock, 1, world.a)
    mock.bump()
    page.wait_for_function("() => document.querySelector('.agents-waits').offsetHeight > 0", timeout=20000)
    show_part(page, part)
    page.wait_for_function(f"(word) => !!({ABOVE})(word)", arg=word, timeout=20000)
    if hand == "wheel":
        page.mouse.move(60, 60)
        for step in [30] * 120 + [-30] * 240:          # a turn goes no farther than the little of the list that is seen
            if page.evaluate(ABOVE, word)["met"]:
                break
            page.mouse.wheel(0, step)
            page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    else:
        page.evaluate("() => document.querySelector('#agents-panel button').focus()")
        for _ in range(80):
            if page.evaluate(ABOVE, part if word == "Agents" else word)["focus"]:          # Tab comes to the name of the part that is open, an arrow to the others
                break
            page.keyboard.press("Tab")
        if word == "Agents":
            page.keyboard.press("ArrowRight")
        assert page.evaluate(ABOVE, word)["focus"], "the case"
    at = page.evaluate(ABOVE, word)
    assert at["met"], f"come to: {at}"
    assert page.evaluate(WHOLE)["pause"], "and the stop for all stays in sight"
    card_stood(page)
    page.mouse.click(at["x"], at["y"]) if hand == "wheel" else page.keyboard.press("Enter")
    if word == "Review":
        page.wait_for_selector(".modal.show", timeout=20000)
    elif word == "Pause":
        _wait(page, lambda: len(mock.count("POST", "/pause")) == 1, "that agent is paused")
    elif word == "Pause all":
        _wait(page, lambda: len(mock.count("POST", "pause-all")) == 1, "all are paused")
    else:
        page.wait_for_selector("#agents-pane-agents.active", timeout=20000)


# Two drawings in a window held sideways are not asked: neither the wheel nor the Tab key brings a Cancel into sight there. Pause all agents ends both, asked above.
@pytest.mark.parametrize("size,agents", [(LYING[0], 1), (LYING[1], 1), ((320, 640, 200), 1), ((320, 640, 200), 2)], ids=lambda v: f"{v[0]}x{v[1]}" if isinstance(v, tuple) else str(v))
def test_where_a_cancel_has_no_room_the_stop_for_all_is_in_sight_and_the_tab_key_comes_to_each_cancel(world, size, agents):  # noqa: F811
    page, mock = _draws(world, size, agents=agents)
    _asks(world, page)
    assert page.evaluate(WHOLE)["pause"], "the stop for all"
    page.evaluate("() => document.querySelector('#agents-panel button').focus()")
    met = """() => { const b = document.activeElement, r = b.getBoundingClientRect(); return document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2) === b; }"""
    for n in range(agents):          # each of them, the newest first
        for _ in range(60):
            if page.evaluate("(n) => document.activeElement === document.querySelectorAll('.agents-drawing button')[n]", n):
                break
            page.keyboard.press("Tab")
        else:
            raise AssertionError(f"Tab comes to it: {n}")
        assert page.evaluate(met), f"in sight with the focus: {n} {page.evaluate(WHOLE)}"
    card_stood(page)
    page.keyboard.press("Enter")
    _wait(page, lambda: len(mock.count("POST", "d1/cancel")) == 1, "the press was for that drawing")
    assert not mock.count("POST", "d2/cancel"), "and for no other"


A_BAR = """() => { const box = document.body.appendChild(document.createElement('div')); box.style.cssText = 'position: absolute; width: 60px; height: 60px; overflow-y: scroll';
    const wide = box.offsetWidth - box.clientWidth; box.remove(); return wide; }"""
#: what the drawings need, and what they may have (agents.css)
ROOM = """(said) => { const foot = parseFloat(document.querySelector('.agents-below').style.maxHeight), part = document.querySelector('.agents-drawing').parentNode;
    return { needs: part.scrollHeight, high: part.offsetHeight, over: part.scrollHeight - part.clientHeight,
        most: said ? foot / 2 : foot - 3 * parseFloat(getComputedStyle(document.documentElement).fontSize) }; }"""


@pytest.mark.parametrize("which", [0, -1], ids=["the first", "the last"])
@pytest.mark.parametrize("size,agents", [(SMALL[0], 2), (SMALL[0], 3), (SMALL[1], 3), (SMALL[3], 2)], ids=["320x640-two", "320x640-three", "390x844-three", "390x844-200-two"])
def test_of_several_drawings_the_pressed_cancel_and_the_sentence_are_in_sight(world, size, agents, which):  # noqa: F811
    page, mock = _draws(world, size, agents=agents)
    _asks(world, page)
    tried = []
    page.route("**/renders/*/cancel*", lambda route: tried.append(route.request.url))
    show = page.evaluate("""() => { const foot = document.querySelector('.agents-below'), b = foot.querySelector('.agents-waits button'); foot.scrollTop = 0;
        foot.scrollTop += b.getBoundingClientRect().top - foot.getBoundingClientRect().top - 4; const r = b.getBoundingClientRect(); return document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2) === b; }""")
    assert show, "what stands above the drawings can be reached"
    for n in range(agents):
        assert page.evaluate(REACH, n)["met"], f"each Cancel can be reached: {n}"
    at = page.evaluate(REACH, which % agents)
    page.mouse.click(at["x"], at["y"])
    page.wait_for_function("() => document.querySelector('.agents-below .agents-not-yet').offsetHeight", timeout=20000)
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    seen = page.evaluate(SEES)
    assert seen["said"]["begins"] >= 0 and seen["said"]["lines"] >= 2, f"the sentence begins in sight: {seen}"
    assert seen["cancels"][which]["met"] and seen["names"][which] == (size[2] == 100), f"the pressed one is in sight: {seen}"
    for n in range(agents):
        assert page.evaluate(REACH, n)["met"], f"each Cancel can be reached: {n}"
    _wait(page, lambda: len(tried) == 1 and f"d{agents - which % agents}/" in tried[0], "the press was for that drawing")


ENDS = [(size, 3, ends, hand) for size in ((1400, 900, 100), SMALL[0]) for ends in range(3) for hand in range(3) if ends != hand] + [(SMALL[0], 2, 0, 1), (SMALL[0], 2, 1, 0)]


@pytest.mark.parametrize("size,agents,ends,hand", ENDS, ids=lambda v: f"{v[0]}x{v[1]}" if isinstance(v, tuple) else str(v))
def test_a_drawing_that_ends_moves_the_cancel_of_no_other(world, size, agents, ends, hand):  # noqa: F811
    """A hand is on its way to that one: the stop is for that drawing and for no other."""
    page, mock = _draws(world, size, agents=agents)
    asked = []
    page.route("**/renders/*/cancel*", lambda route: asked.append(route.request.url))
    at = page.evaluate(REACH, hand)
    assert at["met"], f"the case: the Cancel is in sight {at}"
    page.mouse.move(at["x"], at["y"])
    page.evaluate("""([n, all]) => { const button = document.querySelectorAll('.agents-drawing button')[n], y = () => button.getBoundingClientRect().top, was = y(), moves = (window.__moves = []); let since = 0;
        const frame = () => { if (document.querySelectorAll('.agents-drawing button').length < all) { since ||= performance.now(); moves.push(Math.abs(y() - was)); }
            if (!since || performance.now() - since < 450) requestAnimationFrame(frame); else window.__told = true; }; frame(); }""", [hand, agents])
    mock.renders.pop(agents - 1 - ends)          # the newest is on top
    mock.bump()
    page.wait_for_function("(n) => document.querySelectorAll('.agents-drawing button').length === n", arg=agents - 1, polling="raf", timeout=20000)
    page.mouse.click(at["x"], at["y"])
    page.wait_for_function("() => window.__told", timeout=5000)
    moves = page.evaluate("() => window.__moves")
    assert len(moves) > 3 and max(moves) <= 1, f"the same place: {moves}"
    _wait(page, lambda: len(asked) == 1 and f"d{agents - hand}/" in asked[0], "the press was for the drawing under the hand")
    page.wait_for_function("(n) => document.querySelector('.agents-drawing').childNodes.length === n", arg=agents - 1, timeout=5000)          # the empty place goes


@pytest.mark.parametrize("beside", ["nothing more", "a sentence", "an agent waits"])
@pytest.mark.parametrize("agents,hand", [(1, 0), (2, 0), (2, 1)], ids=str)
@pytest.mark.parametrize("size", [(1400, 900, 100), SMALL[0], SMALL[1]], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_drawing_that_comes_moves_the_cancel_of_no_other(world, size, agents, hand, beside):  # noqa: F811
    page, mock = _draws(world, size, agents=agents)
    said = beside == "a sentence"
    if beside == "an agent waits":
        _asks(world, page)          # in a small window the lower end scrolls by that line already
        card_stood(page)
    bar = page.evaluate(A_BAR) > 0
    assert bar or page.context.browser.browser_type.name == "firefox", "the case: a scroll bar takes room in this browser"
    asked = []
    page.route("**/renders/*/cancel*", lambda route: asked.append(route.request.url))
    at = page.evaluate(REACH, hand)
    if said:
        page.mouse.click(at["x"], at["y"])
        page.wait_for_function("() => document.querySelector('.agents-below .agents-not-yet').offsetHeight", timeout=20000)
        page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
        at = page.evaluate(REACH, hand)
    assert at["met"], f"the case: the Cancel is in sight {at}"
    before = len(asked)
    page.mouse.move(at["x"], at["y"])
    page.evaluate("(n) => { window.__hand = document.querySelectorAll('.agents-drawing button')[n]; window.__was = window.__hand.getBoundingClientRect().top; }", hand)
    mock.renders.append(_render("d9", status="queued", agent=NAMES[agents], dataset=world.a))          # as long as the others: a short one leaves room
    mock.bump()
    page.wait_for_function("(n) => document.querySelectorAll('.agents-drawing button').length === n", arg=agents + 1, polling="raf", timeout=20000)
    page.mouse.click(at["x"], at["y"])
    moved = page.evaluate("() => Math.abs(window.__hand.getBoundingClientRect().top - window.__was)")
    assert moved <= 1, f"the same place: {moved}"
    room = page.evaluate(ROOM, said)
    more = room["needs"] > room["most"]
    assert more or not (size[0] == 320 or (size[0] == 390 and agents == 2 and bar)), f"the case: they need more than the room they are to have {room}"
    assert not more or room["over"] > 0, f"they scroll within themselves {room}"
    _wait(page, lambda: len(asked) == before + 1 and f"d{agents - hand}/" in asked[-1], "the press was for the drawing under the hand")


@pytest.mark.parametrize("press", ["on its way", "mouse", "Space"])
@pytest.mark.parametrize("size", [(1400, 900, 100), SMALL[0], SMALL[1]], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_drawing_allowed_later_than_one_asked_for_after_it_moves_no_cancel(world, size, press):  # noqa: F811
    """The user says yes to it in another tab, or the answer to the yes comes late: the hand is on the Cancel of the one that stands."""
    world.mock.renders.append(_render("d0", agent=NAMES[2], dataset=world.a))          # it asked first, and waits for the user
    page, mock = _draws(world, size)
    asked = []
    page.route("**/renders/*/cancel*", lambda route: asked.append(route.request.url))
    at = page.evaluate(REACH, 0)
    assert at["met"], f"the case: the Cancel is in sight {at}"
    page.evaluate("() => { window.__hand = document.querySelector('.agents-drawing button'); window.__was = window.__hand.getBoundingClientRect().top; }")
    page.mouse.move(at["x"], at["y"])
    if press == "mouse":
        page.mouse.down()
    elif press == "Space":
        page.locator("[data-focus-key='cancel-d1']").focus()
        page.keyboard.down("Space")
    mock.renders[0]["status"] = "queued"
    mock.bump()
    page.locator("[data-focus-key='cancel-d0']").wait_for(timeout=20000)
    if press == "Space":
        page.keyboard.up("Space")
    elif press == "mouse":
        page.mouse.up()
    else:
        page.mouse.click(at["x"], at["y"])
    _wait(page, lambda: asked, "the press counts")
    expect_stays(lambda: len(asked) == 1 and "d1/" in asked[0], "it was for the drawing under the hand, once", page=page, seconds=1)
    stands = page.evaluate("() => [window.__hand.isConnected, Math.abs(window.__hand.getBoundingClientRect().top - window.__was)]")
    assert stands[0] and stands[1] <= 1, f"the same button at the same place: {stands}"


def test_the_limit_goes_with_the_last_empty_place(world):  # noqa: F811
    page, mock = _draws(world, SMALL[0], agents=3)
    at = page.evaluate(REACH, 2)
    assert at["met"], f"the case: the Cancel is in sight {at}"
    for left in (2, 1):
        mock.renders.pop()
        mock.bump()
        page.wait_for_function("(n) => document.querySelectorAll('.agents-drawing button').length === n", arg=left, polling="raf", timeout=20000)
    page.wait_for_function("() => document.querySelector('.agents-drawing').childNodes.length === 1", timeout=5000)
    room = page.evaluate(ROOM, False)
    assert room["over"] == 0, f"one drawing has all the height it needs {room}"
    assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest(\"[data-focus-key='cancel-d1']\")", [at["x"], at["y"]]), "its Cancel is where it was"


def test_a_second_press_on_a_cancel_that_counted_is_for_no_other_drawing(world):  # noqa: F811
    page, mock = _draws(world, SMALL[1], agents=2)
    at = page.evaluate(REACH, 1)
    page.mouse.click(at["x"], at["y"])
    page.wait_for_function("() => document.querySelectorAll('.agents-drawing button').length === 1", polling="raf", timeout=20000)
    page.mouse.click(at["x"], at["y"])
    expect_stays(lambda: not mock.count("POST", "d2/cancel"), "the other agent's drawing is not stopped by it", page=page, seconds=1)
    assert len(mock.count("POST", "d1/cancel")) == 1


@pytest.mark.parametrize("size", SMALL[:2], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_press_just_as_the_last_drawing_ends_meets_nothing(world, size):  # noqa: F811
    page, mock = _draws(world, size)
    _asks(world, page)
    at = page.evaluate(SEES)["cancels"][0]
    page.evaluate("""([x, y]) => { const ends = (window.__ends = []); let since = 0; const frame = () => { const gone = !document.querySelector('.agents-drawing'); since ||= gone ? performance.now() : 0;
        if (gone) ends.push([performance.now() - since, !!document.elementFromPoint(x, y)?.closest('button, a, .agents-waits, .tab-content')]); if (!since || performance.now() - since < 450) requestAnimationFrame(frame); else window.__told = true; }; frame(); }""", [at["x"], at["y"]])
    mock.renders.clear()
    mock.bump()
    page.wait_for_function("() => window.__told", timeout=20000)
    ends = page.evaluate("() => window.__ends")
    assert len(ends) > 3 and not any(met for ms, met in ends), f"its place takes the press for a moment: {ends}"


def test_lines_scrolled_by_hand_stay_so_when_the_panel_is_painted_again(world):  # noqa: F811
    page, mock = _draws(world, SMALL[0])
    _asks(world, page)
    page.evaluate("() => { document.querySelector('.agents-below').scrollTop = 7; }")
    assert page.evaluate(SEES)["scrolled"] == 7, "the case: the lines scroll"
    mock.renders[0]["status"] = "drawing"
    mock.bump()
    page.wait_for_function("() => document.querySelector('.agents-drawing').textContent.startsWith('Drawing ')", timeout=20000)
    assert page.evaluate(SEES)["scrolled"] == 7


def test_what_has_the_focus_there_is_not_behind_the_drawing(world):  # noqa: F811
    page, mock = _draws(world, SMALL[0])
    _asks(world, page)
    page.evaluate("() => { document.querySelector('.agents-below').scrollTop = 0; }")
    shows = """() => { const b = document.querySelector('.agents-waits button'), r = b.getBoundingClientRect(); return document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2) === b; }"""
    page.evaluate("() => document.querySelector('.agents-waits button').focus()")
    page.wait_for_function(shows, timeout=5000)


@pytest.mark.parametrize("press", ["mouse", "Space"])
def test_a_cancel_that_got_lost_counts_as_it_is_pressed_again_and_then_nothing_is_said_of_it(world, press):  # noqa: F811
    """The sentence names the button that stands beside it; the first request never has an answer."""
    page, mock = _draws(world, (1400, 900, 100))
    lost = []
    page.route("**/renders/*/cancel*", lambda route: lost.append(route) if not lost else route.fallback())
    cancel, said = page.locator(".agents-drawing button"), page.locator(".agents-below .agents-not-yet")
    cancel.click()
    page.wait_for_function("() => document.querySelector('.agents-below .agents-not-yet').textContent.includes('Press Cancel again, or Revoke.')", timeout=20000)
    card_stood(page)
    assert not mock.count("POST", "d1/cancel"), "the server has not heard of it"
    if press == "mouse":
        cancel.click()
    else:
        cancel.focus()
        page.keyboard.press("Space")
    page.wait_for_selector(".agents-drawing", state="detached", timeout=10000)
    assert len(mock.count("POST", "d1/cancel")) == 1, "the second press counted"
    said.wait_for(state="hidden", timeout=5000)
    lost[0].abort()
    expect_stays(lambda: "Cancel again" not in page.inner_text("#agents-panel"), "the lost request says nothing more as it breaks", page=page)


@pytest.mark.parametrize("first, second, known", [("slow", "lost", True), ("lost", "refused", False)], ids=["the first was only slow", "the second is refused"])
def test_two_presses_on_one_cancel_are_told_of_by_what_is_known_of_the_drawing(world, first, second, known):  # noqa: F811
    """An answer to either ends what is said of both; a refusal that says nothing of the drawing (signed out meanwhile) leaves the lost one unknown."""
    page, mock = _draws(world, (1400, 900, 100))
    out = []
    page.route("**/renders/*/cancel*", lambda route: out.append(route))
    cancel, said = page.locator(".agents-drawing button"), page.locator(".agents-below .agents-not-yet")
    cancel.click()
    page.wait_for_function("() => document.querySelector('.agents-below .agents-not-yet').textContent.includes('Press Cancel again, or Revoke.')", timeout=20000)
    card_stood(page)
    cancel.click()
    _wait(page, lambda: len(out) == 2, "both are out")
    if known:
        out[0].fallback()
        page.wait_for_selector(".agents-drawing", state="detached", timeout=10000)
        said.wait_for(state="hidden", timeout=5000)
        assert len(mock.count("POST", "d1/cancel")) == 1
        out[1].abort()
        expect_stays(lambda: "Cancel again" not in page.inner_text("#agents-panel"), "the lost second press says nothing more as it breaks", page=page)
    else:
        out[1].fulfill(status=403, json={"error": "forbidden"})
        panel = page.locator("#agents-panel")
        _wait(page, lambda: "That did not work. Try again." in panel.inner_text(), "the refusal is told")
        out[0].abort()
        _wait(page, lambda: "this choice may or may not have arrived" in panel.inner_text() and "Press Cancel again, or Revoke." in panel.inner_text(), "the lost one is told as not known")
        assert cancel.is_enabled(), "and the press that is left stands beside it"
