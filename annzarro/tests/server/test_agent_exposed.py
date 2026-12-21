"""Secrets that travel unprotected, other starts, other login modes and broken bodies (M2-CONTRACT 3h, L1 to L4 and L7)."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import grants, limits, owner, pairing, store
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_token, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, new_session, rpc
from annzarro.tests.server.test_agent_owner import LOCAL, PAGE_OK, handshake, unlock_key

FAR = {"REMOTE_ADDR": "203.0.113.7"}


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def _whoami(app, token, **kw):
    return rpc(app.test_client(), "tools/call", {"name": "whoami", "arguments": {}}, token, **kw)


# ---- L1: what counts as a proxy --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("header", [{"Forwarded": "for=203.0.113.7"}, {"X-Real-IP": "203.0.113.7"}, {"Via": "1.1 front"},
                                    {"X-Forwarded-For": "203.0.113.7"}])
def test_every_proxy_header_of_an_undeclared_proxy_refuses_plain_http(tmp_path, header):
    app = make_world(tmp_path)
    code = Page(app).post("pairing").get_json()["code"]
    reply = app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "x"}, headers=header)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})


def test_behind_a_declared_proxy_a_request_without_forwarded_for_is_refused_and_nothing_is_spent(tmp_path):
    """Q2: it never came through the proxy, so it is not loopback, and no network has seen its secret."""
    app = make_world(tmp_path, proxy_count=1, hosted=True)
    page = Page(app)
    page.headers = {**page.headers, "X-Forwarded-For": "127.0.0.1"}
    token, gid = page.pair(headers=page.headers)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    code = page.post("pairing").get_json()["code"]
    client = app.test_client()
    for environ in ({}, FAR):
        assert _whoami(app, token, environ_base=environ).status_code == 403
        reply = client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base=environ)
        assert reply.get_json() == {"error": "insecure_transport"}
    through = {"X-Forwarded-For": "127.0.0.1"}
    assert _whoami(app, token, headers=through).status_code == 200, "the grant lives"
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, headers=through).status_code == 200, "so does the code"


# ---- L2: a secret that crossed a network is spent ---------------------------------------------------------------------------

@pytest.mark.parametrize("proxied", [False, True])
def test_a_token_sent_unprotected_from_beyond_the_machine_ends_its_grant_and_says_so(tmp_path, proxied):
    extra = {"proxy_count": 1, "hosted": True} if proxied else {}
    app = make_world(tmp_path, **extra)
    page = Page(app)
    near = {"X-Forwarded-For": "127.0.0.1"} if proxied else {}
    page.headers = {**page.headers, **near}
    token, gid = page.pair(name="Claude", headers=near)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    far = {"headers": {"X-Forwarded-For": "203.0.113.7"}} if proxied else {"environ_base": FAR}
    assert _whoami(app, token, **far).status_code == 403
    again = _whoami(app, token, headers=near)
    assert again.status_code == 401, "dead from this machine too"
    state = page.get("state").get_json()
    assert state["grants"][0]["status"] == "revoked"
    assert state["activity_tail"][0]["text"] == ('The token of "Claude" was sent over an unprotected connection and was ended. '
                                                 "Pair again.")


def test_a_pairing_code_sent_unprotected_is_voided_and_a_wrong_one_voids_nothing(tmp_path):
    app = make_world(tmp_path)
    page = Page(app)
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    wrong = "AAAA-AAAA-AAAA-AAAA" if code != "AAAA-AAAA-AAAA-AAAA" else "BBBB-BBBB-BBBB-BBBB"
    assert client.post("/api/v1/agent/pair", json={"code": wrong, "name": "x"}, environ_base=FAR).status_code == 403
    assert page.get("state").get_json()["pairing"] is not None
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base=FAR).status_code == 403
    assert page.get("state").get_json()["pairing"] is None
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}).get_json() == {"error": "invalid_code"}


def test_an_unprotected_code_is_voided_though_its_try_cannot_be_counted_and_a_wrong_one_voids_nothing(tmp_path, monkeypatch):
    app = make_world(tmp_path)
    page = Page(app)
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    wrong = code[:-1] + ("A" if code[-1] != "A" else "B")          # the first half finds the code, the second is wrong
    real = atomic_store.write_json

    def broken(path, *a, **k):
        if Path(path).name == limits.FILE:
            raise OSError("read-only")
        return real(path, *a, **k)
    monkeypatch.setattr(atomic_store, "write_json", broken)
    assert client.post("/api/v1/agent/pair", json={"code": wrong, "name": "x"}, environ_base=FAR).status_code == 403
    assert page.get("state").get_json()["pairing"] is not None, "only the code itself spends the code"
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base=FAR).status_code == 403
    assert page.get("state").get_json()["pairing"] is None, "never left live"


def test_an_unprotected_code_is_voided_though_its_tries_are_used_up_and_the_answer_and_a_miss_tell_nothing(tmp_path, monkeypatch):
    """A secret that arrives on a refused transport is spent (5-L2), also when the code's ten tries of the minute are gone."""
    app = make_world(tmp_path)
    page = Page(app)
    client = app.test_client()
    now = [limits.clock()]
    monkeypatch.setattr(limits, "clock", lambda: now[0])
    code = page.post("pairing").get_json()["code"]
    wrong = code[:-1] + ("A" if code[-1] != "A" else "B")          # the first half finds the code, the second is wrong
    miss = "AAAA-AAAA-AAAA-AAAA" if not code.startswith("AAAA-AAAA") else "BBBB-BBBB-BBBB-BBBB"
    for _ in range(limits.CODE_TRIES):
        assert client.post("/api/v1/agent/pair", json={"code": wrong, "name": "x"}).status_code == 403
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}).status_code == 429, "the tries are used up"

    def sent_far(value):
        reply = client.post("/api/v1/agent/pair", json={"code": value, "name": "x"}, environ_base=FAR)
        return reply.status_code, reply.get_data(), sorted(k for k, _ in reply.headers)
    writes, real = [], atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: writes.append(Path(path).name) or real(path, *a, **k))
    missed, wronged = sent_far(miss), sent_far(wrong)
    assert not {limits.FILE, "agents.json"} & set(writes), writes
    assert page.get("state").get_json()["pairing"] is not None, "only the code itself spends the code"
    voided = sent_far(code)
    assert voided == wronged == missed and voided[0] == 403
    assert "agents.json" in writes and limits.FILE not in writes
    now[0] += 61
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}).get_json() == {"error": "invalid_code"}
    assert page.get("state").get_json()["pairing"] is None


