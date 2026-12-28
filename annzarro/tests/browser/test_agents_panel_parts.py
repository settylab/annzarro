"""The three parts of the Agents panel: what waits is counted wherever the user is, the part changes only by a press, the view makes room for
the panel in a wide window, and the button in the header opens and closes the panel and keeps the count."""
import time

import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.agents_parts import show_part, shown_part
from annzarro.tests.browser.test_agents_page import _panel, _ready, browser, on_server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import CHANGED, _doc, _mock, _open as _open_view, server  # noqa: F401  (fixture)
from annzarro.tests.browser.test_agents_ux import view  # noqa: F401  (fixture)
from annzarro.tests.browser.waits import expect_stays

expect = pytest.importorskip("playwright.sync_api").expect

FOR_YOU, LINE = "#agents-tab-you", ".agents-waits"


def _pending(gid):
    return grant(gid, name=f"Agent {gid}", status="pending", datasets=[], scopes={})


def _render(rid, gid="g1", status="waiting_for_user"):
    return {"id": rid, "grant": gid, "agent": "Claude Code", "status": status, "total": 1, "dataset": "fixture_small.zarr", "panels": [], "current": None}


def _focus_key(page):
    return page.evaluate("() => document.activeElement.dataset.focusKey || document.activeElement.id")


def _edges(page):
    """Right end of the view and of its tiles, left end of what stands beside it."""
    return page.evaluate("""() => { const side = document.querySelector('#agents-panel:not([hidden])');
        const view = document.getElementById('tile-container'), tiles = [...view.children].filter((el) => el.offsetParent).map((el) => el.getBoundingClientRect().right);
        return { view: view.getBoundingClientRect().right, tiles: Math.max(...tiles), side: side ? side.getBoundingClientRect().left : innerWidth, over: document.documentElement.scrollWidth - innerWidth }; }""")


def test_it_opens_where_the_user_is_needed_else_where_they_were(view):  # noqa: F811
    mock = AgentMock()
    page = view(mock)
    _panel(page)
    assert shown_part(page) == "Agents" and page.is_visible(".agents-give"), "no agent is connected: how to connect one"
    page.keyboard.press("Escape")
    mock.grants = [grant("g1")]
    mock.bump()
    page.wait_for_function("() => document.querySelector('#btn-agents').title.includes('1 allowed')", timeout=30000)
    _panel(page)
    show_part(page, "Activity")
    page.keyboard.press("Escape")
    _panel(page)
    assert shown_part(page) == "Activity", "where the user was"
    page.keyboard.press("Escape")
    mock.grants = [grant("g1"), _pending("g2")]
    mock.bump()
    page.wait_for_function("() => document.querySelector('#btn-agents').title.includes('1 request')", timeout=30000)
    _panel(page)
    assert shown_part(page) == "For you" and page.is_visible(".agents-card[data-grant=g2]")


def _asks_unseen(page, mock):
    """An agent asks, and the page has not heard of it yet: the state it asks for waits until the test lets it through."""
    held, holding = [], [True]
    page.route("**/api/v1/agent/state*", lambda route: held.append(route) if holding else route.fallback())
    mock.grants = [grant("g1"), _pending("g2")]
    mock.bump()
    with page.expect_request("**/api/v1/agent/state*"):
        page.click("#btn-agents")
    page.wait_for_selector("#agents-panel:not([hidden])")

    def answer():
        holding.clear()
        for route in held:
            mock.handle(route)
        expect(page.locator(FOR_YOU)).to_have_text("For you (1)", timeout=30000)
    return answer


@pytest.mark.parametrize("pressed", [None, "with focus", "without focus"], ids=["nothing pressed", "a part pressed", "a part pressed that takes no focus"])
def test_an_agent_that_asked_just_before_the_opening_counts_unless_the_user_went_on(view, pressed):  # noqa: F811
    mock = AgentMock()
    mock.grants = [grant("g1")]
    page = view(mock)
    _panel(page)
    show_part(page, "Agents")
    page.keyboard.press("Escape")
    answer = _asks_unseen(page, mock)
    assert shown_part(page) == "Agents"
    if pressed == "with focus":
        page.click("#agents-tab-activity")
    elif pressed:
        show_part(page, "Activity")         # a press in Safari gives a button no focus
    answer()
    assert shown_part(page) == ("Activity" if pressed else "For you")


