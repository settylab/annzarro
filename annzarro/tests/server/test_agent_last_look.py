"""An answer that is ready is given only where the agent may still have it: the user pressed, or a right ended, while the tool worked."""
import os

import pytest

from annzarro.agent import wire
from annzarro.server import access
from annzarro.server.auth import AuthManager
from annzarro.server.agent import activity, grants, guides, proposals, renders, store, tools
from annzarro.tests.server import agent_keys
from annzarro.tests.server.agent_keys import Tab, connected
from annzarro.tests.server.test_agent_every_dataset import (ask, decide, granted_folders, make, no_kept_walk,  # noqa: F401
                                                           reads, take_away)
from annzarro.tests.server.test_agent_proposals import doc

AGENT = {"connections": True, "every_dataset": True, "values": True, "guides": True, "max_level": "change"}


@pytest.fixture(params=["owner", "signed in"])
def site(request, tmp_path, monkeypatch):
    auth = request.param == "signed in"
    app, clock = agent_keys.world(tmp_path, monkeypatch, auth=auth, agent=dict(AGENT))
    return app, clock, Tab(app, "a", "alice" if auth else None)


@pytest.fixture
def meanwhile(monkeypatch):
    """``meanwhile(press)``: ``press()`` happens once, when the next tool has done its work and nothing of its answer is sent yet."""
    real, waiting = tools.call, []

    def call(ctx, name, args):
        try:
            return real(ctx, name, args)
        finally:
            while waiting:
                waiting.pop()()
    monkeypatch.setattr(tools, "call", call)
    return waiting.append


def said(app, user):
    """What Activity says the agent was told."""
    return [r["text"] for r in activity.of(app.config, user, limit=50)[0] if any(word in r["text"] for word in (" described ", " specified ", " listed ", " checked ", " looked "))]


def values(tab, gid, dataset, on):
    assert decide(tab, gid, "scope", dataset=dataset, values=on).status_code == 200


def raw(agent, tool, **arguments):
    return agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})


LESS = {
    "paused": (lambda tab, gid, clock: decide(tab, gid, "pause"), "paused"),
    "all paused": (lambda tab, gid, clock: tab.post("pause-all"), "paused"),
    "Values off": (lambda tab, gid, clock: decide(tab, gid, "scope", dataset="a.zarr", values=False), "rights_changed"),
    "the view off": (lambda tab, gid, clock: decide(tab, gid, "scope", see_view=False), "rights_changed"),
    "Images off": (lambda tab, gid, clock: decide(tab, gid, "scope", dataset="a.zarr", images="off"), "rights_changed"),
    "Values off for the site": (lambda tab, gid, clock: tab.app.config["agent"].update(values=False), "rights_changed"),
    "taken away": (lambda tab, gid, clock: take_away(tab, gid, "a.zarr"), "not_in_scope"),
}


@pytest.mark.parametrize("what", LESS)
@pytest.mark.parametrize("tool", ["plot_spec", "describe_dataset", "whoami"])
def test_a_right_that_ended_while_the_tool_worked_keeps_the_answer_back(site, meanwhile, tool, what):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab)
    values(tab, gid, "a.zarr", True)
    press, code = LESS[what]
    args = {"plot_spec": {"dataset": "a.zarr", "set": doc()}, "describe_dataset": {"dataset": "a.zarr"}, "whoami": {}}[tool]
    assert isinstance(ask(agent, tool, **args), dict)
    before = len(said(app, grants.user_key(tab.user)))
    meanwhile(lambda: press(tab, gid, clock))
    reply = raw(agent, tool, **args)
    result = reply.get_json()["result"]
    assert result["isError"] and result["structuredContent"]["error"] == code
    assert set(result["structuredContent"]) <= {"error", "message"} and "a.zarr" not in reply.get_data(as_text=True)
    assert len(said(app, grants.user_key(tab.user))) == before, "Activity does not say the agent was told what it was not"


@pytest.mark.parametrize("tool", ["plot_spec", "whoami"])
def test_an_agent_that_was_revoked_meanwhile_gets_what_its_next_call_gets(site, meanwhile, tool):
    app, _, tab = site
    agent, gid, _ = connected(app, tab)
    args = {"dataset": "a.zarr", "set": doc()} if tool == "plot_spec" else {}
    meanwhile(lambda: decide(tab, gid, "revoke"))
    reply = raw(agent, tool, **args)
    after = raw(agent, tool, **args)
    assert reply.status_code == after.status_code == 401 and reply.get_json() == after.get_json()


