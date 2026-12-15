"""An account that goes, or whose password changes, takes its agents with it: removal (command line, admin route), password reset
(command line, admin route) and the user's own change. A token is also refused when the account is missing or is not the one the
grant was made for (design: a grant ties one agent to one user)."""
import json
from types import SimpleNamespace

import pytest

from annzarro import cli
from annzarro.server.admin import audit, state_dir as admin_dir
from annzarro.server.agent import activity, grants, proposals, renders, store, tokens
from annzarro.server.auth import AuthManager
from annzarro.tests.server.admin_helpers import PASSWORD, USER, login, unsafe_headers
from annzarro.tests.server.agent_helpers import Page, keep_view, make_world, upload, view_of
from annzarro.tests.server.test_agent_mcp import call, rpc
from annzarro.tests.server.test_agent_renders import document

NEW_PASSWORD = "another long password"


@pytest.fixture
def world(tmp_path):
    app = make_world(tmp_path, auth=True)
    return app, Page(app, "bob")


def _manager(app):
    return AuthManager(user_file=app.config["user_file"])


def _agent(app, page, name="bob agent"):
    token, gid = page.pair(name=name)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True}).status_code == 200
    return token, gid


def _works(app, token):
    """Whether ``token`` still reaches a tool."""
    reply = rpc(app.test_client(), "tools/call", {"name": "whoami", "arguments": {}}, token=token)
    return reply.status_code == 200 and reply.get_json()["result"]["isError"] is False


def _status(app, token):
    """The statuses of every tool an agent can name, and of a plain whoami: all 401 once the grant is gone."""
    client = app.test_client()
    listed = rpc(client, "tools/list").get_json()["result"]["tools"]
    assert listed, "no tool to try"
    return {t["name"]: rpc(client, "tools/call", {"name": t["name"], "arguments": {}}, token=token).status_code
            for t in listed if t["name"] != "pair"}


def _cli(tmp_path, app, *argv):
    """``annzarro user ...`` as run on the server's machine: the environment names the server's state directory."""
    cfg = tmp_path / "site.yaml"
    cfg.write_text(json.dumps({"server": {"log_file": str(tmp_path / "cli.log"), "state_dir": app.config["state_dir"]},
                               "auth": {"user_file": app.config["user_file"]}}))
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("ANNZARRO_HOME", app.config["state_dir"])
        return cli.main(["--config", str(cfg), "user", *argv])


def _admin(app, method, path, **body):
    client = login(app, "root")
    return getattr(client, method)(f"/api/v1/admin/users/{path}", data=json.dumps(body), headers=unsafe_headers(client))


def _remove_by_cli(tmp_path, app, page):
    assert _cli(tmp_path, app, "remove", "--username", "bob") == 0


def _remove_by_admin(tmp_path, app, page):
    assert _admin(app, "delete", "bob").status_code == 200


def _reset_by_cli(tmp_path, app, page):
    assert _cli(tmp_path, app, "passwd", "--username", "bob", "--password", NEW_PASSWORD) == 0


def _reset_by_admin(tmp_path, app, page):
    assert _admin(app, "post", "bob/password", password=NEW_PASSWORD).status_code == 200


def _change_own(tmp_path, app, page):
    reply = page.client.post("/api/v1/account/password", data=json.dumps({"current": PASSWORD, "new": NEW_PASSWORD}),
                             headers=unsafe_headers(page.client))
    assert reply.status_code == 200, reply.get_data()


REMOVALS = [_remove_by_cli, _remove_by_admin]
CHANGES = [_reset_by_cli, _reset_by_admin, _change_own]


def _proposal(app, gid, user="user:bob"):
    """A pending proposal card of ``user``, put into the index past the route."""
    now = grants.clock()
    held = store.read(app.config)["grants"][gid]
    row = {"id": "p1", "user": user, "grant": gid, "agent": held["name"], "dataset": "a.zarr", "status": "pending", "created_ts": now,
           "expires_ts": now + 3600, "reviewing_until": None, "bytes": 2, "account": held.get("account")}
    proposals.update(app.config, lambda data: data["proposals"].__setitem__("p1", row))
    (proposals.root_dir(app.config) / "p1.json").write_text("{}")


