"""``POST /api/v1/agent/prove`` (amendment 5, Part A) and the administrator's agent routes (C9)."""
import hashlib
import hmac
import json
import os

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import grants, limits, store
from annzarro.tests.server.agent_helpers import OTHER_SITE, Page, make_world
from annzarro.tests.server.test_agent_mcp import new_session, rpc, call

PROVE = "/api/v1/agent/prove"
NONCE = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


@pytest.fixture(params=["login", "owner"])
def world(request, tmp_path):
    app = make_world(tmp_path, auth=request.param == "login")
    return app, Page(app, "alice"), app.test_client()


def expected(token, instance, gid, nonce):
    key = hmac.new(token.encode(), b"annzarro server proof v1", hashlib.sha256).hexdigest()
    return hmac.new(bytes.fromhex(key), "\0".join(("grant", instance, gid, nonce)).encode(), hashlib.sha256).hexdigest()


def prove(client, gid, nonce=NONCE, **kw):
    return client.post(PROVE, json={"grant": gid, "nonce": nonce}, **kw)


def test_a_live_grant_gets_the_proof_its_token_derives(world):
    app, page, client = world
    token, gid = page.pair()
    reply = prove(client, gid)
    instance = app.extensions["annzarro_agent"].instance
    assert reply.status_code == 200 and reply.get_json() == {"instance": instance, "proof": expected(token, instance, gid, NONCE)}
    assert reply.headers["Cache-Control"] == "no-store" and reply.headers["X-AnnZarro-Instance"] == instance


def test_the_server_keeps_K_never_the_token_and_K_does_not_open_mcp(world):
    app, page, client = world
    token, gid = page.pair()
    text = open(store.path(app.config)).read()
    key = grants.proof_key(token)
    assert token not in text and key in text and grants.token_hash(token) in text
    assert key == hmac.new(token.encode(), b"annzarro server proof v1", hashlib.sha256).hexdigest() and key != token
    assert rpc(client, "tools/list", token=key).status_code == 401 and rpc(client, "tools/list", token="azagt_" + key[:43]).status_code == 401


def test_a_fresh_nonce_gives_a_different_proof_and_an_old_answer_does_not_fit_a_new_nonce(world):
    app, page, client = world
    token, gid = page.pair()
    first = prove(client, gid, "a" * 32).get_json()["proof"]
    second = prove(client, gid, "b" * 32).get_json()["proof"]
    assert first != second and first == prove(client, gid, "a" * 32).get_json()["proof"], "deterministic for one nonce, different for another"
    instance = app.extensions["annzarro_agent"].instance
    assert second != expected(token, instance, gid, "a" * 32), "a replayed answer fails against a fresh nonce"


@pytest.mark.parametrize("end", ["revoke", "expire", "unknown", "session"])
def test_an_unknown_ended_expired_or_keyless_grant_answers_with_the_same_shape_and_a_proof_no_token_makes(world, end, monkeypatch):
    app, page, client = world
    token, gid = page.pair()
    instance = app.extensions["annzarro_agent"].instance
    if end == "revoke":
        page.post(f"grants/{gid}/revoke")
    elif end == "expire":
        real = grants.clock
        monkeypatch.setattr(grants, "clock", lambda: real() + 31 * 86400)
    elif end == "unknown":
        gid = "f" * 16
    elif end == "session":
        session = new_session(client)
        gid = call(client, None, "pair", {"code": page.post("pairing").get_json()["code"], "name": "S"}, session=session)[0]["grant"]
    reply = prove(client, gid)
    assert reply.status_code == 200 and set(reply.get_json()) == {"instance", "proof"} and reply.get_json()["instance"] == instance
    assert len(reply.get_json()["proof"]) == 64
    assert reply.get_json()["proof"] != expected(token, instance, gid, NONCE)
    assert reply.get_json() == prove(client, gid).get_json(), "stable for one nonce, so it reveals nothing by varying"
    live_token, live_gid = page.pair(name="control") if end != "expire" else (None, None)
    if live_gid:
        assert prove(client, live_gid).get_json()["proof"] == expected(live_token, instance, live_gid, NONCE)


def test_a_grant_made_before_the_key_existed_has_no_key_and_gets_the_decoy(world):
    app, page, client = world
    token, gid = page.pair()
    store.update(app.config, lambda data: data["grants"][gid].pop("proof_key"))
    instance = app.extensions["annzarro_agent"].instance
    assert prove(client, gid).get_json()["proof"] != expected(token, instance, gid, NONCE)


@pytest.mark.parametrize("body", [None, {}, {"grant": "x"}, {"nonce": NONCE}, {"grant": 5, "nonce": NONCE}, {"grant": "x" * 65, "nonce": NONCE},
                                  {"grant": "x", "nonce": "A" * 32}, {"grant": "x", "nonce": "a" * 31}, {"grant": "x", "nonce": "a" * 33},
                                  {"grant": "x", "nonce": "g" * 32}, {"grant": "x", "nonce": 5}, {"grant": "x", "nonce": ["a" * 32]}])
