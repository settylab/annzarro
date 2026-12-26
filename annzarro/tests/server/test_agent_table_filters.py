"""A set applied without a press may change a table's filter or search only where its agent was handed the view with it as it is now."""
import json

import pytest

from annzarro.server.agent import grants, levels, table_filters, views
from annzarro.tests.server.test_agent_mcp import call
from annzarro.tests.server.test_agent_proposals import PAGE, World, doc

T, P = "cell-table-t", "cell-plot-a"
OTHER_PAGE = "f" * 16


def rows(*criteria, logic="AND"):
    return {"logic": logic, "criteria": list(criteria)}


def is_(value, column="leiden"):
    return {"condition": "=", "data": column, "origData": f"obs_{column}_main", "type": "string", "value": [value]}


COLUMNS = [{"type": "obs", "key": "leiden", "column": ""}, {"type": "obs", "key": "cell_type", "column": ""}]
TABLE = {"columns": COLUMNS, "searchBuilderConfig": rows(is_("x"))}
SEEN = {T: TABLE, P: {"tableFilter": T, "removeNonTableEntries": True}}


def a_set(configs, **view):
    made = doc(*configs, **view)
    made["view"]["layout"]["panelConfigs"] = {i: {"id": i, **config} for i, config in configs.items()}
    return made


def on_screen(configs, closed=()):
    return {i: {**table_filters.sent(i, configs), "closed": i in closed} for i in configs if table_filters.has_one(configs[i])}


def changes(was, will, closed=()):
    return table_filters.changes(on_screen(was, closed), a_set(will))


# ---- what changes ---------------------------------------------------------------------------------------------------------------

def test_a_first_filter_is_named_and_takes_none_away():
    (one,) = changes({T: {"columns": COLUMNS}}, {T: TABLE})
    assert one == {"panel": T, "filter": [None, "leiden = “x”"], "search": None, "takes": []}


@pytest.mark.parametrize("will, said", [
    ({T: {**TABLE, "searchBuilderConfig": rows(is_("y"))}}, ["leiden = “x”", "leiden = “y”"]),
    ({T: {**TABLE, "searchBuilderConfig": rows()}}, ["leiden = “x”", None]),
    ({T: {}}, ["leiden = “x”", None]),
    ({P: {}}, ["leiden = “x”", None]),                                           # the table goes
    ({T: {**TABLE, "columns": COLUMNS[1:]}}, ["leiden = “x”", "leiden = “x”"]),      # the column it names goes
], ids=["another", "emptied", "left-out", "table-gone", "column-gone"])
def test_a_filter_that_is_there_and_changes_is_told_with_its_old_words(will, said):
    (one,) = changes({T: TABLE}, will)
    assert (one["panel"], one["filter"], one["takes"]) == (T, said, ["filter"])


def test_a_search_is_told_apart_from_the_filter():
    (one,) = changes({T: {**TABLE, "searchText": "B12"}}, {T: {**TABLE, "searchText": "C3"}})
    assert (one["filter"], one["search"], one["takes"]) == (None, ["“B12”", "“C3”"], ["search"])
    (one,) = changes({T: {**TABLE, "searchText": "B12"}}, {T: {**TABLE, "searchText": "B12", "searchRegex": True}})
    assert one["takes"] == ["search"], "the same text, read in another way"


def test_what_stays_is_no_change():
    assert changes(SEEN, {T: {**TABLE, "title": "Other"}, P: {**SEEN[P], "pointSize": 9}}) == []
    assert changes({T: TABLE}, {P: {}}, closed=(T,)) == [], "a closed table that the set does not name stays as it is"
    assert changes({T: {}}, {T: {}}) == []


@pytest.mark.parametrize("plot", [{}, {"tableFilter": "none"}, {"tableFilter": T}, {"tableFilter": "cell-table-u", "removeNonTableEntries": True}])
def test_a_plot_that_stops_following_a_filtered_table_is_a_change_of_what_follows(plot):
    (one,) = changes(SEEN, {T: TABLE, P: plot})
    assert (one["filter"], one["search"], one["takes"]) == (None, None, ["follows"])


