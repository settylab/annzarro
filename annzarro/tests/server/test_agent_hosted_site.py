"""Where a program without the helper may connect (contract 0.10.0, section 9): the one-time code, the ``pair`` tool, its session and the token
work on a hosted site over the site's own https, and nowhere else."""
import logging

import pytest

from annzarro.server.agent import grants, guard, limits, owner, pairing, store, tokens
from annzarro.tests.server.agent_helpers import HOSTED, Page, make_agent_app, make_token, make_world
from annzarro.tests.server.test_agent_mcp import rpc
from annzarro.utils import host_words

PEER = {"environ_base": {"REMOTE_ADDR": "203.0.113.7"}}
NEAR = {"environ_base": {"REMOTE_ADDR": "127.0.0.1"}}
OWN = {"base_url": "https://localhost"}
PROXY = {"proxy_count": 1, "hosted": True}


def through(proto, **more):
    return {**NEAR, "headers": {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": proto}, **more}


#: (the server's configuration, how the request comes, the ``reason`` a refusal names)
ELSEWHERE = {"plain http from another computer": ({}, PEER, None), "plain http from this computer": ({}, NEAR, None), "https from this computer": ({}, {**OWN, **NEAR}, None),
             "a declared proxy that got plain http": (PROXY, through("http"), None),
             "a proxy nobody declared": ({}, {**PEER, "headers": {"X-Forwarded-Proto": "https"}}, "undeclared_proxy"),
             **{f"a scheme only {name} says": ({}, {**OWN, **PEER, "headers": {name: value}}, "undeclared_proxy" if name == "X-Forwarded-Proto" else None)
                for name, value in (("X-Forwarded-Proto", "https"), ("X-Forwarded-Protocol", "ssl"), ("X-Forwarded-Ssl", "on"))}}
SITES = {"its own certificate": ({}, HOSTED), "a declared proxy that got https": (PROXY, through("https"))}
SIGN_IN = pytest.mark.parametrize("auth", [True, False], ids=["sign-in", "no sign-in"])


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def stored_code(app, auth):
    """A live code put into the store, where the page itself would not get one."""
    key = grants.user_key("alice" if auth else None)
    return store.update(app.config, lambda data: pairing.make(data, key, grants.clock(), account=tokens.account_of(app.config, key)))["code"]


def asked(app, auth, how):
    """The answers to everything that would give or take a secret of this kind."""
    page, client = Page(app, "alice"), app.test_client()
    page_how = {**how, "headers": {**how.get("headers", {}), **page.headers}}
    return {"make a code": page.post("pairing", **page_how),
            "redeem a code": client.post("/api/v1/agent/pair", json={"code": stored_code(app, auth), "name": "A"}, **how),
            "start a session": rpc(client, "initialize", {"protocolVersion": "2025-06-18"}, **how),
            "use a token": rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, make_token(app, "alice" if auth else None, datasets=["a.zarr"])[0], **how)}


@SIGN_IN
@pytest.mark.parametrize("where", ELSEWHERE)
def test_no_code_no_session_and_no_token_works_anywhere_else(tmp_path, where, auth):
    config, how, reason = ELSEWHERE[where]
    app = make_world(tmp_path, auth=auth, **config)
    got = asked(app, auth, how)
    refused = {"error": "insecure_transport", **({"reason": reason} if reason else {})}
    for what in ("redeem a code", "start a session", "use a token"):
        assert (got[what].status_code, got[what].get_json()) == (403, refused), what
        assert "Mcp-Session-Id" not in got[what].headers and "azagt_" not in got[what].get_data(as_text=True)
    assert got["make a code"].status_code in (403, 404) and "code" not in got["make a code"].get_json()


@SIGN_IN
@pytest.mark.parametrize("where", SITES)
def test_on_a_hosted_site_over_its_https_each_of_them_works(tmp_path, where, auth):
    config, how = SITES[where]
    got = asked(make_world(tmp_path, auth=auth, **config), auth, how)
    assert {what: reply.status_code for what, reply in got.items()} == dict.fromkeys(got, 200)
    assert got["start a session"].headers["Mcp-Session-Id"].startswith("azmcp_") and got["redeem a code"].get_json()["token"].startswith("azagt_")


@SIGN_IN
def test_a_start_ends_the_agents_an_older_annzarro_allowed_and_no_other(tmp_path, auth, monkeypatch):
    """They have a token and no key, and no word that it was given on a hosted site (contract T14). A row that already ended stays as it is."""
    app = make_world(tmp_path, auth=auth)
    user = "alice" if auth else None
    (older, old), (_, ended), (site, here) = [make_token(app, user, name=name, datasets=["a.zarr"]) for name in ("Older", "Ended", "Site")]
    page = Page(app, "alice")
    assert page.post(f"grants/{ended}/revoke").status_code == 200
    store.update(app.config, lambda data: [data["grants"][gid].pop("hosted") for gid in (old, ended)])
    was = store.read(app.config)["grants"][ended]
    said = []
    monkeypatch.setattr(owner.logger, "warning", lambda message, *args: said.append(message % args))
    for _ in range(2):
        again = make_agent_app(tmp_path, auth=auth)
        assert said == ["Agents: 1 agents that were allowed by an AnnZarro before 0.10 were ended. Connect them again."], "once, not at every start"
    rows = {g["id"]: g["status"] for g in Page(again, "alice").get("state").get_json()["grants"]}
    assert rows[here] == "allowed" and rows[old] != "allowed" and store.read(again.config)["grants"][ended] == was
    whoami = [rpc(again.test_client(), "tools/call", {"name": "whoami", "arguments": {}}, token).status_code for token in (older, site)]
    assert whoami == [401, 200]


def test_the_desktop_app_is_no_hosted_site(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=False)
    monkeypatch.setattr(host_words, "is_desktop", lambda: True)
    assert {reply.status_code for what, reply in asked(app, False, HOSTED).items() if what != "make a code"} == {403}


def test_the_pair_tool_says_how_long_its_session_lasts(tmp_path):
    app = make_world(tmp_path, auth=True)
    page, client = Page(app, "alice"), app.test_client()
    session = rpc(client, "initialize", {"protocolVersion": "2025-06-18"}).headers["Mcp-Session-Id"]
    code = page.post("pairing").get_json()["code"]
    told = rpc(client, "tools/call", {"name": "pair", "arguments": {"code": code, "name": "Claude"}}, session=session).get_json()["result"]["structuredContent"]
    assert told["note"].startswith("This session is paired for at most 12 hours. The user must allow this agent") and "transport" not in told


def test_the_server_warns_once_that_a_proxy_is_not_declared(tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(guard, "_warned_undeclared_proxy", False)
    monkeypatch.setattr(logging.getLogger("annzarro.server.agent.guard"), "warning", lambda message, *args, **kw: said.append(message % args if args else message))
    client = make_world(tmp_path, auth=True).test_client()
    for how in (PEER, *[ELSEWHERE["a proxy nobody declared"][1]] * 3):
        rpc(client, "ping", **how)
    assert len([line for line in said if "server.proxy_count" in line]) == 1, said
