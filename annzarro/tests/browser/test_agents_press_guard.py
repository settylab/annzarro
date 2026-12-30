"""A press counts for the card the user saw (static/js/agents/press-guard.js): what an agent brings under the finger takes no press until it has stood there
a moment, what stood takes the first one, and what stops an agent never waits. The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import grant  # noqa: E402
from annzarro.tests.browser.test_agents_page import _render  # noqa: E402
from annzarro.tests.browser.test_agents_proposals import CHANGED, _doc, _mock, _open, _wait, browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.waits import card_stood, expect_stays  # noqa: E402

SAID = "This card has just changed. Read it, then press again."
MOVED = "This has just moved. Look at it, then press again."
UNSEEN = "This was out of sight, so the press did not count. Look at it, then press again."
STILL_MS = 600      # press-guard.js


class Kind:
    """One sort of card with a button that gives something: how an agent makes it, and what a press of it does."""

    def __init__(self, button, make, done, attr):
        self.button, self.make, self.done, self.attr = button, make, done, attr


def _drawing(mock, n, a):
    mock.renders.append(_render(f"r{n}", dataset=a))
    mock.bump()
    return f"r{n}"


def _proposal(mode):
    return lambda mock, n, a: mock.propose(_doc(CHANGED), dataset=a, mode=mode, pid=f"{n:032x}")["id"]


def _guide(mock, n, a):
    guide = mock.offer_guide(("open-dataset", "Press it."), dataset=a)
    guide["id"] = f"{n:032x}"
    return guide["id"]


def _request(mock, n, a):
    mock.grants.append(grant(f"p{n}", name="Agent", status="pending", datasets=[], scopes={}))
    mock.bump()
    return f"p{n}"


def _sent(tail):
    return lambda page, mock, cid: len(mock.count("POST", f"{cid}/{tail}"))


KINDS = {
    "draw": Kind("Draw", _drawing, _sent("consent"), "render"),
    "decline": Kind("Decline", _drawing, _sent("decline"), "render"),
    "accept": Kind("Accept", _proposal("replace"), _sent("accept"), "proposal"),
    "add": Kind("Add", _proposal("add"), _sent("accept"), "proposal"),
    "start a guide": Kind("Start guide", _guide, _sent("start"), "offer"),
    "review a request": Kind("Review…", _request, lambda page, mock, cid: page.locator(".modal.show").count(), "grant"),
    "deny a request": Kind("Deny", _request, _sent("deny"), "grant"),
    "decline a proposal": Kind("Decline", _proposal("replace"), _sent("decline"), "proposal"),
    "decline a guide": Kind("Decline", _guide, _sent("decline"), "offer"),
}
#: a refusal gives nothing, and the agent can ask again
AT_ONCE = [name for name in KINDS if name.startswith(("decline", "deny"))]


@pytest.fixture
def world(browser, server):  # noqa: F811
    contexts = []

    class World:
        a = server[1]
        mock = _mock(server[1])

        def open(self):
            ctx, self.page = _open(browser, server, self.mock)
            contexts.append(ctx)
            return self.page

        def show(self):
            self.page.click("#btn-agents")
            self.page.wait_for_selector("#agents-panel:not([hidden])")

        def button(self, kind, cid):
            return self.page.locator(f".agents-card[data-{kind.attr}='{cid}'] button", has_text=kind.button)

        def middle(self, found):
            found.wait_for(timeout=30000)
            found.scroll_into_view_if_needed()
            box = found.bounding_box()
            return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

        def forget(self, cid):
            for rows in (self.mock.renders, self.mock.proposals, self.mock.guides, self.mock.grants):
                rows[:] = [row for row in rows if row["id"] != cid]
            self.mock.bump()

        def takes(self, kind, cid):
            _wait(self.page, lambda: kind.done(self.page, self.mock, cid) >= 1, "the press counted")

        def refused(self, kind, cid, said=SAID):
            """The press did nothing, and the page says so in a line that a screen reader is told too."""
            expect_stays(lambda: kind.done(self.page, self.mock, cid) == 0, "the press counted", page=self.page, seconds=0.4)
            assert self.page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == said
    yield World()
    for ctx in contexts:
        ctx.close()


def test_under_what_the_page_says_a_card_gives_nothing_and_its_refusal_counts(world):
    """The line stands below the card it is about, and can lie on the next one. The test lays it there."""
    draw, decline, page = KINDS["draw"], KINDS["decline"], world.open()
    world.show()
    card = draw.make(world.mock, 1, world.a)
    world.button(draw, card).wait_for(timeout=30000)
    card_stood(page)
    page.mouse.click(*world.middle(world.button(draw, draw.make(world.mock, 2, world.a))))      # as it comes
    page.wait_for_function("(said) => document.querySelector('.agents-too-soon').textContent === said", arg=SAID)
    card_stood(page)
    for kind in (draw, decline):
        at = world.button(kind, card).evaluate("""(b) => { const said = document.querySelector('.agents-too-soon'), { left, top, width, height } = b.getBoundingClientRect();
            said.style.left = `${left - 4}px`; said.style.top = `${top - 4}px`; return said.textContent ? [left + width / 2, top + height / 2] : null; }""")
        assert at, "the case: it still stands"
        page.mouse.click(*at)
        if kind is draw:
            world.refused(draw, card, UNSEEN)
    world.takes(decline, card)
    assert draw.done(page, world.mock, card) == 0


@pytest.mark.parametrize("name", AT_ONCE)
def test_a_refusal_never_waits_and_a_held_key_refuses_once(world, name):
    kind, page = KINDS[name], world.open()
    world.show()
    card = kind.make(world.mock, 1, world.a)
    found = world.button(kind, card)
    found.wait_for(timeout=20000)
    found.focus()
    for _ in range(3):
        page.keyboard.down("Enter")      # the second and third are the key's repeat
    page.keyboard.up("Enter")
    world.takes(kind, card)
    expect_stays(lambda: kind.done(page, world.mock, card) == 1, "a held key is one press and no more", page=page)
    assert page.locator(".agents-too-soon").inner_text() == ""


@pytest.mark.parametrize("name", [name for name in KINDS if name not in AT_ONCE])
def test_a_press_meant_for_the_card_before_does_nothing_and_an_honest_one_counts(world, name):
    kind, page = KINDS[name], world.open()
    old = kind.make(world.mock, 1, world.a)
    world.show()
    page.mouse.move(*world.middle(world.button(kind, old)))
    card_stood(page)
    world.forget(old)
    new = kind.make(world.mock, 2, world.a)
    page.mouse.click(*world.middle(world.button(kind, new)))
    world.refused(kind, new)
    card_stood(page)
    page.mouse.click(*world.middle(world.button(kind, new)))
    world.takes(kind, new)


@pytest.mark.parametrize("name", ["draw", "accept", "start a guide"])
def test_a_card_that_moved_up_under_the_finger_takes_no_press_at_once(world, name):
    kind, page = KINDS[name], world.open()
    above, card = _request(world.mock, 9, world.a), kind.make(world.mock, 1, world.a)
    world.show()
    was = world.middle(world.button(kind, card))
    card_stood(page)
    world.forget(above)
    page.wait_for_selector(f"[data-grant={above}]", state="detached", timeout=20000)
    assert world.middle(world.button(kind, card)) == was, "what an agent takes back moves nothing"
    page.click("#agents-pane-you button:text-is('Put away')")
    now = world.middle(world.button(kind, card))
    assert now[1] < was[1] - 20
    page.mouse.click(*now)
    world.refused(kind, card, MOVED)
    card_stood(page)
    page.mouse.click(*now)
    world.takes(kind, card)


@pytest.mark.parametrize("how", ["a wheel, in its own frame", "frame by frame"])
def test_a_card_that_moves_while_the_user_scrolls_takes_no_press_at_once(world, how):
    page, kind = world.open(), KINDS["draw"]
    above = _request(world.mock, 9, world.a)
    for n in range(1, 7):
        _drawing(world.mock, n, world.a)
    world.show()
    page.set_viewport_size({"width": 1500, "height": 600})
    world.middle(world.button(kind, "r3"))          # scrolled to it
    world.forget(above)
    page.wait_for_selector(f"[data-grant={above}]", state="detached", timeout=20000)
    card_stood(page)
    if how != "frame by frame":
        page.evaluate("""() => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-render='r3'] button"), place = () => b.getBoundingClientRect().top + panel.scrollTop, was = place();
            panel.addEventListener('scroll', () => { [...panel.querySelectorAll('button')].find((x) => x.textContent === 'Put away').click(); requestAnimationFrame(() => { window.__moved = was - place(); }); }, { once: true, capture: true }); }""")
        around = page.locator("#agents-panel").bounding_box()
        page.mouse.move(around["x"] + around["width"] / 2, 300)
        page.mouse.wheel(0, 30)
        page.wait_for_function("() => window.__moved !== undefined", polling="raf", timeout=10000)
    moved = page.evaluate("() => window.__moved") if how != "frame by frame" else page.evaluate("""() => new Promise((done) => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-render='r3'] button");
        const place = () => b.getBoundingClientRect().top + panel.scrollTop, was = place(); let n = 0;
        const step = () => { n += 1; panel.scrollTop += n % 2 ? -4 : 4;
            if (n === 6) [...panel.querySelectorAll('button')].find((x) => x.textContent === 'Put away').click();
            if (n < 12) requestAnimationFrame(step); else done(was - place()); }; step(); })""")
    assert moved > 20, "the case: the card moved in the list meanwhile"
    page.mouse.click(*world.middle(world.button(kind, "r3")))
    world.refused(kind, "r3", MOVED)


def _one(world, name="draw"):
    """A page with the panel shut, and one card that waits in it."""
    page, kind = world.open(), KINDS[name]
    return page, kind, kind.make(world.mock, 1, world.a)


def test_a_press_must_begin_after_the_cards_time_and_not_only_end_there(world):
    page, kind, card = _one(world)
    world.show()
    page.mouse.move(*world.middle(world.button(kind, card)))
    page.mouse.down()
    card_stood(page)
    page.mouse.up()
    world.refused(kind, card)


def test_a_key_and_a_screen_reader_press_after_the_same_time_and_a_held_key_presses_once(world):
    page, kind, card = _one(world)
    world.show()
    found = world.button(kind, card)
    found.focus()
    page.keyboard.press("Enter")
    world.refused(kind, card)
    page.keyboard.down("Enter")
    card_stood(page)
    page.evaluate("() => { document.querySelector('.agents-too-soon').textContent = ''; }")
    page.keyboard.down("Enter")                      # the key repeats: the first press has said why
    expect_stays(lambda: kind.done(page, world.mock, card) == 0 and page.locator(".agents-too-soon").inner_text() == "", "a repeat does nothing and says nothing", page=page)
    page.keyboard.up("Enter")
    page.keyboard.press("Enter")
    world.takes(kind, card)


#: the frame that shows the button is painted a quarter of a second late; it is pressed so many ms after it can be seen, by the page's own clock
PAINTED_LATE = """([told, found, ms]) => { const panel = document.getElementById('agents-panel'), frame = requestAnimationFrame;
    panel.addEventListener(told, () => frame(() => { const until = performance.now() + 250; while (performance.now() < until);
        frame(() => { const seen = performance.now(); setTimeout(() => { window.__after = performance.now() - seen; panel.querySelector(found).click(); }, ms); }); }), { once: true }); }"""


@pytest.mark.parametrize("ms", [450, 700])
@pytest.mark.parametrize("told", ["scroll", "agents:shown"], ids=["the page scrolls to it", "a press shows it"])
def test_the_time_of_a_button_begins_when_it_can_be_seen_however_late_that_is(world, told, ms):
    page, kind = world.open(), KINDS["draw"]
    for n in range(1, 7 if told == "scroll" else 1):
        _drawing(world.mock, n, world.a)
    card = _drawing(world.mock, 9, world.a)
    here = f".agents-card[data-{kind.attr}='{card}'] button[data-focus-key^='draw-']"
    if told == "scroll":
        page.set_viewport_size({"width": 1440, "height": 640})
        world.show()
        world.button(kind, card).wait_for(timeout=20000)
        card_stood(page)
        was = page.evaluate("() => document.getElementById('agents-panel').scrollTop")
        page.evaluate(PAINTED_LATE, [told, here, ms])
        page.evaluate("async (here) => { const { bring } = await import('/static/js/agents/panel-sight.js'); bring(document.querySelector(here)); }", here)
        assert page.evaluate("() => document.getElementById('agents-panel').scrollTop") > was + 50, "the case: the page scrolled to it"
    else:
        world.show()
        card_stood(page)
        page.evaluate(PAINTED_LATE, [told, here, ms])
        page.evaluate("(here) => document.querySelector(here).dispatchEvent(new CustomEvent('agents:shown', { bubbles: true }))", here)
    page.wait_for_function("() => window.__after !== undefined", timeout=20000)
    if ms > STILL_MS:
        world.takes(kind, card)
    else:
        assert page.evaluate("() => window.__after") < STILL_MS - 20, "the case: too soon"
        world.refused(kind, card, MOVED if told == "scroll" else SAID)


def test_a_screen_readers_press_has_no_pointer_and_counts(world):
    page, kind, card = _one(world)
    world.show()
    found = world.button(kind, card)
    found.evaluate("(b) => b.click()")
    world.refused(kind, card)
    card_stood(page)
    found.evaluate("(b) => b.click()")
    world.takes(kind, card)


#: when a card's button could first be seen, and when a press went down, both by the page's clock
CLOCK = """() => { window.__shown = {}; window.__down = null;
    for (const type of ['keydown', 'pointerdown']) addEventListener(type, (e) => { if (e.isTrusted && !e.repeat && !['Shift', 'Tab'].includes(e.key)) window.__down = e.timeStamp; }, true);
    const look = () => { for (const b of document.querySelectorAll('#agents-panel .agents-card button')) { const id = Object.values(b.closest('.agents-card').dataset).find((v) => v in window.__shown || b.getBoundingClientRect().width);
        if (id && !(id in window.__shown)) window.__shown[id] = performance.now(); } requestAnimationFrame(look); }; look(); }"""
#: the focus moves, and before a timer can run the page is busy: what goes down now comes first
BUSY = "(b) => { b.focus(); setTimeout(() => { b.blur(); b.focus(); const from = window.__moved = performance.now(); while (performance.now() - from < 300); }, 0); }"
#: a second finger, on what is no control
FINGER = """() => { const at = document.querySelector('.agents-panel-head');
    at.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, pointerId: 77, pointerType: 'touch' })); }"""


def _early(world, name, order):
    """A press that goes down before the card's time, with ``order`` between that and its end after it. On a slow machine it may go down too late: then on a new card.
    The window's blur and the second finger are events sent by script."""
    page, kind = world.open(), KINDS[name]
    if order == "the timer of a focus that moved" and page.context.browser.browser_type.name == "firefox":
        pytest.skip("Firefox gives the key before the page is busy, so this order does not come about there")
    page.evaluate(CLOCK)
    world.show()
    for n in range(1, 9):
        card = kind.make(world.mock, n, world.a)
        found = world.button(kind, card)
        found.wait_for(timeout=30000)
        if order == "a second finger":
            page.mouse.move(*world.middle(found))
            page.mouse.down()
            page.evaluate(FINGER)
        else:
            found.evaluate(BUSY if order == "the timer of a focus that moved" else "(b) => b.focus()")
            if order == "another key comes up":
                page.keyboard.down("Shift")
            page.keyboard.down("Space")
            if order == "another key comes up":
                page.keyboard.up("Shift")
            if order == "the window loses the focus":
                page.evaluate("() => window.dispatchEvent(new Event('blur'))")
        card_stood(page)
        page.mouse.up() if order == "a second finger" else page.keyboard.up("Space")
        stood = page.evaluate("(id) => window.__down - window.__shown[id]", card)
        # a key that went down before the focus moved is another case: the browser makes no click of it, so there is no press to refuse
        too_soon = order == "the timer of a focus that moved" and page.evaluate("() => window.__down < window.__moved")
        if stood < STILL_MS and not too_soon:
            return page, kind, card, f"{order}: the press went down {stood:.0f} ms after the card could be seen, and must stand {STILL_MS} ms"
        if too_soon:
            expect_stays(lambda: kind.done(page, world.mock, card) == 0, "a key without a click gives nothing", page=page, seconds=0.4)
        world.forget(card)
        page.wait_for_selector(f"[data-{kind.attr}='{card}']", state="detached", timeout=20000)
        away = page.locator("#agents-pane-you button:text-is('Put away')")
        if away.count():            # after two cards that ended so, the agent's next request is one line until the user moves on
            away.click()
    pytest.fail("no press went down in the order asked for before the card's time in eight tries")


