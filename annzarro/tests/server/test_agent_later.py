"""Later on the notice of what waits (server/agent/quiet.py): whom it quiets, for how long, and that it is no decision."""
import json

import pytest

from annzarro.server.agent import grants, quiet, store
from annzarro.tests.server.test_agent_grants import _fresh_limits, allowed, world  # noqa: F401  (fixtures)

NONE = {"agents": [], "came": [], "new": False}


@pytest.fixture
def at(monkeypatch):
    """The server's clock, moved by ``at(seconds)``."""
    real = grants.clock
    moved = [0]
    monkeypatch.setattr(grants, "clock", lambda: real() + moved[0])
    return lambda seconds: moved.__setitem__(0, seconds)


def _quiet(page):
    return page.get("state").get_json()["quiet"]


def test_later_quiets_the_agents_it_names_and_ends_by_the_servers_clock(world, at):  # noqa: F811
    _, page = world
    (_, one), (_, two) = allowed(page), allowed(page)
    assert _quiet(page) == NONE
    tag = page.get("state").headers["ETag"]
    assert page.post("later", {"agents": [one]}).status_code == 200
    assert _quiet(page) == {**NONE, "agents": [one]}
    assert page.get("state").headers["ETag"] != tag, "another tab hears of it"
    page.post("later", {"came": [two]})
    assert _quiet(page) == {"agents": [one], "came": [two], "new": False}, "that an agent connected is quieted by itself"
    page.post("later", {"new": True})
    assert _quiet(page)["new"] is True
    at(quiet.FOR_S - 30)
    tag = page.get("state").headers["ETag"]
    assert _quiet(page) == {"agents": [one], "came": [two], "new": True}
    at(quiet.FOR_S + 30)
    assert _quiet(page) == NONE and page.get("state").headers["ETag"] != tag, "a page that waits for a change hears of the end"


def test_opening_the_panel_ends_it(world):  # noqa: F811
    _, page = world
    _, gid = allowed(page)
    page.post("later", {"agents": [gid], "came": [gid], "new": True})
    assert page.delete("later").status_code == 200
    assert _quiet(page) == NONE


def test_later_decides_nothing_and_no_agent_hears_of_it(world):  # noqa: F811
    app, page = world
    token, gid = allowed(page)

    def heard():
        """What the agent gets, but for the time of its own last call."""
        reply = app.test_client().post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}})
        assert reply.status_code == 200, reply.get_data()
        return reply.get_json()
    before, state = heard(), page.get("state").get_json()
    page.post("later", {"agents": [gid], "came": [gid], "new": True})
    after = page.get("state").get_json()
    assert heard() == before
    assert after["version"] == state["version"] and after["activity_tail"] == state["activity_tail"]
    assert after["grants"] == state["grants"], "no row, so no card, changes by it"
    # a press decided on the state from before it still counts
    assert page.post(f"grants/{gid}/scope", {"see_view": True, "version": state["grants"][0]["version"]}).status_code == 200


def test_an_agent_of_nobody_or_of_another_user_is_not_kept(world):  # noqa: F811
    app, page = world
    _, gid = allowed(page)

    def another(data):
        data["grants"]["theirs"] = {**data["grants"][gid], "id": "theirs", "user": "user:bob"}
    store.update(app.config, another)
    page.post("later", {"agents": ["theirs", "f" * 32], "came": ["theirs"]})
    assert _quiet(page) == NONE and "theirs" not in json.dumps(store.read(app.config)["quiet"])


@pytest.mark.parametrize("body", [{"agents": "g1"}, {"agents": [1]}, {"new": "yes"}, {"agents": ["x"] * 21}, {"until": 9}])
def test_a_later_of_another_shape_is_refused(world, body):  # noqa: F811
    _, page = world
    assert page.post("later", body).status_code == 400


def test_a_store_from_before_there_was_a_later_is_read(world):  # noqa: F811
    app, page = world
    _, gid = allowed(page)
    path = store.path(app.config)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data.pop("quiet", None)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    assert page.post("later", {"agents": [gid]}).status_code == 200 and _quiet(page)["agents"] == [gid]