def test_a_malformed_request_is_a_400(world, body):
    app, page, client = world
    reply = client.post(PROVE, json=body)
    assert (reply.status_code, reply.get_json()) == (400, {"error": "bad_request"})


def test_prove_takes_no_bearer_and_no_cookie_and_does_not_need_the_forgery_header(world):
    app, page, client = world
    token, gid = page.pair()
    reply = prove(client, gid, headers={"Authorization": f"Bearer {token}"})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"})
    instance = app.extensions["annzarro_agent"].instance
    signed_in = page.client
    assert prove(signed_in, gid, headers={"X-AnnZarro-CSRF": ""}).get_json()["proof"] == expected(token, instance, gid, NONCE), "a cookie changes nothing"
    assert b"proof" not in client.get(PROVE).get_data(), "a GET is not served as a proof"


def test_prove_has_no_limit_and_writes_nothing(world, monkeypatch):
    """3h item 7: a proof costs one HMAC; a counter here let any account on the machine stop another's agent."""
    app, page, client = world
    token, gid = page.pair()
    prove(client, gid)                                 # the decoy secret is made once
    writes, real = [], atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: writes.append(os.path.basename(path)) or real(path, *a, **k))
    assert {prove(client, gid).status_code for _ in range(1000)} == {200}
    assert not {store.FILE, limits.FILE} & set(writes)


@pytest.mark.parametrize("header", [{"Origin": "http://localhost"}, {"Sec-Fetch-Site": "same-origin"}])
def test_prove_refuses_a_browser(world, header):
    app, page, client = world
    token, gid = page.pair()
    reply = prove(client, gid, headers=header)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "browser_request"})


def test_prove_refuses_a_name_the_server_does_not_answer_to(tmp_path):
    app = make_world(tmp_path, auth=True)
    reply = prove(app.test_client(), "nobody00", headers={"Host": "attacker.example"})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "unknown_host"})


def test_prove_does_not_say_which_grants_exist_by_its_timing_or_its_status(world):
    app, page, client = world
    token, gid = page.pair()
    page.post(f"grants/{gid}/revoke")
    assert prove(client, gid).status_code == prove(client, "0" * 16).status_code == 200


def test_prove_is_absent_when_agents_are_off(tmp_path):
    from annzarro.tests.server.agent_helpers import make_agent_app
    app = make_agent_app(tmp_path, agent={"connections": False})
    assert b"proof" not in app.test_client().post(PROVE, json={"grant": "x", "nonce": NONCE}).get_data()
    assert not [r for r in app.url_map.iter_rules() if "prove" in r.rule]


# ---- the administrator's routes (C9) ---------------------------------------------------------------------------------------