def test_space_must_go_down_after_the_cards_time_and_not_only_come_up_there(world):
    page, kind, card, when = _early(world, "draw", "nothing")
    expect_stays(lambda: kind.done(page, world.mock, card) == 0, f"the press counted; {when}", page=page, seconds=0.4)
    world.refused(kind, card)
    page.keyboard.press("Space")
    world.takes(kind, card)


ORDERS = ["the timer of a focus that moved", "another key comes up", "the window loses the focus", "a second finger"]


@pytest.mark.parametrize("name", ["draw", "accept"])
@pytest.mark.parametrize("order", ORDERS)
def test_a_press_that_went_down_before_the_cards_time_never_counts_whatever_ends_before_it(world, order, name):
    page, kind, card, when = _early(world, name, order)
    expect_stays(lambda: kind.done(page, world.mock, card) == 0, f"the press counted; {when}", page=page, seconds=0.6)
    if order != "the window loses the focus":
        assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == SAID, when
    card_stood(page)
    world.button(kind, card).focus()
    page.keyboard.press("Space")
    world.takes(kind, card)


def test_a_space_bar_that_gives_another_character_is_the_space_bar(world):
    page, kind, card = _one(world)
    world.show()
    found = world.button(kind, card)
    key = "(b, [type]) => { b.dispatchEvent(new KeyboardEvent(type, { key: '\\u00a0', code: 'Space', bubbles: true })); if (type === 'keyup') b.click(); }"
    found.evaluate(key, ["keydown"])
    card_stood(page)
    found.evaluate(key, ["keyup"])
    world.refused(kind, card)
    found.evaluate(key, ["keydown"])
    found.evaluate(key, ["keyup"])
    world.takes(kind, card)


