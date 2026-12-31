"""How long what the page says at a plot of a drawing stays, and what ends it."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_drawing_of_several_plots import PLOTS, TITLES, drawing  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_agents_lost_stop import CHANGED, STOPS, TURNED, _doc  # noqa: E402
from annzarro.tests.browser.test_agents_page import browser, on_server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_agents_press_answered_in_place import STOPS_UNDER_IT, UNDER_IT  # noqa: E402
from annzarro.tests.browser.test_agents_row_guard import _sent  # noqa: E402
from annzarro.tests.browser.waits import card_stood, expect_stays  # noqa: E402

SAYS = "() => !!document.querySelector('.agents-too-soon').textContent"
QUIET = "() => !document.querySelector('.agents-too-soon').textContent"


def _size(page, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    card_stood(page)


def _too_soon(page, nth, top=False):
    """The first press at a button that has just moved; `top`: the list stands at its beginning, where it moves as a card comes."""
    page.wait_for_function(QUIET, timeout=9000)
    found = page.locator(".agents-drawn-plot").nth(nth).get_by_text("Add to view", exact=True)
    found.evaluate("(b, top) => { if (top) document.getElementById('agents-panel').scrollTop = 0; else b.scrollIntoView({ block: 'center' }); }", top)
    card_stood(page)
    found.evaluate("(b) => { b.style.transform = b.style.transform ? '' : 'translateX(6px)'; }")
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    box = found.bounding_box()
    at = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.click(*at)
    page.wait_for_function(SAYS, timeout=3000)
    return found, at


@pytest.mark.parametrize("names", [False, True], ids=["the names of the data", "renamed groups"])
@pytest.mark.parametrize("size", [(1280, 720), (320, 640)], ids=lambda size: "x".join(map(str, size)))
def test_what_is_said_at_a_plot_stays_six_seconds_over_no_stop_or_until_a_press_that_counts(drawing, size, names):  # noqa: F811
    page, mock = drawing, drawing.context.agent_mock
    if names:
        labels = {"c:B cell": "T cell", "c:T cell": "B cell", "c:NK": "Natural killer"}
        plots = [f"cell-plot-D{n}" for n in range(1, PLOTS + 1)]
        mock.drawn[0]["id"] = "d3"      # another drawing: the page asks for the names of each once
        mock.details["d3"] = [{"panel": pid, "panel_set": {"document": {"view": {"layout": {"panelConfigs": {pid: {
            "id": pid, "type": "cell-count", "title": pid, "x": {"source": {"type": "obs", "key": "cell_type", "column": ""}, "labels": labels}}}}}}}} for pid in plots]
        mock.bump()
        page.locator(".agents-drawn-plot").nth(PLOTS - 1).get_by_text("is called").first.wait_for(timeout=20000)
    _size(page, size)
    for nth in range(PLOTS):
        _too_soon(page, nth)
        assert page.evaluate(STOPS_UNDER_IT) == []
    expect_stays(lambda: page.evaluate(SAYS), "long enough to be found and read", page=page, seconds=4.5)
    page.wait_for_function(QUIET, timeout=4000)
    _, at = _too_soon(page, 3)
    card_stood(page)
    assert page.evaluate(SAYS), "it is still there"
    if names:
        return
    page.mouse.click(*at)
    page.wait_for_function(QUIET, timeout=1000)
    page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2", timeout=30000)
    assert page.evaluate(TITLES)[-1] == "Drawn 4"


def test_a_button_under_the_line_is_uncovered_by_a_press_and_opens_its_own_plot_with_the_next(drawing):  # noqa: F811
    page = drawing
    _size(page, (320, 640))
    found, _ = _too_soon(page, 1)
    assert "Add to view" in found.evaluate(UNDER_IT), "the case: the line lies over the next plot's button"
    box = page.locator(".agents-drawn-plot").nth(2).get_by_text("Add to view", exact=True).bounding_box()
    at = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(2):      # the second one is too early: it has just come into sight
        page.mouse.click(*at)
        assert page.evaluate(SAYS), "it is answered"
    assert len(page.evaluate(TITLES)) == 1
    card_stood(page)
    page.mouse.click(*at)
    page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2", timeout=30000)
    assert page.evaluate(TITLES)[-1] == "Drawn 3"


@pytest.mark.parametrize("size", [(1280, 1000), (320, 1400)], ids=lambda size: "x".join(map(str, size)))
def test_it_goes_as_the_list_moves_and_a_stop_that_comes_to_its_place_counts_at_once(drawing, size):  # noqa: F811
    page, mock = drawing, drawing.context.agent_mock
    css, tail = STOPS["Decline a proposal"]
    _size(page, size)
    _too_soon(page, 0, top=True)
    since = page.evaluate("() => performance.now()")
    line = page.locator(".agents-too-soon").bounding_box()
    # the request that comes has its button just where the line lies
    page.add_style_tag(content=f"{css} {{ position: fixed; z-index: 1; left: {line['x'] + 8}px; top: {line['y']}px; }}")
    mock.propose(_doc(CHANGED), dataset="fixture_small.zarr", mode="replace", pid=f"{1:032x}")
    mock.bump()
    page.locator(css).wait_for(timeout=20000)
    box = page.locator(css).bounding_box()
    at = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
    assert line["x"] < at[0] < line["x"] + line["width"] and line["y"] < at[1] < line["y"] + line["height"], "the case: the stop comes to the line's place"
    assert page.locator(css).evaluate("(b, [x, y]) => b.contains(document.elementFromPoint(x, y))", at), "the press meets the stop"
    page.mouse.click(*at)
    _sent(page, mock, tail)
    assert page.evaluate("(since) => performance.now() - since", since) < 5500, "the case: its own time is not over"
    assert page.evaluate(QUIET)


def test_that_a_stop_did_not_count_is_said_its_full_time_also_where_a_plot_came_under_the_finger(drawing):  # noqa: F811
    page, mock = drawing, drawing.context.agent_mock
    css, tail = STOPS["Decline a proposal"]
    _size(page, (1280, 1000))
    mock.propose(_doc(CHANGED), dataset="fixture_small.zarr", mode="replace", pid=f"{1:032x}")
    mock.bump()
    page.locator(css).wait_for(timeout=20000)
    page.locator(css).evaluate("(b) => b.scrollIntoView({ block: 'center' })")
    card_stood(page)
    box = page.locator(css).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    mock.proposals.clear()
    mock.bump()
    page.locator(css).wait_for(state="detached", timeout=20000)
    # the request is gone, and a plot's button stands where the finger is
    button = page.locator(".agents-drawn-plot").first.get_by_text("Add to view", exact=True)
    button.evaluate("(b, [x, y]) => { b.style.cssText = `position: fixed; z-index: 1; left: ${x - 5}px; top: ${y - 5}px`; }", [box["x"], box["y"]])
    page.mouse.up()
    said = "() => document.querySelector('.agents-too-soon').textContent"
    page.wait_for_function(f"(words) => ({said})() === words", arg=TURNED, timeout=1000)
    button.evaluate("(b) => { b.style.left = `${parseFloat(b.style.left) + 12}px`; }")      # the list moves once more
    expect_stays(lambda: page.evaluate(said) == TURNED, "who misses it takes the agent for stopped", page=page, seconds=1.8)
    page.wait_for_function(QUIET, timeout=2000)
    assert mock.count("POST", tail) == [] and len(page.evaluate(TITLES)) == 1