def test_show_keeps_the_proposal_it_was_pressed_for_in_sight_when_the_answer_comes(server, browser):  # noqa: F811
    """Several wait and the window is low: the first answer after the opening must not scroll to another card."""
    mock = _mock(server[1])
    ctx, page = _open_view(browser, server, mock)
    page.set_viewport_size({"width": 1100, "height": 450})
    now = time.time()                       # made in one moment: the last is the newest all the same
    for n in (1, 2, 3):
        last = mock.propose(_doc(CHANGED), dataset=server[1], description=f"Proposal {n}.", now=now)
    notice = page.locator("#agents-notices .notification", has_text="Also waiting: 2 proposals.").locator("button:text-is('Show')")
    notice.wait_for(state="attached", timeout=45000)
    held, holding = [], [True]
    page.route("**/api/v1/agent/state*", lambda route: held.append(route) if holding else route.fallback())
    with page.expect_request("**/api/v1/agent/state*"):
        notice.evaluate("(b) => b.click()")
    card = page.locator(f".agents-proposal[data-proposal='{last['id']}']")
    expect(card).to_be_in_viewport()
    first = "() => document.querySelector('#agents-pane-you .agents-card').getBoundingClientRect().bottom < 0 || document.querySelector('#agents-pane-you .agents-card').getBoundingClientRect().top < 0"
    assert page.evaluate(first), "the cards do not all fit, else this shows nothing"
    holding.clear()
    with page.expect_response("**/api/v1/agent/state*"):
        for route in held:
            mock.handle(route)
    in_sight = f"""() => {{ const card = document.querySelector(".agents-proposal[data-proposal='{last['id']}']").getBoundingClientRect(); return card.top < innerHeight && card.bottom > 0; }}"""
    expect_stays(lambda: page.evaluate(in_sight), "the card the user asked for stays", page=page, seconds=1.5)
    ctx.close()


def test_what_waits_is_counted_in_every_part_and_changes_neither_the_part_nor_the_focus(view):  # noqa: F811
    mock = AgentMock()
    mock.grants = [grant("g1")]
    page = view(mock)
    _panel(page)
    show_part(page, "Agents")
    assert page.inner_text(FOR_YOU) == "For you" and page.is_hidden(LINE)
    page.focus("[data-focus-key=pause-g1]")
    mock.grants, mock.renders = [grant("g1"), _pending("g2")], [_render("r1")]
    mock.bump()
    expect(page.locator(FOR_YOU)).to_have_text("For you (2)", timeout=30000)
    assert shown_part(page) == "Agents" and _focus_key(page) == "pause-g1"
    for part in ("Agents", "Activity"):
        show_part(page, part)
        assert page.is_visible(LINE) and "2 requests are waiting for you." in page.inner_text(LINE)
    mock.paused = True
    mock.bump()
    expect(page.locator("button:text-is('Resume all agents')")).to_be_visible(timeout=30000)
    assert "2 requests are waiting for you." in page.inner_text(LINE) and page.inner_text(".agents-badge") == "2", "also while all are paused"
    page.click(f"{LINE} button:text-is('Show')")
    assert shown_part(page) == "For you" and page.is_hidden(LINE)
    assert page.is_visible(".agents-card[data-grant=g2]") and page.is_visible(".agents-card[data-render=r1]")
    assert page.evaluate("() => document.activeElement.textContent") == "Waiting for you"
    mock.grants, mock.renders = [grant("g1"), _pending("g2")], []
    mock.bump()
    expect(page.locator(FOR_YOU)).to_have_text("For you (1)", timeout=30000)
    show_part(page, "Activity")
    assert "1 request is waiting for you." in page.inner_text(LINE)


@pytest.mark.parametrize("waits, words", [(("render",), "1 request is waiting"), (("proposal",), "1 proposal is waiting"), (("proposal", "proposal"), "2 proposals are waiting"),
                                          (("proposal", "render"), "2 requests are waiting")], ids=lambda v: v if isinstance(v, str) else "")
