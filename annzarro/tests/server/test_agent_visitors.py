"""Visitors of a server without sign-in (``agent.visitors``; contract 0.10.0: 3.2, 15 rule 8, the server's half of T15 (b) and (c)): off it is
absent; on, each visitor has agents of their own and nothing of anybody else's, another site's page gets nothing, and the places come free."""
import json
import os
import re

import pytest

from annzarro.agent import wire
from annzarro.server import agent as agent_package
from annzarro.server.agent import activity, grants, guides, levels, limits, owner, pages, proposals, renders, store, tools, views, visitor_routes, visitors
from annzarro.server.policy import REGISTRY, agents as settings
from annzarro.tests.server.agent_helpers import OTHER_SITE, make_agent_app, upload
from annzarro.tests.server.agent_keys import API, Agent, Tab, Visitor, connected, world
from annzarro.tests.server.route_reach import agent_rules, concrete, guard_kind
from annzarro.tests.server.test_agent_proposals import doc

ON = {"connections": True, "visitors": True}
FAR = {"environ_overrides": {"REMOTE_ADDR": "192.0.2.7"}}
HOUR = 3600


@pytest.fixture
def made(tmp_path, monkeypatch):
    limits.reset()
    app, clock = world(tmp_path, monkeypatch, agent=dict(ON))
    return app, clock


def held(app):
    return set(store.read(app.config).get("visitors", {}))


def answer(tab):
    """Everything of ``GET state``, and its tag, as the page gets it."""
    reply = tab.state()
    assert reply.status_code == 200, reply.get_data()
    return reply.get_data(), reply.headers["ETag"], tab.get("activity").get_data()


# ---- off, the default ------------------------------------------------------------------------------------------------------------------

def test_it_is_off_unless_an_administrator_turns_it_on():
    key = REGISTRY.get("agent.visitors")
    assert key.default is False and key.scope == "config" and key.restart
    assert not settings.visitors_on({"agent": {"connections": True}})
    assert not settings.visitors_on({"agent": {**ON, "visitors": "yes please"}}), "what is no clear yes is none"
    assert settings.visitors_on({"agent": ON}) and not settings.visitors_on({"agent": ON, "auth_enabled": True})


@pytest.mark.parametrize("auth, agent", [(False, {"connections": True}), (True, ON)])
def test_off_nothing_of_it_answers_and_nothing_is_said(tmp_path, auth, agent):
    app = make_agent_app(tmp_path, auth=auth, agent=dict(agent))
    assert not [r.rule for r in agent_rules(app) if "visitor" in r.rule and not r.rule.endswith("/revoke-visitors")], "no way in; the owner's stop is there and finds nobody"
    client, secret = app.test_client(), {wire.VISITOR_HEADER: "azvis_" + "A" * 22}
    for method, path in (("get", "state"), ("post", "prompt"), ("post", "requests"), ("get", "activity")):
        for where in ({}, FAR):
            bare = getattr(client, method)(API + path, **where)
            sent = getattr(client, method)(API + path, headers=secret, **where)
            assert (sent.status_code, sent.get_data()) == (bare.status_code, bare.get_data())
            assert sent.status_code in (401, 403)
    assert client.post(API + "visitor").status_code in (404, 405)
    assert "visitor" not in client.get(API + "hello").get_data(as_text=True)
    assert not os.path.exists(store.path(app.config)) or "visitor" not in open(store.path(app.config), encoding="utf-8").read()


def test_off_the_owner_is_told_nothing_of_it_either(tmp_path, monkeypatch):
    app, _ = world(tmp_path, monkeypatch)
    assert "visitor" not in Tab(app, "a").state().get_data(as_text=True)