def _audit(app, action):
    with open(audit._path(admin_dir(app.config)), encoding="utf-8") as handle:
        return [r for r in (json.loads(line) for line in handle if line.strip()) if r["action"] == action]


@pytest.mark.parametrize("remove", REMOVALS)
def test_removing_a_user_ends_their_agents_and_a_new_account_of_the_name_inherits_nothing(tmp_path, world, remove):
    app, page = world
    token, gid = _agent(app, page)
    assert _works(app, token)
    keep_view(app.config, "user:bob")
    waiting = page.post("pairing").get_json()["code"]
    other_token, _ = _agent(app, Page(app, "alice"), name="alice agent")
    _proposal(app, gid)

    remove(tmp_path, app, page)

    assert set(_status(app, token).values()) == {401}
    data = store.read(app.config)
    assert not [g for g in data["grants"].values() if g["user"] == "user:bob"]
    assert "user:bob" not in data["codes"] and view_of(app.config, "user:bob") is None
    assert app.test_client().post("/api/v1/agent/pair", json={"code": waiting, "name": "late"}).status_code != 200
    assert not proposals.read(app.config)["proposals"] and not (proposals.root_dir(app.config) / "p1.json").exists()
    assert _works(app, other_token), "another user's agent goes on"
    record, = _audit(app, "agent.account_removed")
    assert record["target"] == "bob" and record["detail"] == {"agents": 1}

    _manager(app).create_user("bob", PASSWORD)
    body = Page(app, "bob").get("state").get_json()
    assert body["grants"] == [] and body["activity_tail"] == [] and body["pairing"] is None
    assert set(_status(app, token).values()) == {401}


@pytest.mark.parametrize("change", CHANGES)
def test_a_new_password_ends_the_agents(tmp_path, world, change):
    app, page = world
    token, gid = _agent(app, page)
    keep_view(app.config, "user:bob")
    waiting = page.post("pairing").get_json()["code"]
    _proposal(app, gid)

    change(tmp_path, app, page)

    assert proposals.read(app.config)["proposals"]["p1"]["status"] == "withdrawn"

    assert set(_status(app, token).values()) == {401}
    data = store.read(app.config)
    assert data["grants"][gid]["status"] == "revoked" and "user:bob" not in data["codes"]
    assert view_of(app.config, "user:bob") is None
    assert app.test_client().post("/api/v1/agent/pair", json={"code": waiting, "name": "late"}).status_code != 200
    texts = [r["text"] for r in activity.of(app.config, "user:bob")[0]]
    assert "Your password changed: 1 agent ended." in texts
    record = _audit(app, "agent.password_reset")[-1]
    assert record["detail"] == {"agents": 1} and record["actor"] == "annzarro", "not the user: an administrator may have done it"


@pytest.mark.parametrize("end", REMOVALS + CHANGES)
def test_a_drawing_that_waits_does_not_outlive_the_access(tmp_path, world, end):
    app, page = world
    token, gid = _agent(app, page)
    with app.app_context():
        req = renders.create(app.config, "user:bob", store.read(app.config)["grants"][gid], dataset="a.zarr", document=document(),
                             purpose="figure", panels=None, formats=None, width=None, height=None, scale=None, reason="")

    end(tmp_path, app, page)

    left = renders.read(app.config)["requests"].get(req["id"])
    if end in REMOVALS:
        assert left is None and not (renders.root_dir(app.config) / req["id"]).exists()
    else:
        assert left["status"] == "cancelled" and left["why"] == "The agent was revoked."


def _table(app, change):
    path = app.config["user_file"]
    with open(path, encoding="utf-8") as handle:
        table = json.load(handle)
    change(table)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(table, handle)


def _prove(app, gid):
    reply = app.test_client().post("/api/v1/agent/prove", json={"grant": gid, "nonce": "0" * 32})
    assert reply.status_code == 200
    return reply.get_json()["proof"]


def _real_proof(app, gid):
    from annzarro.server.agent import prove
    grant = store.read(app.config)["grants"][gid]
    return prove.proof_of(bytes.fromhex(grant["proof_key"]), app.extensions["annzarro_agent"].instance, gid, "0" * 32)


