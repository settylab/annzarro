"""In the part "Agents" a button or a tick that gives an agent something counts only once it has stood where it stands, with its words; what only takes
away counts at once (static/js/agents/press-guard.js). Which control is which: tests/js/agents-one-control.test.mjs. The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser import test_agents_page as tp
from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_slow_answers import _hold, open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

A, B = "a.zarr", "b.zarr"
SAID = "This has just changed. Look at it, then press again."
MOVED = "This has just moved. Look at it, then press again."
#: a press that began on what takes away, where the next one there would give
TURNED = "This changed under your press, so the press did not count. Look at how it stands now."
VIEW = "[id='agents-view-{}']"


def _open(panel, **first):  # noqa: F811
    """Two agents, one row above the other, both without the user's view."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant("g1", datasets=(A, B), **first), grant("g2", name="Second", datasets=(A,))])
    page.set_viewport_size({"width": 1500, "height": 1400})
    page.wait_for_selector(VIEW.format("g2"))
    return mock, page


def _middle(found):
    found.scroll_into_view_if_needed()
    box = found.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _refused(page, mock, tail, said=SAID):
    expect_stays(lambda: mock.count("POST", tail) == [], "nothing is given", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == said


def _sent(page, mock, tail, n=1):
    page.wait_for_function("() => true")
    for _ in range(200):
        if len(mock.count("POST", tail)) >= n:
            break
        page.evaluate("() => new Promise((done) => setTimeout(done, 25))")
    assert len(mock.count("POST", tail)) == n


@pytest.mark.parametrize("press", ["mouse", "label", "Space"])
def test_a_tick_that_comes_under_the_finger_gives_nothing_and_an_honest_press_counts(panel, press):  # noqa: F811
    mock, page = _open(panel)
    card_stood(page)
    page.evaluate("() => { document.querySelector('.agents-one-dataset').open = true; }")
    tick = page.locator(".agents-row[data-grant=g1] [id$='-values']").first
    where = page.locator(".agents-row[data-grant=g1] label[for$='-values']").first if press == "label" else tick

    def once():
        if press == "Space":
            tick.focus()
            page.keyboard.press("Space")
        else:
            page.mouse.click(*_middle(where))
    once()
    _refused(page, mock, "/scope")
    assert not tick.is_checked(), "the browser takes the tick back"
    card_stood(page)
    once()
    _sent(page, mock, "/scope")


def test_a_row_that_goes_brings_no_tick_of_another_agent_under_the_finger(panel):  # noqa: F811
    mock, page = _open(panel)
    second = page.locator(VIEW.format("g2"))
    card_stood(page)
    before = _middle(second)
    mock.grants[:] = [row for row in mock.grants if row["id"] != "g1"]
    mock.bump()
    page.wait_for_selector(".agents-row[data-grant=g1]", state="detached", timeout=20000)
    now = _middle(second)
    assert now[1] < before[1] - 50
    page.mouse.click(*now)
    _refused(page, mock, "/scope", MOVED)
    assert not second.is_checked()


def test_unticked_at_once_and_a_second_press_does_not_tick_again(panel):  # noqa: F811
    mock, page = _open(panel, see_view=True)
    tick = page.locator(VIEW.format("g1"))
    assert tick.is_checked()
    x, y = _middle(tick)
    page.mouse.click(x, y)
    _sent(page, mock, "/scope")
    page.wait_for_function("(s) => !document.querySelector(s).checked", arg=VIEW.format("g1"))
    page.mouse.click(x, y)
    expect_stays(lambda: len(mock.count("POST", "/scope")) == 1 and not tick.is_checked(), "taken away stays taken away", page=page)


def test_a_finger_that_went_down_to_take_a_tick_away_does_not_set_it_as_it_comes_up(panel):  # noqa: F811
    mock, page = _open(panel, see_view=True)
    tick = page.locator(VIEW.format("g1"))
    card_stood(page)
    page.mouse.move(*_middle(tick))
    page.mouse.down()
    tick.evaluate("(el) => { el.checked = false; el.closest('.agents-row').classList.add('test-changed'); }")      # taken away elsewhere meanwhile
    card_stood(page)
    page.mouse.up()
    _refused(page, mock, "/scope", TURNED)
    assert not tick.is_checked()


@pytest.mark.parametrize("answer", ["yes", "Cancel"])
def test_the_yes_of_a_question_waits_and_cancel_does_not(panel, answer):  # noqa: F811
    mock, page = _open(panel)
    card_stood(page)
    page.mouse.click(*_middle(page.locator(".agents-row[data-grant=g1] button[data-level='add']")))
    asked = page.locator(".agents-row[data-grant=g1] .session-card-ask")
    asked.wait_for()
    yes, cancel = asked.locator("button").nth(0), asked.locator("button:text-is('Cancel')")
    if answer == "Cancel":
        page.mouse.click(*_middle(cancel))
        asked.wait_for(state="detached")
        return
    page.mouse.click(*_middle(yes))
    _refused(page, mock, "/level")
    assert asked.is_visible()
    card_stood(page)
    page.mouse.click(*_middle(yes))
    _sent(page, mock, "/level")


def test_what_takes_away_counts_right_after_the_part_is_shown(panel):  # noqa: F811
    mock, page = _open(panel)
    page.click("#agents-tab-you")
    page.click("#agents-tab-agents")
    page.mouse.click(*_middle(page.locator("[data-focus-key='pause-g1']")))
    _sent(page, mock, "/pause")
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g1']\").textContent === 'Resume'", timeout=20000)
    page.mouse.click(*_middle(page.locator("[data-focus-key='revoke-g2']")))
    asked = page.locator(".agents-row[data-grant=g2] .session-card-ask")
    asked.wait_for()
    page.mouse.click(*_middle(asked.locator("button").nth(0)))
    _sent(page, mock, "/revoke")


def test_an_agents_requests_cost_the_controls_of_its_row_no_time(panel):  # noqa: F811
    mock, page = _open(panel)
    card_stood(page)
    mock.grants[0]["last_used"] = "2026-12-11T14:00:00Z"
    mock.bump()
    page.wait_for_function("() => document.querySelector('.agents-row[data-grant=g1]').textContent.includes('last active')", timeout=20000)
    page.mouse.click(*_middle(page.locator(VIEW.format("g1"))))
    _sent(page, mock, "/scope")


@pytest.mark.parametrize("how", ["it came just now", "it says the same as the lower one now"])
def test_two_questions_open_in_one_row_have_each_their_own_time(panel, how):  # noqa: F811
    """Both say "Allow always": the time of the lower one, which has stood long, does not count for the upper one."""
    mock, page = _open(panel)
    page.evaluate("() => { for (const fold of document.querySelectorAll('.agents-row[data-grant=g1] .agents-one-dataset')) fold.open = true; }")
    images = page.locator(".agents-row[data-grant=g1] select[id$='-images']")
    asked = page.locator(".agents-row[data-grant=g1] .session-card-ask")
    yes = asked.locator("button:text-is('Allow always')")
    images.nth(1).select_option("on")
    yes.first.wait_for()
    card_stood(page)
    images.nth(0).select_option("on")
    page.wait_for_function("() => document.querySelectorAll('.agents-row[data-grant=g1] .session-card-ask').length === 2")
    if how != "it came just now":
        card_stood(page)
        upper = _middle(yes.nth(0))
        page.evaluate("() => { const [upper, lower] = document.querySelectorAll('.agents-row[data-grant=g1] .session-card-ask > span'); upper.replaceChildren(...lower.cloneNode(true).childNodes); }")
        assert _middle(yes.nth(0)) == upper, "nothing moves, else this shows nothing"
    page.mouse.click(*_middle(yes.nth(0)))
    _refused(page, mock, "/scope")
    card_stood(page)
    page.mouse.click(*_middle(yes.nth(1)))
    _sent(page, mock, "/scope")
    assert mock.count("POST", "/scope")[0]["body"]["dataset"].endswith(B)


@pytest.mark.parametrize("control", ["select[id$='-images']", "#agents-paste"], ids=["the menu of the images", "the field for a code"])
def test_the_word_beside_what_is_no_button_leads_there_and_nothing_is_said(panel, control):  # noqa: F811
    """A menu and a field give nothing by a press: no time is held against their labels."""
    _mock, page = _open(panel)
    page.evaluate("() => { for (const fold of document.querySelectorAll('#agents-pane-agents details')) fold.open = true; }")
    found = page.locator(f"#agents-pane-agents {control}").first
    word = page.locator(f"#agents-pane-agents label[for='{found.get_attribute('id')}']").first
    page.mouse.click(*_middle(word))
    page.wait_for_function("(id) => document.activeElement.id === id", arg=found.get_attribute("id"), timeout=5000)
    assert page.locator(".agents-too-soon").text_content() == ""


def test_the_question_of_two_datasets_with_one_name_says_which(panel):  # noqa: F811
    mock = AgentMock(policy={"values": True})
    mock.dataset_names = {path: path for path in ("first/x.zarr", "second/x.zarr")}      # as the server names two that end alike
    page = panel(mock, [grant("g1", datasets=("first/x.zarr", "second/x.zarr"))])
    page.wait_for_selector(".agents-one-dataset")
    page.evaluate("() => { for (const fold of document.querySelectorAll('.agents-one-dataset')) fold.open = true; }")
    for n, place in enumerate(("first", "second")):
        fold = page.locator(".agents-one-dataset").nth(n)
        fold.locator("select").select_option("on")
        assert place in fold.locator(".session-card-ask").inner_text()


def test_a_question_that_is_open_while_a_row_above_goes_gives_nothing_to_another_agent(panel):  # noqa: F811
    mock, page = _open(panel)
    row = page.locator(".agents-row[data-grant=g2]")
    row.locator(".agents-one-dataset summary").first.click()
    row.locator("select[id$='-images']").first.select_option("on")
    row.locator(".session-card-ask").wait_for()
    card_stood(page)
    mock.grants[:] = [one for one in mock.grants if one["id"] != "g1"]
    mock.bump()
    page.wait_for_selector(".agents-row[data-grant=g1]", state="detached", timeout=20000)
    page.wait_for_function("() => !document.querySelector('.session-card-ask')")
    assert mock.count("POST", "/scope") == []
    assert page.locator(".agents-aside .dialog-note").inner_text(), "the page says that the question went"


#: the page's own times, begun anew at each press: a fault that no user could get past
ANEW = ("        look();\n        begun = el ?", "        afresh();\n        begun = el ?")


def test_a_page_that_begins_its_time_anew_without_a_cause_fails_a_press_of_these_tests(panel):  # noqa: F811
    """Of the tests' own clock (conftest.py): it lets no refusal pass of a button that has stood in sight."""
    def anew(route):
        text = route.fetch().text()
        assert text.count(ANEW[0]) == 1, "the place in press-guard.js"
        route.fulfill(body=text.replace(*ANEW), content_type="text/javascript")
    page = panel(AgentMock(), [grant("g1")])
    page.context.route("**/js/agents/press-guard.js*", anew)
    page.reload()
    page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
    tp._panel(page)
    show_part(page, "Agents")
    for _ in range(2):
        card_stood(page)
    with pytest.raises(AssertionError, match="an honest press was refused"):
        page.click("[data-focus-key='level-add-g1']")


@pytest.mark.parametrize("pushed", [False, True], ids=["in sight", "pushed out of sight"])
def test_an_answer_moves_the_row_it_was_given_in_only_where_that_is_out_of_sight(panel, pushed):  # noqa: F811
    """Else the next button jumps under the finger, and an honest press on it is refused."""
    page = panel(AgentMock(), [grant("g1")])
    row = "#agents-pane-agents .agents-row[data-grant=g1]"
    at = "(row) => { const root = document.getElementById('agents-panel').getBoundingClientRect(), box = document.querySelector(row).getBoundingClientRect(); return [box.top, box.top < root.bottom && box.bottom > root.top, box.bottom > root.bottom]; }"
    page.click("[data-focus-key='level-add-g1']")
    top, seen, longer = page.evaluate(at, row)
    assert seen and longer, "the case: the row begins in sight and is longer than what is left of the panel"
    _hold(page, "/level", lambda: page.click(".session-card-ask button:has-text('Allow until this tab closes')"))
    if pushed:
        page.evaluate("() => { document.getElementById('agents-pane-agents').style.paddingTop = '3000px'; }")
        assert not page.evaluate(at, row)[1]
    page.evaluate("() => { for (const go of window.__held.splice(0)) go(); }")
    page.wait_for_function("(row) => document.activeElement === document.querySelector(row)", arg=row)      # the answer is drawn, and the focus is in the row
    now = page.evaluate(at, row)
    assert now[1] and (pushed or now[0] == top), "in sight, and where it was"


#: where a button is, and whether all of it is free: nothing over it at its four corners
PLACE = """(css) => { const b = document.querySelector(css), { left, top, right, bottom } = b.getBoundingClientRect();
    return [top, [[left + 3, top + 3], [right - 3, top + 3], [left + 3, bottom - 3], [right - 3, bottom - 3]].every(([x, y]) => b.contains(document.elementFromPoint(x, y)))]; }"""
#: what the guard says -> whether it stands in the window whole, and which words of the question it covers
SAID_WHERE = """() => { const box = (el) => el.getBoundingClientRect(), said = box(document.querySelector('.agents-too-soon')), met = [], range = document.createRange(), ask = document.querySelector('.session-card-ask');
    const over = (r) => r.width && r.left < said.right && r.right > said.left && r.top < said.bottom && r.bottom > said.top, words = document.createTreeWalker(ask, NodeFilter.SHOW_TEXT);
    for (let node = words.nextNode(); node; node = words.nextNode()) { range.selectNodeContents(node); if ([...range.getClientRects()].some(over)) met.push(node.data); }
    return [said.height > 0 && said.top >= 0 && said.bottom <= innerHeight, met]; }"""


def _question_at_the_edge(page):
    """The question before a level of the second agent, just opened, its end at the panel's lower end: the list did not move for it. Its yes, and that one's middle."""
    wider, yes = page.locator("[data-focus-key='level-add-g1']"), page.locator(".session-card-ask .btn-primary")
    wider.click()
    yes.wait_for()
    far = page.evaluate("() => document.querySelector('.session-card-ask').getBoundingClientRect().bottom + 4 - document.getElementById('agents-panel').getBoundingClientRect().bottom")
    page.locator(".session-card-ask button:text-is('Cancel')").click()
    page.evaluate("(far) => { document.getElementById('agents-panel').scrollTop += far; }", far)
    card_stood(page)
    x, y = wider.evaluate("(b) => { const { left, top, width, height } = b.getBoundingClientRect(); return [left + width / 2, top + height / 2]; }")
    page.mouse.click(x, y)
    yes.wait_for()
    room, *at = yes.evaluate("""(b) => { const { left, top, width, height } = b.getBoundingClientRect(), end = (s) => document.querySelector(s).getBoundingClientRect().bottom;
        return [end('#agents-panel') - end('.session-card-ask'), left + width / 2, top + height / 2]; }""")
    assert 0 <= room < 20, "the case: no room below the question"
    return at


def _too_soon(page, at):
    page.mouse.click(*at)
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == SAID, "the case: a press that came too soon after the question"


def test_another_agents_pause_stays_where_it_was_as_a_yes_is_pressed_too_soon_and_again_and_answered(panel):  # noqa: F811
    page = panel(AgentMock(), [grant("g0", name="Above"), grant("g1")])
    stop = "[data-focus-key='pause-g0']"
    at = _question_at_the_edge(page)
    before = page.evaluate(PLACE, stop)
    assert before[1], "the case: the Pause of the agent above is wholly in sight"
    _too_soon(page, at)
    assert page.evaluate(SAID_WHERE) == [True, []], "whole, and over no word of the question"
    assert page.evaluate(PLACE, stop) == before, "by the press that did not count"
    card_stood(page)
    _hold(page, "/level", lambda: page.mouse.click(*at))
    assert page.evaluate(PLACE, stop) == before, "by the press that counted"
    page.evaluate("() => { for (const go of window.__held.splice(0)) go(); }")
    page.wait_for_function("() => document.activeElement === document.querySelector('.agents-row[data-grant=g1]')")
    assert page.evaluate(PLACE, stop) == before, "by the answer"


@pytest.mark.parametrize("press", ["mouse", "finger"])
@pytest.mark.parametrize("stop", ["nothing", "Pause", "Revoke"])
def test_a_stop_under_what_the_page_says_counts_at_once(panel, stop, press):  # noqa: F811
    """The sentence lets a press through, wherever it stands. The test lays it over the stop."""
    mock = AgentMock()
    page = panel(mock, [grant("g0", name="Above"), grant("g1")])
    _too_soon(page, _question_at_the_edge(page))
    css = {"nothing": "[data-focus-key='level-ask-g1']", "Pause": "[data-focus-key='pause-g0']", "Revoke": "[data-focus-key='revoke-g0']"}[stop]
    page.evaluate("(css) => { const said = document.querySelector('.agents-too-soon'), { left, top } = document.querySelector(css).getBoundingClientRect(); said.style.left = `${left - 4}px`; said.style.top = `${top}px`; }", css)
    over = page.evaluate("""(css) => { const a = document.querySelector('.agents-too-soon').getBoundingClientRect(), b = document.querySelector(css).getBoundingClientRect();
        const left = Math.max(a.left, b.left), right = Math.min(a.right, b.right), top = Math.max(a.top, b.top), bottom = Math.min(a.bottom, b.bottom); return right - left > 4 && bottom - top > 4 ? [(left + right) / 2, (top + bottom) / 2] : null; }""", css)
    assert over, "the case: the sentence lies over that button"
    if press == "mouse":
        page.mouse.click(*over)
    else:
        from annzarro.tests.browser.test_agents_lost_stop import _finger      # that file takes from this one
        _finger(page, "touchStart", *over)
        _finger(page, "touchEnd")
    if stop == "Revoke":          # it asks first
        page.wait_for_function("() => document.querySelector('.agents-row[data-grant=g0] .session-card-ask')")
    else:
        _sent(page, mock, "/level" if stop == "nothing" else "g0/pause")
    assert stop != "nothing" or mock.count("POST", "/level")[0]["body"]["level"] == "ask"
    assert page.locator(".agents-too-soon").inner_text() in ("", SAID), "that press is not called an early one"


OUT = "This was out of sight, so the press did not count. Look at it, then press again."
LAY = """(css) => { const said = document.querySelector('.agents-too-soon'), { left, top, width, height } = document.querySelector(css).getBoundingClientRect();
    said.style.left = `${left - 4}px`; said.style.top = `${top - 4}px`; return [left + width / 2, top + height / 2]; }"""


@pytest.mark.parametrize("press", ["mouse", "Space"])
@pytest.mark.parametrize("gives", ["tick", "level"])
def test_what_gives_does_nothing_under_what_the_page_says_and_an_honest_press_counts(panel, gives, press):  # noqa: F811
    """The user does not see what they would allow. The test lays the sentence over it."""
    mock = AgentMock()
    page = panel(mock, [grant("g0", name="Above"), grant("g1")])
    page.set_viewport_size({"width": 1440, "height": 1200})
    css = VIEW.format("g0") if gives == "tick" else "[data-focus-key='level-add-g0']"
    asked = page.locator(".agents-row[data-grant=g0] .session-card-ask")
    _too_soon(page, _question_at_the_edge(page))
    if press == "Space":
        page.locator(css).focus()
    card_stood(page)      # the button too: it is refused for the sentence alone
    assert page.locator(".agents-too-soon").inner_text() == SAID, "the case: it still stands"
    at = page.evaluate(LAY, css)
    others = page.evaluate(PLACE, "[data-focus-key='pause-g1']")

    def once():
        page.mouse.click(*at) if press == "mouse" else page.keyboard.press("Space")
    once()
    page.wait_for_function("([out, css]) => document.querySelector('.agents-too-soon').textContent === out || document.querySelector(css).checked || document.querySelector('.agents-row[data-grant=g0] .session-card-ask')", arg=[OUT, css])
    assert mock.count("POST", "/scope") == [] and asked.count() == 0 and not page.evaluate("(css) => !!document.querySelector(css).checked", css), "given, or asked, unseen"
    assert page.locator(".agents-too-soon").inner_text() == OUT
    assert page.evaluate(PLACE, "[data-focus-key='pause-g1']") == others, "nor does the list move"
    once()         # in the same breath
    expect_stays(lambda: mock.count("POST", "/scope") == [] and asked.count() == 0, "nothing is given, nor asked", page=page)
    card_stood(page)
    once()
    if gives == "tick":
        _sent(page, mock, "/scope")
    else:
        asked.wait_for()


def _presses(page, css, press):
    """One press on it as it stands: nothing scrolls, and by "Space" and "screen reader" no pointer moves."""
    found = page.locator(css)
    x, y = found.evaluate("(b) => { const { left, top, width, height } = b.getBoundingClientRect(); return [left + width / 2, top + height / 2]; }")
    if press == "mouse":
        page.mouse.click(x, y)
    elif press == "finger":
        from annzarro.tests.browser.test_agents_lost_stop import _finger      # that file takes from this one
        _finger(page, "touchStart", x, y)
        _finger(page, "touchEnd")
    elif press == "Space":
        page.keyboard.press("Space")
    else:
        found.evaluate("(b) => b.click()")


@pytest.mark.parametrize("press", ["mouse", "finger", "Space", "screen reader"])
def test_who_presses_again_and_again_where_the_page_can_say_it_nowhere_else_gets_on(panel, press):  # noqa: F811
    """In a very low window, with large letters. The test makes the sentence as high as the window: it lies on every button then."""
    mock = AgentMock()
    page = panel(mock, [grant("g0", name="Above"), grant("g1")])
    at, tick = _question_at_the_edge(page), VIEW.format("g0")
    page.add_style_tag(content=".agents-too-soon:not(:empty) { height: calc(100vh - 8px); max-width: none; width: calc(100vw - 8px); }")
    page.mouse.click(*at)
    page.wait_for_function("() => document.querySelector('.agents-too-soon').textContent")
    for _ in range(20):      # the tick stood under the parts' names, which stay: the user turns the wheel until it is free
        place, free = page.evaluate(PLACE, tick)
        if free:
            break
        page.mouse.wheel(0, -60)
        page.wait_for_function("([css, at]) => document.querySelector(css).getBoundingClientRect().top > at", arg=[tick, place])
    assert page.evaluate(PLACE, tick)[1] and page.locator(".session-card-ask").count() == 1, "the case: the tick is free, and the question still open"
    began = page.evaluate("() => performance.now()")
    if press == "Space":
        page.locator(tick).focus()
    stands, under = "() => !!document.querySelector('.agents-too-soon').textContent", 0
    assert page.evaluate(stands), "the case: the sentence still stands as the first press goes"
    while page.evaluate(stands):
        assert page.evaluate("() => performance.now()") - began < 5000, "it goes, however often the user presses"
        _presses(page, tick, press)
        under += page.evaluate(stands)
        page.evaluate("() => new Promise((done) => setTimeout(done, 300))")
    assert mock.count("POST", "/scope") == [], "nothing was given under it"
    assert under, "the case: a press while it stood"
    card_stood(page)
    _presses(page, tick, press)
    _sent(page, mock, "/scope")


def test_a_press_that_ends_under_what_the_page_says_gives_nothing(panel):  # noqa: F811
    """It began on a button in sight. The sentence comes by another press: a second finger's, a screen reader's."""
    mock = AgentMock()
    page = panel(mock, [grant("g0", name="Above"), grant("g1")])
    tick, yes = VIEW.format("g0"), page.locator(".session-card-ask .btn-primary")
    page.set_viewport_size({"width": 1440, "height": 2000})
    card_stood(page)
    page.mouse.move(*page.locator(tick).evaluate("(b) => { const { left, top, width, height } = b.getBoundingClientRect(); return [left + width / 2, top + height / 2]; }"))
    page.mouse.down()
    before = page.evaluate(PLACE, tick)
    page.locator("[data-focus-key='level-add-g1']").evaluate("(b) => b.click()")
    yes.evaluate("(b) => b.click()")       # too soon
    assert page.locator(".agents-too-soon").inner_text() == SAID, "the case: the sentence has come"
    assert page.evaluate(PLACE, tick) == before, "the case: the finger is still on it"
    page.evaluate(LAY, tick)
    page.mouse.up()
    _refused(page, mock, "/scope", OUT)


def test_a_question_that_fills_the_panel_moves_by_no_press_and_the_sentence_is_whole(panel):  # noqa: F811
    """No room below it, and above it none but the button that opened it."""
    page = panel(AgentMock(), [grant("g0", name="Above"), grant("g1")])
    _question_at_the_edge(page)
    high = page.evaluate("""() => { const box = (s) => document.querySelector(s).getBoundingClientRect(); return box('.session-card-ask').bottom - box("[data-focus-key='level-add-g1']").top + box('.agents-tabs').bottom; }""")
    page.locator(".session-card-ask button:text-is('Cancel')").click()
    page.set_viewport_size({"width": 1440, "height": int(high) + 16})
    at = _question_at_the_edge(page)
    top = page.evaluate("() => document.getElementById('agents-panel').scrollTop")
    _too_soon(page, at)
    whole, met = page.evaluate(SAID_WHERE)
    assert whole and met == [] and page.evaluate("() => document.getElementById('agents-panel').scrollTop") == top


IN_SIGHT = """(what) => { const root = document.getElementById('agents-panel'), all = root.getBoundingClientRect(), box = (what ? document.querySelector(what) : document.activeElement).getBoundingClientRect();
    const { scrollPaddingTop, scrollPaddingBottom } = getComputedStyle(root);
    return box.height > 0 && box.top >= all.top + (parseFloat(scrollPaddingTop) || 0) - 1 && box.bottom <= all.bottom - (parseFloat(scrollPaddingBottom) || 0) + 1; }"""
SEEN = "(css) => { const el = document.querySelector(css), box = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(box.x + 5, box.y + box.height / 2)); }"      # at the lower end, over the list
TOP = "() => document.getElementById('agents-panel').scrollTop"
ENDS_UNDER = """(row) => { const root = document.getElementById('agents-panel'), edge = root.getBoundingClientRect().bottom - (parseFloat(getComputedStyle(root).scrollPaddingBottom) || 0);
    return document.querySelector(row).getBoundingClientRect().bottom > edge + 40; }"""
ROW, NOTE = "#agents-pane-agents .agents-row[data-grant=g1]", ".agents-aside .dialog-note"


@pytest.mark.parametrize("what", ["a choice refused", "a tick refused", "a question that went"])
def test_a_sentence_about_a_long_row_is_in_sight_and_moves_nothing(panel, what):  # noqa: F811
    """It says that the choice did not count: unseen, the user takes it for one that did."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant("g1", datasets=(A, B))])
    page.set_viewport_size({"width": 1440, "height": 640})
    page.evaluate("() => { for (const fold of document.querySelectorAll('.agents-one-dataset')) fold.open = true; }")
    page.wait_for_selector(VIEW.format("g1"))
    if what != "a question that went":
        page.evaluate("() => { window.__still = []; }")      # this tab hears nothing of the change
        card_stood(page)
    if what != "a tick refused":
        page.click("[data-focus-key='level-add-g1']")
    else:
        page.locator(VIEW.format("g1")).scroll_into_view_if_needed()
    assert page.evaluate(ENDS_UNDER, ROW), "the case: the end of the row is out of sight"
    at = page.evaluate(TOP)
    if what == "a question that went":
        mock.elsewhere("grants/g1/scope", {"see_view": True})
    else:
        mock.elsewhere("grants/g1/scope", {"dataset": A, "values": True})
        press = (lambda: page.click(VIEW.format("g1"))) if what == "a tick refused" else (lambda: page.click(".session-card-ask button:has-text('Allow until this tab closes')"))
        _hold(page, "/scope" if what == "a tick refused" else "/level", press)
        page.evaluate("() => { const held = window.__still; window.__still = null; for (const go of [...held, ...window.__held.splice(0)]) go(); }")
    page.wait_for_selector(NOTE, state="attached", timeout=20000)
    assert ": Something changed" in page.inner_text(NOTE)
    page.wait_for_function(SEEN, arg=NOTE, timeout=30000)          # ten seconds more where the pointer rests on a stop it would cover
    assert page.evaluate(TOP) == at
    assert mock.grants[0]["level"] == "ask"


def _long_rows(panel):  # noqa: F811
    """Two agents in a window lower than a row, and the question before a wider choice open in the first."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant("g1", datasets=(A, B)), grant("g2", name="Second", datasets=(A, B))])
    page.set_viewport_size({"width": 1440, "height": 640})
    page.wait_for_selector(VIEW.format("g2"))
    page.evaluate("() => { for (const fold of document.querySelectorAll('.agents-one-dataset')) fold.open = true; }")
    page.click("[data-focus-key='level-add-g1']")
    assert page.evaluate(ENDS_UNDER, ROW), "the case: the end of the row, where the sentence will stand, is out of sight"
    return mock, page


def test_a_sentence_about_an_agent_is_in_sight_in_another_part_too_and_once_the_user_is_back(panel):  # noqa: F811
    mock, page = _long_rows(panel)
    show_part(page, "For you")
    mock.elsewhere("grants/g1/scope", {"see_view": True})
    page.wait_for_selector(NOTE, state="attached", timeout=20000)
    page.wait_for_function(SEEN, arg=NOTE, timeout=5000)
    show_part(page, "Agents")
    page.wait_for_function(SEEN, arg=NOTE, timeout=5000)


@pytest.mark.parametrize("hand", ["there", "gone"])
def test_a_sentence_about_one_agent_moves_nothing_under_a_finger_in_the_row_of_another(panel, hand):  # noqa: F811
    """Once the hand is gone the row above gives back the room of a question that was closed. A browser that holds the place itself does so; WebKit has none such, and there the rows below go up by that room."""
    mock, page = _long_rows(panel)
    page.evaluate("() => document.activeElement.blur()")
    mock.elsewhere("grants/g1/scope", {"see_view": True})
    page.wait_for_selector(NOTE, state="attached", timeout=20000)
    stop, height = page.locator("[data-focus-key='revoke-g2']"), "() => document.querySelector('.agents-row').offsetHeight"
    if hand == "there":
        stop.evaluate("(b) => b.scrollIntoView({ block: 'center' })")
        box = stop.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.wheel(0, 1)
        card_stood(page)
    else:
        page.evaluate("() => { const root = document.getElementById('agents-panel'); root.scrollTop = root.scrollHeight; }")
    stop.evaluate("(b) => b.focus({ preventScroll: true })")
    place = "(b) => b.getBoundingClientRect().top"
    at, was = stop.evaluate(place), page.evaluate(height)
    mock.elsewhere("grants/g2/scope", {"see_view": True})
    page.wait_for_function("() => document.getElementById('agents-view-g2').checked", timeout=20000)
    moves = hand == "gone" and page.context.browser.browser_type.name == "webkit"
    expect_stays(lambda: abs(at - (was - page.evaluate(height) if moves else 0) - stop.evaluate(place)) < 2, "the row of the second agent stands", page=page)


def test_a_question_under_the_edge_of_a_low_window_comes_into_sight(panel):  # noqa: F811
    page = panel(AgentMock(), [grant("g1", datasets=(A, B))])
    page.set_viewport_size({"width": 720, "height": 450})
    page.click("[data-focus-key='level-add-g1']")
    page.wait_for_function("() => document.activeElement.closest('.session-card-ask')")      # its Cancel
    page.wait_for_function(IN_SIGHT, arg=None, timeout=5000)


def test_once_the_hand_is_away_the_browser_may_keep_the_place_of_the_list_again(panel):  # noqa: F811
    """While the hand is there it may not (its scroll anchor). News that draws no row turned that off as well, and for good."""
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant("g1", datasets=(A, B)), grant("g2", datasets=(A, B))])
    page.set_viewport_size({"width": 1440, "height": 420})
    card_stood(page)
    stop, turned = page.locator("[data-focus-key='pause-g2']"), "(to) => getComputedStyle(document.getElementById('agents-panel')).overflowAnchor === to"
    stop.evaluate("(b) => b.scrollIntoView({ block: 'center' })")
    page.evaluate("() => { window.__row = document.querySelector('.agents-row[data-grant=g1]'); }")
    assert page.evaluate(turned, "auto"), "the case: a browser that knows it, with no hand there"
    box = stop.bounding_box()
    page.mouse.move(box["x"] + 60, box["y"] - 20)
    page.mouse.wheel(0, 1)
    mock.bump()
    page.wait_for_function(turned, arg="none", timeout=9000)
    page.mouse.move(5, 5)
    page.wait_for_function(turned, arg="auto", timeout=15000)
    assert page.evaluate("() => window.__row.isConnected"), "the case: no row was drawn anew"


