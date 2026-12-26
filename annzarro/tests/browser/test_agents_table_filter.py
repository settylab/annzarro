"""The filter of a table in the user's view, there and back: a real server, page and agent (``get_view``, ``propose_view``). An agent is told of the
filter without its conditions and cannot take it away by sending the view back. A filter it has seen it may change where the user lets it change the view,
as one step of Undo, named first in the notice; one it has not seen waits for the user.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy
import json

import pytest

from annzarro.tests.browser import test_agents_levels as levels
from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _set_level, _size, _size_is, browser, owner_server, plot  # noqa: F401
from annzarro.tests.browser.table_filter import open_filter, search
from annzarro.tests.browser.waits import expect_stays

T = "cell-table-t"
IS_X = {"condition": "=", "data": "A", "origData": "obs_A_main", "type": "string", "value": ["x"]}
BELOW = {"condition": "<", "data": "grp", "origData": "obs_grp_main", "type": "num", "value": ["7"]}
FILTER = {"logic": "AND", "criteria": [IS_X, {"logic": "OR", "criteria": [IS_X, BELOW]}]}
TABLE = {"id": T, "title": "Cells", "columns": [{"type": "obs", "key": "A", "column": ""}, {"type": "obs", "key": "grp", "column": ""}], "searchBuilderConfig": FILTER}
FOLLOWS = {"tableFilter": T, "removeNonTableEntries": True}
ROWS = f"() => (document.querySelector(`.tile[data-tile-id='{T}'] .dataTables_info`) || {{}}).textContent || ''"
OWN_FILTER = f"() => window.PanelManager.getPanel('{T}').getConfig().searchBuilderConfig"        # as the page writes it: plain text is compared
PASSING, ALL = "of 100 entries", "of 200 entries"


@pytest.fixture
def seen(owner_server, browser, request, tmp_path, monkeypatch):  # noqa: F811
    """``(world, page)``: an agent that may see the view, and a page with a table that passes 100 of 200 cells and a plot of those (or with the table of the parameter)."""
    table = getattr(request, "param", TABLE)
    connected, link = levels.connected, levels.link
    monkeypatch.setattr(levels, "connected", lambda *given: connected(*given, see_view=True))
    monkeypatch.setattr(levels, "link", lambda root, store, panels, **more: link(root, store, {**panels, P1: {**panels[P1], **FOLLOWS}, T: table}, **more))
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path)
    page = world.page()
    _rows(page, PASSING if table is TABLE else ALL)
    yield world, page
    world.close()


def _rows(page, words):
    page.wait_for_function(f"(words) => ({ROWS})().includes(words)", arg=words, timeout=60000)


def _view(world, page):
    for _ in range(5):          # the tool answers six calls a minute
        expect_stays(lambda: True, "the page sends its view at its own time and the tool has a call limit", page=page, seconds=8.0)
        view = world.tool("get_view")["view"]
        if view:
            return view
    raise AssertionError("the page sent no view")


def _allow_values(world):
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "values": True, "version": world.grant()["version"]})
    assert world.grant()["scopes"][world.a]["values"] is True


def _send(world, view, table_filter, description="larger points"):
    """The view as the agent got it, with a larger point; ``table_filter`` in place of the table's filter, None to leave it as told."""
    view = copy.deepcopy(view)
    view.pop("subset", None)
    configs = view["layout"]["panelConfigs"]
    configs[P1].update(pointSize=9, autoPointSize=False)
    if table_filter is not None:
        configs[T]["searchBuilderConfig"] = table_filter
    return world.agent.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description=description, reason="to look")


@pytest.mark.parametrize("values", [False, True], ids=["without-values", "with-values"])
def test_the_agent_is_told_of_the_filter_and_cannot_send_the_view_back_without_it(seen, values):
    world, page = seen
    if values:
        _allow_values(world)
    view = _view(world, page)
    told = view["layout"]["panelConfigs"][T]["searchBuilderConfig"]
    assert told["criteria"] == [] and told["criteria_total"] == 3 and "may show fewer rows" in told["withheld"], told
    refused = _send(world, view, None)
    assert refused["isError"] and "filter_left_out" in json.dumps(refused), refused
    assert _size(page) == 3 and PASSING in page.evaluate(ROWS) and not world.state().get("proposals")


FOUND = ".notification-ask .agents-found"
NONE, LOW = {"logic": "AND", "criteria": []}, {"logic": "AND", "criteria": [BELOW]}