def test_a_code_given_to_the_pair_tool_unprotected_is_voided(tmp_path):
    app = make_world(tmp_path)
    page = Page(app)
    client = app.test_client()
    session = new_session(client)
    code = page.post("pairing").get_json()["code"]
    reply = rpc(client, "tools/call", {"name": "pair", "arguments": {"code": code, "name": "x"}}, session=session, environ_base=FAR)
    assert reply.status_code == 403 and page.get("state").get_json()["pairing"] is None


def test_an_owner_token_sent_unprotected_is_ended(tmp_path):
    app = make_world(tmp_path)
    page, other = Page(app), Page(app)
    assert page.get("state", environ_base=FAR).status_code == 403
    assert page.get("state").status_code == 403, "that token is dead"
    assert other.get("state").status_code == 200, "and only that one"


def test_an_unlock_key_sent_unprotected_opens_nothing(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    key = unlock_key(client, app)
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK, environ_base=FAR).status_code == 403
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code == 403


def test_a_key_sent_unprotected_to_a_name_the_server_refuses_is_spent_all_the_same(tmp_path):
    """The Host rule answers first; the key has crossed the network by then (red-team p08)."""
    app = make_agent_app(tmp_path, host="0.0.0.0")
    with app.app_context():
        assert owner.prepare_run_dir(app.config) is None
        key, _ = owner.make_unlock_key(app.config)
    client = app.test_client()
    reply = client.post("/api/v1/agent/owner", json={"key": key}, environ_base=FAR, headers={"Host": "attacker.example:8000"})
    assert reply.get_json() == {"error": "unknown_host"}
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code == 403

def test_over_tls_nothing_is_spent(tmp_path):
    app = make_world(tmp_path)
    token, gid = allowed(Page(app))
    assert _whoami(app, token, environ_base=FAR, base_url="https://localhost").status_code == 200


# ---- L3: another server holds the run directory -----------------------------------------------------------------------------------