@pytest.mark.parametrize("way", ["a space with another key let go", "a held space", "a screen reader, a key's end never told", "a screen reader after two fingers", "a screen reader",
                                 "a mouse, a letter let go by another name", "a mouse, a key let go under Cmd", "a screen reader, a key let go under Cmd"])
def test_an_honest_press_counts_whatever_ends_before_it(world, way):
    """What a headless browser cannot be made to do is told by script: the window's blur, a key whose end is not told or comes under another name."""
    page, kind, card = _one(world)
    world.show()
    found = world.button(kind, card)
    found.focus()
    if way == "a screen reader, a key's end never told":
        found.evaluate("(b) => b.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true }))")
        page.evaluate("() => window.dispatchEvent(new Event('blur'))")
    if way == "a screen reader after two fingers":
        page.evaluate(FINGER)
    tell = "(b, [type, more]) => b.dispatchEvent(new KeyboardEvent(type, { bubbles: true, ...more }))"
    if way == "a mouse, a letter let go by another name":
        found.evaluate(tell, ["keydown", {"key": "A", "code": "KeyA", "repeat": True}])
        found.evaluate(tell, ["keyup", {"key": "a", "code": "KeyA"}])
    if way.endswith("under Cmd"):
        for more in ({"key": "Meta"}, {"key": "Enter", "metaKey": True}, {"key": "Enter", "metaKey": True, "repeat": True}):
            found.evaluate(tell, ["keydown", more])
        found.evaluate(tell, ["keyup", {"key": "Meta"}])
    card_stood(page)
    if way.startswith("a mouse"):
        page.mouse.click(*world.middle(found))
    elif way.startswith("a screen reader"):
        found.evaluate("(b) => b.click()")
    else:
        if way == "a space with another key let go":
            page.keyboard.down("Shift")
        page.keyboard.down("Space")
        if way == "a space with another key let go":
            page.keyboard.up("Shift")
        else:
            page.keyboard.down("Space")          # the key repeats
        page.keyboard.up("Space")
    world.takes(kind, card)
    expect_stays(lambda: kind.done(page, world.mock, card) == 1, "one press and no more", page=page)