#: where a press on it goes
CENTER = "(b) => { const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }"


def _five(panel):  # noqa: F811
    """Five agents with long rows, scrolled to the fourth one's Pause."""
    mock = AgentMock(policy={"values": True})
    sets = tuple(f"{x}.zarr" for x in "abcdef")
    page = panel(mock, [grant(f"g{n}", name=f"Agent {n}", datasets=sets) for n in range(1, 6)])
    page.set_viewport_size({"width": 1500, "height": 900})
    card_stood(page)
    following = page.locator("[data-focus-key='pause-g4']")
    following.evaluate("(b) => b.scrollIntoView({ block: 'end' })")
    card_stood(page)
    assert page.evaluate("() => document.getElementById('agents-panel').scrollTop") > 0, "the case: a list that is scrolled"
    return mock, page


def test_news_does_not_move_a_list_on_which_the_pointer_has_long_rested(panel):  # noqa: F811
    """Its rows are let go by then. They are drawn anew by the news, and are gone for a moment as that happens: the browser may not go by that."""
    mock, page = _five(panel)
    page.mouse.click(*page.locator("[data-focus-key='pause-g3']").evaluate(CENTER))
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g3']\").textContent === 'Resume'", timeout=20000)
    page.wait_for_function("() => getComputedStyle(document.getElementById('agents-panel')).overflowAnchor === 'auto'", timeout=25000)          # let go
    at = page.evaluate("() => document.getElementById('agents-panel').scrollTop")
    mock.elsewhere("grants/g5/scope", {"see_view": True})
    page.wait_for_function("() => document.getElementById('agents-view-g5').checked", timeout=20000)
    expect_stays(lambda: page.evaluate("() => document.getElementById('agents-panel').scrollTop") == at, "the list stays where the user scrolled it", page=page)
