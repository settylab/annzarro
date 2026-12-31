"""A press on what takes something from an agent counts once, also where the button was drawn anew between its beginning and its end
(static/js/agents/press-guard.js): an agent at work changes its own row. The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import _render, on_server  # noqa: F401
from annzarro.tests.browser.test_agents_proposals import CHANGED, _doc
from annzarro.tests.browser.test_agents_row_guard import PLACE, _open, _sent
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

SAID = "This was drawn anew under your press, so the press did not count. Press again."
TURNED = "This changed under your press, so the press did not count. Look at how it stands now."
ROW, CARD = "[data-focus-key='{}-g1']", "#agents-pane-you [data-focus-key='{}']"
#: the stop -> where it is, and what a press of it asks of the server (None: a question in the row)
STOPS = {
    "Pause": (ROW.format("pause"), "g1/pause"),
    "Revoke": (ROW.format("revoke"), None),
    "a tick taken away": ("[id='agents-view-g1']", "/scope"),
    "Decline": (CARD.format("decline-r1"), "r1/decline"),
    "Decline a proposal": (CARD.format(f"decline-p-{1:032x}"), f"{1:032x}/decline"),
    "Decline a guide": (CARD.format(f"decline-g-{2:032x}"), f"{2:032x}/decline"),
    "Deny": (CARD.format("deny-w-p9"), "p9/deny"),
    "Pause all": ("[data-focus-key='pause-all']", "pause-all"),
    "Revoke all": ("[data-focus-key='revoke-all']", None),
    "Cancel a drawing": (".agents-drawing [data-focus-key='cancel-d5']", "d5/cancel"),
}


def _stop(panel, name):  # noqa: F811
    mock, page = _open(panel, see_view=True)
    css, tail = STOPS[name]
    if name == "Cancel a drawing":
        mock.renders.append(_render("d5", status="drawing", dataset="a.zarr", current={"panel": "p2", "title": "Plot 0", "index": 2}))
        mock.bump()
    if css.startswith("#agents-pane-you"):
        if name == "Decline a proposal":
            mock.propose(_doc(CHANGED), dataset="a.zarr", mode="replace", pid=f"{1:032x}")
        elif name == "Decline a guide":
            mock.offer_guide(("open-dataset", "Press it."), dataset="a.zarr")["id"] = f"{2:032x}"
        else:
            mock.renders.append(_render("r1", dataset="a.zarr"))
        mock.grants.append(grant("p9", name="Stranger", status="pending", datasets=[], scopes={}))
        mock.bump()
        page.click("#agents-tab-you")
    page.locator(css).wait_for(timeout=20000)
    _drawn_anew(mock, page, page.locator(css), 9)      # an agent at work: its row says already from where it asks
    card_stood(page)
    return mock, page, page.locator(css), tail


def _drawn_anew(mock, page, found, n=1):
    """The agent asked for something: its row and its cards say when, or from where, and are drawn anew. The button is another one then, or was out of the page.
    "Pause all agents", in the panel's head, stays the same one whatever comes, and so does a drawing's Cancel while the words beside it change."""
    found.evaluate("(b) => { window.__old = b; window.__out = false; new MutationObserver((all) => { window.__out ||= all.some((c) => [...c.removedNodes].some((n) => n.contains(b))); })"
                   ".observe(document.getElementById('agents-panel'), { childList: true, subtree: true }); }")
    for row in mock.grants:
        row.update(last_used=f"2026-12-11T14:00:0{n}Z", last_address=f"10.0.0.{n}")
    for row in mock.renders:
        if row["status"] == "drawing":
            row["current"] = {**row["current"], "title": f"Plot {n}"}      # it goes on to its next plot
    if found.evaluate("(b) => b.dataset.focusKey.endsWith('-all')"):
        mock.grants.append(grant(f"q{n}", name="Another", status="pending", datasets=[], scopes={}))      # the foot is drawn anew by how many there are
    mock.bump()
    if found.evaluate("(b) => b.dataset.focusKey === 'pause-all'"):
        page.locator(f"[data-grant='q{n}']").first.wait_for(state="attached", timeout=20000)      # the news is drawn
        assert found.evaluate("(b) => b === window.__old && !window.__out"), "the same button, never out of the page"
        return
    if found.evaluate("(b) => b.dataset.focusKey.startsWith('cancel-')"):
        page.locator(".agents-drawing", has_text=f"Plot {n}").wait_for(timeout=20000)      # its next plot is told
        assert found.evaluate("(b) => b === window.__old && !window.__out"), "the same button, never out of the page"
        return
    page.wait_for_function("() => window.__out", timeout=20000)
    found.wait_for(timeout=20000)


def _middle(found):
    found.scroll_into_view_if_needed()
    box = found.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _finger(page, kind, *at):
    """Chromium's own finger: the touch the page hears, and the browser's click after it."""
    if kind == "touchStart":
        if page.context.browser.browser_type.name != "chromium":
            pytest.skip("this finger is Chromium's own tool")
        page.finger = page.context.new_cdp_session(page)
    page.finger.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": at[0], "y": at[1]}] if at else []})


def _down(page, found, press):
    if press == "finger":
        _finger(page, "touchStart", *_middle(found))
    elif press == "mouse":
        page.mouse.move(*_middle(found))
        page.mouse.down()
    else:
        found.focus()
        page.keyboard.down("Space")


def _up(page, press):
    if press == "finger":
        _finger(page, "touchEnd")
    else:
        page.mouse.up() if press == "mouse" else page.keyboard.up("Space")


def _asks(page):
    return page.locator("#agents-panel .session-card-ask")


def _once(mock, page, tail):
    if tail is None:
        _asks(page).wait_for(timeout=5000)
        expect_stays(lambda: _asks(page).count() == 1, "the question stands", page=page)
        return
    _sent(page, mock, tail)
    expect_stays(lambda: len(mock.count("POST", tail)) == 1, "one press and no more", page=page)


@pytest.mark.parametrize("press", ["mouse", "Space", "finger"])
@pytest.mark.parametrize("name", STOPS)
def test_a_stop_counts_once_where_its_button_was_drawn_anew_under_the_press(panel, name, press):  # noqa: F811
    mock, page, found, tail = _stop(panel, name)
    _down(page, found, press)
    _drawn_anew(mock, page, found)
    _up(page, press)
    _once(mock, page, tail)
    assert page.locator(".agents-too-soon").inner_text() == ""


@pytest.mark.parametrize("press", ["mouse", "Space", "finger"])
@pytest.mark.parametrize("name", STOPS)
def test_a_stop_whose_button_stands_counts_once(panel, name, press):  # noqa: F811
    mock, page, found, tail = _stop(panel, name)
    _down(page, found, press)
    _up(page, press)
    _once(mock, page, tail)


def test_a_stop_held_long_over_several_drawings_counts_once(panel):  # noqa: F811
    mock, page, found, tail = _stop(panel, "Pause")
    _down(page, found, "mouse")
    for n in range(1, 4):
        _drawn_anew(mock, page, found, n)
        card_stood(page)
    _up(page, "mouse")
    _once(mock, page, tail)


def _under(page, x, y):
    """What the control under the pointer is called."""
    return page.evaluate("([x, y]) => { const el = document.elementFromPoint(x, y).closest('button, input'); return el && (el.dataset.focusKey || el.id); }", [x, y])


def _slid(mock, page, found, by, n=1):
    """A line comes above the row, and the row is drawn anew: the button stands `by` px lower."""
    was = found.bounding_box()["y"]
    found.evaluate("""(b, by) => { const line = document.createElement('div'), y = () => b.getBoundingClientRect().y, was = y();
        document.querySelector('.agents-row').parentElement.before(line);
        line.style.height = `${by}px`;
        line.style.height = `${2 * by - (y() - was)}px`; }""", by)      # the list's own gap comes with it
    _drawn_anew(mock, page, found, n)
    assert abs(found.bounding_box()["y"] - was - by) < 4, "it slid"


@pytest.mark.parametrize("press", ["mouse", "a hand that trembles", "finger", "Space"])
@pytest.mark.parametrize("name", ["Pause", "Revoke", "a tick taken away"])
def test_a_stop_that_slid_from_under_a_press_that_stayed_counts_once(panel, name, press):  # noqa: F811
    mock, page, found, tail = _stop(panel, name)
    x, y = _middle(found)
    _down(page, found, press if press in ("finger", "Space") else "mouse")
    _slid(mock, page, found, 60)
    if press == "a hand that trembles":
        page.mouse.move(x + 6, y)
    assert _under(page, x, y) != found.evaluate("(b) => b.dataset.focusKey || b.id"), "it is not under the pointer any more"
    _up(page, "mouse" if press == "a hand that trembles" else press)
    _once(mock, page, tail)


@pytest.mark.parametrize("press", ["mouse", "finger"])
def test_another_agents_stop_that_slid_under_the_press_is_not_pressed(panel, press):  # noqa: F811
    mock, page, second, _tail = _stop(panel, "Pause")
    first, second = second, page.locator("[data-focus-key='pause-g2']")
    page.set_viewport_size({"width": page.viewport_size["width"], "height": 2000})      # both in sight: in a list that is scrolled Firefox keeps its place, and nothing slides
    card_stood(page)
    x, y = _middle(second)
    assert page.evaluate("() => document.getElementById('agents-panel').scrollTop") == 0, "the case: nothing is scrolled"
    by = y - _middle(first)[1]
    _down(page, second, press)
    _slid(mock, page, first, by)
    assert _under(page, x, y) == "pause-g1", "the first agent's stands there now"
    _up(page, press)
    _sent(page, mock, "g2/pause")
    expect_stays(lambda: len(mock.count("POST", "g2/pause")) == 1 and mock.count("POST", "g1/pause") == [], "the one the press began on, once", page=page)


def test_a_press_that_slid_off_and_came_back_counts_once_and_one_that_stayed_off_does_not(panel):  # noqa: F811
    mock, page, found, tail = _stop(panel, "Pause")
    x, y = _middle(found)
    _down(page, found, "mouse")
    _slid(mock, page, found, 60)
    page.mouse.move(x - 300, y)
    _up(page, "mouse")
    expect_stays(lambda: mock.count("POST", tail) == [], "who slid off means no", page=page)
    card_stood(page)
    x, y = _middle(found)
    _down(page, found, "mouse")
    page.mouse.move(x - 300, y)
    _slid(mock, page, found, 60, 2)
    page.mouse.move(x, y)
    _up(page, "mouse")
    _once(mock, page, tail)


def test_an_agent_whose_row_is_gone_under_the_press_leaves_no_other_stopped(panel):  # noqa: F811
    mock, page, found, _tail = _stop(panel, "Pause")
    _down(page, found, "mouse")
    del mock.grants[0]
    mock.bump()
    found.wait_for(state="detached", timeout=20000)
    card_stood(page)
    _up(page, "mouse")
    expect_stays(lambda: mock.count("POST", "/pause") == [], "nobody is paused", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == TURNED


def test_who_slides_off_a_stop_that_was_drawn_anew_stops_nothing_and_is_told(panel):  # noqa: F811
    mock, page, found, tail = _stop(panel, "Pause")
    _down(page, found, "mouse")
    _drawn_anew(mock, page, found)
    page.mouse.move(*_middle(page.locator("[data-focus-key='pause-g2']")))      # another agent's Pause
    _up(page, "mouse")
    expect_stays(lambda: mock.count("POST", "/pause") == [], "nobody is paused", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == SAID


def test_what_is_said_of_a_stop_that_did_not_count_moves_no_other_stop(panel):  # noqa: F811
    """Its button stands at the panel's lower end, with no room below it for the sentence."""
    mock, page, first, _tail = _stop(panel, "Pause")
    page.set_viewport_size({"width": 1500, "height": 900})
    found = page.locator("[data-focus-key='pause-g2']")
    found.evaluate("(b) => { const p = document.getElementById('agents-panel'); p.scrollTop += b.getBoundingClientRect().bottom + 4 - p.getBoundingClientRect().bottom; }")
    card_stood(page)
    _down(page, found, "mouse")
    _drawn_anew(mock, page, found)
    before = page.evaluate(PLACE, "[data-focus-key='pause-g1']")
    assert before[1], "the case: another agent's Pause is wholly in sight"
    page.mouse.move(*_middle(first))
    assert page.evaluate(PLACE, "[data-focus-key='pause-g1']") == before
    _up(page, "mouse")
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == SAID
    assert page.evaluate(PLACE, "[data-focus-key='pause-g1']") == before, "by what the page says"
    expect_stays(lambda: mock.count("POST", "/pause") == [], "nobody is paused", page=page)


