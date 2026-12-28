"""In the part "Agents" a button or a tick that gives an agent something counts only once it has stood where it stands, with its words; what only takes
away counts at once (static/js/agents/press-guard.js). Which control is which: tests/js/agents-one-control.test.mjs. The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

A, B = "a.zarr", "b.zarr"
SAID = "This card has just changed. Read it, then press again."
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


def _refused(page, mock, tail):
    expect_stays(lambda: mock.count("POST", tail) == [], "nothing is given", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == SAID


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
    _refused(page, mock, "/scope")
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


@pytest.mark.parametrize("how", ["it came just now", "its words changed"])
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
    if how == "its words changed":
        card_stood(page)
        upper = _middle(yes.nth(0))
        asked.nth(0).locator("span").first.evaluate("(words) => { const text = document.createTreeWalker(words, NodeFilter.SHOW_TEXT).nextNode(); text.data = text.data.replace(/^./, 'X'); }")
        assert _middle(yes.nth(0)) == upper, "nothing moves, else this shows nothing"
    page.mouse.click(*_middle(yes.nth(0)))
    _refused(page, mock, "/scope")
    card_stood(page)
    page.mouse.click(*_middle(yes.nth(1)))
    _sent(page, mock, "/scope")
    assert mock.count("POST", "/scope")[0]["body"]["dataset"].endswith(B)
