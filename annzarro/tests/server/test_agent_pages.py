"""Pages: which are open, the goodbye, whose agent shows where, and Use here (contract 0.10.0: 3.3, 6.3, 6.7, 15 rule 8; the server's half
of T15 (c), (e) and of its goodbye rows). Every row runs with a moved clock."""
import json

import pytest

from annzarro.server.agent import activity, grants, key_grants, pages, renders, store
from annzarro.tests.server.agent_helpers import kept, upload
from annzarro.tests.server.agent_keys import Agent, Tab, connected, world
from annzarro.tests.server.test_agent_proposals import document
from annzarro.tests.server.test_agent_renders import document as plots


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    return app, clock, Tab(app, "a")


def pasted(app, tab):
    """``(agent, invitation, grant id)`` of a request that waits."""
    agent, invite = Agent(app), tab.prompt()
    return agent, invite, tab.paste(agent.code(invite)).get_json()["id"]


def gone(app, tab):
    return pages.gone_at(app.config, grants.OWNER, tab.page) is not None


# ---- the goodbye ---------------------------------------------------------------------------------------------------------------------

def test_a_closed_tab_is_gone_thirty_seconds_after_its_goodbye(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    assert tab.bye().status_code == 200
    clock.on(29)
    assert not gone(app, tab)
    clock.on(1)
    assert gone(app, tab) and agent.collect(invite) == {"status": "ended", "why": "page_closed"}
    version = store.read(app.config)["decided"].get(grants.OWNER, 0)
    assert version == 0, "nobody decided anything"


def test_silence_ends_nothing(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    clock.on(300)
    assert not gone(app, tab) and not pages.is_open(app.config, grants.OWNER, tab.page)
    told = agent.collect(invite)
    assert (told["status"], told["page"]) == ("allowed", "closed")
    assert tab.row(told["grant"])["page"] == "here", "the tab wakes"


@pytest.mark.parametrize("after, kept", [(14, True), (40, False)])
def test_a_reload(made, after, kept):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    tab.bye()
    clock.on(after)
    tab.load = "c" * 16
    seen = tab.poll()["requests"]
    assert [(r["status"], r["ended"]) for r in seen] == ([("waiting", None)] if kept else [("ended", "page_closed")])
    clock.on(60)
    assert agent.collect(invite)["status"] == ("allowed" if kept else "ended")


def test_a_reload_whose_goodbye_comes_after_the_new_loads_first_poll(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    before, tab.load = tab.load, "c" * 16
    tab.poll()
    tab.bye(load=before)
    clock.on(60)
    tab.poll()
    assert not gone(app, tab)


def test_back_after_twenty_seconds_and_gone_again_for_good(made):
    app, clock, tab = made
    tab.poll()
    tab.bye(count=1)
    clock.on(20)
    tab.poll()
    tab.bye(count=1)                             # the same goodbye arrives again
    clock.on(40)
    assert not gone(app, tab)
    tab.poll()
    tab.bye(count=2)
    clock.on(30)
    assert gone(app, tab)


@pytest.mark.parametrize("asleep, kept", [(300, True), (660, False)])
def test_a_closed_duplicate_beside_a_frozen_original(made, asleep, kept):
    app, clock, tab = made
    tab.poll()
    clock.on(asleep - 30)
    twin = Tab(app, "a", load="c")
    twin.poll()
    twin.bye()
    clock.on(30)
    assert gone(app, tab) is not kept


def test_a_closed_duplicate_beside_its_open_original(made):
    app, clock, tab = made
    tab.poll()
    twin = Tab(app, "a", load="c")
    twin.poll()
    twin.bye()
    for _ in range(40):
        clock.on(29)
        tab.poll()
    assert not gone(app, tab)
    tab.bye()
    clock.on(30)
    assert gone(app, tab)


def test_a_goodbye_that_ends_nothing(made, tmp_path, monkeypatch):
    app, clock, tab = made
    tab.poll()
    assert tab.bye(load="d" * 16).status_code == 200            # a load nobody heard of
    assert Tab(app, "b").bye().status_code == 404               # a page nobody heard of
    assert app.test_client().post(f"/api/v1/agent/pages/{tab.page}/bye", json={"load": tab.load}).status_code == 403
    assert tab.post(f"pages/{tab.page}/bye", {}).get_json() == {"error": "bad_load"}
    clock.on(60)
    assert not gone(app, tab)


def test_a_goodbye_for_another_users_page(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    alice, bob = Tab(app, "a", "alice"), Tab(app, "b", "bob")
    alice.poll()
    bob.page, bob.load = alice.page, alice.load
    assert bob.bye().status_code == 404
    clock.on(60)
    assert pages.gone_at(app.config, grants.user_key("alice"), alice.page) is None


def test_a_collect_ten_seconds_after_the_goodbye(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    other = Tab(app, "b")
    tab.bye()
    clock.on(10)
    told = agent.collect(invite)
    assert (told["status"], told["page"]) == ("allowed", "open")
    clock.on(20)
    assert other.row(gid)["page"] == "closed" and agent.tool("get_view") == (200, "no_page")


def test_a_goodbye_outlives_a_restart_and_no_page_is_open_after_one(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    other = Tab(app, "b")
    other.poll()
    tab.bye()
    clock.on(10)
    pages.restarted(app.config)
    assert not pages.is_open(app.config, grants.OWNER, tab.page) and not pages.is_open(app.config, grants.OWNER, other.page)
    clock.on(20)
    assert agent.collect(invite) == {"status": "ended", "why": "page_closed"}


def test_a_reloaded_page_is_open_at_its_first_poll_after_a_restart(made):
    """Also where its new load was written down less than ``ASK_S`` before: the goodbye of the old load keeps the page over the start."""
    app, clock, tab = made
    before, tab.load = tab.load, "c" * 16
    tab.poll(), pages.heard(app.config, grants.OWNER, tab.page, before)
    tab.bye(load=before)
    clock.on(5)
    pages.restarted(app.config)
    assert not pages.is_open(app.config, grants.OWNER, tab.page)
    clock.on(5)
    tab.poll()
    assert pages.is_open(app.config, grants.OWNER, tab.page)


# ---- nothing in another page ------------------------------------------------------------------------------------------------------------

def test_a_second_page_notices_nothing_of_a_request_while_its_page_is_open(made):
    app, clock, tab = made
    other = Tab(app, "b")
    agent, invite = Agent(app), tab.prompt()
    tab.poll()
    other.poll()
    first = other.state()
    for end in ("deny", "time"):
        row = tab.paste(agent.code(invite), version=next((r["version"] for r in tab.poll()["requests"]), None)).get_json()
        while_it_waits = other.state()
        if end == "deny":
            assert tab.post(f"grants/{row['id']}/deny").status_code == 200
        else:
            for _ in range(22):
                clock.on(29)
                tab.poll()
                other.poll()
            assert tab.poll()["requests"][0]["ended"] == "not_collected"
        for now in (while_it_waits, other.state()):
            if end == "deny":
                assert (now.data, now.headers["ETag"]) == (first.data, first.headers["ETag"])
            assert now.get_json()["requests"] == [] and now.get_json()["version"] == first.get_json()["version"]


def test_a_silent_page_shows_its_request_in_the_others_with_deny(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    other = Tab(app, "b")
    assert other.poll()["requests"] == []
    clock.on(pages.OPEN_S)
    [row] = other.poll()["requests"]
    assert row["id"] == gid and not row["here"]
    assert other.post(f"grants/{gid}/deny").status_code == 200
    assert agent.collect(invite) == {"status": "ended", "why": "taken_back"}


def test_a_page_that_was_closed_is_told_once_in_the_first_page_that_opens(made):
    app, clock, tab = made
    along = Tab(app, "b")
    along.poll()
    agent, invite, gid = pasted(app, tab)
    tab.bye()
    clock.on(31)
    assert along.poll()["requests"] == []
    clock.on(1)
    first, second = Tab(app, "c"), Tab(app, "d")
    assert [r["ended"] for r in first.poll()["requests"]] == ["page_closed"]
    clock.on(1)
    assert second.poll()["requests"] == [] and along.poll()["requests"] == []
    assert len(first.poll()["requests"]) == 1
    second.paste(Agent(app).code(second.prompt()))
    assert first.poll()["requests"] == [], "the user pasted again"


def test_with_sign_in_every_page_of_the_account_shows_the_request_and_no_other_accounts(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    one, two, bob = Tab(app, "a", "alice"), Tab(app, "b", "alice"), Tab(app, "c", "bob")
    before = bob.state()
    agent, invite, gid = pasted(app, one)
    assert [(r["id"], r["here"]) for r in two.poll()["requests"]] == [(gid, False)]
    assert bob.state().data == before.data and bob.post(f"grants/{gid}/deny").status_code == 404
    assert two.post(f"grants/{gid}/deny").status_code == 200


def test_with_sign_in_what_one_users_agent_does_changes_no_byte_of_another_users_state(tmp_path, monkeypatch):
    """Rule 8, the tag included: the stores are files of all users, so a tag made of their stamps would tell."""
    app, clock = world(tmp_path, monkeypatch, auth=True, agent={"connections": True, "max_level": "change"})
    alice, bob = Tab(app, "a", "alice"), Tab(app, "c", "bob")
    first, mine = bob.state(), alice.state().headers["ETag"]

    def changed(what):
        nonlocal mine
        before, mine = mine, alice.state().headers["ETag"]
        assert mine != before, f"{what}: the user's own page is told"
        now = bob.state()
        assert (now.data, now.headers["ETag"]) == (first.data, first.headers["ETag"]), what
        assert bob.state(headers={"If-None-Match": first.headers["ETag"]}).status_code == 304, what
    agent, gid, invite = connected(app, alice)
    changed("collect")
    activity.record(app.config, user="user:alice", text="Something was read.", action="agent.read", grant=gid, agent="Agent A")
    changed("a record")
    sent = {"level": "add", "page": alice.page, "version": alice.row(gid)["version"]}
    assert alice.post(f"grants/{gid}/level", sent).status_code == 200
    changed("a level")
    assert agent.tool("propose_view", dataset="a.zarr", set=document(), mode="replace", description="d", reason="r") == (200, None)
    assert len(alice.poll()["proposals"]) == 1
    changed("a proposal")
    status, error = agent.tool("render", dataset="a.zarr", set=document())
    assert (status, error) == (200, None) and len(alice.poll()["renders"]) == 1
    changed("a drawing")


# ---- the page an agent belongs to ------------------------------------------------------------------------------------------------------

def test_use_here_moves_the_agent_and_needs_the_version(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    other = Tab(app, "b")
    assert other.row(gid)["page"] == "open"
    other.prompt()
    agent.collect(invite)
    assert tab.row(gid)["page"] == "here", "neither a prompt, nor a collect, nor a page opened last moves it"
    moved = other.use_here(gid, version="9.9")
    assert moved.status_code == 409 and moved.get_json()["error"] == "state_moved" and tab.row(gid)["page"] == "here"
    assert other.use_here(gid).get_json()["page"] == "here"
    assert tab.row(gid)["page"] == "open" and other.row(gid)["page"] == "here"
    tab.post(f"grants/{gid}/revoke")
    assert other.use_here(gid).status_code == 409


def test_use_here_for_a_request_that_waits(made):
    app, clock, tab = made
    agent, invite, gid = pasted(app, tab)
    other = Tab(app, "b")
    clock.on(pages.OPEN_S)
    assert other.use_here(gid).get_json()["here"]
    tab.bye()
    clock.on(30)
    assert agent.collect(invite)["status"] == "allowed" and other.row(gid)["page"] == "here"


def test_an_agent_with_a_token_has_no_page(made):
    app, clock, tab = made
    _, gid = tab.pair()
    tab.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "page": tab.page})
    assert tab.use_here(gid).get_json() == {"error": "not_allowed"} and "page" not in tab.row(gid)


def test_the_agent_sees_the_view_of_its_own_page(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    other = Tab(app, "b")
    other.poll()
    assert tab.put("view", upload(page=tab.load, dormant=1)).status_code == 200
    assert other.put("view", upload(page=other.load, dormant=2)).status_code == 200

    def seen():
        reply = agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_view", "arguments": {}}})
        return reply.get_json()["result"]["structuredContent"]["dormant"]
    assert seen() == 1
    other.use_here(gid)
    assert seen() == 2


def test_calls_that_need_a_page_say_so_and_the_others_go_on(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    clock.on(pages.OPEN_S)
    assert agent.tool("get_view") == (200, "no_page")
    assert agent.tool("render", dataset="a.zarr") == (200, "no_page")
    assert agent.tool("propose_view", dataset="a.zarr", set=document(), mode="replace", description="d", reason="r") == (200, "no_page")
    assert agent.tool("describe_dataset", dataset="a.zarr") == (200, None) and agent.hello()["agent"]["page"] == "closed"


def test_proposals_show_in_the_agents_page(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    other = Tab(app, "b")
    assert agent.tool("propose_view", dataset="a.zarr", set=document(), mode="replace", description="d", reason="r") == (200, None)
    assert len(tab.poll()["proposals"]) == 1 and other.poll()["proposals"] == []
    assert len(tab.get("state").get_json()["proposals"]) == 1, "a page that does not say which it is sees them all"
    other.use_here(gid)
    assert tab.poll()["proposals"] == [] and len(other.poll()["proposals"]) == 1


def test_a_decision_stands_where_the_list_of_pages_cannot_be_written(made, monkeypatch):
    app, clock, tab = made
    agent, invite, version = Agent(app), tab.prompt(), tab.poll()["version"]

    def full(*args, **kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setitem(app.config, "PROPAGATE_EXCEPTIONS", False)
    monkeypatch.setattr(pages, "_change", full)
    reply = tab.paste(agent.code(invite), version=version)
    assert reply.status_code == 200, "stored, so it is no error"
    told = agent.collect(invite)
    assert told["status"] == "allowed" and tab.use_here(told["grant"]).status_code == 200


def test_lock_closes_the_owners_pages(made):
    app, clock, tab = made
    tab.poll()
    tab.delete("owner")
    assert not pages.is_open(app.config, grants.OWNER, tab.page)


def test_what_is_due_is_read_without_a_copy_of_the_store_and_without_a_change_to_what_is_shared(made):
    app, clock, tab = made
    agent, gid, _ = connected(app, tab)
    waiting, invite = Agent(app), tab.prompt()
    due = tab.paste(waiting.code(invite)).get_json()["id"]
    data = store.read(app.config)
    was = json.dumps(data, sort_keys=True)
    clock.on(key_grants.REQUEST_S)
    read = key_grants.settled(app.config, data, clock())
    assert (read["grants"][due]["status"], read["grants"][due]["ended_by"]) == ("denied", "not_collected")
    assert json.dumps(data, sort_keys=True) == was, "what all readers share is as it was"
    assert read["grants"][gid] is data["grants"][gid], "a row that is not due is not copied"


def test_the_file_is_written_at_most_every_thirty_seconds_for_a_load(made):
    app, clock, tab = made
    tab.poll()
    path = pages._path(app.config)
    before = open(path, encoding="utf-8").read()
    clock.on(pages.ASK_S - 1)
    tab.poll()
    assert open(path, encoding="utf-8").read() == before
    clock.on(1)
    tab.poll()
    assert open(path, encoding="utf-8").read() != before


def test_the_list_of_pages_stays_small(made):
    app, clock, tab = made
    for n in range(pages.MAX_PAGES + 3):
        clock.on(1)
        pages.heard(app.config, grants.OWNER, f"{n:016x}", "a" * 16)
    assert len(pages._all(app.config)[grants.OWNER]) == pages.MAX_PAGES
    for n in range(pages.MAX_LOADS + 3):
        clock.on(1)
        pages.heard(app.config, grants.OWNER, "a" * 16, f"{n:016x}")
    assert len(pages.loads(app.config, grants.OWNER, "a" * 16)) == pages.MAX_LOADS


# ---- drawings ------------------------------------------------------------------------------------------------------------------------

def test_a_drawing_whose_page_is_closed_waits_for_it_and_holds_up_no_other_page(made, monkeypatch):
    app, clock, tab = made
    monkeypatch.setattr(renders, "clock", clock)
    other = Tab(app, "b")

    def queued(tab, name):
        _, gid, _ = connected(app, tab, name)
        assert tab.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "on"}).status_code == 200
        with app.app_context():
            return renders.create(app.config, grants.OWNER, store.read(app.config)["grants"][gid], dataset=kept(app, "a.zarr"), document=plots(), purpose="figure",
                                  panels=None, formats=None, width=None, height=None, scale=None, reason="")["id"]

    def status(rid):
        return renders.shown(app.config, renders.read(app.config)["requests"][rid])["status"]
    first = queued(tab, "Agent A")
    clock.on(1)
    second = queued(other, "Agent B")
    assert other.post(f"renders/{second}/claim", {"kind": "same"}).get_json()["error"] == "not_your_turn", "both pages are open: the older one is first"
    tab.bye()
    clock.on(pages.GONE_S)
    assert [r["id"] for r in other.poll()["renders"]] == [second]
    assert (status(first), status(second)) == ("waiting_for_browser", "queued")
    assert other.post(f"renders/{second}/claim", {"kind": "same"}).status_code == 200