@pytest.mark.parametrize("width", [390, 1440])
def test_a_drawing_and_a_request_that_come_and_go_move_no_control_of_an_agents_row(world, width):
    """The line of a drawing and the count of what waits stand above the parts, and the agent chooses when they come."""
    page = world.open()
    page.set_viewport_size({"width": width, "height": 900})
    world.show()
    page.click("#agents-tab-agents")
    where = """() => [...document.querySelectorAll('#agents-pane-agents button, #agents-pane-agents input, #agents-pane-agents select, .agents-foot button')]
        .filter((el) => el.getClientRects().length).map((el) => [el.dataset.focusKey || el.id || el.textContent, Math.round(el.getBoundingClientRect().top)])"""
    page.wait_for_function(f"() => ({where})().length > 5")
    before = page.evaluate(where)
    now = {"panel": "p1", "title": "UMAP by cell type and by sample, a long title of a plot", "type": "cell-plot", "index": 1}
    world.mock.renders.append(_render("d1", status="drawing", dataset=world.a, current=now))
    world.mock.bump()
    page.wait_for_selector(".agents-drawing button:text-is('Cancel')", timeout=20000)
    assert page.evaluate(where) == before, "a drawing begins"
    _drawing(world.mock, 2, world.a)
    page.wait_for_function("() => document.querySelector('.agents-waits').textContent.includes('for you.')", timeout=20000)
    assert page.evaluate(where) == before, "a request comes"
    world.forget("d1")
    world.forget("r2")
    page.wait_for_selector(".agents-drawing", state="detached", timeout=20000)
    assert page.is_hidden(".agents-waits") and page.evaluate(where) == before, "both are over"


#: Cancel goes, and a moment later the finger that was on its way comes down where it was. The timer runs in the page, so a slow machine keeps the order.
PRESS_AS_IT_GOES = """(at) => { const { left, right, top, bottom } = document.querySelector('.agents-drawing button').getBoundingClientRect();
    window.__hit = null;
    const watch = new MutationObserver(() => { if (document.querySelector('.agents-drawing')) return;
        watch.disconnect();
        setTimeout(() => { const el = document.elementFromPoint(...at);
            window.__corners = [[left + 1, top + 1], [right - 1, top + 1], [left + 1, bottom - 1], [right - 1, bottom - 1]].filter(([x, y]) => !document.elementFromPoint(x, y).closest('.agents-below'));
            el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
            el.click();
            window.__hit = el.closest('.agents-below') ? 'the foot' : el.outerHTML.slice(0, 120); }, 100); });
    watch.observe(document.getElementById('agents-panel'), { subtree: true, childList: true }); }"""


@pytest.mark.parametrize("part", ["you", "agents"])
def test_what_the_foot_covered_takes_no_press_meant_for_its_cancel(world, part):
    """The finger is on Cancel, over a button that gives; an agent ends its own drawing in that moment."""
    page, kind = world.open(), KINDS["accept"]
    page.set_viewport_size({"width": 390, "height": 800})
    card = kind.make(world.mock, 1, world.a) if part == "you" else None      # else the line of what waits comes to lie where Cancel was
    world.show()
    page.click(f"#agents-tab-{part}")
    under = world.button(kind, card) if part == "you" else page.locator("#agents-pane-agents input[type=checkbox]").first
    under.wait_for()
    page.wait_for_function("() => [...document.querySelectorAll('#agents-pane-you .agents-card button')].every((b) => !b.disabled)", timeout=20000)
    world.mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    world.mock.bump()
    page.wait_for_selector(".agents-drawing button")
    # the button that gives is scrolled to lie right under Cancel
    under.evaluate("""(el) => { const c = document.querySelector('.agents-drawing button').getBoundingClientRect(), b = el.getBoundingClientRect();
        document.getElementById('agents-panel').scrollTop += (b.top + b.height / 2) - (c.top + c.height / 2); }""")
    card_stood(page)
    before = page.evaluate("() => { const b = document.querySelector('.agents-drawing button').getBoundingClientRect(); return b.top + b.height / 2; }")
    box = under.bounding_box()
    at = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert abs(at[1] - before) < 3, "it lies under the line, at the height of Cancel"
    page.evaluate(PRESS_AS_IT_GOES, list(at))
    world.forget("d1")
    page.wait_for_function("() => window.__hit !== null", timeout=20000)
    assert page.evaluate("() => window.__hit") == "the foot", "the place of the line takes the press"
    assert page.evaluate("() => window.__corners") == [], "Cancel's whole box is covered, to its edges"
    page.wait_for_function("() => !document.querySelector('.agents-below > :last-child').offsetHeight")
    if part == "agents":
        assert not under.is_checked()
    else:
        at = world.middle(under)          # which may scroll it into sight: its time begins then
        card_stood(page)
        page.mouse.click(*at)
        world.takes(kind, card)


def _under_the_foot(world, css):
    """The first `css` of the part Agents has the focus and lies right under Cancel in the foot; the middle of it, and its box."""
    page = world.open()
    page.set_viewport_size({"width": 390, "height": 800})
    world.show()
    page.click("#agents-tab-agents")
    under = page.locator(f"#agents-pane-agents {css}").first
    under.wait_for()
    world.mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    world.mock.bump()
    page.wait_for_selector(".agents-drawing button")
    under.evaluate("""(el) => { const c = document.querySelector('.agents-drawing button').getBoundingClientRect(), b = el.getBoundingClientRect();
        document.getElementById('agents-panel').scrollTop += (b.top + b.height / 2) - (c.top + c.height / 2); el.focus({ preventScroll: true }); }""")
    card_stood(page)
    box = under.bounding_box()
    at = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(*at)
    page.evaluate("""([x, y]) => { const el = document.activeElement, free = () => document.elementFromPoint(x, y) === el; window.__covered = !free(); window.__free = 0;
        const frame = () => { if (free()) window.__free = performance.now(); else requestAnimationFrame(frame); }; frame();
        for (const type of ['pointerdown', 'keydown']) addEventListener(type, () => { window.__took = performance.now() - window.__free; }, true); }""", list(at))
    assert page.evaluate("() => window.__covered"), "the case: the foot lies over it"
    return page, under, box, at


@pytest.mark.parametrize("after", [0, 100, 1000])
@pytest.mark.parametrize("by", ["mouse", "key"])
def test_what_the_foot_uncovers_gives_nothing_at_once(world, by, after):
    """It has not moved, and nobody could see it before: its time begins as the foot goes."""
    page, under, box, at = _under_the_foot(world, "input[type=checkbox]")
    world.forget("d1")
    page.wait_for_function("(ms) => window.__free && performance.now() - window.__free >= ms", arg=after, timeout=20000)
    assert abs(under.bounding_box()["y"] - box["y"]) < 1, "the case: it stands where it stood"
    if by == "key":
        page.keyboard.press("Space")
    else:
        page.mouse.click(*at)
    took = page.evaluate("() => window.__took")
    if after < 600:
        assert took < 600, f"the press came too late for the case: {took:.0f} ms"
        assert page.locator(".agents-too-soon").inner_text(timeout=3000), "the page says why"
        assert not under.is_checked()
    else:
        page.wait_for_function("() => document.activeElement.checked", timeout=5000)


