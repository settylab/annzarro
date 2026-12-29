"""What the page says of a press that did not count stands at what was pressed, and moves nothing: a second press at the same place is for the same thing
(static/js/agents/press-guard.js). The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_drawing_of_several_plots import PLOTS, TITLES, drawing  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_agents_lost_stop import SAID as DRAWN_ANEW, _down, _drawn_anew, _stop, _up  # noqa: E402
from annzarro.tests.browser.test_agents_page import browser, on_server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_agents_row_guard import _sent  # noqa: E402
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.waits import card_stood, expect_stays  # noqa: E402

SAID = "This card has just changed. Read it, then press again."
BOX = "(el) => { const { left, top, right, bottom } = el.getBoundingClientRect(); return [left, top, right, bottom]; }"
#: how far the end of this button's card is above the lower end of the list, less 4 px
ROOM = """(b) => Math.min(innerHeight, document.querySelector('#agents-panel .agents-below').getBoundingClientRect().top) - 4
    - b.closest('.agents-card').getBoundingClientRect().bottom"""
#: the stops the line lies on, the one that was pressed too
STOPS_UNDER_IT = """() => { const line = document.querySelector('.agents-too-soon').getBoundingClientRect();
    return [...document.querySelectorAll('#agents-panel [data-stops]')].filter((b) => { const box = b.getBoundingClientRect();
        return box.width && box.left < line.right && box.right > line.left && box.top < line.bottom && box.bottom > line.top; }).map((b) => b.textContent); }"""
#: the buttons the line lies on, beside the one that was pressed; not the link to what an agent may do, which gives nothing and stands in the card's text
UNDER_IT = """(pressed) => { const a = document.querySelector('.agents-too-soon').getBoundingClientRect();
    return [...document.querySelectorAll('#agents-panel button')].filter((b) => b.textContent !== 'Choose what it may do').filter((b) => { const r = b.getBoundingClientRect(); return b !== pressed && r.width && a.left < r.right && a.right > r.left && a.top < r.bottom && a.bottom > r.top; })
        .map((b) => b.textContent); }"""


@pytest.mark.parametrize("size", [(1500, 1000), (1280, 720), (390, 844), (1280, 420)], ids=lambda size: "x".join(map(str, size)))
@pytest.mark.parametrize("nth", [1, 3, PLOTS])
def test_add_to_view_pressed_too_soon_is_answered_at_that_plot_and_pressed_again_there_it_opens(drawing, size, nth):  # noqa: F811
    page = drawing
    page.set_viewport_size({"width": size[0], "height": size[1]})
    found = page.locator(".agents-drawn-plot").nth(nth - 1).get_by_text("Add to view", exact=True)
    found.evaluate("(b) => b.scrollIntoView({ block: 'nearest' })")      # it has just come into sight
    before = found.evaluate(BOX)
    at = ((before[0] + before[2]) / 2, (before[1] + before[3]) / 2)
    page.mouse.click(*at)
    line = page.locator(".agents-too-soon[role=status]")
    assert line.inner_text(timeout=3000), "the page says why"
    assert found.evaluate(BOX) == before, "it stands on its pixel"
    said = line.evaluate(BOX)
    assert max(said[1] - before[3], before[1] - said[3]) < 40 and said[0] < before[2] and said[2] > before[0], f"beside the button: {said}, {before}"
    assert said[0] >= 0 and said[1] >= 0 and said[2] <= size[0] and said[3] <= size[1], f"in sight: {said}"
    assert found.evaluate(UNDER_IT) == [], "over no other button"
    expect_stays(lambda: page.evaluate(TITLES) and len(page.evaluate(TITLES)) == 1, "the refused press opens nothing later", page=page, seconds=3)
    page.mouse.click(*at)
    page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2", timeout=30000)
    assert page.evaluate(TITLES)[-1] == f"Drawn {nth}"


def _pressed_as_it_was_drawn_anew(mock, page, found):
    """A stop whose card ends at the list's lower end, with no room below it for the sentence: pressed as it was drawn anew. Where it stands: (box, middle)."""
    page.set_viewport_size({"width": 1500, "height": 480})
    # its end at the lower end of the list; where the list is not long enough to scroll it there, a lower window does it
    for _ in range(6):
        room = found.evaluate(ROOM)
        if room > 4 and page.evaluate("() => document.getElementById('agents-panel').scrollTop") < 1:
            page.set_viewport_size({"width": 1500, "height": page.viewport_size["height"] - int(room)})
        found.evaluate("(b, room) => new Promise((done) => { document.getElementById('agents-panel').scrollTop -= room; requestAnimationFrame(() => requestAnimationFrame(done)); })", room)
    assert abs(found.evaluate(ROOM)) <= 4, "the case: its card ends where the list does"
    card_stood(page)
    _down(page, found, "mouse")
    _drawn_anew(mock, page, found)
    before = found.evaluate(BOX)
    at = ((before[0] + before[2]) / 2, (before[1] + before[3]) / 2)
    page.mouse.move(at[0], before[1] - 12)      # the hand slid off it
    _up(page, "mouse")
    return before, at


@pytest.mark.parametrize("name", ["Decline", "Decline a proposal", "Decline a guide", "Deny"])
def test_a_stop_that_did_not_count_keeps_its_place_and_pressed_again_there_it_counts(panel, name):  # noqa: F811
    mock, page, found, tail = _stop(panel, name)
    before, at = _pressed_as_it_was_drawn_anew(mock, page, found)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == DRAWN_ANEW
    assert found.evaluate(BOX) == before, "it stands on its pixel"
    assert found.evaluate(ROOM) < page.locator(".agents-too-soon").bounding_box()["height"], "the case: below its card there is no room for the line"
    assert mock.count("POST", tail) == [], "the first press did not count"
    assert not page.evaluate(STOPS_UNDER_IT), "over no stop"
    page.mouse.click(*at)      # at once
    _sent(page, mock, tail)


@pytest.mark.parametrize("freed", ["by a press on it", "as its time is over"])
def test_what_the_sentence_lies_over_gives_nothing_until_it_has_been_in_sight_again(panel, freed):  # noqa: F811
    """A press there is refused, and the sentence goes to another place for it; without one it goes after its time."""
    mock, page, found, _ = _stop(panel, "Decline a proposal")
    _pressed_as_it_was_drawn_anew(mock, page, found)
    line = page.locator(".agents-too-soon[role=status]")
    assert line.inner_text(timeout=3000) == DRAWN_ANEW
    gives = page.locator(".agents-card button:not([data-stops])", has_text="Open a.zarr")
    gives.evaluate("(b) => { window.__given = 0; b.addEventListener('click', (e) => { window.__given += 1; e.stopImmediatePropagation(); }, true); }")
    box = gives.bounding_box()
    at = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    lies = line.bounding_box()
    assert lies["y"] < at[1] < lies["y"] + lies["height"] and lies["x"] < at[0] < lies["x"] + lies["width"], "the case: the sentence lies over its middle"
    given = "() => window.__given"
    if freed == "by a press on it":
        page.mouse.click(*at)
        page.wait_for_function("() => document.querySelector('.agents-too-soon').textContent.startsWith('This was out of sight')", timeout=3000)
    else:
        page.wait_for_function("() => !document.querySelector('.agents-too-soon').textContent", timeout=15000)
    page.mouse.click(*at)      # at once
    assert page.evaluate(given) == 0, "it has just come into sight"
    page.wait_for_function("() => !document.querySelector('.agents-too-soon').textContent", timeout=15000)
    card_stood(page)
    page.mouse.click(*at)
    assert page.evaluate(given) == 1
