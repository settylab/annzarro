"""The filter of a table in the user's view, there and back: a real server, page and agent (``get_view``, ``propose_view``). An agent is told of the
filter without its conditions, cannot take it away by sending the view back, and a change of it waits for the user at every level.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy
import json

import pytest

from annzarro.tests.browser import test_agents_levels as levels
from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _set_level, _size, _size_is, browser, owner_server, plot  # noqa: F401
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
    """``(world, page)``: an agent that may see the view, and a page with a table that passes 100 of 200 cells and a plot of those."""
    connected, link = levels.connected, levels.link
    monkeypatch.setattr(levels, "connected", lambda *given: connected(*given, see_view=True))
    monkeypatch.setattr(levels, "link", lambda root, store, panels, **more: link(root, store, {**panels, P1: {**panels[P1], **FOLLOWS}, T: TABLE}, **more))
    world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path)
    page = world.page()
    _rows(page, PASSING)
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


def _send(world, view, table_filter):
    """The view as the agent got it, with a larger point; ``table_filter`` in place of the table's filter, None to leave it as told."""
    view = copy.deepcopy(view)
    view.pop("subset", None)
    configs = view["layout"]["panelConfigs"]
    configs[P1].update(pointSize=9, autoPointSize=False)
    if table_filter is not None:
        configs[T]["searchBuilderConfig"] = table_filter
    return world.agent.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description="larger points", reason="to look")


@pytest.mark.parametrize("values", [False, True], ids=["without-values", "with-values"])
def test_the_agent_is_told_of_the_filter_and_cannot_send_the_view_back_without_it(seen, values):
    world, page = seen
    if values:
        world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "values": True, "version": world.grant()["version"]})
        assert world.grant()["scopes"][world.a]["values"] is True
    view = _view(world, page)
    told = view["layout"]["panelConfigs"][T]["searchBuilderConfig"]
    assert told["criteria"] == [] and told["criteria_total"] == 3 and "may show fewer rows" in told["withheld"], told
    refused = _send(world, view, None)
    assert refused["isError"] and "filter_left_out" in json.dumps(refused), refused
    assert _size(page) == 3 and PASSING in page.evaluate(ROWS) and not world.state().get("proposals")


@pytest.mark.parametrize("way", ["undo", "back"])
@pytest.mark.parametrize("table_filter", [{"logic": "AND", "criteria": []}, {"logic": "AND", "criteria": [BELOW]}], ids=["marks-taken-out", "another-filter"])
def test_a_change_of_the_filter_waits_for_the_user_who_can_undo_it(seen, table_filter, way):
    world, page = seen
    view = _view(world, page)          # first: the page takes the level's question back when the agent's row changes under it
    _set_level(world, page, "change")
    made = _send(world, view, table_filter)["structuredContent"]
    page.wait_for_function("() => /[1-9]/.test(document.getElementById('btn-agents').getAttribute('aria-label') || '')", timeout=45000)
    expect_stays(lambda: _size(page) == 3 and PASSING in page.evaluate(ROWS), "the proposal is not applied without the user", page=page, seconds=6.0)
    told = world.status(made)
    assert told["status"] == "pending" and "filter or search of a table" in (told["why"] or ""), told
    _open_panel(page)
    page.wait_for_selector("text=Filters", timeout=30000)
    page.click("button:has-text('Accept')")
    _size_is(page, 9)
    _rows(page, ALL if not table_filter["criteria"] else "of 7 entries")
    assert world.status(made)["applied"] == "by_user"
    if way == "undo":
        page.click("#view-undo")
    else:
        page.evaluate("() => history.back()")
    _size_is(page, 3)
    _rows(page, PASSING)


def test_a_view_that_writes_the_same_filter_as_on_screen_is_still_applied_without_asking(seen):
    world, page = seen
    view = _view(world, page)          # first: the page takes the level's question back when the agent's row changes under it
    _set_level(world, page, "change")
    made = _send(world, view, page.evaluate(OWN_FILTER))["structuredContent"]
    _size_is(page, 9)
    _rows(page, PASSING)
    assert world.status(made)["applied"] == "unasked"


U = "cell-table-u"


def _tile_renamed(node, old, new):
    if isinstance(node, list):
        return [_tile_renamed(n, old, new) for n in node]
    return {k: _tile_renamed(v, old, new) for k, v in node.items()} if isinstance(node, dict) else new if node == old else node


def _plot_let_go(view, configs):
    for key in FOLLOWS:
        configs[P1].pop(key, None)


def _table_under_a_new_id(view, configs):
    configs[U] = {**configs.pop(T), "id": U, "searchBuilderConfig": {"criteria": []}}
    configs[P1]["tableFilter"] = U
    view["layout"]["hierarchy"] = _tile_renamed(view["layout"]["hierarchy"], T, U)


def _tile_with_no_entry(view, configs):
    del configs[T]


def _column_taken_out(view, configs):
    configs[T]["columns"] = [c for c in configs[T]["columns"] if c["key"] != "A"]


@pytest.mark.parametrize("change", [_plot_let_go, _table_under_a_new_id, _tile_with_no_entry, _column_taken_out], ids=lambda f: f.__name__.strip("_").replace("_", "-"))
def test_what_reads_or_holds_the_filter_is_not_changed_without_the_user(seen, change):
    """The filter itself is written back as it is; the plot that follows it, the table or the column it names is not. The test above is the control."""
    world, page = seen
    view = _view(world, page)
    configs = view["layout"]["panelConfigs"]
    assert configs[P1].get("tableFilter") == T, configs[P1]
    configs[T]["searchBuilderConfig"] = page.evaluate(OWN_FILTER)
    change(view, configs)
    _set_level(world, page, "change")
    sent = _send(world, view, None)
    if change is _tile_with_no_entry:          # the plot names a table the set does not describe
        assert sent["isError"] and "reference_missing" in json.dumps(sent), sent
        return
    assert not sent["isError"], json.dumps(sent)[:1500]
    made = sent["structuredContent"]
    page.wait_for_function("() => /[1-9]/.test(document.getElementById('btn-agents').getAttribute('aria-label') || '')", timeout=45000)
    expect_stays(lambda: _size(page) == 3 and PASSING in page.evaluate(ROWS), "the proposal is not applied without the user", page=page, seconds=6.0)
    told = world.status(made)
    assert told["status"] == "pending" and "filter or search of a table" in (told["why"] or ""), told


def test_the_notice_names_what_the_page_found_changed_beside_the_agents_words(seen):
    world, page = seen
    view = _view(world, page)
    view["layout"]["panelConfigs"][P1].update(hideOutliers=True, title="<img src=x class=planted>" + "y" * 200)
    _set_level(world, page, "change")
    made = _send(world, view, page.evaluate(OWN_FILTER))["structuredContent"]
    notice = page.wait_for_selector(".notification-ask:has-text('AnnZarro found changed')", timeout=45000)
    said = notice.inner_text()
    assert "“larger points”. AnnZarro found changed: " in said and "Hide outliers: off → on; " in said and "Point size: 3 → 9" in said, said
    assert "<img src=x" in said and "y" * 100 not in said, "the title is text, and cut"
    page.click(".notification-ask button:has-text('Review')")
    page.wait_for_selector(".modal.show li:has-text('Hide outliers: off → on')", timeout=15000)
    assert not page.query_selector("img.planted")
    assert world.status(made)["applied"] == "unasked"
