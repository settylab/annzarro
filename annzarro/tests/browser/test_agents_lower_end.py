"""The sentence that a stop has no answer yet stands at the Agents panel's lower end (static/js/agents/panel-below.js): it moves no stop, none lies under it once
it is scrolled to, and it does not come over the one under the user's hand at once.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_page import _render
from annzarro.tests.browser.test_agents_press_guard import KINDS, STILL_MS, browser, server, world  # noqa: F401
from annzarro.tests.browser.test_agents_proposals import _previewing
from annzarro.tests.browser.waits import card_stood, expect_stays

#: a stop of the panel, scrolled to: whether a pointer in its middle would press it
FREE = """(key) => { const b = document.querySelector(`#agents-panel [data-focus-key='${key}']`); b.scrollIntoView({ block: 'nearest' });
    const r = b.getBoundingClientRect(), on = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b.contains(on) || on?.className || 'nothing'; }"""
#: where each stop stands, against what scrolls them
PLACES = """() => { const panel = document.getElementById('agents-panel'); return Object.fromEntries([...panel.querySelectorAll("[data-focus-key^='pause-'], [data-focus-key^='revoke-']")]
    .filter((b) => b.checkVisibility()).map((b) => [b.dataset.focusKey, Math.round(b.getBoundingClientRect().top)])); }"""
UNSEEN = "This was out of sight, so the press did not count. Look at it, then press again."
SAID = "() => document.querySelector('.agents-below .agents-not-yet')?.textContent.startsWith('AnnZarro has not answered')"


def _two(page, mock):
    mock.grants.append(grant("g2", "Codex"))
    mock.bump()
    return page


def _hangs(page):
    """A Pause of the first agent has no answer, and the page says so."""
    page.route("**/grants/g1/pause*", lambda route: None)
    page.locator("#agents-panel [data-focus-key='pause-g1']").evaluate("(b) => b.click()")
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Pausing\u2026 no answer yet'", timeout=6000)          # soon in the head
    page.wait_for_function(f"() => ({SAID})() && document.querySelector('.agents-below .agents-not-yet').offsetHeight", timeout=30000)          # ten seconds more where the pointer rests on a stop it would cover


def _all_free(page):
    seen = page.evaluate("""() => { const foot = document.querySelector('.agents-below'), line = foot.querySelector('.agents-not-yet');
        return { share: foot.offsetHeight / document.getElementById('agents-panel').clientHeight, top: line.getBoundingClientRect().top >= foot.getBoundingClientRect().top }; }""")
    assert seen["share"] <= 0.34 and seen["top"], f"the list keeps two thirds, and the sentence begins in sight: {seen}"
    for key in ("pause-all", "revoke-all", "pause-g1", "revoke-g1", "pause-g2", "revoke-g2"):
        assert page.evaluate(FREE, key) is True, key


@pytest.mark.parametrize("size", [(720, 450), (360, 640), (320, 640), (1000, 380), (1400, 900)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_stop_without_an_answer_moves_no_other_and_none_lies_under_what_is_said(world, size):  # noqa: F811
    """720 x 450 is 1440 x 900 at 200 per cent."""
    page = _two(world.open(), world.mock)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    before = page.evaluate(PLACES)
    _hangs(page)
    assert page.evaluate(PLACES) == before
    _all_free(page)


def test_nor_under_it_or_the_bar_of_a_preview(browser, server):  # noqa: F811
    ctx, page, mock, _row = _previewing(server, browser)
    _two(page, mock)
    page.set_viewport_size({"width": 720, "height": 450})
    page.click("#btn-agents")
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    _hangs(page)
    _all_free(page)
    ctx.close()


def test_it_does_not_come_over_the_stop_under_a_pointer_that_rests_there_for_ten_seconds(world):  # noqa: F811
    page = _two(world.open(), world.mock)
    page.set_viewport_size({"width": 1400, "height": 700})
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    # the stop stands at the panel's lower edge
    at = page.evaluate("""() => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-focus-key='pause-g2']");
        panel.scrollTop += b.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom + 6;
        const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }""")
    page.mouse.move(*at)
    page.evaluate(f"""([x, y]) => {{ const under = () => document.elementFromPoint(x, y)?.dataset.focusKey === 'pause-g2';
        window.__before = under(); window.__came = null;
        const timer = setInterval(() => {{ if (!({SAID})()) return; window.__came ??= performance.now();
            if (!under()) {{ window.__free = performance.now() - window.__came; clearInterval(timer); }} }}, 20); }}""", at)
    page.route("**/grants/g1/pause*", lambda route: None)
    page.locator("#agents-panel [data-focus-key='pause-g1']").evaluate("(b) => b.click()")
    page.wait_for_function("() => window.__free !== undefined", timeout=45000)
    assert page.evaluate("() => window.__before"), "the case: the pointer lies on the stop"
    assert 9000 <= page.evaluate("() => window.__free") <= 20000          # and then it is told, for a pointer may lie there for good


def test_a_stop_without_an_answer_that_is_pressed_again_and_again_is_asked_for_each_time(world):  # noqa: F811
    """The user presses Pause at the panel's lower edge, nothing comes back, and they press on: what the page says of it does not come between."""
    page = _two(world.open(), world.mock)
    page.set_viewport_size({"width": 1400, "height": 700})
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    at = page.evaluate("""() => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-focus-key='pause-g2']");
        panel.scrollTop += b.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom + 6;
        const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }""")
    asked = []
    page.route("**/grants/g2/pause*", lambda route: asked.append(route))
    page.mouse.move(*at)
    page.evaluate("() => { window.__began = performance.now(); }")
    for n in range(1, 13):          # one press every half a second, for six
        page.mouse.click(*at)
        page.wait_for_function("(ms) => performance.now() - window.__began >= ms", arg=n * 500, polling="raf")
    assert page.evaluate(SAID), "the case: the page has something to say of it by now"
    waits = page.evaluate("""() => [document.querySelector('.agents-below .agents-not-yet').offsetHeight, document.querySelector('.agents-panel-head .agents-stopping').textContent,
        document.querySelector("#agents-panel [data-focus-key='pause-g2']").textContent]""")
    assert waits == [0, "Pausing\u2026 no answer yet", "Pausing\u2026"], "while that waits the panel's head says that no answer has come, and nothing says that it is paused"
    assert len(asked) == 12, "each press on Pause is asked of the server"
    page.mouse.move(5, 5)
    page.wait_for_function("() => document.querySelector('.agents-below .agents-not-yet').offsetHeight > 0", timeout=20000)          # the hand is gone: it is told