def test_what_is_said_of_a_stop_that_did_not_count_has_its_full_time_where_another_sentence_stood(panel):  # noqa: F811
    """In a very low window it lies where that lay, on the stop itself. The test makes it as high as the window."""
    mock, page, first, _tail = _stop(panel, "Pause")
    page.add_style_tag(content=".agents-too-soon:not(:empty) { height: calc(100vh - 8px); max-width: none; width: calc(100vw - 8px); }")
    found = page.locator("[data-focus-key='pause-g2']")
    _down(page, found, "mouse")
    _drawn_anew(mock, page, found)
    page.mouse.move(*_middle(first))
    page.evaluate("() => { document.querySelector(\"[data-focus-key='level-add-g2']\").click(); }")
    page.evaluate("() => { document.querySelector('.session-card-ask .btn-primary').click(); window.__told = performance.now(); }")      # too soon
    found.evaluate("(b) => b.scrollIntoView({ block: 'center' })")      # its row is a long one, with a question open in it
    said = page.locator(".agents-too-soon[role=status]")
    page.wait_for_function("() => performance.now() - window.__told > 1700", polling="raf")
    assert said.inner_text() == "This has just changed. Look at it, then press again.", "the case: another sentence stands"
    assert found.evaluate("(b) => { const { top, bottom } = b.getBoundingClientRect(); return top > 4 && bottom < innerHeight - 8; }"), "the case: over that stop"
    _up(page, "mouse")
    assert said.inner_text(timeout=3000) == SAID
    page.wait_for_function("() => performance.now() - window.__told > 3200", polling="raf")
    assert said.inner_text() == SAID, "when the other's time is over"


