"""``get_view`` tells of what the page shows now: nothing of a dataset that was closed or left, the same words with none open as with one the
agent may not use, and "opening" for one it may."""
import pytest

from annzarro.agent import wire
from annzarro.server.agent import tools
from annzarro.tests.server.agent_helpers import upload
from annzarro.tests.server.agent_keys import Tab, connected, world


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    tab = Tab(app, "a")
    agent, gid, _ = connected(app, tab)
    return app, tab, agent


def asks(tab, opened):
    """The page asks for its state with ``opened`` open."""
    more = f"&open={opened}" if opened else ""
    return tab.get(f"state?page={tab.page}&load={tab.load}{more}").get_json()


def shows(tab, opened="a.zarr", focus="one"):
    asks(tab, opened)
    assert tab.put("view", upload(dataset=opened, view={"v": 1, "description": focus}, page=tab.load)).status_code == 200


def seen(agent):
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_view", "arguments": {}}})
    answer = reply.get_json()["result"]
    assert not answer["isError"], answer
    return answer["structuredContent"]


def focus(agent):
    view = seen(agent)["view"]
    return view and view["description"]


NOTHING = {"dataset": None, "age_s": None, "view": None, "panels": None, "dormant": 0}


def test_after_the_dataset_is_closed_no_old_view_is_given(made):
    app, tab, agent = made
    shows(tab)
    assert focus(agent) == "one" and asks(tab, "a.zarr")["view_held"] is True
    said = asks(tab, None)
    assert seen(agent) == {**NOTHING, "note": tools.NO_VIEW_NOTE} and said["view_held"] is False


def test_a_dataset_the_agent_may_not_use_is_answered_as_none_open(made):
    app, tab, agent = made
    asks(tab, None)
    none = seen(agent)
    asks(tab, "b.zarr")
    assert seen(agent) == none == {**NOTHING, "note": tools.NO_VIEW_NOTE} and none["note"].startswith("No dataset you may use is open.")
    shows(tab)
    asks(tab, "b.zarr")
    assert seen(agent) == none, "nor is the view from before it given"


def test_a_dataset_it_may_use_is_said_to_be_opening_until_its_view_comes_and_no_old_view_is_given(made):
    app, tab, agent = made
    shows(tab, focus="before")
    asks(tab, "b.zarr")
    asks(tab, "a.zarr")
    assert seen(agent) == {**NOTHING, "note": tools.OPENING_NOTE}
    shows(tab, focus="after")
    assert focus(agent) == "after"


@pytest.mark.parametrize("now", ["b.zarr", None])
def test_a_view_that_arrives_after_the_switch_is_not_told_as_the_one_open_now(made, now):
    app, tab, agent = made
    shows(tab)
    asks(tab, now)
    tab.opened = "a.zarr"          # the helper would say so first; this view was on its way
    assert tab.put("view", upload(view={"v": 1, "description": "late"}, page=tab.load)).status_code == 200
    assert seen(agent) == {**NOTHING, "note": tools.NO_VIEW_NOTE}
    assert asks(tab, now)["view_held"] is False
    shows(tab, focus="again")
    assert focus(agent) == "again"


def test_the_view_of_a_closed_tab_is_not_given_and_counts_again_when_the_tab_comes_back(made):
    app, tab, agent = made
    other = Tab(app, "a", load="c")          # a second load of the same page, which has nothing open: the page itself stays open
    shows(tab)
    asks(other, None)
    tab.bye()
    asks(other, None)
    assert seen(agent) == {**NOTHING, "note": tools.NO_VIEW_NOTE}
    asks(tab, "a.zarr")
    assert focus(agent) == "one"


def test_a_view_that_stays_is_given_as_before_however_often_the_page_asks(made):
    app, tab, agent = made
    shows(tab)
    for _ in range(3):
        assert asks(tab, "a.zarr")["view_held"] is True and focus(agent) == "one"