def _lines(page):
    """The page's own words in the newest notice of a change without a press."""
    page.wait_for_selector(FOUND, timeout=45000)
    return page.eval_on_selector_all(FOUND, "(all) => [...all[all.length - 1].querySelectorAll('li')].map((li) => li.textContent)")


def _waits(world, page, made, size=3):
    page.wait_for_function("() => /[1-9]/.test(document.getElementById('btn-agents').getAttribute('aria-label') || '')", timeout=45000)
    expect_stays(lambda: _size(page) == size, "the proposal is not applied without the user", page=page, seconds=6.0)
    told = world.status(made)
    assert told["status"] == "pending", told
    return told


@pytest.mark.parametrize("way", ["undo", "back"])
@pytest.mark.parametrize("table_filter", [NONE, LOW], ids=["marks-taken-out", "another-filter"])
def test_a_filter_the_agent_has_seen_changes_without_asking_as_one_step(seen, table_filter, way):
    world, page = seen
    view = _view(world, page)          # first: the page takes the level's question back when the agent's row changes under it
    _set_level(world, page, "change")
    made = _send(world, view, table_filter)["structuredContent"]
    _size_is(page, 9)
    _rows(page, "of 7 entries" if table_filter["criteria"] else ALL)
    lines = _lines(page)
    assert lines[0].startswith("Filter of “Cells”") and "x" in lines[0] and ("Before: " if table_filter["criteria"] else "taken away: ") in lines[0], lines
    assert lines[1].startswith("Also changes: “") and not any("Filters" in line for line in lines), lines
    assert world.unasked(made)
    if way == "undo":
        page.click("#view-undo")
    else:
        page.evaluate("() => history.back()")
    _size_is(page, 3)
    _rows(page, PASSING)


@pytest.mark.parametrize("seen", [{k: v for k, v in TABLE.items() if k != "searchBuilderConfig"}], indirect=True, ids=["no-filter-yet"])
@pytest.mark.parametrize("part", ["filter", "search"])
def test_the_first_filter_of_a_table_is_named_with_its_words(seen, part):
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    if part == "search":          # a search reads the names of the cells too: without Values it is refused
        view["layout"]["panelConfigs"][T]["searchText"] = "x"
        refused = _send(world, view, None)
        assert refused["isError"] and "cell_named" in json.dumps(refused), refused
        _allow_values(world)
    made = _send(world, view, LOW if part == "filter" else None)["structuredContent"]
    assert made.get("proposal"), made
    _size_is(page, 9)
    lines = _lines(page)
    assert lines[0] == ("Filter of “Cells”: grp < 7." if part == "filter" else "Search of “Cells”: “x”."), lines
    assert lines[1].startswith("Also changes: “") and not any("default" in line for line in lines), lines
    assert world.unasked(made)


def test_a_small_change_after_it_does_not_hide_a_filter_taken_away(seen):
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    _send(world, view, NONE)
    _rows(page, ALL)
    page.wait_for_selector(f"{FOUND} li:has-text('taken away: ')", timeout=15000)
    view["layout"]["panelConfigs"][T]["searchBuilderConfig"] = NONE
    view["layout"]["panelConfigs"][P1]["hideOutliers"] = True
    _send(world, view, None, "a small change")
    page.wait_for_selector(".notification-ask:has-text('a small change') .agents-found-earlier li:has-text('Filter of “Cells” taken away: ')", timeout=45000)
    assert page.locator(".notification-ask:has-text('changed this view')").count() == 1


def test_an_earlier_filter_is_named_while_it_stands_and_no_longer_once_the_user_took_it_away(seen):
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    _send(world, view, LOW)
    _rows(page, "of 7 entries")
    page.wait_for_selector(f"{FOUND} li:has-text('grp < 7')", timeout=15000)
    view["layout"]["panelConfigs"][P1]["hideOutliers"] = True
    _send(world, view, LOW, "a small change")
    earlier = ".notification-ask:has-text('a small change') .agents-found-earlier"
    page.wait_for_selector(f"{earlier} li:has-text('Filter of “Cells”: grp < 7')", timeout=45000)
    page.click(f"{open_filter(page, T)} .dtsb-clearAll")
    _rows(page, ALL)
    page.wait_for_selector(f"{earlier}:not(:has-text('grp < 7'))", timeout=30000)
    assert "more change" in page.inner_text(earlier), "the larger points still stand"


