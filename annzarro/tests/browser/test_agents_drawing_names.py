"""A drawing that calls a group of the data by another name says so in words: before "Draw", and beside the picture before "Add to view"
(static/js/agents/drawn-names.js). With a server and an agent of its own.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from annzarro.tests.browser.test_agents_level_page import _draw  # noqa: E402
from annzarro.tests.browser.test_agents_levels import _open_panel, browser, owner_server, plot, view_of, world  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.waits import card_stood, expect_stays  # noqa: E402

COUNT, GROUPS, PLOT = "cell-count-N", "cell-grouping-N", "cell-plot-N"
LINES = "(card) => [...card.querySelectorAll('.agents-proposal-names li')].filter((li) => !li.querySelector('li')).map((li) => li.textContent)"


def _factor(labels):
    return {"source": {"type": "obs", "key": "A", "column": ""}, "labels": labels}


def _asked(world, page, panels):
    _open_panel(page, "For you")
    rid = world.tool("render", dataset=world.a, set={"view": view_of(panels)}, purpose="figure")["id"]
    page.locator(_draw(rid)).wait_for(timeout=30000)
    return rid


def _drawn(page, rid):
    card_stood(page)
    page.locator(_draw(rid)).click()
    card = page.locator(f".agents-card[data-drawn='{rid}']")
    card.wait_for(timeout=60000)
    return card


def _says(card, lines):
    card.locator(".agents-proposal-names li").first.wait_for(timeout=15000)
    assert card.evaluate(LINES) == lines


SWAPPED = {"c:x": "z", "c:z": "x"}


@pytest.mark.parametrize("panels,lines", [
    pytest.param({COUNT: {"id": COUNT, "title": "Counts", "x": _factor(SWAPPED)}}, ["“x” is called “z” here", "“z” is called “x” here"], id="a count"),
    pytest.param({PLOT: plot(PLOT, color={"type": "cell-group", "key": GROUPS, "column": ""}),
                  GROUPS: {"id": GROUPS, "title": "Groups", "version": 1, "partitionings": [_factor(SWAPPED)], "_closed": True}},
                 ["“Groups”: “x” is called “z” here", "“Groups”: “z” is called “x” here"], id="a grouping the plot reads"),
])
def test_the_names_a_drawing_gives_are_said_before_it_is_drawn_and_before_it_is_added(world, panels, lines):  # noqa: F811
    page = world.page()
    rid = _asked(world, page, panels)
    _says(page.locator(f".agents-card[data-render='{rid}']"), lines)
    card = _drawn(page, rid)
    _says(card, lines)
    assert card.locator("button:text-is('Add to view')").is_enabled()


def test_a_drawing_with_the_names_of_the_data_says_nothing_of_names(world):  # noqa: F811
    page = world.page()
    rid = _asked(world, page, {COUNT: {"id": COUNT, "title": "Counts", "x": _factor({"c:x": "x"})}})
    page.wait_for_function("(b) => !b.disabled", arg=page.locator(_draw(rid)).element_handle(), timeout=15000)
    assert page.locator(f".agents-card[data-render='{rid}'] .agents-proposal-names").count() == 0
    assert _drawn(page, rid).locator(".agents-proposal-names").count() == 0


def test_nothing_is_drawn_or_added_by_a_press_before_the_names_are_there(world):  # noqa: F811
    page, held = world.page(), []
    page.route("**/api/v1/agent/renders/*", lambda route: held.append(route) if route.request.method == "GET" else route.continue_())
    with page.expect_request(lambda r: "/agent/renders/" in r.url and r.method == "GET", timeout=30000):
        rid = _asked(world, page, {COUNT: {"id": COUNT, "title": "Counts", "x": _factor(SWAPPED)}})
    draw = page.locator(_draw(rid))
    assert draw.is_disabled(), "the names are not known yet"
    decline = page.locator(f".agents-card[data-render='{rid}'] button:text-is('Decline')")
    assert decline.is_enabled(), "a stop never waits"
    assert held, "the page has asked for the names"
    for route in held:
        route.continue_()
    page.wait_for_function("(rid) => { const b = document.querySelector(`.agents-card[data-render='${rid}'] button.btn-primary`); return b && !b.disabled; }", arg=rid, timeout=15000)
    _says(page.locator(f".agents-card[data-render='{rid}']"), ["“x” is called “z” here", "“z” is called “x” here"])


@pytest.mark.parametrize("labels", [pytest.param(SWAPPED, id="names"), pytest.param({"c:x": "x"}, id="none")])
def test_a_press_as_the_names_come_gives_nothing(world, labels):  # noqa: F811
    """The time a button has to stand begins as it opens, not with the card: also where there is no name to say and nothing moves."""
    page, held = world.page(), []
    page.route("**/api/v1/agent/renders/*", lambda route: held.append(route) if route.request.method == "GET" else route.continue_())
    rid = _asked(world, page, {COUNT: {"id": COUNT, "title": "Counts", "x": _factor(labels)}})
    draw = page.locator(_draw(rid))
    draw.scroll_into_view_if_needed()
    expect_stays(draw.is_disabled, "the card stands longer than a button has to", page=page, seconds=1.2)
    page.evaluate("""(sel) => { window.opened = new Promise((done) => { const look = () => { const b = document.querySelector(sel);
        if (b && !b.disabled) { const { left, top, width, height } = b.getBoundingClientRect(); done([left + width / 2, top + height / 2]); } else requestAnimationFrame(look); }; look(); }); }""",
                  f".agents-card[data-render='{rid}'] button.btn-primary")
    for route in held:
        route.continue_()
    page.mouse.click(*page.evaluate("window.opened"))
    expect_stays(lambda: draw.count() == 1, "a press that counted takes the card away", page=page, seconds=2)


@pytest.mark.parametrize("card", ["the card stays", "the card is drawn again"])
def test_a_list_that_was_opened_stays_open_when_the_card_is_drawn_again(world, card):  # noqa: F811
    page = world.page()
    rid = _asked(world, page, {COUNT: {"id": COUNT, "title": "Counts", "x": _factor({f"c:{i}": f"n{i}" for i in range(9)})}})
    more = page.locator(f".agents-card[data-render='{rid}'] .agents-proposal-names details")
    more.locator("summary").click()
    page.evaluate("(rid) => { window.first = document.querySelector(`.agents-card[data-render='${rid}']`); }", rid)
    if card == "the card is drawn again":      # the day is a part of what a card is made from
        page.evaluate("() => { const Own = Date; window.Date = class extends Own { constructor(...a) { super(...(a.length ? a : [Own.now() + 86400000])); } }; }")
    world.tool("propose_view", dataset=world.a, set={"view": view_of({COUNT: {"id": COUNT}})}, mode="add", description="another", reason="to look")
    page.locator(".agents-proposal[data-proposal]").wait_for(timeout=30000)
    assert page.evaluate("(rid) => document.querySelector(`.agents-card[data-render='${rid}']`) === window.first", rid) == (card == "the card stays"), "the case"
    assert more.evaluate("(d) => d.open")


def test_the_first_press_counts_once_the_button_has_stood_open(world):  # noqa: F811
    """Also where no name is said, so that nothing on the card changes but the button."""
    page, held = world.page(), []
    page.route("**/api/v1/agent/renders/*", lambda route: held.append(route) if route.request.method == "GET" else route.continue_())
    rid = _asked(world, page, {COUNT: {"id": COUNT, "title": "Counts", "x": _factor({"c:x": "x"})}})
    draw = page.locator(_draw(rid))
    draw.scroll_into_view_if_needed()
    expect_stays(draw.is_disabled, "the card has stood before the button opens", page=page, seconds=1.2)
    for route in held:
        route.continue_()
    expect(draw).to_be_enabled(timeout=15000)
    expect_stays(draw.is_enabled, "the button has stood as long as it has to", page=page, seconds=1.0)
    box = draw.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(draw).to_have_count(0, timeout=5000)