def test_an_account_removed_by_hand_is_refused_and_one_made_again_under_the_name_is_another(tmp_path, world):
    app, page = world
    token, gid = _agent(app, page)
    waiting = page.post("pairing").get_json()["code"]
    assert _prove(app, gid) == _real_proof(app, gid)

    _table(app, lambda table: table.pop("bob"))
    assert store.read(app.config)["grants"][gid]["status"] == "allowed", "nothing but the table changed"
    assert set(_status(app, token).values()) == {401}
    assert _prove(app, gid) != _real_proof(app, gid)
    assert app.test_client().post("/api/v1/agent/pair", json={"code": waiting, "name": "late"}).status_code != 200

    _manager(app).create_user("bob", PASSWORD)
    assert set(_status(app, token).values()) == {401}
    assert _prove(app, gid) != _real_proof(app, gid)
    assert app.test_client().post("/api/v1/agent/pair", json={"code": waiting, "name": "late"}).status_code != 200, "the old code"


def test_a_password_set_where_the_agent_store_is_not_known_still_ends_the_agents(tmp_path, world):
    app, page = world
    token, gid = _agent(app, page)
    manager = _manager(app)
    manager.agent_config = {"state_dir": str(tmp_path / "elsewhere")}

    manager.set_password("bob", NEW_PASSWORD)

    assert set(_status(app, token).values()) == {401}
    assert _prove(app, gid) != _real_proof(app, gid)
    assert not (tmp_path / "elsewhere").exists(), "no agent store there: nothing is made"


def test_removing_a_user_of_a_server_that_never_had_agents_writes_no_agent_file(tmp_path):
    from annzarro.tests.server.admin_helpers import make_app
    state = tmp_path / "state"
    app = make_app(tmp_path, state_dir=str(state))
    manager = _manager(app)
    manager.agent_config = app.config

    assert manager.remove_user(USER)

    assert not list(tmp_path.rglob("agent*")) and not (state / "run").exists()


def test_a_refused_removal_ends_nothing(tmp_path, world):
    app, page = world
    token, gid = _agent(app, Page(app, "root"), name="root agent")
    assert _cli(tmp_path, app, "remove", "--username", "root") == 1
    assert _works(app, token)


# ---- an account that left without the server's store being told ------------------------------------------------------------------

MARK = "OLD-BOB-VIEW"


def _by_hand(tmp_path, app):
    _table(app, lambda table: table.pop("bob"))


def _by_cli_elsewhere(tmp_path, app):
    """``annzarro user remove`` whose configuration names another state directory than the server's."""
    elsewhere = {"state_dir": str(tmp_path / "elsewhere"), "user_file": app.config["user_file"]}
    assert _cli(tmp_path, SimpleNamespace(config=elsewhere), "remove", "--username", "bob") == 0
    assert _manager(app).get_user("bob") is None


GONE = [_by_hand, _by_cli_elsewhere]


def _everything(app, page):
    """An allowed agent of bob with a kept view, an activity line, a queued drawing and a pending proposal."""
    token, gid = _agent(app, page)
    assert page.put("view", upload(view={"v": 1, "constants": {"focusedGene": MARK}})).status_code == 200
    seen, is_error = call(app.test_client(), token, "get_view")
    assert not is_error and MARK in json.dumps(seen), "control: the agent sees the view"
    with app.app_context():
        req = renders.create(app.config, "user:bob", store.read(app.config)["grants"][gid], dataset="a.zarr", document=document(),
                             purpose="figure", panels=None, formats=None, width=None, height=None, scale=None, reason="")
        assert renders.may_draw(app.config, {"id": gid, "user": "user:bob"}, "a.zarr").code != "not_allowed", "control"
    _proposal(app, gid)
    return token, gid, req["id"]


def _listed(app):
    body = Page(app, "bob").get("state").get_json()
    return {"grants": body["grants"], "activity": body["activity_tail"], "renders": body["renders"], "drawn": body["drawn"],
            "proposals": body["proposals"],
            "kept": [r for r in renders.read(app.config)["requests"].values() if r["user"] == "user:bob"]
                    + [p for p in proposals.read(app.config)["proposals"].values() if p["user"] == "user:bob"],
            "view": view_of(app.config, "user:bob")}