def test_turned_off_again_every_visitors_agent_is_over(made, tmp_path):
    app, clock = made
    visitor, tab = Visitor(app, "b"), Tab(app, "a")
    agent, gid, _ = connected(app, visitor)
    own, _, _ = connected(app, tab, "Own")
    off = make_agent_app(tmp_path, state_dir=app.config["state_dir"])
    agent.app = own.app = off
    assert agent.tool("whoami") == (401, "ended") and own.tool("whoami")[0] == 200
    data = store.read(off.config)
    assert "visitors" not in data and "visitors_left" not in data and data["grants"][gid]["ended_by"] == "visitor_left"


def test_a_start_with_it_on_says_so_once(tmp_path, monkeypatch):
    said = []
    for module in (visitor_routes, agent_package):
        monkeypatch.setattr(module.logger, "warning", lambda text, *args: said.append(text))
    make_agent_app(tmp_path / "on", agent=dict(ON))
    assert said.count(visitor_routes.STARTED) == 1 and not any(agent_package.NO_SIGN_IN in text for text in said), "that only an unlocked tab has agents is not so here"
    said.clear()
    make_agent_app(tmp_path / "off")
    assert said == [agent_package.NO_SIGN_IN + agent_package.UNLOCK]


# ---- a visitor and their agent ------------------------------------------------------------------------------------------------------------

def test_a_visitor_connects_an_agent_over_plain_http_from_another_computer(made):
    app, clock = made
    reply = app.test_client().post(API + "visitor", **FAR)
    visitor = Visitor(app, "b", secret=reply.get_json()["visitor"])
    assert re.fullmatch(r"azvis_[A-Za-z0-9_-]{22}", visitor.secret) and reply.headers["Cache-Control"] == "no-store"
    assert visitor.state(**FAR).status_code == 200
    agent, gid, _ = connected(app, visitor)
    assert agent.tool("whoami") == (200, None) and agent.tool("describe_dataset", dataset="a.zarr") == (200, None)
    state = visitor.poll()
    assert [g["id"] for g in state["grants"]] == [gid] and state["visitor"] is True and state["owner_warning"] is False
    assert "owner" not in state


def test_the_secret_itself_is_kept_nowhere(made):
    app, clock = made
    visitor = Visitor(app, "b")
    connected(app, visitor)
    for folder, _, names in os.walk(app.config["state_dir"]):
        for name in names:
            with open(os.path.join(folder, name), "rb") as f:
                assert visitor.secret.encode() not in f.read(), name


def test_the_owner_token_stays_refused_over_plain_http_and_is_ended(made):
    app, clock = made
    tab = Tab(app, "a")
    reply = tab.state(**FAR)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})
    assert tab.state().status_code == 403


def test_the_owner_token_wins_and_one_that_ended_makes_nobody_a_visitor(made):
    app, clock = made
    tab, visitor = Tab(app, "a"), Visitor(app, "b")
    both = {**tab.headers, **visitor.headers}
    assert "visitor" not in visitor.get("state", headers=both).get_json()
    owner.lock(app.config)
    reply = visitor.get("state", headers=both)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "locked"})


# ---- what is whose ------------------------------------------------------------------------------------------------------------------------

def test_a_visitor_cannot_see_use_count_or_end_anothers_agent(made):
    """Every route that names a grant, by a stranger for each kind of owner: not found, and nothing changed."""
    app, clock = made
    tab, first, second = Tab(app, "a"), Visitor(app, "b"), Visitor(app, "c")
    for mine, others in ((first, (second, tab)), (tab, (first, second)), (second, (first, tab))):
        agent, gid, _ = connected(app, mine, f"Agent of {mine.page[0]}")
        version = mine.row(gid)["version"]
        before = json.dumps(store.read(app.config)["grants"][gid], sort_keys=True)
        for other in others:
            assert gid not in other.state().get_data(as_text=True) and gid not in other.get("activity").get_data(as_text=True)
            for path, body in (("allow", {"datasets": ["b.zarr"], "page": other.page}), ("deny", {}), ("revoke", {}), ("pause", {}), ("resume", {}),
                               ("scope", {"dataset": "a.zarr", "values": True}), ("scope", {"dataset": "b.zarr", "add": True}), ("scope", {"see_view": False}),
                               ("level", {"level": "add", "page": other.page}), ("page", {"page": other.page})):
                reply = other.post(f"grants/{gid}/{path}", {**body, "version": version})
                assert (reply.status_code, reply.get_json()["error"]) == (404, "not_found"), (path, reply.get_json())
            agent_of_other, invite = Agent(app, "New"), other.prompt()
            reply = other.paste(agent_of_other.code(invite), replaces=gid)
            assert (reply.status_code, reply.get_json()["error"]) == (404, "not_found")
            assert other.post("pause-all", {"paused": True}).status_code == 200 and other.post("revoke-all").get_json()["revoked"] == 0
            other.post("pause-all", {"paused": False, "version": other.poll()["version"]})
        assert json.dumps(store.read(app.config)["grants"][gid], sort_keys=True) == before and agent.tool("whoami") == (200, None)
        mine.post(f"grants/{gid}/revoke")