@pytest.mark.parametrize("key", ["Enter", "Space"])
@pytest.mark.parametrize("when", ["under the foot", "as the foot goes"])
def test_a_pause_by_key_counts_at_once_under_the_foot_and_as_it_goes(world, when, key):
    """What takes away never waits for the eye."""
    page, under, _, _ = _under_the_foot(world, "[data-focus-key^='pause-']")
    assert under.inner_text() == "Pause", "the case: a stop"
    if when == "as the foot goes":
        world.forget("d1")
        page.wait_for_function("() => window.__free", timeout=20000)
    page.keyboard.press(key)
    page.wait_for_function("() => document.querySelector(\"#agents-pane-agents [data-focus-key^='pause-']\").textContent === 'Resume'", timeout=10000)      # built anew by then
    assert len(world.mock.count("POST", "/pause")) == 1, "asked for once"
    assert page.locator(".agents-too-soon").inner_text() == "", "nothing was refused"


def test_a_drawing_that_waits_behind_another_is_seen_whole_in_the_foot_and_its_place_is_kept_too(world):
    page, now = world.open(), {"panel": "p1", "title": "UMAP by cell type", "type": "cell-plot", "index": 1}
    page.set_viewport_size({"width": 390, "height": 800})
    KINDS["draw"].make(world.mock, 1, world.a)
    world.mock.renders += [_render("d1", status="drawing", dataset=world.a, current=now), {**_render("d2", status="waiting_idle", dataset=world.a), "behind": True}]
    world.show()
    page.click("#agents-tab-agents")
    page.wait_for_function("() => document.querySelectorAll('.agents-drawing button').length === 2 && document.querySelector('.agents-waits').offsetHeight")
    assert "waits for the drawing before it." in page.inner_text(".agents-below")
    assert page.evaluate("() => { const f = document.querySelector('.agents-below'); return f.scrollHeight - f.clientHeight; }") <= 0, "all three lines are seen whole"
    page.evaluate("""() => { const { left, right, top, bottom } = document.querySelector("[data-focus-key='cancel-d2']").getBoundingClientRect(); window.__there = null;
        const watch = new MutationObserver(() => { if (document.querySelectorAll('.agents-drawing button').length !== 1) return;
            watch.disconnect();
            setTimeout(() => { window.__there = [[left + 1, top + 1], [right - 1, bottom - 1], [(left + right) / 2, (top + bottom) / 2]].map(([x, y]) => {
                const el = document.elementFromPoint(x, y); return !!el.closest('.agents-below') && !el.closest('button'); }); }, 100); });
        watch.observe(document.getElementById('agents-panel'), { subtree: true, childList: true }); }""")
    world.forget("d2")
    page.wait_for_function("() => window.__there !== null", timeout=20000)
    assert page.evaluate("() => window.__there") == [True, True, True], "its place takes the presses"


def test_in_a_low_window_the_foot_leaves_some_of_the_list_in_sight(world):
    page = world.open()
    page.set_viewport_size({"width": 720, "height": 450})
    KINDS["draw"].make(world.mock, 1, world.a)
    world.mock.renders += [_render("d1", status="drawing", dataset=world.a), {**_render("d2", status="waiting_idle", dataset=world.a), "behind": True}]
    world.show()
    page.click("#agents-tab-agents")
    page.wait_for_function("() => document.querySelectorAll('.agents-drawing button').length === 2 && document.querySelector('.agents-waits').offsetHeight")
    page.evaluate("() => { const p = document.getElementById('agents-panel'); p.scrollTop = p.scrollHeight; }")      # to where the parts' names stick
    page.wait_for_function("""() => { const top = (s) => document.querySelector(s).getBoundingClientRect(); return top('.agents-below').top - top('.agents-tabs').bottom >= 40; }""")
    line, foot = page.locator(".agents-waits").bounding_box(), page.locator(".agents-below").bounding_box()
    assert line["y"] + line["height"] <= foot["y"] + foot["height"], "how much waits is seen whole"
    page.locator(".agents-drawing button").nth(1).scroll_into_view_if_needed()      # reached within the foot


def test_the_place_of_a_line_that_has_gone_ends_after_its_time_however_often_the_panel_is_painted(world):
    """An agent at work brings one state after the other; the empty place must not lie over the user's card for as long."""
    page, kind = world.open(), KINDS["draw"]
    kind.make(world.mock, 1, world.a)
    world.show()
    page.click("#agents-tab-agents")
    page.wait_for_selector(".agents-waits")
    page.evaluate("""() => { const tab = document.getElementById('agents-tab-you'), foot = document.querySelector('.agents-below');
        window.__gone = null;
        tab.addEventListener('shown.bs.tab', () => { const from = performance.now();
            const timer = setInterval(() => { const ms = performance.now() - from;
                if (!foot.offsetHeight) { window.__gone = ms; clearInterval(timer); return; }
                if (ms > 2500) { window.__gone = Infinity; clearInterval(timer); return; }
                tab.dispatchEvent(new Event('shown.bs.tab', { bubbles: true })); }, 100); }, { once: true }); }""")      # each paints the count anew, as a state does
    page.click("#agents-tab-you")
    page.wait_for_function("() => window.__gone !== null")
    assert page.evaluate("() => window.__gone") < 1500
    assert page.evaluate("() => document.getElementById('agents-panel').style.getPropertyValue('--agents-below')") == "0px", "the list reaches the lower edge again"


def test_nothing_slides_at_the_lists_end_when_the_foot_comes_and_goes(world):
    page, kind = world.open(), KINDS["draw"]
    page.set_viewport_size({"width": 390, "height": 600})
    for n in range(1, 6):
        kind.make(world.mock, n, world.a)
    world.show()
    last = world.button(kind, "r5")
    last.wait_for()
    end = "() => { const p = document.getElementById('agents-panel'); p.scrollTop = p.scrollHeight; }"
    page.evaluate(end)
    top = world.middle(last)
    world.mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    world.mock.bump()
    page.wait_for_selector(".agents-drawing")
    assert world.middle(last) == top, "the foot comes"
    page.evaluate(end)
    card_stood(page)
    top = world.middle(last)
    world.forget("d1")
    page.wait_for_function("() => !document.querySelector('.agents-below').offsetHeight", timeout=20000)
    expect_stays(lambda: world.middle(last) == top, "the foot is gone", page=page)
    page.mouse.click(*top)
    world.takes(kind, "r5")
    world.forget("r5")      # while it waits to be drawn the foot says so
    page.evaluate("() => { document.getElementById('agents-panel').scrollTop = 0; }")
    page.wait_for_function("() => document.getElementById('agents-panel').style.getPropertyValue('--agents-below') === '0px'")


def test_a_key_let_go_elsewhere_is_no_longer_held(world):
    page, kind, card = _one(world)
    world.show()
    found = world.button(kind, card)
    found.focus()
    page.keyboard.down("Enter")
    page.keyboard.down("Enter")
    page.focus("#btn-agents")
    page.keyboard.up("Enter")
    card_stood(page)
    found.evaluate("(b) => b.click()")
    world.takes(kind, card)


def test_a_key_on_a_card_that_is_exchanged_under_the_focus_does_nothing(world):
    page, kind, card = _one(world)
    world.show()
    world.button(kind, card).focus()
    card_stood(page)
    world.forget(card)
    new = kind.make(world.mock, 2, world.a)
    world.button(kind, new).wait_for(timeout=20000)
    card_stood(page)
    page.keyboard.press("Enter")
    expect_stays(lambda: kind.done(page, world.mock, new) == 0, "the focus went to the card, not to its button", page=page)