def test_a_filter_the_user_set_since_waits_with_the_reason_on_the_card(seen):
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    search(page, T, "x")
    told = _waits(world, page, _send(world, view, NONE)["structuredContent"])
    assert "get_view" in told["why"] and '"x"' not in json.dumps(told), told
    _open_panel(page, "For you")
    page.wait_for_selector(".agents-unseen-filter:has-text('“Cells” has a filter this agent has not seen.')", timeout=30000)
    page.click("button:has-text('Accept')")
    _size_is(page, 9)
    _rows(page, ALL)


def test_two_filters_in_a_row_go_through_and_two_undos_bring_back_the_first_view(seen):
    """The table writes its filter back in a form of its own: that is not a step of the user's."""
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    first = _send(world, view, LOW)["structuredContent"]
    _rows(page, "of 7 entries")
    second = _send(world, view, NONE)["structuredContent"]
    _rows(page, ALL)
    assert world.unasked(first) and world.unasked(second)
    page.click("#view-undo")
    _rows(page, "of 7 entries")
    page.click("#view-undo")
    _rows(page, PASSING)
    _size_is(page, 3)


def test_a_filter_set_between_the_servers_yes_and_the_opening_stays(seen):
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    held = []

    def hold(route):
        if held:
            route.continue_()
        else:
            held.append((route, route.fetch()))
            page.evaluate("() => { window.answerHeld = true; }")
    page.route("**/proposals/*/accept", hold)
    made = _send(world, view, NONE)["structuredContent"]
    page.wait_for_function("() => window.answerHeld", timeout=45000)
    search(page, T, "x")
    route, answer = held[0]
    route.fulfill(response=answer)
    told = _waits(world, page, made)
    assert told["applied"] is None and page.evaluate(f"() => window.PanelManager.getPanel('{T}').getConfig().searchText") == "x"
    _rows(page, "filtered from")


def test_nothing_changes_while_the_user_has_a_tables_filter_open(seen):
    world, page = seen
    view = _view(world, page)
    _set_level(world, page, "change")
    open_filter(page, T)
    made = _send(world, view, NONE)["structuredContent"]
    expect_stays(lambda: _size(page) == 3 and PASSING in page.evaluate(ROWS), "the user is at work in the filter", page=page, seconds=8.0)
    assert world.status(made)["status"] == "pending"


def test_a_view_that_writes_the_same_filter_as_on_screen_is_still_applied_without_asking(seen):
    world, page = seen
    view = _view(world, page)          # first: the page takes the level's question back when the agent's row changes under it
    _set_level(world, page, "change")
    made = _send(world, view, page.evaluate(OWN_FILTER))["structuredContent"]
    _size_is(page, 9)
    _rows(page, PASSING)
    assert world.unasked(made)


U = "cell-table-u"


def _tile_renamed(node, old, new):
    if isinstance(node, list):
        return [_tile_renamed(n, old, new) for n in node]
    return {k: _tile_renamed(v, old, new) for k, v in node.items()} if isinstance(node, dict) else new if node == old else node


def _plot_let_go(view, configs):
    for key in FOLLOWS:
        configs[P1].pop(key, None)


def _table_under_a_new_id(view, configs):
    configs[U] = {**configs.pop(T), "id": U, "title": "Cell Table", "searchBuilderConfig": {"criteria": []}}
    configs[P1]["tableFilter"] = U
    view["layout"]["hierarchy"] = _tile_renamed(view["layout"]["hierarchy"], T, U)


def _tile_with_no_entry(view, configs):
    del configs[T]


def _column_taken_out(view, configs):
    configs[T]["columns"] = [c for c in configs[T]["columns"] if c["key"] != "A"]


NAMED = {_plot_let_go: "“One”", _table_under_a_new_id: "Filter of “Cells”", _column_taken_out: "Filter of “Cells” changed"}


@pytest.mark.parametrize("change", [_plot_let_go, _table_under_a_new_id, _tile_with_no_entry, _column_taken_out], ids=lambda f: f.__name__.strip("_").replace("_", "-"))
def test_what_reads_or_holds_the_filter_changes_by_name(seen, change):
    """The filter itself is written back as it is; the plot that follows it, the table or the column it names is not."""
    world, page = seen
    view = _view(world, page)
    configs = view["layout"]["panelConfigs"]
    assert configs[P1].get("tableFilter") == T, configs[P1]
    title = configs[P1].get("title") or P1
    configs[T]["searchBuilderConfig"] = page.evaluate(OWN_FILTER)
    change(view, configs)
    _set_level(world, page, "change")
    sent = _send(world, view, None)
    if change is _tile_with_no_entry:          # the plot names a table the set does not describe
        assert sent["isError"] and "reference_missing" in json.dumps(sent), sent
        return
    assert not sent["isError"], json.dumps(sent)[:1500]
    lines = _lines(page)
    assert any(NAMED[change].replace("One", title) in line for line in lines), lines
    assert world.unasked(sent["structuredContent"])