def test_five_agents_of_one_leave_five_places_for_the_next(made):
    app, clock = made
    tab, first, second = Tab(app, "a"), Visitor(app, "b"), Visitor(app, "c")
    for mine in (first, second, tab):
        for n in range(grants.MAX_AGENTS):
            connected(app, mine, f"Agent {n}")
        reply = mine.paste(Agent(app).code(mine.prompt()))
        assert (reply.status_code, reply.get_json()["error"]) == (403, "too_many_agents")


def test_a_code_made_with_anothers_invitation_collects_nothing(made):
    app, clock = made
    first, second = Visitor(app, "b"), Visitor(app, "c")
    agent, invite = Agent(app), first.prompt()
    second.prompt()
    assert second.paste(agent.code(invite)).status_code == 200
    assert agent.collect(invite)["status"] == "waiting"


GUIDE = {"dataset": "a.zarr", "title": "Colors", "controls": ["plot.options"], "texts": ["Open it."]}


def test_an_agents_proposal_drawing_and_view_are_its_visitors_alone(made):
    app, clock = made
    first, second, tab = Visitor(app, "b"), Visitor(app, "c"), Tab(app, "a")
    agent, gid, _ = connected(app, first)
    strangers = [(agent2, page) for page in (second, tab) for agent2, _, _ in [connected(app, page, "Other")]]

    def call(who, name, **arguments):
        said = who.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        return said.get_json()["result"]["structuredContent"]
    pid = call(agent, "propose_view", dataset="a.zarr", set=doc(), mode="replace", description="One plot.", reason="To compare.")["proposal"]
    rid = call(agent, "render", dataset="a.zarr", set=doc(), reason="To look.")["id"]
    assert first.put("view", upload(page=first.load, dormant=3)).status_code == 200
    assert first.get(f"proposals/{pid}").status_code == first.get(f"renders/{rid}").status_code == 200
    assert call(agent, "get_view")["dormant"] == 3
    for other, page in strangers:
        for path in (f"proposals/{pid}", f"renders/{rid}"):
            assert page.get(path).status_code == 404
        for path in (f"proposals/{pid}/decline", f"renders/{rid}/decline", f"renders/{rid}/cancel", f"renders/{rid}/consent"):
            assert page.post(path).status_code == 404, path
        assert call(other, "get_view")["view"] is None and "error" in call(other, "get_proposal", proposal=pid) and "error" in call(other, "get_render", id=rid)
    assert proposals.read(app.config)["proposals"][pid]["status"] == "pending"