LINES = {"not answered": ".agents-not-yet", "waits for you": ".agents-waits", "drawings": ".agents-drawing"}
CAME_OVER = "Something came over a button just as you pressed, so nothing was pressed. Scroll down to that button, then press again."


def _at_the_edge(world, size=(1400, 700), key="pause-g4"):  # noqa: F811
    """The list with that stop at the panel's lower edge; the middle of the stop."""
    page, mock = world.open(), world.mock
    page.set_viewport_size({"width": size[0], "height": size[1]})
    mock.grants += [grant(f"g{n}", f"Agent {n}") for n in range(2, 14)]
    mock.bump()
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector(f"#agents-panel [data-focus-key='{key}']")
    at = page.evaluate("""(key) => { const p = document.getElementById('agents-panel'), b = p.querySelector(`[data-focus-key='${key}']`);
        p.scrollTop += b.getBoundingClientRect().bottom - p.getBoundingClientRect().bottom + 6;
        const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }""", key)
    page.evaluate("""([x, y]) => { window.__over = 0; const frame = () => { if (document.elementFromPoint(x, y)?.closest('.agents-below')) window.__over ||= performance.now(); requestAnimationFrame(frame); }; frame(); }""", at)
    return page, mock, at


def _comes(world, page, why):  # noqa: F811
    mock = world.mock
    if why == "not answered":
        page.route("**/grants/g1/pause*", lambda route: None)
        page.locator("#agents-panel [data-focus-key='pause-g1']").evaluate("(b) => b.click()")
        return
    if why == "waits for you":
        KINDS["draw"].make(mock, 1, world.a)
    else:
        mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    mock.bump()