def test_a_second_start_beside_a_live_one_leaves_agents_off_and_touches_nothing(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    token = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    path = owner.run_dir(app.config) / owner.VIEWS_MARK
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        path.write_text(json.dumps({"pid": other.pid, "started": datetime.now(timezone.utc).isoformat()}))
        held = {p.name: p.read_bytes() for p in owner.run_dir(app.config).iterdir() if p.is_file()}
        second = make_agent_app(tmp_path, auth=False)
        assert "annzarro_agent" not in second.extensions
        assert {p.name: p.read_bytes() for p in owner.run_dir(app.config).iterdir() if p.is_file()} == held
        assert client.get("/api/v1/agent/state", headers={owner.HEADER: token}).status_code == 200, "the first page stays unlocked"
    finally:
        other.kill()
        other.wait()
    assert "annzarro_agent" in make_agent_app(tmp_path, auth=False).extensions, "a dead process holds nothing"


# ---- L4: a grant of the other login mode --------------------------------------------------------------------------------------

@pytest.mark.parametrize("auth", [True, False])
def test_a_grant_or_code_of_the_other_login_mode_is_refused(tmp_path, auth):
    app = make_world(tmp_path, auth=auth)
    foreign = None if auth else "alice"
    token, gid = make_token(app, user=foreign, datasets=["a.zarr"])
    assert _whoami(app, token).status_code == 401
    nonce = "ab" * 16
    client = app.test_client()
    instance = app.extensions["annzarro_agent"].instance
    from annzarro.tests.server.test_agent_prove import expected
    proof = client.post("/api/v1/agent/prove", json={"grant": gid, "nonce": nonce}).get_json()["proof"]
    assert proof != expected(token, instance, gid, nonce), "answered as an unknown grant is"
    code = store.update(app.config, lambda data: pairing.make(data, grants.user_key(foreign), grants.clock()))["code"]
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}).get_json() == {"error": "invalid_code"}
    if auth:
        rows = Page(app, "root").client.get("/api/v1/admin/agents").get_json()["agents"]
        assert gid in [r["id"] for r in rows], "listed, so it can be revoked"


# ---- L7: a body that cannot be read -------------------------------------------------------------------------------------------

DEEP = "[" * 100000 + "]" * 100000
SURROGATE = '{"name": "\\ud800", "code": "\\ud800", "key": "\\ud800", "nonce": "\\ud800", "grant": "\\ud800"}'


@pytest.mark.parametrize("body", [DEEP, '{"a":' * 300 + "1" + "}" * 300, SURROGATE], ids=["too deep", "nested", "surrogate"])
def test_a_body_too_deep_or_with_a_lone_surrogate_is_a_bad_request_everywhere(tmp_path, body):
    app = make_world(tmp_path)
    page = Page(app)
    client = app.test_client()
    token, gid = allowed(page)
    send = lambda c, method, path, headers: getattr(c, method)(path, data=body, content_type="application/json", headers=headers)
    for path in ("/api/v1/agent/pair", "/api/v1/agent/prove", f"{LOCAL}/hello", f"{LOCAL}/unlock", f"{LOCAL}/connect",
                 "/api/v1/agent/owner"):
        reply = send(client, "post", path, PAGE_OK if path.endswith("owner") else {})
        assert reply.status_code in (400, 413), (path, reply.status_code, reply.get_data()[:200])
    for method, path in (("post", f"grants/{gid}/allow"), ("post", f"grants/{gid}/scope"), ("post", "pause-all"), ("put", "view")):
        reply = send(page.client, method, f"/api/v1/agent/{path}", page.headers)
        assert reply.status_code == 400, (path, reply.status_code, reply.get_data()[:200])
    reply = send(client, "post", "/mcp", {"Authorization": f"Bearer {token}"})
    assert reply.status_code == 400 and reply.get_json()["jsonrpc"] == "2.0"


@pytest.mark.parametrize("header", [{"X-Forwarded-For": "203.0.113.7"}, {"X-Real-IP": "203.0.113.7"}, {"Forwarded": "for=203.0.113.7;proto=http"}])
def test_a_token_an_undeclared_proxy_carried_for_a_remote_client_is_spent(tmp_path, header):
    """The peer is this machine, the headers name who sent it: the token has crossed a network in clear."""
    app = make_world(tmp_path)
    page = Page(app)
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    assert _whoami(app, token).status_code == 200
    assert _whoami(app, token, headers=header).status_code == 403
    assert _whoami(app, token).status_code == 401, "dead from loopback too"
