"""A row that its agent changes, or that leaves the store, between the user's decision and the answer to it (contract 0.10.0, 6.3 and 7.1).

An agent that collects a new request makes the store forget the older rows of its key. What the user did was stored before: the answer says so."""
import pytest

from annzarro.server.agent import grants, levels, page_routes, pages, store
from annzarro.tests.server.agent_helpers import kept
from annzarro.tests.server.agent_keys import Agent, Tab, connected, world


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    app.testing = False
    app.config["PROPAGATE_EXCEPTIONS"] = False          # an error is an answer of 500, as it is for the page
    return app, clock, Tab(app, "a")


@pytest.mark.parametrize("press", ["paste", "use here"])
def test_an_agent_that_collects_before_the_page_has_its_answer_is_no_error(made, monkeypatch, press):
    """It waits for the paste, so it often comes in that moment. What the user did was stored, and the page is told so."""
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    if press == "use here":
        gid = tab.paste(agent.code(invite)).get_json()["id"]
    real, told = pages.pressed, []

    def then_it_collects(*args):
        real(*args)
        told.append(agent.collect(invite))
    monkeypatch.setattr(pages, "pressed", then_it_collects)
    reply = tab.paste(agent.code(invite)) if press == "paste" else tab.use_here(gid)
    assert told[0]["status"] == "allowed" and reply.status_code == 200
    body = reply.get_json()
    assert (body["id"], body["status"], body["ended"]) == (told[0]["grant"], "waiting", None)
    assert tab.row(body["id"])["status"] == "allowed", "the next look at the state shows the agent"


@pytest.mark.parametrize("press", ["paste", "use here"])
def test_a_request_that_left_the_store_is_shown_as_it_was_decided(made, monkeypatch, press):
    app, clock, tab = made
    agent, invite = Agent(app), tab.prompt()
    gid = tab.paste(agent.code(invite)).get_json()["id"]
    real = pages.pressed
    monkeypatch.setattr(pages, "pressed", lambda *args: (real(*args), _forget(app, gid)))
    reply = tab.paste(agent.code(invite)) if press == "paste" else tab.use_here(gid)
    assert reply.status_code == 200 and reply.get_json()["status"] == "waiting" and gid not in store.read(app.config)["grants"]


def _forget(app, gid):
    store.update(app.config, lambda data: data["grants"].pop(gid, None) and None)


def _ended_and_pasted_again(app, tab):
    """``(grant id, collect)``: an agent that was paused and removed, and whose new request waits. ``collect()`` makes the store forget the grant."""
    agent, gid, _ = connected(app, tab)
    assert tab.post(f"grants/{gid}/pause", {}).status_code == 200 and tab.post(f"grants/{gid}/revoke", {}).status_code == 200
    invite = tab.prompt()
    first = tab.paste(agent.code(invite))
    assert first.status_code == 409 and tab.paste(agent.code(invite), version=first.get_json()["version"]).status_code == 200

    def collect():
        assert agent.collect(invite)["status"] == "allowed" and gid not in store.read(app.config)["grants"]
    return gid, collect


def test_a_level_whose_row_is_forgotten_before_the_answer_is_answered(made, monkeypatch):
    app, clock, tab = made
    gid, collect = _ended_and_pasted_again(app, tab)
    real = levels.choose

    def then_it_collects(*args):
        grant = real(*args)
        collect()
        return grant
    monkeypatch.setattr(levels, "choose", then_it_collects)
    reply = tab.post(f"grants/{gid}/level", {"level": "ask", "page": tab.load})
    assert reply.status_code == 200, reply.get_data()
    assert [reply.get_json()[key] for key in ("id", "status", "level")] == [gid, "revoked", "ask"]


@pytest.mark.parametrize("renew", [False, True])
def test_a_level_given_to_a_row_that_leaves_is_not_said_to_be_in_force(made, monkeypatch, renew):
    app, clock, tab = made
    gid = connected(app, tab)[1]
    body = {"level": "add", "page": tab.load, "version": tab.row(gid)["version"]}
    if renew:
        assert tab.post(f"grants/{gid}/level", body).get_json()["level"] == "add"
    name = "renew" if renew else "choose"
    real = getattr(levels, name)

    def then_it_goes(*args):
        grant = real(*args)
        _forget(app, gid)
        return grant
    monkeypatch.setattr(levels, name, then_it_goes)
    reply = tab.post(f"grants/{gid}/level", {**body, "renew": renew})
    assert reply.status_code == 200, reply.get_data()
    assert (reply.get_json()["id"], reply.get_json()["level"]) == (gid, "ask")


def test_a_refusal_whose_row_is_forgotten_before_the_answer_stays_a_refusal(made, monkeypatch):
    app, clock, tab = made
    gid, collect = _ended_and_pasted_again(app, tab)
    real, done = store.read, []

    def after_the_refusal(error, *args):
        """Every look at the store from here on is watched: the agent collects after the first."""
        def read(config):
            found = real(config)
            if not done:
                done.append(True)
                collect()
            return found
        monkeypatch.setattr(store, "read", read)
        return real_error(error, *args)
    real_error = page_routes._error
    monkeypatch.setattr(page_routes, "_error", after_the_refusal)
    reply = tab.post(f"grants/{gid}/resume", {"version": "0.0"})
    assert done and (reply.status_code, reply.get_json()["error"]) == (409, "state_moved")
    assert reply.get_json()["grant"]["id"] == gid, "the row as that one look had it"


def test_a_refusal_whose_row_is_gone_already_names_no_grant(made, monkeypatch):
    app, clock, tab = made
    gid, collect = _ended_and_pasted_again(app, tab)
    real = page_routes._error
    monkeypatch.setattr(page_routes, "_error", lambda *args: (collect(), real(*args))[1])
    reply = tab.post(f"grants/{gid}/resume", {"version": "0.0"})
    assert (reply.status_code, reply.get_json()) == (409, {"error": "state_moved"})


@pytest.mark.parametrize("path,body", [("allow", {"datasets": ["a.zarr"], "see_view": False}),
                                       ("scope", {"dataset": "a.zarr", "images": "off", "values": True})])
def test_a_choice_that_stands_in_part_is_told_and_recorded_where_its_row_has_gone(made, monkeypatch, path, body):
    app, clock, tab = made
    app.config["agent"] = {**(app.config.get("agent") or {}), "values": True}
    gid, real = connected(app, tab)[1], store.update

    def then_it_goes(config, mutate):
        try:
            return real(config, mutate)
        except grants.GrantError as error:
            if error.lowered:
                monkeypatch.setattr(store, "update", real)
                _forget(app, gid)
            raise
    monkeypatch.setattr(store, "update", then_it_goes)
    reply = tab.post(f"grants/{gid}/{path}", {**body, "version": "of before"})
    assert gid not in store.read(app.config)["grants"], "the choice was lowered in part, and the row went"
    assert reply.status_code in (403, 409), reply.get_data()
    if reply.status_code == 409:
        told = reply.get_json()["grant"]
        assert told["id"] == gid and (told["see_view"] is False if path == "allow" else told["scopes"][kept(app, "a.zarr")]["images"] == "off")
    assert any(row["text"].endswith("changed what \"Agent A\" may receive.") for row in tab.get("activity").get_json()["records"])