def test_a_plot_that_stops_following_a_closed_table_the_set_does_not_name():
    [row] = changes(SEEN, {P: {}}, closed=(T,))
    assert row == {"panel": T, "filter": None, "search": None, "takes": ["follows"]}
    assert changes(SEEN, {P: SEEN[P]}, closed=(T,)) == [], "the table stays closed as it is, and what follows it follows on"
    assert changes(SEEN, {"cell-plot-other": {}}, closed=(T,)) == [], "a plot that closes shows nothing it did not show"


@pytest.mark.parametrize("more, will", [
    ({"methods": {"detect_above": 1}}, {}), ({}, {"methods": {"clip": None}}),
    ({"columns": [{"type": "derived", "key": "d", "formula": {"f": "$0"}}]}, {"columns": [{"type": "derived", "key": "d", "formula": {"f": "$0 * 2"}}]}),
], ids=["methods-taken-out", "methods-set", "formula"])
def test_what_a_filtered_column_is_computed_by_is_part_of_the_filter(more, will):
    [row] = changes({T: {**TABLE, **more}}, {T: {**TABLE, **will}})
    assert row["filter"][0] == row["filter"][1] and row["takes"] == ["filter"]
    unfiltered = {k: v for k, v in TABLE.items() if k != "searchBuilderConfig"}
    assert changes({T: {**unfiltered, **more}}, {T: {**unfiltered, **will}}) == []


def test_the_title_of_a_column_is_not():
    named = {**TABLE, "columns": [{**c, "name": "mine"} for c in TABLE["columns"]]}
    assert changes({T: TABLE}, {T: named}) == []


def test_a_normal_form_takes_two_filters_for_different_when_in_doubt():
    same = [rows(is_("x")), {"criteria": [{**is_("x"), "data": "Shown as"}]}, json.loads(json.dumps(rows(is_("x")), sort_keys=True))]
    other = [rows(is_("y")), rows(is_("x"), logic="OR"), rows(is_("x"), is_("x")), rows(rows(is_("x"))), rows({**is_("x"), "type": "num"}),
             rows({**is_("x"), "value": "x"}), rows({**is_("x"), "more": 1}), rows(is_("x", "cell_type")), rows()]
    digests = [table_filters.digests({T: {"searchBuilderConfig": f}}).get(T) for f in same + other]
    assert len(set(map(str, digests[:3]))) == 1 and len(set(map(str, digests[2:]))) == len(other) + 1


@pytest.mark.parametrize("config", [None, [], {"searchBuilderConfig": 5}, {"searchBuilderConfig": {"criteria": 5}}, {"searchBuilderConfig": {"criteria": [None, 5, {}]}},
                                    {"searchText": {"a": 1}}, {"searchText": 5}, {"columns": 5, "searchText": "x"}, {"columns": [None, {"key": {}}], "searchText": "x"}])
def test_a_malformed_table_breaks_nothing(config):
    table_filters.digests({T: config})
    table_filters.changes({T: {"config": config, "follows": [], "closed": False}}, a_set({T: TABLE}))
    table_filters.changes(on_screen({T: TABLE}), {"view": {"layout": {"panelConfigs": {T: config}, "hierarchy": 7}}})


# ---- who has seen it --------------------------------------------------------------------------------------------------------------

@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(levels, "may_apply", lambda *given: (True, None))
    made = World(tmp_path)
    page = made.page.get("state").get_json()["grants"][0]
    assert made.page.post(f"grants/{made.gid}/scope", {"dataset": "a.zarr", "values": True, "version": page["version"]}).status_code == 200
    return made


def let_see(world, on=True):
    (row,) = world.page.get("state").get_json()["grants"]
    reply = world.page.post(f"grants/{world.gid}/scope", {"see_view": on, "version": row["version"]})
    assert reply.status_code == 200, reply.get_json()


