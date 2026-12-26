"""A name given by hand is never given, changed or taken away by an agent without a press, nor a color that another group has: a real server, page and
agent (``get_view``, ``propose_view``) under "Change this view without asking" and "Add panels without asking".

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy

import pytest

from annzarro.tests.browser import test_agents_levels as levels
from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _set_level, _size_is, browser, owner_server, plot, view_of  # noqa: F401
from annzarro.tests.browser.test_agents_table_filter import FILTER, LOW, T, TABLE, _lines, _view, _waits
from annzarro.tests.browser.test_memory_guard import until

G = "cell-grouping-G"
CARD = ".agents-proposal"
GROUPS_ARE_THERE = """async (id) => { const { groupSources } = await import('/static/js/utils/group-host.js');
    return groupSources().sources.handlesOf(id).some((h) => { const s = h.read(); return !!(s && s.values && s.values.reply); }); }"""


def _group(of, **more):
    return {"name": of, "key": [f"c:{of}"], **more}


def _grouping(*groups, by="A"):
    return {"id": G, "title": "Groups", "version": 1, "partitionings": [{"source": {"type": "obs", "key": by, "column": ""}}], "groupOverrides": list(groups)}


def _grouped(page):
    """The groups are worked out, which a grouping does on screen, so the page knows their colors."""
    page.locator(f".tile[data-tile-id='{G}']").scroll_into_view_if_needed()
    try:
        until(page, GROUPS_ARE_THERE, G, timeout=45.0)
    except Exception as error:
        raise AssertionError("no groups: " + str(page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}']`)?.innerText", G))) from error


@pytest.fixture
def shown(owner_server, browser, request, tmp_path):  # noqa: F811
    """``(world, page)``: an agent that may see the view, and a page with a plot and a grouping whose groups are called as the parameter says."""
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path, see_view=True)
    page = world.page(panels={P1: plot(P1, pointSize=3, autoPointSize=False), G: _grouping(*request.param)})
    _grouped(page)
    yield world, page
    world.close()


def _change(world, view, grouping=None):
    """The view as the agent got it with larger points, and with the settings of ``grouping``."""
    view = copy.deepcopy(view)
    view.pop("subset", None)
    view["layout"]["panelConfigs"][P1].update(pointSize=9, autoPointSize=False)
    if grouping:
        view["layout"]["panelConfigs"][G] = grouping
    made = world.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description="larger points", reason="to look")
    assert made.get("proposal"), made
    return made


def _card(page):
    _open_panel(page, "For you")
    page.wait_for_selector(f"{CARD} .change-card li, {CARD} .agents-proposal-names li", timeout=30000)
    return page.eval_on_selector_all(f"{CARD} .change-card__changes li, {CARD} .agents-proposal-names li", "(all) => all.map((li) => li.textContent)")


MINE = (_group("x", label="B cells"),)
ASKS = [
    pytest.param((), _grouping(_group("x", label="z"), _group("z", label="x")), ["“x” is called “z” here", "“z” is called “x” here"], id="swap"),
    pytest.param(MINE, _grouping(_group("x", label="T cells")), ["“x” is called “T cells” here, before “B cells”"], id="another"),
    pytest.param(MINE, _grouping(), ["“x” is no longer called “B cells”"], id="taken-away"),
    pytest.param(MINE, _grouping(*MINE, by="C"), ["“B cells” is made of other cells here"], id="other-cells"),
    pytest.param((_group("x", color="#ff0000"),), _grouping(_group("x", color="#ff0000"), _group("z", color="#fa0505")), ["“z”: red #fa0505"], id="one-color"),
]


@pytest.mark.parametrize("shown, grouping, says", ASKS, indirect=["shown"])
def test_what_says_something_else_of_a_group_waits_and_the_card_says_it_in_words(shown, grouping, says):
    world, page = shown
    view = _view(world, page)
    _set_level(world, page, "change")
    made = _change(world, view, grouping)
    _waits(world, page, made)
    lines = _card(page)
    found = [line for line in lines if any(line.startswith(one) for one in says)]
    assert len(found) == len(says), lines
    assert not any("custom" in line or "groupOverrides" in line for line in lines), lines
    page.click(f"{CARD} button:has-text('Accept')")
    _size_is(page, 9)


@pytest.mark.parametrize("shown", [(_group("x", label="B cells"), _group("z", color="#ff0000"))], indirect=True, ids=["named"])
def test_names_that_come_back_as_they_were_and_a_color_nobody_has_go_through(shown):
    world, page = shown
    view = _view(world, page)
    _set_level(world, page, "change")
    _change(world, view)
    _size_is(page, 9)
    assert _lines(page) == [f"“{P1}” Point size: 3 → 9"]
    view["layout"]["panelConfigs"][P1].update(pointSize=9)
    _change(world, view, _grouping(_group("x", label="B cells"), _group("z", color="#111111")))
    page.wait_for_function("() => [...document.querySelectorAll('.agents-found li')].some((li) => li.textContent.includes('black'))", timeout=45000)
    assert _lines(page) == ["“Groups”: “z”: black #111111, was red #ff0000"]


@pytest.mark.parametrize("shown", [()], indirect=True, ids=["plain"])
def test_a_set_to_add_that_brings_names_waits_and_says_them_and_one_without_arrives(shown):
    world, page = shown
    _set_level(world, page, "add")
    named = {**_grouping(_group("x", label="z")), "id": "cell-grouping-N", "title": "New"}
    made = world.tool("propose_view", dataset=world.a, set={"view": view_of({"cell-grouping-N": named})}, mode="add", description="a grouping", reason="to look")
    _waits(world, page, made)
    assert _card(page) == ["“New”: “x” is called “z” here"]
    page.click(f"{CARD} button:has-text('Decline')")
    page.wait_for_selector(CARD, state="detached", timeout=15000)
    plain = {**named, "groupOverrides": []}
    made = world.tool("propose_view", dataset=world.a, set={"view": view_of({"cell-grouping-N": plain})}, mode="add", description="a grouping", reason="to look")
    # read from the page: asking the server until it says so uses up what an agent may read in a minute
    page.wait_for_function("() => (document.getElementById('agents-notices')?.textContent || '').includes('added 1 panel')", timeout=45000)
    assert world.status(made)["applied"] == "unasked"


def _page_of(owner_server, browser, request, tmp_path, panels):  # noqa: F811
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path, see_view=True)
    return world, world.page(panels=panels)


OVER_THE_TABLE = {"id": G, "title": "Groups", "version": 1, "partitionings": [{"source": {"type": "table", "key": T, "column": ""}, "labels": {"c:in": "my T cells"}}]}


@pytest.mark.parametrize("named", [True, False], ids=["named", "no-name"])
def test_a_filter_that_a_name_hangs_on_waits_and_one_without_goes_through(owner_server, browser, request, tmp_path, named):  # noqa: F811
    over = OVER_THE_TABLE if named else {**OVER_THE_TABLE, "partitionings": [{"source": OVER_THE_TABLE["partitionings"][0]["source"]}]}
    world, page = _page_of(owner_server, browser, request, tmp_path, {P1: plot(P1, pointSize=3, autoPointSize=False), T: TABLE, G: over})
    page.wait_for_function(f"() => ((document.querySelector(`.tile[data-tile-id='{T}'] .dataTables_info`) || {{}}).textContent || '').includes('of 100 entries')", timeout=60000)
    try:
        view = _view(world, page)
        _set_level(world, page, "change")
        assert view["layout"]["panelConfigs"][T]["searchBuilderConfig"]["criteria"], FILTER
        view["layout"]["panelConfigs"][T]["searchBuilderConfig"] = LOW
        made = _change(world, view)
        if named:
            _waits(world, page, made)
            assert any("“my T cells” is made of other cells here" in line for line in _card(page))
        else:
            _size_is(page, 9)
            assert any(line.startswith("Filter of “Cells”: grp < 7.") for line in _lines(page))
    finally:
        world.close()


@pytest.mark.parametrize("shown", [()], indirect=True, ids=["plain"])
def test_a_set_to_add_with_a_grouping_under_the_users_title_waits_and_says_so(shown):
    world, page = shown
    _set_level(world, page, "add")
    twin = {**_grouping(by="C"), "id": "cell-grouping-N", "title": " groups"}
    made = world.tool("propose_view", dataset=world.a, set={"view": view_of({"cell-grouping-N": twin})}, mode="add", description="a grouping", reason="to look")
    _waits(world, page, made)
    [line] = _card(page)
    assert line.endswith("“Groups” is there already; this is another one, with the groups of “C”"), line
