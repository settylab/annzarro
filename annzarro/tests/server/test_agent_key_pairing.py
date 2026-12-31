"""Pairing by request code and the key at every later request (contract 0.10.0: 5.3, 6.3, 6.4, 7.1 and T5, the server's half of T6)."""
import base64
import ssl

import pytest

from annzarro.agent import fingerprint, keys, messages, wire
from annzarro.server.agent import activity, certificates, collect, grants, identity, key_grants, levels, machine, nonces, owner, store
from annzarro.tests.server.agent_helpers import Page, kept, make_world
from annzarro.tests.server.agent_keys import Agent, Tab, connected, world
from annzarro.tests.server.test_agent_owner import handshake

DAY = 86400


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    return app, clock, Tab(app, "a")


def files(app):
    """Every file of the state directory with its content."""
    folder = owner.run_dir(app.config).parent
    return {str(p): p.read_bytes() for p in folder.rglob("*") if p.is_file() and not p.name.endswith(".lock")}


def refused(reply, status, code):
    assert (reply.status_code, reply.get_json()["error"]) == (status, code), reply.get_data()
    return reply.get_json()


# ---- the flow ------------------------------------------------------------------------------------------------------------------------

def test_collect_waits_until_the_paste_and_is_allowed_once(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    tab.poll()
    before = files(app)
    assert agent.collect(invite) == {"status": "waiting"}
    assert files(app) == before, "a question of a key nobody allowed writes nothing"
    row = tab.paste(agent.code(invite)).get_json()
    assert row["status"] == "waiting" and row["here"] and tab.poll()["grants"] == []
    told = agent.collect(invite)
    assert told["status"] == "allowed" and told["grant"] == row["id"] and told["page"] == "open" and told["user"] is None
    assert tab.poll()["requests"] == []
    shown = tab.row(told["grant"])
    late = tab.paste(agent.code(invite)).get_json()
    assert (row["came"], late["came"], late["status"]) == (False, True, "waiting"), "the same code once more waits for nobody, and the page is told"
    assert tab.post(f"grants/{late['id']}/deny").status_code == 200
    assert (shown["status"], shown["name"], shown["way"], shown["page"], shown["datasets"]) == ("allowed", "Agent A", "encrypted", "here", [kept(app, "a.zarr")])
    assert agent.tool("whoami") == (200, None)
    # a lost answer, two hours later, when the invitation has long ended
    clock.on(7200)
    again = agent.collect(invite)
    assert again["status"] == "allowed" and again["grant"] == told["grant"] and len(store.read(app.config)["grants"]) == 1


def test_the_code_names_one_key_and_one_invitation(made):
    app, clock, tab = made
    agent, other, invite = Agent(app), Agent(app, "Agent B"), tab.prompt()
    tab.paste(agent.code(invite))
    assert other.collect(invite) == {"status": "waiting"}
    assert agent.collect("") == {"status": "waiting"}, "without the invitation nothing is collected"
    assert agent.collect(invite)["status"] == "allowed"


def test_an_invitation_of_another_user_collects_nothing(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    alice, bob = Tab(app, "a", "alice"), Tab(app, "b", "bob")
    agent, hers, his = Agent(app), alice.prompt(), bob.prompt()
    assert hers != his
    assert bob.paste(agent.code(hers)).status_code == 200            # a code made with another user's invitation
    assert agent.collect(hers) == {"status": "waiting"}
    assert agent.collect(his) == {"status": "waiting"}
    assert alice.poll()["requests"] == [] and alice.poll()["grants"] == []
    alice.paste(agent.code(hers))
    told = agent.collect(hers)
    assert (told["status"], told["user"]) == ("allowed", "alice")


@pytest.mark.parametrize("change", [
    {"signed_door": "AZS1-X"}, {"signed_way": "page"}, {"way": "page"}, {"way": "page", "signed_way": "page"}, {"signed_instance": "0" * 32},
    {"signed_invite": "A" * 16}, {"signed_nonce": "0" * 64}, {"signed_name": "Agent B"}, {"name": "Agent B"}, {"signature": ""}, {"key": ""},
    {"key": None}, {"name": None}, {"door": "AZS1-X", "signed_door": "AZS1-X"}], ids=str)
def test_without_a_signature_over_every_field_the_answer_is_waiting_and_nothing_is_written(made, change):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    tab.paste(agent.code(invite))
    tab.poll()
    before = files(app)
    assert agent.collect(invite, **change) == {"status": "waiting"}
    assert files(app) == before
    assert agent.collect(invite)["status"] == "allowed"


def test_a_nonce_is_this_starts_young_and_spent_by_the_collect(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    tab.paste(agent.code(invite))
    old = agent.hello()["nonce"]
    clock.on(nonces.LIFE_S)
    assert agent.collect(invite, nonce=old) == {"error": "nonce_refused"}
    assert agent.collect(invite, nonce="0" * 64) == {"error": "nonce_refused"}
    used = agent.hello()["nonce"]
    assert agent.collect(invite, nonce=used)["status"] == "allowed"
    assert agent.collect(invite, nonce=used) == {"error": "nonce_refused"}
    before = agent.hello()["nonce"]
    nonces.start(app.config)
    assert agent.collect(invite, nonce=before) == {"error": "nonce_refused"}


def test_the_slow_user(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    clock.on(540)
    tab.paste(agent.code(invite))
    clock.on(120)
    assert agent.collect(invite)["status"] == "allowed"


def test_a_pasted_request_ends_after_ten_minutes_and_both_sides_are_told(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    version = tab.poll()["version"]
    tab.paste(agent.code(invite))
    clock.on(key_grants.REQUEST_S - 1)
    assert tab.poll()["requests"][0]["status"] == "waiting"
    clock.on(1)
    assert (tab.poll()["requests"][0]["status"], tab.poll()["requests"][0]["ended"]) == ("ended", "not_collected")
    assert tab.poll()["version"] == version, "nobody decided anything"
    assert agent.collect(invite) == {"status": "ended", "why": "not_collected"}
    assert tab.paste(agent.code(invite)).status_code == 200 and [r["status"] for r in tab.poll()["requests"]] == ["waiting"]
    assert agent.collect(invite)["status"] == "allowed"


def test_an_invitation_that_ends_after_the_paste_still_counts(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    clock.on(key_grants.INVITATION_S - 60)
    tab.paste(agent.code(invite))
    clock.on(120)
    assert agent.collect(invite)["status"] == "allowed"


def test_an_invitation_that_has_ended(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    clock.on(key_grants.INVITATION_S)
    assert agent.collect(invite) == {"status": "invitation_ended"}
    refused(tab.paste(agent.code(invite)), 409, "no_invitation")


def test_the_prompt_reuses_an_invitation_for_half_its_hour_and_five_live_at_most(made):
    app, clock, tab = made
    first = tab.prompt()
    clock.on(1700)
    assert tab.prompt() == first
    clock.on(101)
    second = tab.prompt()
    assert second != first
    found = tab.post("prompt").get_json()
    assert found["connect"].startswith(wire.CONNECT_PREFIX) and fingerprint.read_connect_string(found["connect"])[0] == found["server_key"]
    data = store.read(app.config)
    assert len(key_grants.invitations(data, grants.OWNER, clock())) == 2
    data["invitations"][grants.OWNER]["live"] = [{"invite": c * 16, "ends_ts": clock() + 1} for c in "ABCDE"]
    key_grants.invitation(data, grants.OWNER, None, clock())
    assert [i["invite"][0] for i in key_grants.invitations(data, grants.OWNER, clock())][:4] == list("BCDE")


def test_a_prompt_without_an_entrance_has_port_0_and_without_a_key_there_is_none(made, monkeypatch):
    app, clock, tab = made
    app.config["agent.entrance"] = False
    found = tab.post("prompt").get_json()
    key, invite, port = fingerprint.read_connect_string(found["connect"])
    assert (port, found["port"]) == (0, 0) and key == found["server_key"] == identity.read(app.config).fingerprint

    def lost(config):
        raise identity.IdentityError("gone")
    monkeypatch.setattr(identity, "read", lost)
    reply = tab.post("prompt")
    assert (reply.status_code, reply.get_json()["error"]) == (503, "no_key")


def test_local_connect_under_pause_all_says_paused(made):
    """Section 15: while ``all`` is on, an agent that is attached or detached is told what a paused one is."""
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    assert local(app, agent)[1]["status"] == "already"
    assert tab.post("pause-all", {"paused": True}).status_code == 200
    assert local(app, agent)[1]["status"] == "paused"
    assert tab.post("pause-all", {"paused": False, "version": tab.poll()["version"]}).status_code == 200
    assert local(app, agent)[1]["status"] == "already"


# ---- what is pasted ------------------------------------------------------------------------------------------------------------------

def test_what_is_no_request_code_is_refused_by_name(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    code, version = agent.code(invite), tab.poll()["version"]
    wrong = code[:-1] + ("A" if code[-1] != "A" else "B")
    for text, said in ((wrong, "copied_wrongly"), (tab.post("prompt").get_json()["connect"], "not_a_request_code"),
                       (tab.post("prompt").get_json()["server_key"], "not_a_request_code"), ("", "not_a_request_code"), (7, "not_a_request_code")):
        refused(tab.paste(text, version=version), 400, said)
    refused(tab.paste(code, datasets=["no-such.zarr"]), 400, "bad_datasets")
    refused(tab.paste(code, datasets=[]), 400, "bad_datasets")
    assert refused(tab.paste(code, datasets=["a.zarr", "no-such.zarr"]), 400, "bad_datasets")["refused"] == ["no-such.zarr"]
    refused(tab.paste(code, page="x"), 400, "bad_page")
    assert tab.poll()["requests"] == []
    assert tab.paste(" " + code.lower().replace("-", " ") + "\n").status_code in (200, 400)
    assert tab.paste(code).status_code == 200


def test_the_same_code_again_replaces_the_first_whole(made):
    app, clock, tab = made
    other, agent, invite = Tab(app, "b"), Agent(app), tab.prompt()
    tab.paste(agent.code(invite))
    clock.on(300)
    other.paste(agent.code(invite), datasets=["b.zarr"], see_view=False)
    clock.on(400)
    told = agent.collect(invite)
    row = other.row(told["grant"])
    assert (row["datasets"], row["see_view"], row["page"]) == ([kept(app, "b.zarr")], False, "here")


def test_a_paste_for_an_agent_that_is_connected_changes_nothing_of_it(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    tab.paste(agent.code(invite), datasets=["a.zarr", "b.zarr"])
    assert agent.collect(invite)["grant"] == gid and tab.row(gid)["datasets"] == [kept(app, "a.zarr")]
    assert tab.post(f"grants/{gid}/revoke").status_code == 200
    assert agent.collect(invite) == {"status": "ended", "why": "removed"}, "the late paste does not undo a Remove"


def test_five_agents_and_a_request_that_replaces_one(made):
    app, clock, tab = made
    held = [connected(app, tab, f"Agent {n}") for n in range(4)]
    waiting, invite = Agent(app, "Agent 5"), tab.prompt()
    tab.paste(waiting.code(invite))
    sixth = Agent(app, "Agent 6")
    refused(tab.paste(sixth.code(invite)), 403, "too_many_agents")
    old_agent, old, _ = held[0]
    assert tab.paste(sixth.code(invite), replaces=old).status_code == 200
    refused(tab.paste(Agent(app).code(invite), replaces=old), 403, "too_many_agents")
    refused(tab.paste(sixth.code(invite), replaces="0" * 16), 404, "not_found")
    assert old_agent.tool("whoami") == (200, None), "the old one works until the new one is there"
    assert sixth.collect(invite)["status"] == "allowed"
    assert old_agent.ask("POST", wire.MCP_PATH, json={}).get_json() == {"error": "ended", "why": "replaced"}
    assert waiting.collect(invite)["status"] == "allowed"


def test_an_agent_that_replaces_one_with_wider_rights_asks_before_every_picture_and_every_change(made):
    app, clock, tab = made
    _, old, _ = connected(app, tab, "Wide")
    assert tab.post(f"grants/{old}/scope", {"dataset": "a.zarr", "images": "on", "version": tab.row(old)["version"]}).status_code == 200
    assert tab.post(f"grants/{old}/level", {"level": "change", "page": tab.load, "version": tab.row(old)["version"]}).status_code == 200

    def stands(gid):
        data = store.read(app.config)
        return levels.of(app.config, data["grants"][gid])["level"], set(grants.images_told(app.config, data, data["grants"][gid])["now"]["datasets"].values())
    assert stands(old) == ("change", {"always"})
    new, invite = Agent(app, "New"), tab.prompt()
    tab.paste(new.code(invite), replaces=old)
    gid = new.collect(invite)["grant"]
    assert stands(gid) == ("ask", {"ask"}) and tab.row(old)["status"] != "allowed"


@pytest.mark.parametrize("how", ["deny", "lock", "pause_all", "revoke_all"])
def test_a_request_that_was_taken_back_is_not_collected(made, how):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    row = tab.paste(agent.code(invite)).get_json()
    ready = agent.body(invite)                                        # on its way
    reply = {"deny": lambda: tab.post(f"grants/{row['id']}/deny"), "lock": lambda: tab.delete("owner"),
             "pause_all": lambda: tab.post("pause-all", {"paused": True}), "revoke_all": lambda: tab.post("revoke-all")}[how]()
    assert reply.status_code == 200, reply.get_data()
    assert agent.ask("POST", wire.COLLECT_PATH, json=ready).get_json() == {"status": "ended", "why": "taken_back"}
    if how == "lock":
        refused(Tab(app, "a").paste(agent.code(invite)), 409, "no_invitation")


def test_nothing_of_a_paste_is_in_the_activity_until_it_is_collected(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()

    def texts():
        return [r["text"] for r in activity.of(app.config, grants.OWNER)[0]]
    before = texts()
    row = tab.paste(agent.code(invite)).get_json()
    tab.post(f"grants/{row['id']}/deny")
    tab.paste(agent.code(invite), version=tab.poll()["requests"][0]["version"])
    assert texts() == before
    agent.collect(invite)
    assert texts() == ['"Agent A" connected with the code you pasted.', *before]


def test_a_late_paste_after_the_agent_was_replaced(made):
    """Pressed once and sent twice: the second copy arrives after the user has replaced that agent by another."""
    app, clock, tab = made
    old, invite, seen = Agent(app, "Old"), tab.prompt(), tab.poll()["version"]
    assert tab.paste(old.code(invite), version=seen).status_code == 200
    gid = old.collect(invite)["grant"]
    new = Agent(app, "New")
    tab.paste(new.code(invite), replaces=gid)
    assert new.collect(invite)["status"] == "allowed" and old.collect(invite) == {"status": "ended", "why": "replaced"}
    late = tab.paste(old.code(invite), version=seen)
    assert old.collect(invite)["status"] == "ended", "the late copy brought it back"
    refused(late, 409, "state_moved")
    assert tab.paste(old.code(invite), version=late.get_json()["version"]).status_code == 200, "pasted anew it is the user's word"
    assert old.collect(invite)["status"] == "allowed"


@pytest.mark.parametrize("how", ["revoke", "revoke_all"])
def test_a_code_pasted_again_after_revoke_is_one_row(made, how):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    gid = tab.paste(agent.code(invite)).get_json()["id"]
    assert tab.post(f"grants/{gid}/revoke" if how == "revoke" else "revoke-all").status_code == 200
    [row] = tab.poll()["requests"]
    assert row["status"] == "ended"
    assert tab.paste(agent.code(invite), version=row["version"]).status_code == 200
    assert [r["status"] for r in tab.poll()["requests"]] == ["waiting"]


# ---- an agent on this computer ---------------------------------------------------------------------------------------------------------

def local(app, agent, **more):
    client = app.test_client()
    body = {**handshake(client, app, purpose="connect"), "key": base64.b64encode(agent.spki).decode(), "name": agent.name, **more}
    reply = client.post(wire.LOCAL_CONNECT_PATH, json=body)
    return reply.status_code, reply.get_json()


def test_a_local_request_is_allowed_in_the_page_and_collected(made):
    app, clock, tab = made
    agent = Agent(app)
    status, told = local(app, agent)
    assert (status, told["status"]) == (200, "pending") and "token" not in told
    assert local(app, agent)[1]["grant"] == told["grant"], "asked twice it is one request"
    assert agent.collect() == {"status": "waiting"}
    assert tab.post(f"grants/{told['grant']}/allow", {"datasets": ["a.zarr"], "page": tab.page}).status_code == 200
    assert agent.collect()["grant"] == told["grant"] and tab.row(told["grant"])["page"] == "here"
    assert local(app, agent)[1]["status"] == "already"
    tab.post(f"grants/{told['grant']}/pause")
    assert local(app, agent)[1]["status"] == "paused"


@pytest.mark.parametrize("change", ["name", "way", "address"])
def test_allow_holds_for_the_agent_as_it_was_shown(made, monkeypatch, change):
    """An Allow counts for the question it was pressed at."""
    app, clock, tab = made
    agent = Agent(app)
    gid = local(app, agent)[1]["grant"]
    shown = tab.row(gid)
    local(app, agent)
    assert tab.row(gid)["version"] == shown["version"], "asked again as it was, it is the same question"
    ask = key_grants.ask_here
    other = {"name": {"name": "Another"}, "way": {"way": "http"}, "address": {"address": "10.0.0.9"}}[change]
    monkeypatch.setattr(key_grants, "ask_here", lambda data, user, key, name, way, address, now: ask(
        data, user, key, **{"name": name, "way": way, "address": address, "now": now, **other}))
    assert local(app, agent)[1]["grant"] == gid
    yes = {"datasets": ["a.zarr"], "page": tab.page}
    refused(tab.post(f"grants/{gid}/allow", {**yes, "version": shown["version"]}), 409, "state_moved")
    now = tab.row(gid)
    assert now["status"] == "pending" and agent.collect() == {"status": "waiting"}
    assert tab.post(f"grants/{gid}/allow", {**yes, "version": now["version"]}).status_code == 200
    assert agent.collect()["grant"] == gid


@pytest.mark.parametrize("way, address, said", [("encrypted", "127.0.0.1", "allowed"), ("encrypted", "10.0.0.9", "connected"), ("http", "127.0.0.1", "readable")])
def test_the_page_asks_again_only_of_a_connection_the_question_did_not_show(made, way, address, said):
    """The user has just allowed the agent by its name, way and address: only another one is news. It is judged once, at the first use."""
    from annzarro.server.agent import key_check
    app, clock, tab = made
    agent = Agent(app)
    gid = local(app, agent)[1]["grant"]
    row = tab.row(gid)
    assert (row["way"], row["last_address"]) == ("encrypted", "127.0.0.1"), "the case"
    assert tab.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "page": tab.page, "version": row["version"]}).status_code == 200
    assert tab.row(gid)["connected"]["what"] == "allowed"
    key = key_grants.key_of(agent.spki)
    assert key_check.of_key(app.config, key, address, way)[1] is None
    assert tab.row(gid)["connected"]["what"] == said
    clock.on(120)
    key_check.of_key(app.config, key, "10.0.0.10", way)
    assert tab.row(gid)["connected"]["what"] == said, "a later address is in the agent's row"
    key_check.answered(app.config, gid)
    assert (tab.row(gid)["connected"] or {}).get("what") == (None if said == "allowed" else said), "an answer to a request takes the line away, and no card that asks"


@pytest.mark.parametrize("way", ["http", "https"])
def test_an_agent_allowed_over_a_way_others_can_read_has_the_card_that_says_so(made, monkeypatch, way):
    """The question does not name the way: so the card does, and asks, though nothing has changed since."""
    from annzarro.server.agent import key_check
    app, clock, tab = made
    agent, ask = Agent(app), key_grants.ask_here
    monkeypatch.setattr(key_grants, "ask_here", lambda data, user, key, name, was, address, now: ask(data, user, key, name, way, address, now))
    gid = local(app, agent)[1]["grant"]
    assert tab.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "page": tab.page, "version": tab.row(gid)["version"]}).status_code == 200
    key_check.of_key(app.config, key_grants.key_of(agent.spki), "127.0.0.1", way)
    row = tab.row(gid)
    assert (row["way"], row["connected"]["what"]) == (way, "connected")


def test_an_allowed_agent_that_asks_once_more_keeps_the_name_it_was_allowed_by(made):
    app, clock, tab = made
    agent = Agent(app)
    gid = local(app, agent)[1]["grant"]
    row = tab.row(gid)
    assert tab.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "page": tab.page, "version": row["version"]}).status_code == 200
    assert local(app, agent, name="Another")[1]["grant"] == gid
    now = tab.row(gid)
    assert (now["name"], now["connected"]["what"]) == (row["name"], "allowed")


def test_a_local_request_that_is_denied_unanswered_or_met_by_a_restart(made):
    app, clock, tab = made
    agent = Agent(app)
    for end in ("deny", "time", "restart"):
        gid = local(app, agent)[1]["grant"]
        assert agent.collect() == {"status": "waiting"}
        if end == "deny":
            tab.post(f"grants/{gid}/deny")
        elif end == "time":
            clock.on(key_grants.REQUEST_S)
        else:
            store.update(app.config, lambda data: key_grants.restarted(data, clock()))
        assert agent.collect() == {"status": "ended", "why": "not_allowed"}, end
    assert local(app, agent, key="AAAA") == (400, {"error": "bad_key"})


def test_a_paste_for_a_key_that_asked_locally_is_one_request(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    gid = local(app, agent)[1]["grant"]
    assert tab.paste(agent.code(invite)).get_json()["id"] == gid
    assert tab.poll()["grants"] == [] and local(app, agent)[1]["status"] == "pending"
    assert agent.collect(invite)["grant"] == gid and len(store.read(app.config)["grants"]) == 1


# ---- the key at every request (T5) -----------------------------------------------------------------------------------------------------

def test_revoke_pause_and_the_ends_hold_from_the_next_request(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    tab.post(f"grants/{gid}/pause")
    assert agent.tool("describe_dataset", dataset="a.zarr") == (200, "paused")
    tab.post(f"grants/{gid}/resume")
    assert agent.tool("describe_dataset", dataset="a.zarr") == (200, None)
    tab.post(f"grants/{gid}/revoke")
    assert agent.tool("whoami") == (401, "ended")
    assert agent.ask("POST", wire.MCP_PATH, json={}).get_json() == {"error": "ended", "why": "removed"}
    assert agent.hello()["agent"] is None


@pytest.mark.parametrize("unused", [True, False])
def test_seven_days_unused_and_thirty_days_in_all(made, unused):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    if unused:
        clock.on(grants.IDLE_DAYS * DAY)
    else:
        for _ in range(5):
            clock.on(6 * DAY - 1)
            assert agent.tool("whoami") == (200, None)
        clock.on(5)
    assert agent.ask("POST", wire.MCP_PATH, json={}).get_json() == {"error": "ended", "why": "unused" if unused else "expired"}
    shown = Tab(app, "a").row(gid)
    assert shown["ended"] == ("unused" if unused else "expired")
    clock.on(key_grants.KEEP_ENDED_S)
    assert agent.ask("POST", wire.MCP_PATH, json={}).get_json() == {"error": "unknown_agent"}


def test_a_certificate_of_this_annzarro_for_an_unknown_key_opens_nothing(made):
    app, clock, tab = made
    connected(app, tab)
    other = Agent(app)
    other.certificate = certificates.issue(app.config, key_grants.key_of(other.spki), "0" * 16, clock() + DAY)
    assert other.tool("whoami") == (401, "unknown_agent")
    other.certificate = None
    assert other.tool("whoami") == (401, "no_certificate")


def test_a_key_ends_with_its_account(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    tab = Tab(app, "a", "bob")
    agent, gid, invite = connected(app, tab)
    waiting = Agent(app, "Agent B")
    tab.paste(waiting.code(invite))
    from annzarro.server.auth import AuthManager
    AuthManager(user_file=str(tmp_path / "users" / "users.json")).remove_user("bob")
    assert agent.tool("whoami")[0] == 401
    assert waiting.collect(invite)["status"] != "allowed"


def test_the_certificate(made):
    from cryptography import x509
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    made_for = x509.load_pem_x509_certificate(agent.certificate.encode())
    assert made_for.public_key() == agent.key.public_key()
    assert made_for.subject.rfc4514_string() == f"CN={gid}" and made_for.not_valid_after_utc.timestamp() == clock() + grants.TOKEN_DAYS * DAY
    assert made_for.not_valid_before_utc == certificates.BEGIN
    from annzarro.server.agent import identity
    issuer = x509.load_pem_x509_certificate(identity.read(app.config).certificate_file.read_bytes())
    made_for.verify_directly_issued_by(issuer)
    named = made_for.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value.key_identifier
    assert named == issuer.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
    assert not made_for.extensions.get_extension_for_class(x509.BasicConstraints).value.ca


def test_hello_names_the_grant_to_the_key_that_holds_it(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    told = agent.hello()["agent"]
    assert (told["grant"], told["name"], told["page"]) == (gid, "Agent A", "open") and "user" not in told
    assert agent.ask("GET", f"{wire.HELLO_PATH}?invite={invite}").get_json()["agent"]["user"] is True
    assert agent.ask("GET", f"{wire.HELLO_PATH}?invite={'A' * 16}").get_json()["agent"]["user"] is False
    assert Agent(app).hello()["agent"] is None


def test_initialize_gives_no_session_and_the_guide_needs_the_key(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert reply.status_code == 200 and "Mcp-Session-Id" not in reply.headers
    from annzarro.server.agent import guide, tools
    told = agent.ask("GET", wire.GUIDE_PATH).get_json()
    assert told["next"] == "use_tools" and len(told["guide"]) <= guide.MAX_TEXT
    assert {t["name"] for t in told["tools"]} == set(tools.TOOLS) - {"pair"}
    tab.post(f"grants/{gid}/pause")
    assert agent.ask("GET", wire.GUIDE_PATH).get_json()["next"] == "ask_resume"
    assert agent.ask("GET", wire.GUIDE_PATH, certified=False).status_code == 401
    assert app.test_client().get(wire.GUIDE_PATH).status_code == 401


def test_a_collect_signed_for_the_encrypted_address_is_none_on_the_pages_side(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    tab.paste(agent.code(invite))
    reply = app.test_client().post(wire.COLLECT_PATH, json=agent.body(invite))
    assert reply.get_json() == {"status": "waiting"} and wire.SIGNATURE_HEADER not in reply.headers
    assert agent.collect(invite)["status"] == "allowed"


def test_the_panel_says_when_the_way_becomes_readable(made):
    from annzarro.server.agent import key_check
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    assert tab.row(gid)["connected"]["what"] == "connected"
    key = key_grants.key_of(agent.spki)
    clock.on(5)
    key_check.of_key(app.config, key, "127.0.0.1", key_check.HTTP)
    assert (tab.row(gid)["way"], tab.row(gid)["connected"]["what"]) == ("http", "readable")


def test_a_new_key_ends_every_row_of_every_user(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    alice, bob = Tab(app, "a", "alice"), Tab(app, "b", "bob")
    agent, gid, _ = connected(app, alice)
    waiting, invite = Agent(app), bob.prompt()
    bob.paste(waiting.code(invite))
    versions = alice.poll()["version"], bob.poll()["version"]
    store.update(app.config, lambda data: len(key_grants.new_key(data, clock())))
    assert agent.collect() == {"status": "ended", "why": "new_key"} and waiting.collect(invite) == {"status": "ended", "why": "new_key"}
    assert alice.poll()["version"] != versions[0] and bob.poll()["version"] != versions[1]
    assert not store.read(app.config).get("invitations")


def test_a_held_collect_answers_the_paste(made, monkeypatch):
    import threading
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    monkeypatch.setattr(collect, "HOLD_S", 20)
    monkeypatch.setattr(collect, "HOLD_POLL_S", 0.02)
    waits, real = threading.Event(), collect.time.sleep
    monkeypatch.setattr(collect.time, "sleep", lambda s: (waits.set(), real(s)))
    told = []
    asking = threading.Thread(target=lambda: told.append(agent.collect(invite)))
    asking.start()
    assert waits.wait(20) and not told
    tab.paste(agent.code(invite))
    asking.join(20)
    assert told and told[0]["status"] == "allowed"


# ---- the machine ------------------------------------------------------------------------------------------------------------------------

def test_the_machine_has_a_cell_for_every_state_and_event():
    """``attached`` only where the page is open, what the event itself does to the page included."""
    for state in machine.STATES:
        for event in machine.EVENTS:
            for before in (True, False):
                if state == "attached" and not before:
                    continue                                    # an attached agent's page is open
                page_open = {"yes": True, "no": False}.get(machine.MOVES.get(event, {}).get("open"), before)
                after = machine.step(state, event, page_open)
                assert after.state in machine.STATES and (after.state != "attached" or page_open), (state, event, before)


def test_every_end_has_a_reason_the_contract_publishes():
    for event in machine.EVENTS:
        ends = [s for s in machine.STATES if s not in ("none", "ended") and machine.step(s, event, True).state == "ended"]
        assert not ends or event in grants.REASONS, event


def test_requests_are_not_agents_for_the_administrator(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    tab = Tab(app, "b", "bob")
    agent, invite = Agent(app), tab.prompt()
    row = tab.paste(agent.code(invite)).get_json()
    root = Page(app, "root")
    assert root.client.get("/api/v1/admin/agents").get_json() == {"agents": []} and tab.poll()["grants"] == []
    gid = agent.collect(invite)["grant"]
    assert gid == row["id"] and [g["id"] for g in root.client.get("/api/v1/admin/agents").get_json()["agents"]] == [gid]


# ---- what a row remembers when another takes its place ------------------------------------------------------------------------------------

def test_a_paste_pressed_before_a_deny_is_refused_also_after_the_key_asked_locally(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    code, seen = agent.code(invite), tab.poll()["version"]
    row = tab.paste(code, version=seen).get_json()
    tab.post(f"grants/{row['id']}/deny")
    assert local(app, agent)[1]["status"] == "pending"
    late = refused(tab.paste(code, version=seen), 409, "state_moved")
    assert agent.collect(invite) == {"status": "waiting"}
    assert tab.paste(code, version=late["version"]).status_code == 200 and agent.collect(invite)["status"] == "allowed"


def test_a_paste_pressed_before_a_remove_is_refused_whatever_took_the_rows_place(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    code, seen = agent.code(invite), tab.poll()["version"]
    for _ in range(2):
        version = refused(tab.paste(code, version="old"), 409, "state_moved")["version"]
        tab.paste(code, version=version)
        tab.post(f"grants/{agent.collect(invite)['grant']}/revoke")
        refused(tab.paste(code, version=seen), 409, "state_moved")
        local(app, agent)
        refused(tab.paste(code, version=seen), 409, "state_moved")


def test_a_code_pasted_after_its_invitation_ended_is_never_called_not_collected(made):
    """The user holds a newer invitation, so the paste is taken; the agent's own invitation is over, and it needs a new prompt."""
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    clock.on(key_grants.INVITATION_S - 60)
    tab.prompt()
    clock.on(60)
    assert tab.paste(agent.code(invite)).status_code == 200
    assert agent.collect(invite) == {"status": "invitation_ended"}
    clock.on(key_grants.REQUEST_S)
    assert tab.poll()["requests"][0]["ended"] == "not_collected" and agent.collect(invite) == {"status": "invitation_ended"}


def test_an_ended_request_is_remembered_ten_minutes_at_least(made):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    clock.on(key_grants.INVITATION_S - 1)
    tab.paste(agent.code(invite))
    clock.on(key_grants.REQUEST_S)                                  # it ends now; its invitation ended long before
    clock.on(key_grants.REQUEST_S - 1)
    assert agent.collect(invite) == {"status": "ended", "why": "not_collected"}
    clock.on(1)
    assert agent.collect(invite) == {"status": "invitation_ended"} and tab.poll()["requests"] == []


def test_a_new_key_locks_the_owners_pages_and_closes_every_page(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab)
    assert [g["id"] for g in levels.new_key(app.config)] == [gid] and levels.new_key(app.config) == []
    refused(tab.state(), 403, "locked")
    assert agent.collect(invite) == {"status": "ended", "why": "new_key"}
    assert {"open": "no", "locked": "on"}.items() <= machine.MOVES["new_key"].items()