def test_an_agents_guide_is_its_visitors_alone(made):
    app, clock = made
    app.config["agent"]["guides"] = True
    first, second, tab = Visitor(app, "b"), Visitor(app, "c"), Tab(app, "a")
    agent, _, _ = connected(app, first)
    assert agent.tool("propose_guide", **GUIDE) == (200, None)
    [card] = first.poll()["guides"]
    for page in (second, tab):
        other, _, _ = connected(app, page, "Other")
        assert page.poll()["guides"] == [] and other.tool("get_guide", guide=card["id"])[1] == "not_found"
        for op, body in (("start", {"page": "0123456789abcdef"}), ("decline", {}), ("end", {"page": "0123456789abcdef", "done": True})):
            assert page.post(f"guides/{card['id']}/{op}", body).status_code == 404, op
    assert [g["status"] for g in first.poll()["guides"]] == ["waiting"]
    assert first.post(f"guides/{card['id']}/decline", {}).status_code == 200


def test_a_visitors_later_is_about_their_own_agents_alone(made):
    app, _ = made
    tab, visitor, other = Tab(app, "a"), Visitor(app, "b"), Visitor(app, "c")
    ids = [connected(app, who)[1] for who in (tab, visitor, other)]
    everybodys = {"agents": ids, "came": ids, "new": True}

    def quiet_of(who):
        return who.state().get_json()["quiet"]
    assert visitor.post("later", everybodys).status_code == 200
    assert quiet_of(visitor) == {"agents": [ids[1]], "came": [ids[1]], "new": True}
    assert quiet_of(tab) == quiet_of(other) == {"agents": [], "came": [], "new": False}, "nobody else's notice is held back"
    assert tab.post("later", everybodys).status_code == 200 and quiet_of(tab) == {"agents": [ids[0]], "came": [ids[0]], "new": True}
    assert other.delete("later").status_code == 200
    assert quiet_of(visitor)["new"] and quiet_of(tab)["new"], "nor told of again"


def test_nothing_of_a_pasted_request_shows_in_another_page(made):
    """T15 (c): byte for byte, before, while it waits, when its agent came and after it ended, with the tags and the activity."""
    app, clock = made
    tab, first, again, second = Tab(app, "a"), Visitor(app, "b"), None, Visitor(app, "c")
    again = Visitor(app, "d", secret=first.secret)
    others = (tab, second)

    def answer(page):          # the owner's number of visitors' agents is meant to move; nothing else of the answer does
        body, tag, records = answer_of(page)
        if page is not tab:
            return body, tag, records
        said = json.loads(body)
        numbers.append(said.pop("visitors_agents"))
        return said, records
    numbers, answer_of = [], globals()["answer"]
    for page in (first, again, *others):
        page.poll()
    before, beside = [answer(p) for p in others], answer(again)
    agent, invite = Agent(app), first.prompt()
    gid = first.paste(agent.code(invite)).get_json()["id"]
    assert [answer(p) for p in others] == before and answer(again) == beside, "while it waits"
    assert first.post(f"grants/{gid}/deny").status_code == 200
    assert [answer(p) for p in others] == before, "after it ended"
    came, _, _ = connected(app, first, "Second")
    came.tool("whoami")
    assert [answer(p) for p in others] == before, "an agent of another user"
    assert numbers == [0, 1, 0, 1]


@pytest.mark.parametrize("over", ["page_gone", "request_timeout"])
def test_a_request_that_ends_by_itself_moves_no_version(made, over):
    app, clock = made
    first, second = Visitor(app, "b"), Visitor(app, "c")
    first.poll()
    agent, invite = Agent(app), first.prompt()
    first.paste(agent.code(invite))
    version, other = first.poll()["version"], second.poll()["version"]
    if over == "page_gone":
        first.bye()
    clock.on(40 if over == "page_gone" else 601)
    assert agent.collect(invite) == {"status": "ended", "why": {"page_gone": "page_closed", "request_timeout": "not_collected"}[over]}
    assert (first.poll()["version"], second.poll()["version"]) == (version, other)


# ---- not a visitor's ------------------------------------------------------------------------------------------------------------------------

FOR_VISITORS = {"state", "grant_allow", "grant_deny", "grant_revoke", "grant_pause", "grant_resume", "grant_scope", "grant_level", "pause_all", "revoke_all",
                "view_put", "activity", "prompt", "request_paste", "grant_page", "page_bye", "stage",
                "guide_start", "guide_decline", "guide_end",          # of the visitor's own agents, as their proposals are
                "later", "later_end"}          # about their own notice; it gives nothing