def test_the_time_begins_when_the_card_can_be_seen(world):
    page, kind, card = _one(world)
    _wait(page, lambda: "waiting" in (page.get_attribute("#btn-agents", "aria-label") or ""), "the page knows of the card")
    card_stood(page)
    world.show()
    page.mouse.click(*world.middle(world.button(kind, card)))
    world.refused(kind, card)
    page.click("#agents-tab-activity")
    card_stood(page)
    page.click("#agents-tab-you")
    page.mouse.click(*world.middle(world.button(kind, card)))
    world.refused(kind, card)
    card_stood(page)
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")      # the tab comes back
    page.mouse.click(*world.middle(world.button(kind, card)))
    world.refused(kind, card)


def _redrawn(world, n):
    """Every agent asks from another address: all cards are drawn anew, and of their words no more than that address changed."""
    world.page.evaluate("() => { window.__cards = [...document.querySelectorAll('#agents-pane-you .agents-card')]; }")
    for row in world.mock.grants:
        row.update(last_address=f"10.0.0.{n}", last_used=f"2026-12-11T14:00:0{n}Z")
    world.mock.bump()
    world.page.wait_for_function("(a) => document.querySelector('[data-grant=p9]').textContent.includes(a)", arg=f"10.0.0.{n}", timeout=20000)
    assert not world.page.evaluate("() => window.__cards.some((card) => card.isConnected)"), "the case: each is another one now"


@pytest.mark.parametrize("name", KINDS)
def test_a_card_that_stands_takes_the_press_right_after_the_part_is_drawn_anew(world, name):
    page, kind = world.open(), KINDS[name]
    _request(world.mock, 9, world.a)
    card = kind.make(world.mock, 1, world.a)
    world.show()
    found = world.button(kind, card)
    found.wait_for(timeout=20000)
    page.wait_for_function("() => [...document.querySelectorAll('#agents-pane-you .agents-card button')].every((b) => !b.disabled)", timeout=20000)
    found.scroll_into_view_if_needed()
    card_stood(page)
    for n in (1, 2):
        _redrawn(world, n)
    page.wait_for_function("() => [...document.querySelectorAll('#agents-pane-you .agents-card button')].every((b) => !b.disabled)", timeout=20000)
    page.mouse.click(*world.middle(found))
    world.takes(kind, card)
    assert page.locator(".agents-too-soon").inner_text() == ""


def test_a_card_under_a_proposal_takes_the_press_right_after_the_part_is_drawn_anew(world):
    page, kind = world.open(), KINDS["start a guide"]
    _request(world.mock, 9, world.a)
    KINDS["accept"].make(world.mock, 1, world.a)
    card = kind.make(world.mock, 2, world.a)
    world.show()
    found = world.button(kind, card)
    world.button(KINDS["accept"], f"{1:032x}").wait_for(timeout=20000)
    page.wait_for_function("() => [...document.querySelectorAll('#agents-pane-you .agents-card button')].every((b) => !b.disabled)", timeout=20000)
    found.scroll_into_view_if_needed()
    card_stood(page)
    _redrawn(world, 1)
    page.mouse.click(*world.middle(found))
    world.takes(kind, card)


def test_a_proposals_card_that_is_drawn_anew_is_as_high_at_once(world):
    """For a moment lower, and some browsers let a list that stands at its end slide, and leave it there."""
    page, kind = world.open(), KINDS["accept"]
    _request(world.mock, 9, world.a)
    card = kind.make(world.mock, 1, world.a)
    world.show()
    world.button(kind, card).wait_for(timeout=20000)
    page.wait_for_function("() => [...document.querySelectorAll('.agents-proposal button')].every((b) => !b.disabled)", timeout=20000)
    page.locator(".agents-proposal .agents-why-waits").wait_for(timeout=20000)
    page.evaluate("""() => { const old = document.querySelector('.agents-proposal'), high = old.offsetHeight; window.__high = [];
        new MutationObserver(() => { const now = document.querySelector('.agents-proposal'); if (now && now !== old) window.__high.push([high, now.offsetHeight]); })
            .observe(document.getElementById('agents-pane-you'), { childList: true, subtree: true }); }""")
    _redrawn(world, 1)
    page.wait_for_function("() => window.__high.length && [...document.querySelectorAll('.agents-proposal button')].every((b) => !b.disabled)", timeout=20000)
    heights = page.evaluate("() => window.__high")
    assert all(now == was for was, now in heights), heights


def test_a_card_that_came_under_a_dialog_has_its_time_when_the_dialog_goes(world):
    page, kind = world.open(), KINDS["draw"]
    _request(world.mock, 9, world.a)
    world.show()
    found = world.button(KINDS["review a request"], "p9")
    found.wait_for(timeout=20000)
    card_stood(page)
    page.mouse.click(*world.middle(found))
    page.wait_for_selector(".modal.show")
    card = kind.make(world.mock, 1, world.a)
    world.button(kind, card).wait_for(timeout=20000)
    card_stood(page)
    page.click(".modal.show button:text-is('Cancel')")
    page.wait_for_function("() => !document.querySelector('.modal.show, .modal-backdrop')")
    page.mouse.click(*world.middle(world.button(kind, card)))
    world.refused(kind, card)


def test_the_time_of_a_proposal_runs_from_when_its_document_stands(world):
    page, kind = world.open(), KINDS["accept"]
    world.mock.hold, world.mock.hold_end = True, f"{1:032x}"
    card = kind.make(world.mock, 1, world.a)
    world.show()
    _wait(page, lambda: world.mock.held is not None, "the page asks for the document")
    card_stood(page)
    world.mock.release()
    page.mouse.click(*world.middle(world.button(kind, card)))
    world.refused(kind, card)


def test_the_users_own_scrolling_costs_the_buttons_their_time(world):
    """Who scrolls and presses at once has not looked at what lies there now."""
    page = world.open()
    for n in range(1, 7):
        _drawing(world.mock, n, world.a)
    world.show()
    page.set_viewport_size({"width": 1500, "height": 600})
    kind = KINDS["draw"]
    world.button(kind, "r6").wait_for(timeout=20000)
    card_stood(page)
    box = page.locator("#agents-panel").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, 400)
    at = page.evaluate("() => document.getElementById('agents-panel').scrollTop")
    page.mouse.wheel(0, 260)
    page.wait_for_function("(at) => document.getElementById('agents-panel').scrollTop > at + 100", arg=at)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    shown = next(n for n in range(1, 7) if 200 < world.middle(world.button(kind, f"r{n}"))[1] < 560)
    page.mouse.click(*world.middle(world.button(kind, f"r{shown}")))
    world.refused(kind, f"r{shown}", MOVED)
    card_stood(page)
    page.mouse.click(*world.middle(world.button(kind, f"r{shown}")))
    world.takes(kind, f"r{shown}")