def upload(world, configs, page=PAGE):
    reply = world.page.put("view", {"page": page, "dataset": "a.zarr", "view": a_set(configs)["view"], "panels": None, "dormant": 0})
    assert reply.status_code == 200, reply.get_json()


def look(world):
    payload, is_error = call(world.client, world.token, "get_view", {})
    assert not is_error and payload["view"], payload


def unasked(world, was, will, page=PAGE):
    pid = world.ok(set=a_set(will))["proposal"]
    return pid, world.accept(pid, auto=True, filters=on_screen(was), page=page)


NEW = {**SEEN, T: {**TABLE, "searchBuilderConfig": rows(is_("y"))}}
GONE = {P: {}}
LET_GO = {T: TABLE, P: {}}


def waits(world, pid, reply, panels=(T,)):
    assert (reply.status_code, reply.get_json()) == (403, {"error": "level", "why": "filter_unseen"})
    told = world.get(pid)
    assert told["status"] == "pending" and told["applied"] is None and "get_view" in told["why"]
    (card,) = [p for p in world.page.get("state").get_json()["proposals"] if p["id"] == pid]
    assert card["unseen_filters"] == list(panels)


@pytest.mark.parametrize("will", [NEW, GONE, LET_GO], ids=["changed", "gone", "let-go"])
def test_a_filter_the_agent_has_seen_as_it_is_goes_through(world, will):
    let_see(world)
    upload(world, SEEN)
    look(world)
    pid, reply = unasked(world, SEEN, will)
    assert reply.status_code == 200 and reply.get_json()["status"] == "pending" and [c["panel"] for c in reply.get_json()["filters"]] == [T]
    world.result(pid, "accepted")          # the page has opened it
    assert world.get(pid)["applied"] == "unasked"
    assert world.get(pid)["applied"] == "unasked"


@pytest.mark.parametrize("will", [NEW, GONE, LET_GO], ids=["changed", "gone", "let-go"])
def test_a_filter_the_user_set_after_the_agent_looked_is_a_card(world, will):
    let_see(world)
    upload(world, {**SEEN, T: {"columns": COLUMNS}})
    look(world)
    upload(world, SEEN)                       # sent by the page, and not handed out
    waits(world, *unasked(world, SEEN, will))


@pytest.mark.parametrize("was", [{T: {"columns": TABLE["columns"]}}, {P: {}}], ids=["a-table-without-one", "no-table"])
@pytest.mark.parametrize("more, part", [({"searchBuilderConfig": TABLE["searchBuilderConfig"]}, "filter"), ({"searchText": "b"}, "search")], ids=["filter", "search"])
def test_the_first_filter_and_the_first_search_are_told_too(world, was, more, part):
    assert on_screen(was) == {}, "the page has none to send"
    _, reply = unasked(world, was, {**was, T: {"columns": TABLE["columns"], **more}})
    [row] = reply.get_json()["filters"]
    assert row["panel"] == T and row[part][0] is None and row[part][1], row


def test_a_plot_that_followed_a_closed_table_is_let_go_only_by_an_agent_that_saw_it(world):
    let_see(world)
    pid = world.ok(set=a_set({P: {}}))["proposal"]
    waits(world, pid, world.accept(pid, auto=True, filters=on_screen(SEEN, closed=(T,))))


def test_an_agent_that_may_not_see_the_view_has_seen_no_filter_but_may_set_a_first_one(world):
    waits(world, *unasked(world, SEEN, NEW))
    assert unasked(world, {}, {T: TABLE})[1].status_code == 200


def test_a_plot_that_came_to_follow_after_the_look_is_not_let_go(world):
    let_see(world)
    upload(world, {**SEEN, P: {}})
    look(world)
    waits(world, *unasked(world, SEEN, LET_GO))


def test_what_was_seen_belongs_to_the_page(world):
    let_see(world)
    upload(world, SEEN, OTHER_PAGE)
    look(world)
    waits(world, *unasked(world, SEEN, NEW))