def test_every_page_route_is_decided_on_and_the_owners_are_refused(made):
    """A new page route fails here until somebody says whether it is a visitor's."""
    app, clock = made
    tab, visitor = Tab(app, "a"), Visitor(app, "b")
    reached = set()
    for rule in agent_rules(app):
        if guard_kind(app, rule) != "page":
            continue
        name = rule.endpoint.split(".")[1]
        if app.view_functions[rule.endpoint]._annzarro_visitors:
            reached.add(name)
            continue
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            reply = visitor.client.open(concrete(rule), method=method, headers=visitor.headers, json={})
            assert (reply.status_code, reply.get_json()) == (403, {"error": "owner_only"}), name
    assert {n for n in reached if not n.startswith(("render", "proposal"))} == FOR_VISITORS
    assert tab.state().status_code == 200, "the owner's page is still unlocked"


def test_a_visitor_is_told_no_more_of_the_computer_than_any_page(made):
    app, clock = made
    mine, theirs = (page.poll()["policy"]["reach"] for page in (Tab(app, "a"), Visitor(app, "b")))
    assert mine["machine"] and (theirs["machine"], theirs["elsewhere"], theirs["program"], theirs["local_connect"]) == (None, None, None, False)


def test_an_agent_of_this_computer_asks_the_owner_and_no_visitor(made):
    app, clock = made
    visitor = Visitor(app, "b")
    store.update(app.config, lambda data: grants.create(data, grants.OWNER, "Local", "127.0.0.1", clock(), via="local") and None)
    assert visitor.poll()["grants"] == [] and len(Tab(app, "a").poll()["grants"]) == 1


def test_a_visitors_agent_reads_nothing_that_a_page_without_proof_is_not_served(made):
    """T15 (b): what is answered for a dataset is answered to a bare page too, and what no page is served, the agent cannot be given."""
    app, clock = made
    visitor, bare = Visitor(app, "b"), app.test_client()
    outside = os.path.join(os.path.dirname(app.config["data_dir"]), "outside.zarr")
    os.makedirs(outside)
    for wanted in (outside, "../outside.zarr", "missing.zarr"):
        assert visitor.paste(Agent(app).code(visitor.prompt()), datasets=[wanted]).status_code == 400
    agent, gid, _ = connected(app, visitor)
    read = [name for name, tool in tools.TOOLS.items() if "dataset" in tool.arguments and set(tool.required) <= {"dataset"}]
    assert "describe_dataset" in read
    for name in read:
        for dataset, good in (("a.zarr", True), ("b.zarr", False), (outside, False)):
            status, error = agent.tool(name, dataset=dataset)
            assert status == 200 and (error in (None, "set_not_found")) == good, (name, dataset, error)      # the dataset has no set of its own
    info = bare.get("/api/v1/data/info", query_string={"dataset_path": os.path.join(app.config["data_dir"], "a.zarr")})
    assert info.status_code == 200, info.get_data()


# ---- another site's page ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("headers", [{"Origin": OTHER_SITE}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                                     {"Origin": "null"}, {"Referer": OTHER_SITE + "/x"}, {"Host": "rebound.example"}])
def test_a_page_of_another_origin_gets_nothing(made, headers):
    app, clock = made
    visitor = Visitor(app, "b")
    _, gid, _ = connected(app, visitor)
    before = json.dumps(store.read(app.config), sort_keys=True)
    for method, path in (("post", "visitor"), ("get", "state"), ("post", "prompt"), ("post", f"grants/{gid}/revoke"), ("post", "revoke-all")):
        reply = getattr(visitor.client, method)(API + path, headers={**visitor.headers, **headers}, **({"json": {}} if method == "post" else {}))
        assert reply.status_code in (400, 403), (path, reply.status_code)
        assert "azvis_" not in reply.get_data(as_text=True) and "Access-Control-Allow-Origin" not in reply.headers
    assert json.dumps(store.read(app.config), sort_keys=True) == before