def test_a_press_in_the_same_moment_as_the_scrolling_to_it_counts_the_second_time(world):
    """A screen reader or a tool scrolls to a button and presses it at once: the page hears of the press before it hears of the scrolling."""
    page = world.open()
    for n in range(1, 7):
        _drawing(world.mock, n, world.a)
    world.show()
    page.set_viewport_size({"width": 1500, "height": 600})
    kind = KINDS["draw"]
    found = world.button(kind, "r6")
    found.wait_for(timeout=20000)
    card_stood(page)
    assert found.bounding_box()["y"] > 600, "it is below what is seen"
    page.evaluate("() => addEventListener('scroll', (event) => event.stopImmediatePropagation(), true)")      # so that the press is surely first
    page.mouse.click(*world.middle(found))
    world.refused(kind, "r6", MOVED)
    card_stood(page)
    page.mouse.click(*world.middle(found))
    world.takes(kind, "r6")


@pytest.mark.parametrize("block", ["center", "end"])
@pytest.mark.parametrize("by", ["mouse", "a screen reader"])
def test_who_brings_the_button_to_its_place_before_each_press_is_heard_the_second_time(world, block, by):
    """In a low window the page's sentence must not scroll it away again."""
    page, kind = world.open(), KINDS["draw"]
    for n in range(1, 7):
        _drawing(world.mock, n, world.a)
    world.show()
    page.set_viewport_size({"width": 1000, "height": 380})
    found = world.button(kind, "r4")
    found.wait_for(timeout=20000)
    card_stood(page)

    def press():
        found.evaluate("(el, block) => el.scrollIntoView({ block })", block)
        if by == "mouse":
            box = found.bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        else:
            found.evaluate("(el) => el.click()")
    press()
    world.refused(kind, "r4", MOVED)
    card_stood(page)
    press()
    world.takes(kind, "r4")


def test_a_list_that_gets_shorter_keeps_its_end_and_the_button_stands_under_the_finger(world):
    page, kind = world.open(), KINDS["draw"]
    for n in range(1, 7):
        _drawing(world.mock, n, world.a)
    world.show()
    page.set_viewport_size({"width": 1500, "height": 600})
    world.button(kind, "r6").wait_for(timeout=20000)
    page.evaluate("""() => { const more = document.createElement('div'), panel = document.getElementById('agents-panel');
        more.style.height = '330px'; more.id = 'more'; document.getElementById('agents-pane-you').append(more); panel.scrollTop = panel.scrollHeight; }""")
    x, y = world.middle(world.button(kind, "r6"))          # which may scroll it into sight: its time begins then
    card_stood(page)
    page.evaluate("() => document.getElementById('more').remove()")
    box = world.button(kind, "r6").bounding_box()
    assert abs(box["y"] + box["height"] / 2 - y) < 2, "the browser does not take the list back"
    page.mouse.click(x, y)
    world.takes(kind, "r6")


@pytest.mark.parametrize("where", [".agents-below", "#agents-pane-you"], ids=["the lower end was higher", "the list was longer"])
@pytest.mark.parametrize("how", ["wheel", "frame by frame"])
def test_scrolling_up_from_an_end_that_is_kept_empty_costs_the_time_of_the_scrolling_alone(world, how, where):
    """The empty end goes step by step as the user scrolls up: that is no change of what they see, and once the list stands nothing more goes."""
    page, kind = world.open(), KINDS["draw"]
    for n in range(1, 7):
        _drawing(world.mock, n, world.a)
    world.show()
    page.set_viewport_size({"width": 1500, "height": 600})
    world.button(kind, "r6").wait_for(timeout=20000)
    page.evaluate("""(where) => { const more = document.createElement('div'), panel = document.getElementById('agents-panel');
        more.style.height = '200px'; more.id = 'more'; document.querySelector(where).append(more); requestAnimationFrame(() => requestAnimationFrame(() => { panel.scrollTop = panel.scrollHeight; })); }""", where)
    card_stood(page)
    page.evaluate("() => document.getElementById('more').remove()")
    card_stood(page)
    high = "() => { const p = document.getElementById('agents-panel'); return [p.scrollTop, p.scrollHeight]; }"
    before = page.evaluate(high)
    if how == "wheel":
        around = page.locator("#agents-panel").bounding_box()
        page.mouse.move(around["x"] + around["width"] / 2, 400)
        page.mouse.wheel(0, -120)
        page.wait_for_function("(was) => document.getElementById('agents-panel').scrollTop <= was - 119", arg=before[0])
        page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    else:
        page.evaluate("""() => new Promise((done) => { const panel = document.getElementById('agents-panel'); let left = 8;
            const step = () => { if (!left) { done(); return; } left -= 1; panel.scrollTop -= 15; requestAnimationFrame(step); }; step(); })""")
    after = page.evaluate(high)
    assert after[0] < before[0] - 100 and after[1] < before[1] - 100, "the case: the empty end went with the scrolling"
    box = world.button(kind, "r6").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    world.refused(kind, "r6", MOVED)
    card_stood(page)
    assert (world.button(kind, "r6").bounding_box(), page.evaluate(high)) == (box, after), "the list stands, and so does its end"
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    world.takes(kind, "r6")


def test_what_takes_an_agent_away_never_waits(world):
    page = world.open()
    world.mock.grants[0].update(page="here", way="encrypted", connected={"what": "connected", "at": "2026-12-11T14:00:00Z", "address": "127.0.0.1"})
    world.mock.bump()
    world.show()
    page.mouse.click(*world.middle(page.locator("#agents-pane-you .agents-card button:text-is('Remove')")))
    _wait(page, lambda: len(world.mock.count("POST", "g1/revoke")) == 1, "Remove counted at once")


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("name", ["draw", "accept"])
def test_the_line_covers_no_word_of_the_card_also_at_the_lower_edge(world, name, width):
    page, kind = world.open(), KINDS[name]
    if name == "draw":
        for n in range(1, 5):
            _drawing(world.mock, n, world.a)
    card = kind.make(world.mock, 5, world.a)
    page.set_viewport_size({"width": width, "height": 700})
    world.show()
    found = world.button(kind, card)
    found.wait_for(timeout=20000)
    found.evaluate("(b) => b.scrollIntoView({ block: 'end' })")                     # its button is the last thing in sight
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")      # the card has just come into sight
    page.mouse.click(*world.middle(found))
    world.refused(kind, card)
    said, shown, whole = page.evaluate("""(css) => {
        const box = (r) => [r.left, r.top, r.right, r.bottom], card = document.querySelector(css), said = box(document.querySelector('.agents-too-soon').getBoundingClientRect());
        const range = document.createRange(), words = document.createTreeWalker(card, NodeFilter.SHOW_TEXT), met = [];
        for (let node = words.nextNode(); node; node = words.nextNode()) {
            range.selectNodeContents(node);
            for (const r of range.getClientRects()) if (r.width && r.left < said[2] && r.right > said[0] && r.top < said[3] && r.bottom > said[1]) met.push(node.data);
        }
        return [said, met, said[0] >= 0 && said[2] <= innerWidth && said[3] <= innerHeight];
    }""", f".agents-card[data-{kind.attr}='{card}']")
    assert shown == [] and whole, (said, shown)