def test_the_button_and_the_line_say_what_waits_in_the_same_words(view, waits, words):  # noqa: F811
    mock = AgentMock()
    mock.grants, mock.renders = [grant("g1")], [_render(f"r{n}") for n, what in enumerate(waits) if what == "render"]
    for what in waits:
        if what == "proposal":
            mock.propose(_doc(CHANGED))
    page = view(mock)
    _panel(page)
    show_part(page, "Activity")
    expect(page.locator(".agents-waits span")).to_have_text(f"{words} for you.", timeout=30000)
    assert page.get_attribute("#btn-agents", "aria-label") == f"Agents: {words}"


def test_a_drawing_that_a_pause_ended_is_told_in_for_you_until_the_user_dismisses_it(view):  # noqa: F811
    mock = AgentMock()
    mock.grants, mock.renders = [grant("g1")], [_render("r1")]
    page = view(mock)
    _panel(page)
    page.wait_for_selector(".agents-card[data-render=r1] button:text-is('Draw')")
    mock.renders = [{**_render("r1", status="declined"), "status_why": "The user paused all agents."}]      # what the server makes of it at the press
    page.click("button:text-is('Pause all agents')")
    line = page.locator("#agents-pane-you .agents-ended")
    expect(line).to_contain_text("’s drawing ended before you answered, because you paused all agents.", timeout=30000)
    assert "Claude Code" in line.locator(".agents-frame-text").inner_text(), "the name stands in the agent's frame"
    on_the_box = "() => document.activeElement === document.querySelector('#agents-panel .agents-foot') && document.activeElement.getAttribute('aria-label')"
    assert page.evaluate(on_the_box) == "All agents, paused", "beside Resume, not on it"
    assert page.inner_text(FOR_YOU) == "For you" and page.locator(".agents-badge:visible").count() == 0
    assert "Nothing is waiting." in page.inner_text("#agents-pane-you")
    mock.renders = []
    mock.bump()
    expect_stays(lambda: line.count() == 1, "no later answer takes the line away", page=page, seconds=3)
    assert page.evaluate(on_the_box) == "All agents, paused", "nor the focus"
    line.locator("button:text-is('Dismiss')").click()
    expect(line).to_have_count(0)
    assert page.evaluate("() => document.activeElement.textContent") == "Waiting for you", "the focus stays in the part"


def test_a_running_drawing_and_the_stops_for_all_stand_above_every_part(view):  # noqa: F811
    mock = AgentMock()
    mock.grants, mock.renders = [grant("g1")], [_render("r1", status="waiting_idle")]
    page = view(mock)
    _panel(page)
    for part in ("For you", "Agents", "Activity"):
        show_part(page, part)
        for control in (".agents-drawing button:text-is('Cancel')", "button:text-is('Pause all agents')", "button:text-is('Revoke all')"):
            assert page.is_visible(f"#agents-panel {control}"), (part, control)


def test_the_arrow_keys_change_the_part(view):  # noqa: F811
    mock = AgentMock()
    mock.grants = [grant("g1")]
    page = view(mock)
    _panel(page)
    show_part(page, "For you")
    page.focus(FOR_YOU)
    for key, part, focused in (("ArrowRight", "Agents", "agents-tab-agents"), ("ArrowRight", "Activity", "agents-tab-activity"), ("ArrowLeft", "Agents", "agents-tab-agents"),
                               ("ArrowLeft", "For you", "agents-tab-you")):
        page.keyboard.press(key)
        assert (shown_part(page), _focus_key(page)) == (part, focused), key
    assert page.eval_on_selector_all("#agents-panel [role=tab]", "t => t.map(x => x.getAttribute('aria-selected') + x.tabIndex)") == ["true0", "false-1", "false-1"]


@pytest.mark.parametrize("width", [1440, 1024])
def test_in_a_wide_window_the_view_makes_room(view, width):  # noqa: F811
    page = view(AgentMock(), width=width, dataset=True)
    _ready(page)
    before = _edges(page)
    assert before["view"] == width
    _panel(page)
    now = _edges(page)
    assert now["view"] <= now["side"] and now["tiles"] <= now["side"] and now["over"] <= 0, now
    top = page.evaluate("() => ['agents-panel', 'tile-container'].map((id) => document.getElementById(id).getBoundingClientRect().top)")
    assert abs(top[0] - top[1]) < 1, "it starts where the view starts"
    page.set_viewport_size({"width": 800, "height": 900})
    page.wait_for_function("() => document.getElementById('tile-container').getBoundingClientRect().right === innerWidth")
    page.set_viewport_size({"width": width, "height": 900})
    page.keyboard.press("Escape")
    assert _edges(page) == before