@pytest.mark.parametrize("secret", ["", "azvis_", "azvis_" + "A" * 22, "azvis_" + "A" * 21 + "\u00e9", "azown_" + "A" * 43])
def test_a_wrong_secret_is_a_locked_page_and_writes_nothing(made, secret):
    app, clock = made
    Visitor(app, "b")
    before = os.stat(store.path(app.config)).st_mtime_ns
    reply = app.test_client().get(API + "state", headers={wire.VISITOR_HEADER: secret})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "locked"})
    assert os.stat(store.path(app.config)).st_mtime_ns == before


# ---- the places and the 12 hours ---------------------------------------------------------------------------------------------------------------

@pytest.fixture
def three(tmp_path, monkeypatch):
    limits.reset()
    return world(tmp_path, monkeypatch, agent={**ON, "max_visitors": 3})


def test_one_without_an_agent_makes_room_and_where_all_have_one_the_next_is_refused(three):
    app, clock = three
    first = Visitor(app, "a")
    agent, _, _ = connected(app, first)
    idle = Visitor(app, "b")
    clock.on(1)
    other = Visitor(app, "c")
    connected(app, other)
    last = Visitor(app, "d")
    assert idle.state().status_code == 403 and held(app) == {first.key, other.key, last.key}
    connected(app, last)
    before = json.dumps(store.read(app.config), sort_keys=True)
    reply = app.test_client().post(API + "visitor")
    assert (reply.status_code, reply.get_json()) == (403, {"error": "too_many_visitors"})
    assert json.dumps(store.read(app.config), sort_keys=True) == before and agent.tool("whoami") == (200, None)
    last.post("revoke-all")
    assert Visitor(app, "e").state().status_code == 200


def test_a_flood_of_new_visitors_does_not_put_out_who_is_at_it(three):
    """Whoever asks for places and does nothing more takes them from each other, not from an open page or a request that waits."""
    app, clock = three
    reading, asking = Visitor(app, "a"), Visitor(app, "b")
    reading.poll()
    agent, invite = Agent(app), asking.prompt()
    asking.paste(agent.code(invite))
    for _ in range(20):
        clock.on(1)
        assert app.test_client().post(API + "visitor").status_code == 200
    assert reading.state().status_code == 200 and agent.collect(invite)["status"] == "allowed"


def test_pasted_requests_alone_hold_no_place(three):
    """A paste costs nothing. Were it to hold a place, pasting again every ten minutes would keep everybody out."""
    app, clock = three
    for page in "abc":
        visitor = Visitor(app, page)
        visitor.paste(Agent(app).code(visitor.prompt()))
    new = Visitor(app, "d")
    assert new.state().status_code == 200 and len(held(app)) == 3


def test_places_taken_and_left_come_free_after_twelve_hours_without_anybodys_doing(three):
    app, clock = three
    agents = [connected(app, Visitor(app, page))[0] for page in "abc"]
    clock.on(12 * HOUR - 1)
    for agent in agents:
        assert agent.tool("whoami") == (200, None)
    assert app.test_client().post(API + "visitor").status_code == 403, "its agents' work keeps no visitor"
    clock.on(1)
    assert Visitor(app, "d").state().status_code == 200 and len(held(app)) == 1


