"""A dataset's name leads to that dataset: for an agent that is told two which share a name, in every tool, in what waits and in the page's row."""
import pytest

from annzarro.agent import wire
from annzarro.server import access
from annzarro.server.admin import overlay
from annzarro.server.agent import datasets, store, tools
from annzarro.tests.server import agent_keys
from annzarro.tests.server.agent_helpers import upload
from annzarro.tests.server.agent_keys import Tab, connected
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_proposals import doc

ROOTS = {"the data folder first": ("data", "one"), "the data folder second": ("one", "data"), "two added folders": ("one", "two"),
         "two granted folders": ("one", "two")}


@pytest.fixture(params=list(ROOTS))
def two(request, tmp_path, monkeypatch):
    """``(app, tab, [how the page calls the first dataset, the second])``."""
    restricted = request.param == "two granted folders"
    more = {"auth": True} if restricted else {"admin_data_roots": [str(tmp_path / "more")]}
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True, "values": True, "guides": True}, **more)
    given = []
    for side in ROOTS[request.param]:
        folder = tmp_path / "data" / "lab" if side == "data" else tmp_path / ("data" if restricted else "more") / side / "lab"
        folder.mkdir(parents=True)
        make_rich_store(folder / "x.zarr", zarr2=True)
        given.append("lab/x.zarr" if side == "data" else str(folder / "x.zarr"))
        if restricted:
            access.set_restricted(app.config, "bob", True)
            access.add_grant(app.config, "bob", "dir", str(folder), actor="root")
        elif side != "data":
            overlay.update(app.config, lambda o, folder=folder: o.setdefault("data_roots", []).append(
                {"path": str(folder), "added_by": "root", "added_at": "2026-10-11T00:00:00+00:00"}))
    return app, Tab(app, "a", "bob" if restricted else None), given


def ask(agent, tool, **arguments):
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
    result = reply.get_json()["result"]
    assert not result.get("isError"), result
    return result["structuredContent"]


def given_both(app, tab, given, at_once):
    """``(agent, grant id, [the name it is told of the first, of the second], their real paths)``."""
    agent, gid, _ = connected(app, tab, datasets=given if at_once else given[:1])
    if not at_once:
        reply = tab.post(f"grants/{gid}/scope", {"dataset": given[1], "add": True, "version": tab.row(gid)["version"]})
        assert reply.status_code == 200, reply.get_data()
    with app.app_context():
        told = datasets.names(app.config, tab.user, store.read(app.config)["grants"][gid])
        real = [datasets.resolve(app.config, tab.user, path) for path in given]
    assert sorted(ask(agent, "whoami")["datasets"]) == sorted(told.values()) and len(set(told.values())) == 2
    return agent, gid, list(told.values()), real


@pytest.mark.parametrize("which", [0, 1], ids=["its first", "its second"])
@pytest.mark.parametrize("at_once", [True, False], ids=["at once", "one added"])
def test_every_tool_reads_the_dataset_of_the_name_it_was_told(two, at_once, which, monkeypatch):
    app, tab, given = two
    agent, _, names, real = given_both(app, tab, given, at_once)
    name, path = names[which], real[which]
    went, asked = [], tools._in_scope
    monkeypatch.setattr(tools, "_in_scope", lambda ctx, args: went.append(asked(ctx, args)) or went[-1])
    change = {"propose_view": {"mode": "replace", "description": "Two.", "reason": "To see."}, "render": {"reason": "To see."},
              "propose_guide": {"title": "Colors", "controls": ["plot.options"], "texts": ["Open it."]}}
    with_dataset = {tool: about.arguments for tool, about in tools.TOOLS.items() if "dataset" in about.arguments}
    assert {"describe_dataset", "render", "propose_view"} <= set(with_dataset)
    said = {}
    for tool, takes in with_dataset.items():
        went.clear()
        said[tool] = ask(agent, tool, dataset=name, **({"set": doc()} if "set" in takes else {}), **change.get(tool, {}))
        assert tool == "render" or went == [path], tool
    drawing, proposal = said["render"]["id"], said["propose_view"]["proposal"]
    said["get_proposal"], said["get_render"] = ask(agent, "get_proposal", proposal=proposal), ask(agent, "get_render", id=drawing)
    said["cancel_render"] = ask(agent, "cancel_render", id=drawing)
    said["get_guide"] = ask(agent, "get_guide", guide=said["propose_guide"]["guide"])
    told = {tool: answer["dataset"].get("name", name) if isinstance(answer["dataset"], dict) else answer["dataset"] for tool, answer in said.items() if "dataset" in answer}
    assert {"describe_dataset", "render", "get_render", "cancel_render", "plot_spec", "get_proposal", "propose_guide", "get_guide"} <= set(told)
    assert set(told.values()) == {name}, "every answer calls it what the agent does"
    state = tab.poll()          # the page is told how the grant keeps it
    with app.app_context():
        assert {datasets.resolve(app.config, tab.user, row["dataset"]) for row in [*state["renders"], *state["proposals"], *state["guides"]]} == {path}
    assert state["renders"] and state["proposals"] and state["guides"]