def test_the_room_for_the_panel_is_no_step_of_the_view(server, browser):  # noqa: F811
    """Undo would else take back the opening of the panel instead of the user's last change."""
    ctx, page = _open_view(browser, server, AgentMock())
    width = "() => { const g = document.querySelector('.js-plotly-plot'); return (g && g._fullLayout && g._fullLayout.width) || 0; }"
    page.wait_for_function(width, timeout=60000)
    steps = "() => [history.length, history.state && history.state.azIdx, document.getElementById('view-undo').getAttribute('aria-disabled')]"
    wide, was = page.evaluate(width), page.evaluate(steps)
    for press, narrower in (("#btn-agents", True), ("#btn-agents", False), ("#btn-agents", True), ("#agents-panel .btn-close", False)):
        page.click(press)
        page.wait_for_function(f"([wide, narrower]) => (({width})() < wide) === narrower", arg=[wide, narrower], timeout=20000)
        expect_stays(lambda: page.evaluate(steps) == was, "the plot has its new size and no step was added", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_the_button_in_the_header_closes_and_opens_the_panel_and_keeps_the_count(view, width):  # noqa: F811
    mock = AgentMock()
    mock.grants = [grant("g1")]
    page = view(mock, width=width, dataset=True)
    _panel(page)
    show_part(page, "Activity")
    assert page.locator("#agents-panel button:text-is('Fold')").count() == 0
    page.click("#btn-agents")
    assert page.is_hidden("#agents-panel") and _focus_key(page) == "btn-agents"
    assert page.get_attribute("#btn-agents", "aria-expanded") == "false"
    now = _edges(page)
    assert now["view"] == width and now["tiles"] <= width, "the view has all its room again"
    mock.grants = [grant("g1"), _pending("g2")]
    mock.bump()
    expect(page.locator(".agents-badge")).to_have_text("1", timeout=30000)
    assert page.get_attribute("#btn-agents", "aria-label") == "Agents: 1 request is waiting"
    page.click("#btn-agents")
    assert shown_part(page) == "For you" and page.is_visible(".agents-card[data-grant=g2]") and page.is_visible("button:text-is('Pause all agents')")


def test_a_decision_that_fails_is_said_also_after_the_user_went_to_another_part(view):  # noqa: F811
    mock = AgentMock()
    mock.grants = [grant("g1")]
    page = view(mock)
    _panel(page)
    show_part(page, "Agents")
    held = []
    page.route("**/grants/g1/pause*", lambda route: held.append(route))
    with page.expect_request("**/grants/g1/pause*"):
        page.click("[data-focus-key=pause-g1]")
    show_part(page, "Activity")
    held[0].fulfill(status=500, json={"error": "x"})
    expect(page.locator(".agents-foot .dialog-note")).to_be_visible(timeout=15000)
    assert shown_part(page) == "Activity"


@pytest.mark.parametrize("width,height", [(390, 844), (720, 450)], ids=["phone", "1440 at 200 %"])
def test_the_card_of_who_connected_is_in_sight(view, width, height):  # noqa: F811
    mock = AgentMock()
    mock.grants = [grant("g1", page="here", way="encrypted", connected={"what": "connected", "at": "2026-12-11T14:00:00Z", "address": "127.0.0.1"})]
    page = view(mock, width=width)
    page.set_viewport_size({"width": width, "height": height})
    _panel(page)
    assert page.inner_text(FOR_YOU) == "For you (1)"
    box = page.locator(".agents-card[data-grant=g1]").bounding_box()
    assert box["y"] + 40 <= height, box
    yes = page.locator(".agents-card[data-grant=g1] button:text-is('Yes')").bounding_box()
    assert yes["y"] + yes["height"] <= height, ("its answer too", yes)
    assert box["y"] >= page.locator(FOR_YOU).bounding_box()["y"], "and not under the parts' names"
    show_part(page, "Agents")
    page.evaluate("() => { const p = document.getElementById('agents-panel'); p.scrollTop = p.scrollHeight; }")
    tab = page.locator(FOR_YOU)
    assert page.evaluate("""(b) => document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2).id""", tab.bounding_box()) == "agents-tab-you", "the count stays in sight"
