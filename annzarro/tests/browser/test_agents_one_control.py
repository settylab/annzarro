"""The first lines of an agent's row, in a real page: what is off leads to its setting and switches nothing, and a question is answered on the
state it was written from. The words of each state: tests/js/agents-one-control.test.mjs.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from urllib.parse import parse_qs, urlsplit

import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_choose_datasets import GIVE, ROW_BUTTON, choosing, tick
from annzarro.tests.browser.test_agents_levels import _open_panel, _set_level, _size, _size_is, browser, owner_server, world  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_proposals import P1, _wait
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: F401
from annzarro.tests.browser.test_what_will_change import plot, view_of
from annzarro.tests.browser.waits import card_stood, expect_stays

OFF, YES = ".agents-off .agents-to-setting", ".session-card-ask button:has-text('Allow until this tab closes')"
A, B = "a.zarr", "b.zarr"


def _off(panel):  # noqa: F811
    mock = AgentMock(policy={"values": True})
    page = panel(mock, [grant("g1", datasets=(A, B), scopes={A: {"images": "ask", "values": True}, B: {"images": "ask", "values": False}})])
    page.wait_for_selector(OFF)
    card_stood(page)          # a press by a key is given once
    return mock, page


@pytest.mark.parametrize("press", ["click", "double click", "Enter twice", "Space twice"])
def test_what_is_off_leads_to_its_tick_and_switches_nothing(panel, press):  # noqa: F811
    words, setting = "Values of 1 dataset", "[id$='b_zarr-values']"
    mock, page = _off(panel)
    link = page.locator(OFF, has_text=words)
    if press == "click":
        link.click()
    elif press == "double click":
        link.dblclick()
    else:
        link.focus()
        page.keyboard.press(press.split()[0])
        page.keyboard.press(press.split()[0])
    tick = page.locator(setting)
    assert tick.is_visible() and tick.evaluate("(t) => t === document.activeElement")
    expect_stays(lambda: not tick.is_checked() and not mock.count("POST", "/scope"), "nothing is switched", page=page, seconds=1.0)
    with page.expect_request(lambda r: "/scope" in r.url):
        page.keyboard.press("Space")
    page.wait_for_function("(s) => document.querySelector(s).checked", arg=setting)
    assert len(mock.count("POST", "/scope")) == 1, "a press of the tick itself counts"


def test_a_fold_the_user_opened_stays_open_when_the_row_is_drawn_again(panel):  # noqa: F811
    mock, page = _off(panel)
    folds = page.locator(".agents-one-dataset")
    folds.nth(1).locator("summary").click()
    mock.grants[0]["see_view"] = True
    mock.bump()
    page.wait_for_function("() => document.querySelector('#agents-view-g1').checked", timeout=30000)
    assert [folds.nth(i).evaluate("(d) => d.open") for i in (0, 1)] == [False, True]


def _scope(world, **change):  # noqa: F811
    """What the user does in another tab."""
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {**change, "version": world.grant()["version"]})


def _refused(page, world):  # noqa: F811
    """Once the page hears of the change, the question goes and the row says so."""
    page.locator("#agents-panel", has_text="Something changed while the question was open").wait_for()
    assert page.locator(YES).count() == 0
    assert world.grant()["level"] == "ask"


@pytest.mark.parametrize("heard", [True, False], ids=["the page heard", "the press is first"])
def test_a_dataset_that_comes_while_the_question_is_open_is_not_agreed_to(world, heard):  # noqa: F811
    page = world.page()
    _open_panel(page)
    page.click(".agents-level button[data-level='add']")
    assert "images of its one dataset" in page.inner_text(".agents-may-question")
    if heard:
        _scope(world, dataset=world.b, add=True)
        _refused(page, world)
    else:
        page.route("**/agent/state*", lambda route: None)          # no news of it reaches the page
        _scope(world, dataset=world.b, add=True)
        with page.expect_response(lambda r: "/level" in r.url) as answered:
            page.click(YES)
        assert answered.value.status == 409 and world.grant()["level"] == "ask"
        page.unroute("**/agent/state*")
        page.locator("#agents-panel", has_text="Something changed before this choice arrived").wait_for(timeout=60000)
    _open_panel(page)
    show_part(page, "Agents")
    page.locator(".agents-one-dataset").nth(1).wait_for()
    page.click(".agents-level button[data-level='add']")
    assert "images of all 2 datasets" in page.inner_text(".agents-may-question")
    page.click(YES)
    page.wait_for_selector(".agents-level[data-level='add']")


def test_a_dataset_set_otherwise_while_the_question_is_open_is_not_agreed_to(world):  # noqa: F811
    _scope(world, dataset=world.b, add=True)
    _scope(world, dataset=world.b, images="off")
    page = world.page()
    _open_panel(page)
    page.click(".agents-level button[data-level='add']")
    assert "images of \u201ca.zarr\u201d without asking" in page.inner_text(".agents-may-question")
    _scope(world, dataset=world.b, images="ask")
    _refused(page, world)


def _asks(world, dataset):  # noqa: F811
    """Whether a real request of the agent waits for the user."""
    made = world.tool("render", dataset=dataset, set={"view": view_of({P1: plot(P1)})}, reason="to look")
    asks = made["next"].startswith("The user is asked before")
    world.tool("cancel_render", id=made["id"])
    return asks


def test_a_choice_whose_question_named_no_images_lets_none_through_until_as_above_asks_again(world):  # noqa: F811
    _scope(world, dataset=world.a, images="ask")
    page = world.page()
    _open_panel(page)
    page.click(".agents-level button[data-level='add']:text-is('add panels')")
    assert "It draws no more images without asking" in page.inner_text(".agents-may-question")
    page.click(YES)
    page.wait_for_selector(".agents-level[data-level='add']")
    _scope(world, dataset=world.b, add=True)
    page.locator(".agents-one-dataset").nth(1).wait_for()
    assert _asks(world, world.b) and _asks(world, world.a), "the yes was given to panels alone"
    page.locator(".agents-one-dataset").nth(0).locator("summary").first.click()
    page.locator(".agents-one-dataset").nth(0).locator("select").select_option("follow")
    question = page.locator(".agents-may-question")
    question.wait_for()
    assert "images of all 2 datasets without asking" in question.inner_text()
    page.click(YES)
    page.locator(".agents-reach", has_text="Images: all 2 datasets.").wait_for()
    assert not _asks(world, world.a) and not _asks(world, world.b)


def test_choose_datasets_says_what_holds_now_and_says_it_anew_after_a_refusal(world):  # noqa: F811
    page = world.page()
    _open_panel(page)
    choosing(page, ROW_BUTTON)
    page.locator("#dataset-browser-banner", has_text="Images ask each time.").wait_for()
    tick(page, world.b)
    with page.expect_request(lambda r: "/agent/state" in r.url and "load=" in r.url) as polled:
        pass
    load, row = parse_qs(urlsplit(polled.value.url).query)["load"][0], world.grant()
    page.route("**/agent/state*", lambda route: None)          # the page hears of the change by its refusal
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/level", {"level": "add", "page": load, "images": True, "version": row["version"]})
    page.click(GIVE)
    page.locator("#dataset-browser-banner", has_text="Images are drawn without asking").wait_for()
    assert world.b not in world.grant()["datasets"], "the first press was refused"
    page.unroute("**/agent/state*")
    page.click(GIVE)
    page.locator(".agents-reach", has_text="Images: all 2 datasets.").wait_for()
    assert not _asks(world, world.b)


@pytest.mark.parametrize("left", ["Cancel", "Escape"])
@pytest.mark.parametrize("chosen", ["arrow key", "mouse"])
def test_always_is_stored_by_the_answer_alone_and_the_menu_goes_back_when_the_question_is_left(panel, chosen, left):  # noqa: F811
    mock, page = _off(panel)
    fold = page.locator(".agents-one-dataset").nth(0)
    fold.locator("summary").click()
    menu, question = fold.locator("select"), fold.locator(".session-card-ask")
    held = menu.input_value()
    assert held == "follow"

    def choose():
        if chosen == "arrow key":
            menu.focus()
            page.keyboard.press("ArrowDown")
        else:
            menu.select_option("on")
        question.wait_for()
        assert menu.input_value() == "on"
        assert "always drawn without asking, also after this tab is closed, until you take it back" in question.inner_text()
        assert question.locator("button:text-is('Cancel')").evaluate("(b) => b === document.activeElement"), "a key that is pressed on does not reach the menu"
    choose()
    if left == "Cancel":
        question.locator("button:text-is('Cancel')").click()
    else:
        page.keyboard.press("Escape")
        page.locator("#agents-panel").wait_for(state="hidden")
        _open_panel(page)
    question.wait_for(state="detached")
    assert menu.input_value() == held
    expect_stays(lambda: not mock.count("POST", "/scope"), "nothing is stored", page=page, seconds=1.0)
    choose()
    question.locator("button:text-is('Allow always')").click()
    page.locator(".agents-always, .agents-off", has_text="also after this tab is closed").first.wait_for()
    assert len(mock.count("POST", "/scope")) == 1


def test_what_holds_today_is_not_shown_under_the_open_question(panel):  # noqa: F811
    _mock, page = _off(panel)
    today = page.locator(".agents-glance")
    assert today.is_visible()
    page.click(".agents-level button[data-level='add']")
    page.locator(YES).wait_for()
    assert not today.is_visible()
    page.click(".agents-control button:text-is('Cancel')")
    assert today.is_visible()


def test_one_yes_lets_five_drawings_through_without_a_card_and_ends_with_the_tab(world):  # noqa: F811
    page = world.page()
    _set_level(world, page, "add")
    page.evaluate("""() => { window.__cards = 0; new MutationObserver(() => { if (document.querySelector("#agents-panel .agents-card[data-status='waiting_for_user']")) window.__cards += 1; })
        .observe(document.getElementById('agents-panel'), { childList: true, subtree: true }); }""")
    for size in range(4, 9):
        made = world.tool("render", dataset=world.a, set={"view": view_of({P1: plot(P1, pointSize=size, autoPointSize=False)})}, reason="to look")

        def drawn():
            page.wait_for_function("(since) => performance.now() - since > 1000", arg=page.evaluate("() => performance.now()"))       # an agent may ask 60 times a minute
            return world.tool("get_render", id=made["id"])["status"] == "done"
        _wait(page, drawn, "the page drew it", 60)
    assert page.evaluate("() => window.__cards") == 0
    page.close()
    _wait(world.contexts[-1].new_page(), lambda: world.grant()["level"] == "ask", "the goodbye of the page ends the level")
    assert _asks(world, world.a)


def test_three_changes_in_a_row_are_three_steps_back(world):  # noqa: F811
    page = world.page()
    _set_level(world, page, "change")
    for size in (9, 8, 7):
        proposed = world.propose(size)
        _size_is(page, size)
        assert world.unasked(proposed)
    for size in (8, 9, 3):
        page.click("#view-undo")
        _size_is(page, size)


def test_a_page_that_comes_back_whole_has_no_level_and_asks_again(world):  # noqa: F811
    """What a browser does with a page it keeps while the user is elsewhere: the level ended when it was left."""
    page = world.page()
    _set_level(world, page, "change")
    page.evaluate("() => window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }))")
    _wait(page, lambda: world.grant()["level"] == "ask", "leaving the page ends the level")
    page.evaluate("() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
    _open_panel(page)
    page.wait_for_selector(".agents-level[data-level='ask']")
    assert _asks(world, world.a)
    proposed = world.propose(9)
    expect_stays(lambda: _size(page) == 3, "a change waits for the user again", page=page, seconds=6.0)
    assert world.status(proposed)["status"] == "pending"