def test_a_new_password_meanwhile_ends_the_answer(tmp_path, monkeypatch, meanwhile):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent=dict(AGENT))
    tab = Tab(app, "a", "alice")
    agent, _, _ = connected(app, tab)
    meanwhile(lambda: AuthManager(user_file=app.config["user_file"]).set_password("alice", "another-password-1"))
    assert raw(agent, "describe_dataset", dataset="a.zarr").status_code == 401


@pytest.mark.parametrize("end", ["switched off", "seven days", "kept out", "not offered any more"])
@pytest.mark.parametrize("tool", ["describe_dataset", "whoami"])
def test_the_rule_that_ended_meanwhile(site, meanwhile, tool, end):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert reads(agent, "b.zarr") is True
    press = {"switched off": lambda: decide(tab, gid, "every", every=False), "seven days": lambda: clock.on(7 * 86400 - 3600 * 24),
             "kept out": lambda: take_away(tab, gid, tab.row(gid)["every"]["read"][0]),
             "not offered any more": lambda: app.config["agent"].update(every_dataset=False)}[end]
    if end == "seven days":
        clock.on(86400)          # within the days an unused agent is kept
    meanwhile(press)
    told = ask(agent, tool, **({"dataset": "b.zarr"} if tool == "describe_dataset" else {}))
    assert told in ("not_in_scope", "rights_changed")


@pytest.mark.parametrize("tool", ["describe_dataset", "whoami"])
def test_a_folder_taken_back_from_a_restricted_user_meanwhile(granted_folders, meanwhile, tool):  # noqa: F811
    app, tab, paths, _, take_back = granted_folders
    agent, _, _ = connected(app, tab, datasets=paths[:1])
    [name] = ask(agent, "whoami")["datasets"]
    meanwhile(lambda: take_back(paths[0]))
    assert ask(agent, tool, **({"dataset": name} if tool == "describe_dataset" else {})) == "not_in_scope"


def test_a_user_who_is_restricted_meanwhile(tmp_path, monkeypatch, meanwhile):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent=dict(AGENT))
    tab = Tab(app, "a", "bob")
    agent, _, _ = connected(app, tab)
    meanwhile(lambda: access.set_restricted(app.config, "bob", True))
    assert ask(agent, "describe_dataset", dataset="a.zarr") == "not_in_scope"


# ---- what is no less ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", ["another taken away", "Values of another off", "Values on", "the level", "nothing"])
def test_a_change_that_is_not_about_the_answer_lets_it_go(site, meanwhile, change):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=["a.zarr", "b.zarr"])
    values(tab, gid, "b.zarr", True)
    meanwhile({"another taken away": lambda: take_away(tab, gid, "b.zarr"), "Values of another off": lambda: values(tab, gid, "b.zarr", False),
               "Values on": lambda: values(tab, gid, "a.zarr", True), "the level": lambda: decide(tab, gid, "level", level="change", page=tab.page),
               "nothing": lambda: None}[change])
    assert ask(agent, "describe_dataset", dataset="a.zarr")["dataset"] == "a.zarr"
    assert " described " in said(app, grants.user_key(tab.user))[0]


def test_a_dataset_that_was_gone_before_does_not_keep_the_list_back(site, meanwhile):
    app, _, tab = site
    agent, _, _ = connected(app, tab, datasets=["a.zarr", "b.zarr"])
    os.rename(os.path.join(app.config["data_dir"], "b.zarr"), os.path.join(app.config["data_dir"], "moved"))
    meanwhile(lambda: None)
    assert "b.zarr" in ask(agent, "whoami")["unusable"]


# ---- what a tool made, and answers that are no tool's answer ------------------------------------------------------------------------