#: something that is not the panel's lies over the control; the panel looks meanwhile, as at any news, scroll or new size of the window
LIES_OVER = """([what, x, y, w, h]) => { const el = document.createElement('div'); el.id = 'lies-over'; el.className = what === 'a menu' ? 'dropdown-menu show' : 'notification notification-info';
    el.style.cssText = `position: fixed; inset: auto; z-index: 9999; margin: 0; left: ${x - 20}px; top: ${y - 10}px; width: ${w + 40}px; height: ${h + 20}px; transform: none; animation: none`; document.body.append(el); dispatchEvent(new Event('resize')); }"""
FRAMES = "(n) => new Promise((done) => { const frame = () => { if (n-- > 0) requestAnimationFrame(frame); else done(); }; frame(); })"
#: since when the control `css` can be pressed, by the page's clock, and how old that was at the press
FREE = """(css) => { window.__freeAt = 0; const frame = () => { const el = document.querySelector(css), r = el && el.getBoundingClientRect(), at = r && document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        if (!at || at !== el) window.__freeAt = 0; else window.__freeAt ||= performance.now(); requestAnimationFrame(frame); }; frame();
    addEventListener('pointerdown', () => { window.__took = performance.now() - window.__freeAt; }, true); }"""
FREE_FOR = "(ms) => window.__freeAt && performance.now() - window.__freeAt >= ms"
TICK, STOP = "#agents-pane-agents input[type=checkbox]:not(:checked)", "#agents-pane-agents [data-focus-key^='pause-']"


def _covered(world, target, how, times=1):
    """`target` stood in sight for long; then something lay over it, or the tab was another one, and it is free again. The page, the target, and whether it was pressed."""
    world.mock.grants[0]["paused"] = target == "Resume"
    page, card = world.open(), None
    if target == "Accept":
        card = KINDS["accept"].make(world.mock, 1, world.a)
        css = f"#agents-panel [data-focus-key='accept-{card}']"
    else:
        css = TICK if target == "a tick" else STOP
    world.show()
    if target != "Accept":
        page.click("#agents-tab-agents")
    found = page.locator(css).first
    x, y = world.middle(found)
    page.wait_for_function("(css) => !document.querySelector(css).disabled", arg=css, timeout=20000)
    found.focus()
    card_stood(page)
    x, y = world.middle(found)
    page.mouse.move(x, y)
    card_stood(page)
    assert target == "a tick" or target in found.inner_text(), "the case: this button"
    box = found.bounding_box()
    page.evaluate(FREE, css)
    for n in range(times):
        if n:
            page.wait_for_function(FREE_FOR, arg=350, polling="raf")
        if how == "another tab":
            page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        elif how == "a dialog":
            page.evaluate("""() => { const el = document.createElement('div'); el.id = 'lies-over'; el.className = 'modal'; el.tabIndex = -1; el.innerHTML = '<div class="modal-dialog"><div class="modal-content">A dialog</div></div>';
                document.body.append(el); new bootstrap.Modal(el).show(); }""")
            page.wait_for_function("() => document.querySelector('#lies-over.show') && !window.__freeAt")
            page.evaluate("() => bootstrap.Modal.getInstance(document.getElementById('lies-over')).hide()")
        else:
            page.evaluate(LIES_OVER, [how, box["x"], box["y"], box["width"], box["height"]])
            page.wait_for_function("() => !window.__freeAt")
            page.evaluate(FRAMES, 5)
            page.evaluate("() => document.getElementById('lies-over').remove()")
    page.wait_for_function(FREE_FOR, arg=0, polling="raf")
    assert found.bounding_box() == box, "the case: it has not moved"
    done = {"Accept": lambda: KINDS["accept"].done(page, world.mock, card), "a tick": lambda: len(world.mock.count("POST", "/scope")),
            "Resume": lambda: len(world.mock.count("POST", "/resume")), "Pause": lambda: len(world.mock.count("POST", "/pause"))}[target]
    return page, (x, y), done


@pytest.mark.parametrize("how", ["a menu", "a notice", "a dialog", "another tab"])
@pytest.mark.parametrize("target", ["Accept", "Resume", "a tick", "Pause"])
def test_the_first_press_counts_a_second_after_what_lay_over_it_went_and_a_stop_at_once(world, target, how):
    """Its time begins as it is free again, not at the press that asks for it. The user comes there by closing what they had opened; that it lies just there is made by the test."""
    page, at, done = _covered(world, target, how)
    if target != "Pause":
        page.wait_for_function(FREE_FOR, arg=1000, polling="raf")
    page.mouse.click(*at)
    _wait(page, lambda: done() == 1, "the press counted")
    assert page.locator(".agents-too-soon").inner_text() == "", "nothing was refused"


@pytest.mark.parametrize("by, after", [("mouse", 100), ("mouse", 4000), ("key", 100), ("key", 1000)])
def test_what_lay_under_a_notice_gives_by_mouse_and_by_key_only_after_its_time(world, by, after):
    page, at, done = _covered(world, "Accept", "a notice")
    page.wait_for_function(FREE_FOR, arg=after, polling="raf")
    if by == "key":
        page.keyboard.press("Enter")
    else:
        page.mouse.click(*at)
    if after < STILL_MS:
        expect_stays(lambda: done() == 0, "the press counted", page=page, seconds=0.4)
        assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED
    else:
        _wait(page, lambda: done() == 1, "the press counted")


def test_what_is_covered_again_within_its_time_begins_anew(world):
    page, at, done = _covered(world, "Accept", "a notice", times=2)
    page.wait_for_function(FREE_FOR, arg=100, polling="raf")
    page.mouse.click(*at)
    took = page.evaluate("() => window.__took")
    assert took < STILL_MS, f"the case: too soon after the second time, {took:.0f} ms"
    expect_stays(lambda: done() == 0, "the press counted", page=page, seconds=0.4)
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == MOVED


def test_the_page_looks_again_by_itself_only_while_something_lies_over_a_button(world):
    page, kind, card = _one(world, "accept")
    page.evaluate("""() => { const at = document.elementFromPoint.bind(document); window.__asked = 0; document.elementFromPoint = (x, y) => { window.__asked += 1; return at(x, y); }; }""")
    world.show()
    found = world.button(kind, card)
    world.middle(found)
    page.wait_for_function("() => [...document.querySelectorAll('#agents-pane-you .agents-card button')].every((b) => !b.disabled)", timeout=20000)

    def rests():
        """It looks no more: no question is asked for as long as twenty of its looks would take."""
        page.wait_for_function("() => { if (window.__asked) { window.__asked = 0; window.__quiet = performance.now(); } window.__quiet ||= performance.now(); return performance.now() - window.__quiet > 1000; }", polling="raf", timeout=15000)
    rests()
    page.evaluate(LIES_OVER, ["a menu", *found.bounding_box().values()])
    for _ in range(3):
        page.evaluate("() => { window.__asked = 0; }")
        page.wait_for_function("() => window.__asked", timeout=3000)
    page.evaluate("() => document.getElementById('lies-over').remove()")
    rests()