@pytest.mark.parametrize("why", ["waits for you", "drawings"])
def test_what_an_agent_does_puts_nothing_over_the_stop_under_a_pointer_that_rests_there(world, why):  # noqa: F811
    page, mock, at = _at_the_edge(world)
    page.mouse.move(*at)
    _comes(world, page, why)
    page.wait_for_function("(line) => { const el = document.querySelector(`.agents-below ${line}`); return !!el?.textContent.trim(); }", arg=LINES[why], timeout=20000)          # the page knows of it
    expect_stays(lambda: page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.closest('button')?.dataset.focusKey", at) == "pause-g4", "nothing comes over the stop", page=page, seconds=4)
    page.mouse.click(*at)
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g4']\").textContent !== 'Pause'", timeout=20000)
    assert len(mock.count("POST", "g4/pause")) == 1, "the press counted"
    page.mouse.move(5, 5)
    page.wait_for_function("(line) => document.querySelector(`.agents-below ${line}`).offsetHeight > 0", arg=LINES[why], timeout=20000)          # the hand is gone: it is told


@pytest.mark.parametrize("after", [50, 200])
@pytest.mark.parametrize("why", list(LINES))
@pytest.mark.parametrize("size", [(1400, 700), (320, 700), (1000, 380)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_press_for_a_stop_that_something_came_over_just_then_is_told(world, size, why, after):  # noqa: F811
    """The pointer is on its way to the stop as the line comes."""
    page, mock, at = _at_the_edge(world, size)
    places = page.evaluate(PLACES)
    _comes(world, page, why)
    page.wait_for_function("(ms) => window.__over && performance.now() - window.__over >= ms", arg=after, polling="raf", timeout=25000)
    page.mouse.click(*at)
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == CAME_OVER
    said = page.evaluate("""() => { const s = document.querySelector('.agents-too-soon').getBoundingClientRect(), b = document.querySelector('.agents-below').getBoundingClientRect();
        return s.left >= 0 && s.right <= innerWidth && s.top >= 0 && s.bottom <= b.top; }""")
    assert said, "in sight, and not over what came"
    assert page.evaluate(PLACES) == places, "and it moves nothing"
    expect_stays(lambda: [r for r in mock.count("POST", "/pause") if "g1/" not in str(r)] == [] and page.locator(".agents-too-soon").inner_text() == CAME_OVER, "nothing is stopped by it, and there is time to read that", page=page, seconds=4)
    for key in ("pause-g4", "revoke-g4", "pause-g13", "revoke-g13"):          # the last agent's too, where the list ends
        assert page.evaluate(FREE, key) is True, f"scrolled to, the stop is free: {key}"


def test_a_press_that_was_lost_so_and_slid_off_takes_nothing_from_a_later_one_without_a_pointer(world):  # noqa: F811
    """A screen reader on a touch screen presses by a click alone."""
    page, mock, at = _at_the_edge(world)
    _comes(world, page, "waits for you")
    page.wait_for_function("(ms) => window.__over && performance.now() - window.__over >= ms", arg=50, polling="raf", timeout=25000)
    page.mouse.move(*at)
    page.mouse.down()
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == CAME_OVER, "the case: that press is lost"
    page.mouse.move(5, 5)
    page.mouse.up()
    page.evaluate("() => { window.__up = performance.now(); }")
    page.wait_for_function("() => performance.now() - window.__up > 1300", polling="raf")
    page.evaluate("""() => { document.querySelector("#agents-panel [data-focus-key='pause-g4']").dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })); }""")
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g4']\").textContent !== 'Pause'", timeout=20000)
    assert len(mock.count("POST", "g4/pause")) == 1, "the press counted"


@pytest.mark.parametrize("how", ["just as it comes", "a while later", "with a key"])
@pytest.mark.parametrize("why, name", [("waits for you", "Show"), ("drawings", "Cancel")])
def test_a_button_of_what_came_over_a_stop_does_nothing_for_the_press_that_was_meant_for_that(world, why, name, how):  # noqa: F811
    """The stop is set to the place where that button will be: whether a stop of the list ever stands just there by itself is not known."""
    page, mock, _at = _at_the_edge(world)
    before = list(mock.renders)
    _comes(world, page, why)
    there = page.locator(f".agents-below {LINES[why]} button", has_text=name)
    there.wait_for(timeout=20000)
    box = there.bounding_box()
    at = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
    mock.renders[:] = before
    mock.bump()
    page.wait_for_function("() => document.querySelector('.agents-below').offsetHeight === 0", timeout=20000)
    page.evaluate("""([x, y]) => { const p = document.getElementById('agents-panel'), b = p.querySelector("[data-focus-key='pause-g4']"), middle = () => { const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
        const style = document.head.appendChild(document.createElement('style'));
        style.textContent = `#agents-panel [data-focus-key='pause-g4'] { position: relative; z-index: 1; left: ${x - middle()[0]}px; }`;
        p.scrollTop += middle()[1] - y; }""", at)
    card_stood(page)
    assert page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.closest('button')?.dataset.focusKey", at) == "pause-g4", "the case: the stop lies there"
    page.evaluate("""([[x, y], name]) => { window.__over = 0; const frame = () => { const b = document.elementFromPoint(x, y)?.closest('.agents-below button'); if (b?.textContent === name) window.__over ||= performance.now(); requestAnimationFrame(frame); }; frame();
        for (const type of ['pointerdown', 'keydown']) addEventListener(type, () => { window.__took = performance.now() - window.__over; }, true); }""", [at, name])
    _comes(world, page, why)
    page.wait_for_function("(ms) => window.__over && performance.now() - window.__over >= ms", arg=2 * STILL_MS if how == "a while later" else 50, polling="raf", timeout=20000)
    if how == "with a key":
        there.focus()
        page.keyboard.press("Enter")
    else:
        page.mouse.click(*at)
    done = lambda: bool(mock.count("POST", "/cancel")) if name == "Cancel" else page.evaluate("() => document.getElementById('agents-tab-you').classList.contains('active')")  # noqa: E731
    took = page.evaluate("() => window.__took")
    if how == "just as it comes":
        assert took < STILL_MS, f"the case: at once, {took:.0f} ms"
        assert page.locator(".agents-too-soon").inner_text(timeout=3000) == CAME_OVER
        expect_stays(lambda: not done() and mock.count("POST", "g4/pause") == [], "nothing is done by it", page=page, seconds=1)
    else:
        assert how != "with a key" or took < STILL_MS, f"the case: at once, {took:.0f} ms"
        end = page.evaluate("() => performance.now() + 5000")
        while not done():
            assert page.evaluate("() => new Promise((r) => requestAnimationFrame(() => r(performance.now())))") < end, "it does what it says"


@pytest.mark.parametrize("why", ["no stop lay there", "it has stood a while"])
def test_any_other_press_on_the_lower_end_is_told_nothing(world, why):  # noqa: F811
    page, _mock, at = _at_the_edge(world)
    if why == "no stop lay there":          # beside the stop, at its height, and not where the drawing's own button comes
        at = page.evaluate("""([x, y]) => { const p = document.getElementById('agents-panel').getBoundingClientRect();
            for (let to = p.left + 20; to < p.right - 30; to += 5) if (!document.elementFromPoint(to, y).closest('button, input, label, summary')) return [to, y]; return null; }""", at)
        assert at, "the case: a place without a button"
    _comes(world, page, "drawings")
    page.wait_for_function("(ms) => window.__over && performance.now() - window.__over >= ms", arg=50 if why == "no stop lay there" else 2 * STILL_MS, polling="raf", timeout=25000)
    page.evaluate("() => addEventListener('pointerdown', (e) => { window.__met = !!e.target.closest('.agents-below') && !e.target.closest('button'); }, true)")
    page.mouse.click(*at)
    assert page.evaluate("() => window.__met"), "the case: the press meets the line"
    expect_stays(lambda: page.locator(".agents-too-soon").inner_text() == "", "nothing is said", page=page, seconds=0.5)


def test_the_head_says_that_no_answer_has_come_while_the_hand_is_on_the_stop(world):  # noqa: F811
    page, _mock, at = _at_the_edge(world)
    page.route("**/grants/g4/pause*", lambda route: None)
    page.mouse.move(*at)
    page.mouse.click(*at)
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Pausing\u2026'", polling="raf", timeout=1500)
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Pausing\u2026 no answer yet'", timeout=4000)
    assert page.evaluate(SAID) and page.evaluate("() => document.querySelector('.agents-not-yet').offsetHeight") == 0, "the line at the lower end still waits for the hand"


@pytest.mark.parametrize("width", [1400, 390, 320])
def test_the_head_is_no_higher_for_what_it_says_of_a_stop(world, width):  # noqa: F811
    page = _two(world.open(), world.mock)
    page.set_viewport_size({"width": width, "height": 700})
    world.show()
    high = """(words) => { const head = document.querySelector('.agents-panel-head'), says = head.querySelector('.agents-stopping'); says.textContent = words;
        const inside = says.scrollWidth <= says.clientWidth, height = head.offsetHeight; says.textContent = ''; return [height, inside]; }"""
    empty = page.evaluate(high, "")[0]
    for words in ("Pausing\u2026", "Pausing\u2026 no answer yet", "Taking away\u2026 no answer yet", "Making a new key\u2026 no answer yet"):
        assert page.evaluate(high, words) == [empty, True], words


@pytest.mark.parametrize("button, after", [("Resume", 30), ("Resume", 200), ("Resume", 1000), ("Pause", 30)])
@pytest.mark.parametrize("why", ["a sentence comes", "drawings end"])
@pytest.mark.parametrize("size", [(720, 450), (390, 560)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_what_the_lower_end_uncovers_gives_nothing_at_once_and_a_stop_counts(world, size, why, button, after):  # noqa: F811
    """Three drawings and what waits stand there in a low window, and the pointer rests on its upper lines, over a button of another agent. With a sentence it takes less room, and with fewer drawings too."""
    page, mock = world.open(), world.mock
    page.set_viewport_size({"width": size[0], "height": size[1]})
    mock.grants += [grant(f"g{n}", f"Agent {n}", paused=button == "Resume") for n in range(2, 9)]
    KINDS["draw"].make(mock, 1, world.a)          # with what waits for the user the lower end is as high as it gets
    mock.renders += [_render("d1", status="drawing", dataset=world.a)] + [{**_render(f"d{n}", status="waiting_idle", dataset=world.a), "behind": True} for n in (2, 3)]
    mock.bump()
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g6']")
    page.wait_for_function("() => document.querySelectorAll('.agents-drawing button').length === 3")
    card_stood(page)
    at = page.evaluate("""() => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-focus-key='pause-g5']"), foot = document.querySelector('.agents-below').getBoundingClientRect();
        const r = b.getBoundingClientRect(); panel.scrollTop += (r.top + r.height / 2) - (foot.top + 14); const now = b.getBoundingClientRect(); return [now.left + now.width / 2, now.top + now.height / 2]; }""")
    page.mouse.move(*at)
    card_stood(page)
    assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.agents-below')", at), "the case: the lower end lies over it"
    page.evaluate("""([x, y]) => { window.__free = 0; const frame = () => { const free = document.elementFromPoint(x, y)?.closest('button')?.dataset.focusKey === 'pause-g5'; if (!free) window.__free = 0; else window.__free ||= performance.now(); requestAnimationFrame(frame); }; frame();
        addEventListener('pointerdown', () => { window.__took = performance.now() - window.__free; }, true); }""", at)
    if why == "a sentence comes":
        _hangs(page)
    else:
        mock.renders[:] = [row for row in mock.renders if row["id"] not in ("d2", "d3")]
        mock.bump()
    page.wait_for_function("(ms) => window.__free && performance.now() - window.__free >= ms", arg=after, polling="raf", timeout=20000)
    page.mouse.click(*at)
    sent = f"g5/{button.lower()}"
    if button == "Pause" or after > STILL_MS:
        expect_stays(lambda: page.locator(".agents-too-soon").inner_text() == "", "nothing is refused", page=page, seconds=0.4)
        assert len(mock.count("POST", sent)) == 1, "the press counted"
    else:
        took = page.evaluate("() => window.__took")
        assert took < STILL_MS, f"the case: too soon, {took:.0f} ms"
        expect_stays(lambda: mock.count("POST", sent) == [], "nobody is resumed", page=page, seconds=0.4)
        assert page.locator(".agents-too-soon").inner_text(timeout=3000) == UNSEEN


def test_a_panel_that_is_opened_again_says_that_its_buttons_are_new_and_not_that_they_were_covered(world):  # noqa: F811
    page, mock = world.open(), world.mock
    page.set_viewport_size({"width": 1440, "height": 1800})          # high enough for the whole list: nothing is scrolled
    mock.grants.append(grant("g2", "Codex", paused=True))
    mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    mock.bump()
    world.show()
    show_part(page, "Agents")
    found = page.locator("#agents-panel [data-focus-key='pause-g2']", has_text="Resume")
    found.wait_for(timeout=20000)
    page.wait_for_selector(".agents-drawing button")
    card_stood(page)
    box = found.bounding_box()
    there = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
    assert page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.closest('button')?.dataset.focusKey", there) == "pause-g2", "the case: the button is in sight before the panel is shut"
    page.click("#agents-panel .agents-panel-head .btn-close")
    page.wait_for_selector("#agents-panel", state="hidden")
    page.evaluate("""() => { const frame = () => { const b = document.querySelector("#agents-panel [data-focus-key='pause-g2']"), r = b && b.getBoundingClientRect(), at = r && [r.left + r.width / 2, r.top + r.height / 2];
            if (at && r.width && document.elementFromPoint(...at)?.closest('button') === b) { window.__free = performance.now(); window.__there = at; } else requestAnimationFrame(frame); }; frame();
        addEventListener('pointerdown', () => { window.__took = performance.now() - window.__free; }, true); }""")
    page.click("#btn-agents")
    page.wait_for_function("() => window.__free", polling="raf", timeout=10000)
    page.mouse.click(*page.evaluate("() => window.__there"))          # the rows above it can be a line shorter than before
    took = page.evaluate("() => window.__took")
    assert took < STILL_MS, f"the case: too soon, {took:.0f} ms"
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == "This has just changed. Look at it, then press again."
    assert mock.count("POST", "g2/resume") == []


def test_a_button_whose_middle_lay_just_on_the_edge_was_covered(world):  # noqa: F811
    page, mock = world.open(), world.mock
    page.set_viewport_size({"width": 720, "height": 450})
    mock.grants += [grant(f"g{n}", f"Agent {n}", paused=True) for n in range(2, 9)]
    mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    mock.bump()
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g6']")
    page.wait_for_selector(".agents-drawing button")
    seen = page.evaluate("""async () => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-focus-key='pause-g5']"), foot = document.querySelector('.agents-below'), more = document.createElement('div');
        const middle = () => { const r = b.getBoundingClientRect(); return (r.top + r.bottom) / 2; }, frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
        more.id = 'more'; more.style.cssText = 'flex: none; height: 0'; foot.prepend(more);
        panel.scrollTop += middle() - foot.getBoundingClientRect().top + 12;
        await frame(); more.style.height = `${foot.getBoundingClientRect().top - middle()}px`; await frame();
        const r = b.getBoundingClientRect(); return { at: [r.left + r.width / 2, middle()], edge: foot.getBoundingClientRect().top }; }""")
    assert seen["at"][1] == seen["edge"], f"the case: to the pixel: {seen}"
    card_stood(page)
    assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.agents-below')", seen["at"]), "the case: the lower end lies over it"
    page.evaluate("() => new Promise((done) => { document.getElementById('more').remove(); requestAnimationFrame(() => requestAnimationFrame(done)); })")
    page.mouse.click(*seen["at"])
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == UNSEEN
    assert mock.count("POST", "g5/resume") == []


def test_a_button_whose_middle_was_in_sight_loses_no_time_as_the_lower_end_goes_down(world):  # noqa: F811
    page, mock = world.open(), world.mock
    page.set_viewport_size({"width": 720, "height": 450})
    mock.grants += [grant(f"g{n}", f"Agent {n}", paused=True) for n in range(2, 9)]
    mock.renders += [_render("d1", status="drawing", dataset=world.a)] + [{**_render(f"d{n}", status="waiting_idle", dataset=world.a), "behind": True} for n in (2, 3)]
    mock.bump()
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g6']")
    page.wait_for_function("() => document.querySelectorAll('.agents-drawing button').length === 3")
    seen = page.evaluate("""() => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-focus-key='pause-g5']"), foot = document.querySelector('.agents-below').getBoundingClientRect().top;
        const r = b.getBoundingClientRect(); panel.scrollTop += r.bottom - foot - 9; const now = b.getBoundingClientRect(); return { at: [now.left + now.width / 2, now.top + now.height / 2], bottom: now.bottom, foot }; }""")
    assert seen["bottom"] > seen["foot"] + 4 and seen["at"][1] < seen["foot"] - 4, "the case: its middle in sight, its lower edge covered"
    card_stood(page)
    page.evaluate("(foot) => { const frame = () => { if (document.querySelector('.agents-below').getBoundingClientRect().top > foot + 10) window.__down = true; else requestAnimationFrame(frame); }; frame(); }", seen["foot"])
    mock.renders[:] = [row for row in mock.renders if row["id"] not in ("d2", "d3")]
    mock.bump()
    page.wait_for_function("() => window.__down", polling="raf", timeout=20000)
    page.mouse.click(*seen["at"])
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g5']\").textContent !== 'Resume'", timeout=20000)
    assert len(mock.count("POST", "g5/resume")) == 1, "the press counted"


def test_a_part_of_a_pixel_uncovers_nothing_but_the_parts_add_up(world):  # noqa: F811
    page, mock = world.open(), world.mock
    mock.renders.append(_render("d1", status="drawing", dataset=world.a))
    mock.bump()
    world.show()
    page.wait_for_selector(".agents-drawing button")
    page.evaluate("""() => { const more = document.createElement('div'); more.id = 'more'; more.style.cssText = 'height: 10px; flex: none'; document.querySelector('.agents-below').prepend(more);
        window.__told = []; document.getElementById('agents-panel').addEventListener('agents-uncovered', (e) => window.__told.push(e.detail.to - e.detail.from)); }""")
    lower = """(high) => new Promise((done) => { document.getElementById('more').style.height = `${high}px`; requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(() => done(window.__told)))); })"""
    assert page.evaluate(lower, 10) == []
    assert page.evaluate(lower, 9.5) == [], "half a pixel"
    told = page.evaluate(lower, 8.75)
    assert len(told) == 1 and told[0] >= 1, told


#: the page's own look at what lies under the hand, as the lower end asks for it, fails
FAILS = """() => { const real = Document.prototype.elementFromPoint;
    Document.prototype.elementFromPoint = function (...at) { if (new Error().stack.includes('panel-below.js')) { window.__failed = (window.__failed || 0) + 1; throw new TypeError('made to fail'); } return real.apply(this, at); }; }"""


@pytest.mark.parametrize("when", ["as it comes", "while it waits"])
@pytest.mark.parametrize("why", list(LINES))
def test_a_fault_in_placing_a_line_keeps_neither_it_nor_a_stop_from_being_drawn(world, why, when):  # noqa: F811
    page, mock, at = _at_the_edge(world)
    page.mouse.move(*at)
    if when == "as it comes":
        page.evaluate(FAILS)
    _comes(world, page, why)
    page.wait_for_function("(line) => !!document.querySelector(`.agents-below ${line}`)?.textContent.trim()", arg=LINES[why], timeout=20000)
    if when == "while it waits":
        assert page.evaluate("(line) => !document.querySelector(`.agents-below ${line}`).checkVisibility()", LINES[why]), "the case: it waits for the hand"
        page.evaluate(FAILS)
    page.wait_for_function("(line) => window.__failed && document.querySelector(`.agents-below ${line}`).checkVisibility()", arg=LINES[why], timeout=20000)
    mock.grants.append(grant("g99", "Agent 99"))
    mock.bump()
    stop = page.locator("#agents-panel [data-focus-key='pause-g99']")
    stop.wait_for(state="attached", timeout=20000)
    stop.scroll_into_view_if_needed()
    card_stood(page)
    stop.click()
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g99']\").textContent !== 'Pause'", timeout=20000)
    assert len(mock.count("POST", "g99/pause")) == 1, "a stop that came afterwards is drawn, and its press counts"


@pytest.mark.parametrize("why", ["waits for you", "drawings"])
def test_a_movement_without_a_place_is_none(world, why):  # noqa: F811
    """A script in the page can make one up, a browser does not: the hand stays where it was, and the panel is drawn."""
    page, mock, at = _at_the_edge(world)
    page.mouse.move(*at)
    page.evaluate("() => { setInterval(() => window.dispatchEvent(new Event('pointermove')), 100); }")
    _comes(world, page, why)
    page.wait_for_function("(line) => !!document.querySelector(`.agents-below ${line}`)?.textContent.trim()", arg=LINES[why], timeout=20000)
    expect_stays(lambda: page.evaluate("([x, y]) => !document.elementFromPoint(x, y)?.closest('.agents-below')", at), "nothing comes over the stop under the hand", page=page, seconds=4)
    page.mouse.click(*at)
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g4']\").textContent !== 'Pause'", timeout=20000)
    assert len(mock.count("POST", "g4/pause")) == 1, "the press counted"