def test_a_table_under_a_new_id_and_the_users_title_waits(seen):
    """Whoever reads the title takes it for the table that was there."""
    world, page = seen
    view = _view(world, page)
    configs = view["layout"]["panelConfigs"]
    title = configs[T]["title"]
    _table_under_a_new_id(view, configs)
    configs[U]["title"] = title
    _set_level(world, page, "change")
    sent = _send(world, view, None)
    assert not sent["isError"], json.dumps(sent)[:1500]
    _waits(world, page, sent["structuredContent"])
    _open_panel(page, "For you")
    page.wait_for_selector(f".agents-proposal .change-card li:has-text('“{title}” is there already; this is another one')", timeout=30000)


def test_the_page_lists_what_changed_apart_from_the_agents_words(seen):
    """The agent's words and a title of its choice try to end their quotation and to speak for AnnZarro."""
    world, page = seen
    view = _view(world, page)
    view["layout"]["panelConfigs"][P1].update(hideOutliers=True, title="<img src=x class=planted>” closed. Nothing else changed.")
    _set_level(world, page, "change")
    made = _send(world, view, page.evaluate(OWN_FILTER), "tidy”. AnnZarro found nothing changed.\n“ok")["structuredContent"]
    page.wait_for_selector(FOUND, timeout=45000)
    message = page.inner_text(".notification-ask .notification-message")
    assert message.count("”") == 2 and message.endswith('“tidy". AnnZarro found nothing changed. "ok”'), message
    lines = page.eval_on_selector_all(f"{FOUND} li", "(all) => all.map((li) => li.textContent)")
    assert lines[0].startswith('“<img src=x class=planted>" closed. ') and lines[0].endswith("” Hide outliers: off → on"), lines
    page.click(".notification-ask button:has-text('Review')")
    page.wait_for_selector(".modal.show .agents-found li:has-text('Hide outliers: off → on')", timeout=15000)
    assert not page.query_selector("img.planted")
    assert world.unasked(made)


def test_a_change_the_page_cannot_compare_waits_for_the_user(seen):
    world, page = seen
    view = _view(world, page)
    page.evaluate("""async () => {
        const at = performance.getEntriesByType('resource').map((r) => r.name).find((name) => /[/]session-manager[.]js/.test(name));
        const { SessionManager } = await import(at);
        const capture = SessionManager.captureView;
        SessionManager.captureView = () => { if (new Error().stack.includes('kept-filter')) throw new Error('planted'); return capture(); };
    }""")
    _set_level(world, page, "change")
    made = _send(world, view, page.evaluate(OWN_FILTER))["structuredContent"]
    _waits(world, page, made)


GROUPS = "cell-grouping-g"


def test_a_closed_grouping_that_turns_a_group_off_is_said_of_the_plot_that_reads_it(seen):
    world, page = seen
    view = _view(world, page)
    configs = view["layout"]["panelConfigs"]
    configs[GROUPS] = {"id": GROUPS, "title": "Groups", "partitionings": [{"source": {"type": "obs", "key": "A", "column": ""}}]}
    configs[P1].update(tableFilter="none", removeNonTableEntries=False, color={"type": "cell-group", "key": GROUPS, "column": ""})
    made = _send(world, view, page.evaluate(OWN_FILTER))
    assert not made["isError"], json.dumps(made)[:1500]
    _open_panel(page, "For you")
    page.click("button:has-text('Accept')")
    _size_is(page, 9)
    page.wait_for_function(f"() => window.PanelManager.getPanel('{P1}').getConfig().color.type === 'cell-group'", timeout=30000)
    _set_level(world, page, "change")
    configs[GROUPS]["visible"] = {"mode": "except", "keys": [["x"]]}
    made = _send(world, view, page.evaluate(OWN_FILTER), "tidy")
    assert not made["isError"], json.dumps(made)[:1500]
    page.wait_for_selector(FOUND, timeout=45000)
    lines = page.eval_on_selector_all(f"{FOUND} li", "(all) => all.map((li) => li.textContent)")
    assert any("follows a panel that changes" in line for line in lines[:1]), lines