def test_the_administrator_lists_every_users_grants_without_token_material_and_revokes_one(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob, root = Page(app, "alice"), Page(app, "bob"), Page(app, "root")
    ta, ga = alice.pair(name="Alice's")
    tb, gb = bob.pair(name="Bob's")
    page = root.client.get("/api/v1/admin/agents")
    assert page.status_code == 200
    rows = {r["id"]: r for r in page.get_json()["agents"]}
    assert set(rows) == {ga, gb} and rows[ga]["user"] == "alice" and rows[gb]["user"] == "bob"
    blob = page.get_data(as_text=True)
    assert ta not in blob and tb not in blob and grants.token_hash(ta) not in blob and grants.proof_key(ta) not in blob and "token_hash" not in blob
    from annzarro.tests.server.admin_helpers import unsafe_headers
    ended = root.client.post(f"/api/v1/admin/agents/{ga}/revoke", headers=unsafe_headers(root.client), data="{}")
    assert ended.status_code == 200 and ended.get_json()["status"] == "revoked"
    assert alice.get("state").get_json()["grants"][0]["status"] == "revoked"
    assert bob.get("state").get_json()["grants"][0]["status"] == "pending"
    from annzarro.server.agent import tokens
    assert tokens.authenticate(app.config, ta, "x") is None and tokens.authenticate(app.config, tb, "x")
    from annzarro.server.admin import audit, state_dir
    assert audit.verify(state_dir(app.config))["ok"]
    rows = [json.loads(l) for l in open(os.path.join(state_dir(app.config), "audit.jsonl"))]
    mine = [r for r in rows if r["action"] == "agent.admin_revoke"]
    assert len(mine) == 1 and mine[0]["actor"] == "root" and mine[0]["target"] == ga
    assert root.client.post("/api/v1/admin/agents/nope/revoke", headers=unsafe_headers(root.client), data="{}").status_code == 404
    again = root.client.post(f"/api/v1/admin/agents/{ga}/revoke", headers=unsafe_headers(root.client), data="{}")
    assert again.status_code == 409


def test_the_administrator_routes_refuse_everyone_but_an_administrator_and_a_bearer_token(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice = Page(app, "alice")
    token, gid = alice.pair()
    from annzarro.tests.server.admin_helpers import unsafe_headers
    assert alice.client.get("/api/v1/admin/agents").status_code == 403
    assert alice.client.post(f"/api/v1/admin/agents/{gid}/revoke", headers=unsafe_headers(alice.client), data="{}").status_code == 403
    signed_out = (401, {"error": "Authentication required", "reason": "login_required"})
    for headers in ({}, {"Authorization": f"Bearer {token}"}):      # a bearer token is no sign-in: the same answer with it
        reply = app.test_client().get("/api/v1/admin/agents", headers=headers)
        assert (reply.status_code, reply.get_json()) == signed_out, headers
    assert alice.get("state").get_json()["grants"][0]["status"] == "pending"


def test_the_administrator_routes_exist_only_where_agents_are_on(tmp_path):
    from annzarro.tests.server.agent_helpers import make_agent_app
    on = make_agent_app(tmp_path / "a", auth=True)
    off = make_agent_app(tmp_path / "b", auth=True, agent={"connections": False})
    assert [r.rule for r in on.url_map.iter_rules() if r.rule.startswith("/api/v1/admin/agents")]
    assert not [r for r in off.url_map.iter_rules() if r.rule.startswith("/api/v1/admin/agents")]


def test_the_administrators_list_is_ordered_oldest_first_and_paused_means_the_grants_or_its_users_pause_all(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob, root = Page(app, "alice"), Page(app, "bob"), Page(app, "root")
    _, first = alice.pair(name="first")
    _, second = bob.pair(name="second")
    _, third = alice.pair(name="third")
    bob.post("pause-all")
    alice.post(f"grants/{third}/pause")
    rows = root.client.get("/api/v1/admin/agents").get_json()["agents"]
    assert [r["id"] for r in rows] == [first, second, third]
    assert [r["paused"] for r in rows] == [False, True, True]
    assert set(rows[0]) == {"id", "name", "status", "created", "last_used", "last_address", "datasets", "level", "level_page", "max_level", "see_view", "scopes", "paused", "expires", "user"}


# ---- review L3 and L5 ---------------------------------------------------------------------------------------------------------

def test_the_decoy_proof_of_an_unknown_grant_is_the_same_in_every_worker(tmp_path):
    """A second worker is a second process: its module state is new. Two requests with one nonce must not tell a real grant from a made-up one."""
    import importlib
    from annzarro.server.agent import prove as prove_module
    app = make_world(tmp_path, auth=False)
    client = app.test_client()
    nonce = "ab" * 16
    ask = lambda gid: client.post("/api/v1/agent/prove", json={"grant": gid, "nonce": nonce}).get_json()["proof"]
    first = ask("agt_unknown00000000")
    importlib.reload(prove_module)             # a worker started after the first one answered
    assert ask("agt_unknown00000000") == first, "the decoy must not depend on the process"
    assert ask("agt_other000000000000") != first, "but it differs by grant id, as a real key does"


def test_the_administrator_routes_refuse_a_bearer_header_even_from_a_signed_in_administrator(tmp_path):
    from annzarro.tests.server.admin_helpers import unsafe_headers
    app = make_world(tmp_path, auth=True)
    alice, root = Page(app, "alice"), Page(app, "root")
    token, gid = alice.pair()
    bearer = {"Authorization": f"Bearer {token}"}
    reply = root.client.get("/api/v1/admin/agents", headers=bearer)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"})
    reply = root.client.post(f"/api/v1/admin/agents/{gid}/revoke", headers={**unsafe_headers(root.client), **bearer}, data="{}")
    assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"})
    assert alice.get("state").get_json()["grants"][0]["status"] == "pending", "nothing was revoked"
    assert root.client.get("/api/v1/admin/agents", headers={"Authorization": "Basic eDp5"}).status_code == 200, "other schemes pass (C2)"


def test_a_grant_of_the_other_login_mode_gets_the_decoy(world):
    """3h L4: a grant made with sign-in proves nothing on a server without it, and the other way round."""
    app, page, client = world
    token, gid = page.pair()
    other = grants.OWNER if app.config["auth_enabled"] else "user:alice"
    store.update(app.config, lambda data: data["grants"][gid].update(user=other))
    instance = app.extensions["annzarro_agent"].instance
    reply = prove(client, gid)
    assert reply.status_code == 200 and reply.get_json()["proof"] != expected(token, instance, gid, NONCE)