def test_a_visitor_and_the_agents_end_twelve_hours_after_the_last_page(made):
    app, clock = made
    visitor = Visitor(app, "b")
    agent, gid, invite = connected(app, visitor)
    for _ in range(20):
        clock.on(HOUR)
        assert visitor.state().status_code == 200
    clock.on(12 * HOUR - 1)
    assert agent.tool("whoami") == (200, None)
    clock.on(1)
    assert agent.tool("whoami") == (401, "ended") and agent.collect(invite) == {"status": "ended", "why": "visitor_left"}
    assert visitor.state().get_json() == {"error": "locked"}
    Visitor(app, "c")
    data = store.read(app.config)
    assert visitor.key not in json.dumps([data["visitors"], data["invitations"], data["paused"], data["decided"]])
    assert data["grants"][gid]["ended_by"] == "visitor_left" and agent.collect(invite)["why"] == "visitor_left"
    clock.on(7 * 24 * HOUR)
    Visitor(app, "d")
    assert gid not in store.read(app.config)["grants"]


@pytest.mark.parametrize("end", ["the stay is over", "the place is taken", "visitors are off"])
def test_no_later_is_kept_of_a_visitor_who_is_gone(three, tmp_path, end):
    app, clock = three
    tab, visitor, bare = Tab(app, "a"), Visitor(app, "b"), Visitor(app, "c")
    (agent, gid, _), (_, own, _) = connected(app, visitor), connected(app, tab, "Own")
    for who, named in ((tab, [own]), (visitor, [gid]), (bare, [])):
        assert who.post("later", {"agents": named, "came": named, "new": True}).status_code == 200
    assert set(store.read(app.config)["quiet"]) == {grants.OWNER, visitor.key, bare.key}
    if end == "the stay is over":
        clock.on(12 * HOUR)
        Visitor(app, "d")
    elif end == "the place is taken":
        visitor.post("revoke-all")          # who has an agent keeps the place
        for page in ("d", "e", "f"):
            clock.on(1)
            assert Visitor(app, page).state().status_code == 200
    else:
        agent.app = app = make_agent_app(tmp_path, state_dir=app.config["state_dir"])
        assert agent.tool("whoami") == (401, "ended")
    assert not held(app) & {visitor.key, bare.key}
    assert set(store.read(app.config)["quiet"]) == {grants.OWNER}, "the owner's own stays"


def test_what_a_visitor_left_behind_is_removed_and_nobody_elses(made):
    app, clock = made
    app.config["agent"]["guides"] = True
    tab, gone = Tab(app, "a"), Visitor(app, "b")
    own, _, _ = connected(app, tab, "Own")
    agent, gid, _ = connected(app, gone)
    for who in (own, agent):
        assert who.tool("propose_view", dataset="a.zarr", set=doc(), mode="replace", description="One plot.", reason="To compare.") == (200, None)
        assert who.tool("render", dataset="a.zarr", set=doc(), reason="To look.") == (200, None)
        assert who.tool("propose_guide", **GUIDE) == (200, None)
    for page in (tab, gone):
        assert page.put("view", upload(page=page.load)).status_code == 200
    clock.on(12 * HOUR)
    Visitor(app, "c")
    assert activity.of(app.config, gone.key)[0] == [] and not views.held(app.config, gone.key)
    assert activity.of(app.config, grants.OWNER)[0] and views.held(app.config, grants.OWNER)
    for rows in (proposals._load(app.config)["proposals"], renders._load(app.config)["requests"], guides._load(app.config)["guides"]):
        assert {row["user"] for row in rows.values()} == {grants.OWNER}
    assert "visitors_left" not in store.read(app.config)


def test_a_page_that_asks_is_written_down_seldom(made):
    app, clock = made
    visitor = Visitor(app, "b")
    writes = []
    for _ in range(60):
        clock.on(10)
        visitor.state()
        writes.append(store.read(app.config)["visitors"][visitor.key]["seen_ts"])
    assert len(set(writes)) == 3, "at the start, after 300 s and after 600 s"


def test_ended_rows_of_visitors_are_bounded_and_the_owners_stay(made, monkeypatch):
    app, clock = made
    monkeypatch.setattr(visitors, "MAX_ENDED", 4)
    tab, visitor = Tab(app, "a"), Visitor(app, "b")
    _, own, _ = connected(app, tab, "Own")
    tab.post(f"grants/{own}/revoke")
    for n in range(8):
        clock.on(1)
        _, last, _ = connected(app, visitor, f"Agent {n}")
        visitor.post(f"grants/{last}/revoke")
    visitor.prompt()
    rows = store.read(app.config)["grants"]
    assert own in rows and last in rows and sum(grants.is_visitor(g["user"]) for g in rows.values()) == 4