@pytest.mark.parametrize("in_place", [False, True], ids=["another button there", "Resume there"])
@pytest.mark.parametrize("press", ["mouse", "finger"])
def test_a_pause_that_has_become_resume_under_the_press_resumes_nothing(panel, press, in_place):  # noqa: F811
    mock, page, found, _tail = _stop(panel, "Pause")
    x, y = _middle(found)
    _down(page, found, press)
    mock.grants[0]["paused"] = True            # paused in another page
    _drawn_anew(mock, page, found)
    page.locator("[data-focus-key='pause-g1']", has_text="Resume").wait_for(timeout=20000)
    # the row's buttons keep their place by themselves: another one there is put there by the test
    there = found if in_place else page.locator("[data-focus-key='revoke-g1']")
    if in_place or _under(page, x, y) == "pause-g1":
        there.evaluate("(b, [x, y]) => { const { left, top, width, height } = b.getBoundingClientRect(); b.style.cssText += `position: relative; z-index: 9; left: ${x - left - width / 2}px; top: ${y - top - height / 2}px`; }", [x, y])
    card_stood(page)
    assert _under(page, x, y) == ("pause-g1" if in_place else "revoke-g1"), "what lies under the pointer now"
    _up(page, press)
    expect_stays(lambda: all(mock.count("POST", tail) == [] for tail in ("/resume", "/pause", "/revoke")), "nothing is asked", page=page)
    assert _asks(page).count() == 0, "nor is the question before Revoke open"
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == TURNED, "who presses again would resume the agent"


