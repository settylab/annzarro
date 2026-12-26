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


def page_names(tab, gid):
    """``(state, [what the page calls the agent's first dataset, its second])``. Every row of the state is asked for the same names."""
    state = tab.get("state").get_json()
    names = state["dataset_names"]
    return state, [names[d] for d in next(row for row in state["grants"] if row["id"] == gid)["datasets"]]


@pytest.mark.parametrize("which", [0, 1], ids=["of its first", "of its second"])
def test_the_page_says_two_datasets_apart_whatever_waits(two, which):
    from annzarro.server.agent import activity, grants
    app, tab, given = two
    agent, gid, told, real = given_both(app, tab, given, True)
    _, before = page_names(tab, gid)
    assert len(set(before)) == 2 and not any("(" in name for name in before), "the folder that differs is said"

    def look(when):
        state, now = page_names(tab, gid)
        assert now == before, when
        for key in ("renders", "proposals", "guides"):
            assert {state["dataset_names"][row["dataset"]] for row in state[key]} <= set(before), (when, key)
        return state

    with app.app_context():
        for i in range(25):             # more than the state tells
            activity.record(app.config, user=grants.user_key(tab.user), text=f"Line {i}.", action="agent.test", dataset=real[which])
    look("Activity is of one")
    for one, key in ((1 - which, "the other"), (which, "the same")):
        drawing = ask(agent, "render", dataset=told[one], set=doc(), reason="To see.")
        assert look(f"a drawing of {key} waits")["renders"]
        ask(agent, "propose_view", dataset=told[one], set=doc(), mode="replace", description=f"Of {key}.", reason="To see.")
        look(f"a proposal of {key} waits")
        ask(agent, "propose_guide", dataset=told[one], title="Colors", controls=["plot.options"], texts=["Open it."])
        state = look(f"a guide of {key} waits")
        assert state["renders"] and state["proposals"] and state["guides"]
        ask(agent, "cancel_render", id=drawing["id"])           # one agent has few drawings waiting at a time
    older = tab.get("activity").get_json()
    assert older["records"] and {older["dataset_names"][row["dataset"]] for row in older["records"] if row.get("dataset")} <= set(before)


def test_an_answer_to_a_decision_says_the_names_of_the_state(two):
    """Two agents with one dataset each: the page tells the two apart, also where an answer has the row of one agent only."""
    app, tab, given = two
    gids = [connected(app, tab, name=name, datasets=[path])[1] for name, path in zip(("First", "Second"), given)]
    state = tab.get("state").get_json()
    rows = {row["id"]: row for row in state["grants"]}
    assert len({state["dataset_names"][rows[gid]["datasets"][0]] for gid in gids}) == 2
    for gid in gids:
        answer = tab.post(f"grants/{gid}/pause").get_json()
        assert (answer["datasets"], answer["agent_calls"]) == (rows[gid]["datasets"], rows[gid]["agent_calls"])
        # and brings the names of all of them: a dataset given now can lengthen the name of one in another agent's row
        assert answer["dataset_names"] == {path: state["dataset_names"][path] for row in state["grants"] for path in row["datasets"]}
    names = answer["dataset_names"]
    refused = tab.post(f"grants/{gids[0]}/scope", {"dataset": rows[gids[0]]["datasets"][0], "images": "on", "version": rows[gids[0]]["version"]})
    assert refused.status_code == 409 and refused.get_json()["grant"]["id"] == gids[0] and refused.get_json()["dataset_names"] == names
    assert "dataset_names" not in refused.get_json()["grant"]
    for paused in (True, False):
        everyone = tab.post("pause-all", {"paused": paused, "version": tab.get("state").get_json()["version"]}).get_json()
        assert everyone["dataset_names"] == names and len(everyone["grants"]) == 2


def test_a_decision_is_answered_while_another_tab_gives_the_agent_a_dataset(two, monkeypatch):
    """Between the look for the names and the answer the store may have one dataset more: the answer tells what it looked at."""
    from annzarro.server.agent import page_routes
    app, tab, given = two
    _, gid, _ = connected(app, tab, datasets=given[:1])
    with app.app_context():
        more = datasets.resolve(app.config, tab.user, given[1])
    names_of = page_routes._names

    def meanwhile(rows):
        found = names_of(rows)
        store.update(app.config, lambda data: data["grants"][gid]["datasets"].append(more))
        return found
    monkeypatch.setattr(page_routes, "_names", meanwhile)
    reply = tab.post(f"grants/{gid}/pause")
    assert reply.status_code == 200, reply.get_data()
    assert sorted(reply.get_json()["dataset_names"]) == sorted(reply.get_json()["datasets"]) and len(reply.get_json()["datasets"]) == 1