def test_new_key_ends_visitors_agents_too(made):
    app, clock = made
    visitor = Visitor(app, "b")
    agent, gid, _ = connected(app, visitor)
    assert len(levels.new_key(app.config)) == 1
    assert store.read(app.config)["grants"][gid]["ended_by"] == "new_key" and not pages.any_open(app.config, visitor.key)


# ---- how the owner ends them -----------------------------------------------------------------------------------------------------------------

def _count(tab):
    return tab.poll()["visitors_agents"]


def test_the_owner_ends_every_visitors_agents_and_keeps_their_own(made):
    app, clock = made
    tab, one, other = Tab(app, "a"), Visitor(app, "b"), Visitor(app, "c")
    assert _count(tab) == 0 and "visitors_agents" not in one.poll(), "a visitor hears nothing of the others"
    tag = tab.state().headers["ETag"]
    own, own_gid, _ = connected(app, tab, "Own")
    theirs = [connected(app, who, name) for who, name in ((one, "B1"), (one, "B2"), (other, "C1"))]
    asking = Agent(app, "D1")
    asking_invite = one.prompt()
    assert one.paste(asking.code(asking_invite)).status_code == 200          # allowed, and its agent has not come for it
    before = tab.state()
    assert before.headers["ETag"] != tag and before.get_json()["visitors_agents"] == 4
    assert one.post(f"grants/{theirs[0][1]}/level", {"level": "add", "page": one.load, "version": one.row(theirs[0][1])["version"]}).status_code == 200
    reply = tab.post("revoke-visitors", {})
    assert (reply.status_code, reply.get_json()) == (200, {"revoked": 3}), "a request is no agent yet"
    for agent, gid, _ in theirs:
        assert agent.tool("whoami")[0] == 401
        assert store.read(app.config)["grants"][gid]["status"] == "revoked" and gid not in levels._rows(app.config)
    assert asking.collect(asking_invite)["status"] != "allowed"
    assert own.tool("whoami") == (200, None) and tab.row(own_gid)["status"] == "allowed" and _count(tab) == 0
    told = json.loads(one.get("activity").get_data())["records"]
    assert sum(r["text"] == "The owner of this AnnZarro revoked your agent." for r in told) == 2
    again, _, _ = connected(app, one, "B3")
    assert again.tool("whoami") == (200, None), "the setting is still on: the question says so"


def test_a_new_key_ends_a_visitors_agent_and_they_can_connect_another(made):
    """What the settings say of New key: tried by the owner's own press."""
    app, clock = made
    tab, visitor = Tab(app, "a"), Visitor(app, "b")
    agent, gid, _ = connected(app, visitor)
    assert visitor.post("new-key", {}).status_code == 403
    assert tab.post("new-key", {}).get_json()["ended"] == 1
    assert agent.tool("whoami")[0] == 401 and visitor.row(gid)["status"] == "revoked"
    assert connected(app, visitor, "Next")[0].tool("whoami") == (200, None)


@pytest.mark.parametrize("auth, agent", [(False, {"connections": True}), (True, {"connections": True})])
def test_where_there_are_no_visitors_nothing_is_said_of_their_agents(tmp_path, monkeypatch, auth, agent):
    app, _ = world(tmp_path, monkeypatch, auth=auth, agent=dict(agent))
    tab = Tab(app, "a", "alice" if auth else None)
    assert "visitors_agents" not in tab.poll()
    reply = tab.post("revoke-visitors", {})
    assert (reply.status_code, reply.get_json()) == ((403, {"error": "owner_only"}) if auth else (200, {"revoked": 0}))