@pytest.mark.parametrize("press", ["mouse", "Space", "finger"])
def test_a_pause_of_all_that_has_become_resume_under_the_press_resumes_nobody(panel, press):  # noqa: F811
    mock, page, found, _tail = _stop(panel, "Pause all")
    _down(page, found, press)
    mock.paused = True            # paused in another page
    mock.bump()
    page.locator("[data-focus-key='pause-all']", has_text="Resume").wait_for(timeout=20000)
    card_stood(page)
    _up(page, press)
    expect_stays(lambda: all(mock.count("POST", tail) == [] for tail in ("/resume", "pause-all")) and mock.paused, "nobody is resumed", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == TURNED, "who presses again would resume them"


@pytest.mark.parametrize("press", ["mouse", "finger"])
def test_a_tick_that_was_taken_away_under_the_press_is_not_set_and_nobody_is_told_to_press_again(panel, press):  # noqa: F811
    mock, page, found, tail = _stop(panel, "a tick taken away")
    _down(page, found, press)
    mock.grants[0]["see_view"] = False         # taken away in another page
    _drawn_anew(mock, page, found)
    card_stood(page)
    _up(page, press)
    expect_stays(lambda: mock.count("POST", tail) == [], "nothing is given", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == TURNED
    assert not found.is_checked()


def test_a_question_that_gives_says_when_it_goes_that_nothing_more_was_allowed(panel):  # noqa: F811
    mock, page = _open(panel)
    page.evaluate("""async () => { const { askInCard } = await import('/static/js/ui/card-dialog.js');
        askInCard(document.querySelector('.agents-row[data-grant=g1]'), 'Allow it?', 'Allow'); }""")
    _asks(page).wait_for(timeout=5000)
    mock.grants[0]["see_view"] = True
    mock.bump()
    _asks(page).wait_for(state="detached", timeout=20000)
    assert "so nothing more was allowed." in page.locator(".agents-aside .dialog-note").inner_text()


def test_a_control_that_gives_is_not_pressed_where_it_was_drawn_anew_under_the_press(panel):  # noqa: F811
    mock, page = _open(panel)
    tick = page.locator("[id='agents-view-g1']")
    card_stood(page)
    _down(page, tick, "mouse")
    _drawn_anew(mock, page, tick)
    card_stood(page)
    _up(page, "mouse")
    expect_stays(lambda: mock.count("POST", "/scope") == [], "nothing is given", page=page)
    assert not tick.is_checked()


def _heard(mock, page):
    """The page has asked for the state again and was told what the test changed."""
    n = len(mock.count("GET", "state"))
    mock.bump()
    for _ in range(400):
        if len(mock.count("GET", "state")) >= n + 2:
            return
        page.evaluate("() => new Promise((done) => setTimeout(done, 25))")
    raise AssertionError("the page asked for the state")


def _question(panel):  # noqa: F811
    told = {"what": "connected", "at": "2026-12-11T14:00:00Z", "address": "10.0.0.1"}
    mock, page = _open(panel, last_address="10.0.0.1", connected=told)
    page.click(STOPS["Revoke"][0])
    _asks(page).wait_for(timeout=5000)
    return mock, page, told


def test_the_question_of_a_revoke_stays_where_its_agent_asks_from_another_address(panel):  # noqa: F811
    mock, page, told = _question(panel)
    mock.grants[0].update(last_address="10.0.0.2", connected={**told, "address": "10.0.0.2"})
    _heard(mock, page)
    assert _asks(page).count() == 1, "the question stands"
    _asks(page).locator("button", has_text="Revoke").click()
    _sent(page, mock, "g1/revoke")


def test_a_question_that_goes_before_its_yes_says_that_nothing_was_taken_away(panel):  # noqa: F811
    mock, page, _told = _question(panel)
    mock.grants[0]["see_view"] = True
    mock.bump()
    _asks(page).wait_for(state="detached", timeout=20000)
    note = page.locator(".agents-aside .dialog-note")
    assert "Claude Code" in note.inner_text().split(": ", 1)[0] and note.inner_text().startswith("The agent ") and note.inner_text().split(": ", 1)[1] == "Something changed while the question was open, so nothing was taken away yet. Choose again if you still want it."
    assert mock.count("POST", "g1/revoke") == []


def test_the_question_of_revoke_all_stays_or_the_page_says_that_nothing_was_taken_away(panel):  # noqa: F811
    mock, page = _open(panel)
    page.click(STOPS["Revoke all"][0])
    _asks(page).wait_for(timeout=5000)
    mock.grants.append(grant("q1", name="Another", status="pending", datasets=[], scopes={}))
    mock.bump()
    page.locator(".agents-count, #agents-tab-you", has_text="(1)").first.wait_for(timeout=20000)
    said = "Something changed while the question was open, so nothing was taken away yet. Choose again if you still want it."
    assert _asks(page).count() == 1 or page.locator("#agents-panel .dialog-note", has_text=said).is_visible()
    assert mock.count("POST", "revoke-all") == []


def test_after_a_stop_that_was_drawn_anew_the_next_press_anywhere_counts(panel):  # noqa: F811
    mock, page, found, tail = _stop(panel, "Pause")
    _down(page, found, "mouse")
    _drawn_anew(mock, page, found)
    _up(page, "mouse")
    _sent(page, mock, tail)
    page.mouse.click(*_middle(page.locator("#btn-agents")))      # outside the panel: it closes it
    page.locator("#agents-panel").wait_for(state="hidden", timeout=5000)


def test_a_card_that_went_under_the_press_stops_nothing_and_presses_no_other(panel):  # noqa: F811
    mock, page, found, _tail = _stop(panel, "Decline")
    _down(page, found, "mouse")
    mock.renders[:] = [_render("r2", dataset="a.zarr")]        # taken back, and another asks
    mock.bump()
    page.locator(CARD.format("decline-r2")).wait_for(timeout=20000)
    card_stood(page)
    _up(page, "mouse")
    expect_stays(lambda: [r for r in mock.requests if r["method"] == "POST" and "renders/" in r["path"]] == [], "nothing is asked", page=page)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == TURNED