@pytest.mark.parametrize("press, drawing", [("paused", "declined"), ("taken away", "declined"), ("Values off", "cancelled")])
def test_nothing_the_agent_made_waits_for_the_user_when_its_answer_was_kept_back(site, meanwhile, press, drawing):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab)
    user = grants.user_key(tab.user)
    calls = {"propose_view": {"set": doc(), "mode": "replace", "description": "d", "reason": "r"}, "render": {"set": doc()},
             "propose_guide": {"title": "t", "controls": ["plot.options"], "texts": ["x"]}}
    values(tab, gid, "a.zarr", True)
    for tool, args in calls.items():
        meanwhile(lambda: LESS[press][0](tab, gid, clock))
        assert ask(agent, tool, dataset="a.zarr", **args) == LESS[press][1], tool
        if press == "paused":
            assert decide(tab, gid, "resume").status_code == 200
        elif press == "Values off":
            values(tab, gid, "a.zarr", True)
        else:
            assert decide(tab, gid, "scope", dataset="a.zarr", add=True).status_code == 200
    made = [*proposals.read(app.config)["proposals"].values(), *renders.read(app.config)["requests"].values(), *guides.current(app.config, user)["guides"].values()]
    assert [r["status"] for r in made] == ["withdrawn", drawing, "withdrawn"]


def test_a_refusal_is_kept_back_as_an_answer_is(site, meanwhile):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab)
    assert ask(agent, "check_panel_set", dataset="a.zarr", set="nobodys") == "set_not_found"
    meanwhile(lambda: decide(tab, gid, "pause"))
    reply = raw(agent, "check_panel_set", dataset="a.zarr", set="nobodys").get_json()["result"]["structuredContent"]
    assert reply["error"] == "paused" and "sets" not in reply


@pytest.mark.parametrize("press, fmt, code", [("revoke", "png", None), ("pause", "png", "paused"), ("Images off", "png", "rights_changed"), ("Values off", "png", "rights_changed"),
                                              ("Values off", "svg", "rights_changed"), ("taken away", "svg", "not_in_scope")])
def test_a_figure_is_kept_back_too(site, monkeypatch, press, fmt, code):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab)
    from annzarro.server.agent import render_tools
    values(tab, gid, "a.zarr", True)
    rid = ask(agent, "render", dataset="a.zarr", set=doc(), formats=[fmt])["id"]

    def read(*args):
        reply = LESS[press][0](tab, gid, clock) if press in LESS else decide(tab, gid, press)
        assert reply.status_code == 200
        return "image/png", b"FIGURE"
    monkeypatch.setattr(render_tools, "read_resource", read)
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": f"annzarro-render://{rid}/p0.{fmt}"}})
    assert "contents" not in reply.get_data(as_text=True)
    assert reply.status_code == 401 if code is None else reply.get_json()["error"]["message"] == code


def test_every_tool_says_what_its_answer_is_about():
    """By the dataset, the proposal, the guide or the drawing it names; a new tool that names none of them needs a decision here."""
    named = {"dataset", "proposal", "guide", "id"}
    assert {name for name, tool in tools.TOOLS.items() if not named & set(tool.arguments)} == {"pair", "whoami", "get_view", "panel_schema"}


@pytest.mark.parametrize("tool", ["get_proposal", "get_guide", "get_render"])
def test_what_became_of_it_is_about_its_dataset(site, meanwhile, tool):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=["a.zarr", "b.zarr"])
    if tool == "get_proposal":
        args = {"proposal": ask(agent, "propose_view", dataset="a.zarr", set=doc(), mode="replace", description="d", reason="r")["proposal"]}
    elif tool == "get_guide":
        made = ask(agent, "propose_guide", dataset="a.zarr", title="t", controls=["plot.options"], texts=["x"])
        args = {"guide": made["guide"]}
    else:
        args = {"id": ask(agent, "render", dataset="a.zarr", set=doc())["id"]}
    meanwhile(lambda: take_away(tab, gid, "b.zarr"))
    assert isinstance(ask(agent, tool, **args), dict), "b.zarr is not what it is about"
    meanwhile(lambda: take_away(tab, gid, "a.zarr"))
    assert ask(agent, tool, **args) == "not_in_scope"


def test_the_store_that_cannot_be_read_gives_nothing(site, meanwhile):
    app, _, tab = site
    agent, _, _ = connected(app, tab)
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def cut():
        with open(store.path(app.config), "w", encoding="utf-8") as f:
            f.write('{"grants": {"x')
    meanwhile(cut)
    reply = raw(agent, "describe_dataset", dataset="a.zarr")
    assert reply.status_code >= 400 and "n_obs" not in reply.get_data(as_text=True)