@pytest.mark.parametrize("gone", GONE)
def test_a_new_account_lists_nothing_of_one_the_store_was_not_told_about(tmp_path, world, gone):
    app, page = world
    token, gid, rid = _everything(app, page)

    gone(tmp_path, app)
    _manager(app).create_user("bob", PASSWORD)

    with app.app_context():
        assert renders.may_draw(app.config, {"id": gid, "user": "user:bob"}, "a.zarr").code == "not_allowed", "before any page load"
    left = _listed(app)
    assert not any(left.values()), left
    assert gid not in store.read(app.config)["grants"] and not (renders.root_dir(app.config) / rid).exists()
    assert not (proposals.root_dir(app.config) / "p1.json").exists()
    assert _audit(app, "agent.account_purged")[-1]["detail"] == {"agents": 1}
    # a call of the old agent that was still under way writes its line after the purge
    activity.record(app.config, user="user:bob", text="late", action="agent.tool", grant=gid, agent="bob agent", via="agent")
    assert not _listed(app)["activity"]


@pytest.mark.parametrize("gone", GONE)
def test_the_new_accounts_agent_does_not_read_the_old_view(tmp_path, world, gone):
    app, page = world
    _everything(app, page)
    gone(tmp_path, app)
    _manager(app).create_user("bob", PASSWORD)

    token, gid = _agent(app, Page(app, "bob"), name="new bob agent")

    shown, is_error = call(app.test_client(), token, "get_view")
    assert not is_error and MARK not in json.dumps(shown), shown


def test_a_grant_that_names_no_account_is_nobodys_with_sign_in(world):
    app, page = world
    token, gid = _agent(app, page)
    store.update(app.config, lambda data: data["grants"][gid].pop("account", None))
    assert set(_status(app, token).values()) == {401}


def test_a_grant_that_names_no_account_keeps_working_without_sign_in(tmp_path):
    app = make_world(tmp_path, auth=False)
    page = Page(app)
    token, gid = page.pair(name="owner agent")
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    store.update(app.config, lambda data: data["grants"][gid].pop("account", None))
    assert "account" not in store.read(app.config)["grants"][gid]
    assert _works(app, token)
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "off"}).status_code == 200
    assert [g["id"] for g in page.get("state").get_json()["grants"]] == [gid] and _works(app, token)


def test_the_pages_of_an_owner_without_sign_in_purge_nothing(tmp_path):
    app = make_world(tmp_path, auth=False)
    page = Page(app)
    token, gid = page.pair(name="owner agent")
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    assert [g["id"] for g in page.get("state").get_json()["grants"]] == [gid] and _works(app, token)


@pytest.mark.parametrize("account", [7, True, {}, {"id": 1}, [], "text"], ids=["int", "bool", "empty-dict", "dict", "empty-list", "text"])
def test_a_malformed_account_in_the_store_is_nobody_s_and_no_page_route_fails(world, account):
    """The store is a file: whatever stands there for an account, the grant is not this user's and the page still answers."""
    app, page = world
    token, gid = _agent(app, page)
    store.update(app.config, lambda data: data["grants"][gid].update(account=account))

    assert _works(app, token) is False
    reply = page.get("state")
    assert reply.status_code == 200
    assert gid not in [g["id"] for g in reply.get_json()["grants"]], "not the same account: purged"
    assert gid not in store.read(app.config)["grants"]


@pytest.mark.parametrize("spell", [float, bool], ids=["float", "bool"])
def test_an_account_id_of_another_type_in_the_store_is_nobody_s(world, monkeypatch, spell):
    """``1.0 == 1`` and ``True == 1`` in Python: an id is the same account only where its type is the same too. AnnZarro makes text
    ids; a number is what a users file written by hand may hold, stood in here through ``account_of``."""
    app, page = world
    token, gid = _agent(app, page)
    stamp = store.read(app.config)["grants"][gid]["account"][1]
    monkeypatch.setattr(tokens, "account_of", lambda config, user: [1, stamp])
    store.update(app.config, lambda data: data["grants"][gid].update(account=[1, stamp]))
    assert _works(app, token), "control: the account's own id"
    store.update(app.config, lambda data: data["grants"][gid].update(account=[spell(1), stamp]))

    assert tokens.same_account(app.config, "user:bob", [spell(1), stamp]) is False
    assert _works(app, token) is False
    reply = page.get("state")
    assert reply.status_code == 200
    assert gid not in [g["id"] for g in reply.get_json()["grants"]], "not the same account: purged"
    assert gid not in store.read(app.config)["grants"]