def test_a_look_that_was_refused_at_its_end_counts_for_nothing(world, monkeypatch):
    from annzarro.server.agent import tools
    let_see(world)
    upload(world, SEEN)

    def refuse(ctx, *rest):
        raise tools.ToolError("not_in_scope")
    with monkeypatch.context() as during:
        during.setattr(tools, "last_look", refuse)
        call(world.client, world.token, "get_view", {})
    waits(world, *unasked(world, SEEN, NEW))


@pytest.mark.parametrize("auto", [True, False], ids=["unasked", "by-the-user"])
def test_an_agent_knows_the_filter_it_set(world, auto):
    let_see(world)
    upload(world, SEEN)
    look(world)
    pid = world.ok(set=a_set(NEW))["proposal"]
    assert world.accept(pid, **({"auto": True, "filters": on_screen(SEEN)} if auto else {})).status_code == 200
    if auto:
        world.result(pid, "accepted")
    assert unasked(world, NEW, SEEN)[1].status_code == 200
    waits(world, *unasked(world, {**NEW, T: {**TABLE, "searchBuilderConfig": rows(is_("z"))}}, SEEN))


def test_a_set_that_was_not_opened_leaves_what_its_agent_has_seen(world):
    let_see(world)
    upload(world, SEEN)
    look(world)
    pid, reply = unasked(world, SEEN, NEW)
    assert reply.status_code == 200
    world.result(pid, "discarded")
    assert unasked(world, SEEN, NEW)[1].status_code == 200, "the filter on screen is still the one it saw"


def test_a_page_that_does_not_say_its_filters_gets_a_card(world):
    pid = world.ok(set=a_set(NEW))["proposal"]
    waits(world, pid, world.accept(pid, auto=True), [])
    added = world.ok(mode="add")["proposal"]
    assert world.accept(added, auto=True).status_code == 200, "adding changes no table that is there"


def test_nothing_of_a_filter_is_kept_or_told_to_the_agent(world):
    let_see(world)
    was = {**SEEN, T: {**TABLE, "searchBuilderConfig": rows(is_("secret-donor"))}}
    pid, _ = unasked(world, was, NEW)
    assert "secret-donor" not in json.dumps(world.get(pid)) + world.stored_text()
    assert "secret-donor" not in json.dumps(world.page.get("activity").get_json())
    upload(world, was)
    look(world)
    kept = open(views._path(world.app.config, grants.OWNER), encoding="utf-8").read()
    assert "secret-donor" not in kept and '"seen"' in kept


def test_a_filter_that_leaves_no_row_sounds_to_the_agent_like_one_that_leaves_some(tmp_path, monkeypatch):
    monkeypatch.setattr(levels, "may_apply", lambda *given: (True, None))
    told = []
    for name, left in (("some", 7), ("none", 0)):
        (tmp_path / name).mkdir()
        world = World(tmp_path / name)
        pid, reply = unasked(world, {}, SEEN)
        assert reply.status_code == 200
        shown = {"state": "ready" if left else "empty", "message": f"{left} rows", "coverage": {"shown": left, "total": 200}, "notices": []}
        assert world.result(pid, "accepted", {T: shown, P: shown}).status_code == 200
        got = world.get(pid)
        told.append({k: got[k] for k in ("status", "applied", "why")} | {"panels": got["result"]["panels"]})
    assert told[0] == told[1], told


def test_the_condition_that_changed_is_among_those_named():
    many = [is_(v) for v in "abcdef"]
    [row] = changes({T: {**TABLE, "searchBuilderConfig": rows(*many)}}, {T: {**TABLE, "searchBuilderConfig": rows(*many[:5], is_("z"))}})
    assert [words.split(" and ")[0] for words in row["filter"]] == ["leiden = “f”", "leiden = “z”"]
    inner = [{T: {**TABLE, "searchBuilderConfig": rows(*many[:4], rows(*many[:5], is_(v), logic="OR"))}} for v in "fz"]
    [row] = changes(*inner)
    assert row["filter"][0].startswith("(leiden = “f” or ") and row["filter"][1].startswith("(leiden = “z” or ")