def test_a_guide_ends_with_its_dataset_and_does_not_pass_to_the_other_of_its_name(two):
    app, tab, given = two
    agent, gid, names, real = given_both(app, tab, given, True)
    made = ask(agent, "propose_guide", dataset=names[0], title="Colors", controls=["plot.options"], texts=["Open it."])["guide"]
    with app.app_context():
        entry = next(d for d in store.read(app.config)["grants"][gid]["datasets"] if datasets.resolve(app.config, tab.user, d) == real[0])
        def take_away(data):
            grant = data["grants"][gid]
            grant["datasets"].remove(entry)
            for kept in ("scopes", "called"):
                (grant.get(kept) or {}).pop(entry, None)
        store.update(app.config, take_away)
    assert tab.poll()["guides"] == []
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_guide", "arguments": {"guide": made}}})
    result = reply.get_json()["result"]
    assert result["isError"] and result["structuredContent"]["error"] == "not_in_scope"


def test_a_kept_view_is_told_by_the_name_of_its_dataset(two):
    app, tab, given = two
    agent, _, names, _ = given_both(app, tab, given, True)
    for name, dataset in zip(names, given):
        assert tab.put("view", upload(dataset, page=tab.load)).status_code == 200
        assert ask(agent, "get_view")["dataset"] == name


@pytest.mark.parametrize("which", [0, 1], ids=["the first", "the second"])
def test_what_the_user_sets_in_the_row_goes_to_the_dataset_of_that_line(two, which):
    app, tab, given = two
    agent, gid, names, real = given_both(app, tab, given, True)
    row = tab.row(gid)
    with app.app_context():
        line = next(d for d in row["datasets"] if datasets.resolve(app.config, tab.user, d) == real[which])
    for choice in ({"values": True}, {"images": "on"}):
        assert tab.post(f"grants/{gid}/scope", {"dataset": line, **choice, "version": tab.row(gid)["version"]}).status_code == 200
    with app.app_context():
        grant = store.read(app.config)["grants"][gid]
        for n, (name, path) in enumerate(zip(names, real)):
            entry = datasets.named_in_grant(app.config, tab.user, grant, name)
            assert datasets.resolve(app.config, tab.user, entry) == path
            assert datasets.values_allowed(app.config, grant, entry) is (n == which)
            assert grant["scopes"][entry]["images"] == ("on" if n == which else "ask")
    told = ask(agent, "whoami")["scopes"]
    assert {name: scope["values"] for name, scope in told.items()} == {name: n == which for n, name in enumerate(names)}
    shown = tab.row(gid)["scopes"]
    assert [shown[d]["values"] for d in tab.row(gid)["datasets"]].count(True) == 1 and shown[line]["values"] is True


@pytest.mark.parametrize("which", [0, 1], ids=["the first", "the second"])
def test_the_sentence_that_asks_for_values_names_the_dataset_as_the_agent_does(two, which):
    app, tab, given = two
    agent, _, names, _ = given_both(app, tab, given, True)
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "render", "arguments": {"dataset": names[which], "set": doc(), "reason": "To see.", "formats": ["svg"]}}})
    said = reply.get_json()["result"]["structuredContent"]
    assert said["error"] == "values_scope_needed" and f"Values for {names[which]}. " in said["message"]
