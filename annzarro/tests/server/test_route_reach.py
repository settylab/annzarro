"""The route-reach test (design 0.10.0, amendment 1, "What a token reaches"; HANDOVER section 3).

M2 asserts "a token reaches only /mcp, and the page routes refuse a bearer token". M1 has no agent route, so what is asserted here is
the walk and its classification, and the half that is true already and must stay true: with the agent set empty (switch off, and in
M1 also on), the rest of the app answers a request that carries a bearer token exactly as it answers one that does not. The helpers
are in ``route_reach.py``.
"""
import types

import pytest

from annzarro.tests.server.admin_helpers import login, make_app
from annzarro.tests.server.agent_helpers import make_agent_app, make_token
from annzarro.tests.server.route_reach import AGENT_PREFIX, agent_rules, classify, concrete, guard_kind, rest_rules


def rule(path, endpoint="x"):
    return types.SimpleNamespace(rule=path, endpoint=endpoint)


@pytest.mark.parametrize("path,endpoint,kind", [
    ("/mcp", "mcp_endpoint", "agent"),
    ("/mcp/", "mcp_endpoint", "agent"),
    ("/mcp/stream", "anything", "agent"),
    ("/pairing/start", "agent.pair_start", "agent"),
    ("/mcpx", "mcpx", "rest"),
    ("/mcp-notes", "notes", "rest"),
    ("/api/v1/mcp", "api_mcp", "rest"),
    ("/api/v1/sessions/save", "save_session", "rest"),
    ("/admin", "admin.page", "rest"),
    ("/agentless", "agentless", "rest"),
    ("/static/<path:filename>", "static", "rest"),
    ("/x", "agents_list", "rest"),
])
def test_the_classification_goes_by_the_path_and_the_blueprint_only(path, endpoint, kind):
    assert classify(rule(path, endpoint)) == kind


def test_the_prefix_is_the_one_address_a_token_may_reach():
    assert AGENT_PREFIX == "/mcp"


def test_every_route_of_the_app_is_in_exactly_one_set(tmp_path):
    app = make_app(tmp_path)
    everything = list(app.url_map.iter_rules())
    agent, rest = agent_rules(app), rest_rules(app)
    assert len(everything) > 100, "the walk saw the application's routes"
    assert len(agent) + len(rest) == len(everything)
    assert {r.endpoint for r in agent}.isdisjoint({r.endpoint for r in rest})


def test_the_agent_set_is_empty_when_agents_are_off(tmp_path):
    for switch in ({}, {"agent": {"connections": False}}):
        assert agent_rules(make_app(tmp_path, **switch)) == []


#: The documented agent set of the steps built so far (M2-CONTRACT section 3); each step extends it and nothing else may appear.
DOCUMENTED = {"/api/v1/agent/" + leaf for leaf in (
    "hello", "pair", "state", "pairing", "grants/<gid>/allow", "grants/<gid>/deny", "grants/<gid>/revoke", "grants/<gid>/pause",
    "grants/<gid>/resume", "grants/<gid>/scope", "grants/<gid>/level", "grants/<gid>/every", "every", "pause-all", "revoke-all", "revoke-visitors", "later", "view", "activity",
    "renders/<rid>", "renders/<rid>/consent", "renders/<rid>/decline", "renders/<rid>/claim", "renders/<rid>/heartbeat", "renders/<rid>/done",
    "renders/<rid>/cancel", "renders/<rid>/panels/<panel>", "renders/<rid>/panels/<panel>/<fmt>",
    "proposals/<pid>", "proposals/<pid>/image", "proposals/<pid>/accept", "proposals/<pid>/decline", "proposals/<pid>/result",
    "guides/<gid>/start", "guides/<gid>/decline", "guides/<gid>/end",
    "prompt", "requests", "collect", "guide", "grants/<gid>/page", "pages/<page>/bye", "new-key")} | {"/mcp", "/agent/stage"}
#: Only where login is off: the owner's proof (with login on the session is the proof).
DOCUMENTED_LOGIN_OFF = {"/api/v1/agent/owner", "/api/v1/agent/local/hello", "/api/v1/agent/local/unlock", "/api/v1/agent/local/connect"}
#: Only on the desktop app's own server (M3-CONTRACT 10.3): the document of its hidden drawing window.
DOCUMENTED_APP = {"/agent/lane"}


@pytest.mark.parametrize("auth", [True, False])
def test_the_agent_set_on_is_exactly_the_documented_one(tmp_path, auth):
    app = make_agent_app(tmp_path, auth=auth)
    assert {r.rule for r in agent_rules(app)} == DOCUMENTED | (set() if auth else DOCUMENTED_LOGIN_OFF)
    assert all(r.endpoint.startswith("agent.") for r in agent_rules(app))


def test_on_the_apps_own_server_there_is_one_route_more(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv("HOME", str(tmp_path))                  # the endpoint file is written under the home folder
    app = make_agent_app(tmp_path / "app")
    assert {r.rule for r in agent_rules(app)} == DOCUMENTED | DOCUMENTED_LOGIN_OFF | DOCUMENTED_APP


@pytest.mark.parametrize("auth", [True, False])
def test_every_agent_rule_has_exactly_one_guard_and_each_guard_keeps_to_its_world(tmp_path, auth):
    """Both directions of "what a token reaches", for every rule the URL map holds (probes stand for the rules of later steps):
    no rule without a guard; a page, open or proof rule refuses a bearer token; an agent rule opens to nothing but a token and not to a
    session; every answer names the instance."""
    app = make_agent_app(tmp_path, auth=auth, probes=True)
    alice = login(app, "alice") if auth else None
    bearer = {"Authorization": "Bearer azagt_" + "A" * 43}
    kinds = set()
    for r in agent_rules(app):
        kind = guard_kind(app, r)
        assert kind in ("page", "agent", "open", "proof"), f"{r.rule} has no agent guard"
        kinds.add(kind)
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            send = getattr(app.test_client(), method.lower())
            body = {"json": {}} if method != "GET" else {}
            if r.rule == "/api/v1/agent/collect":       # its body is signed and no header is read: a token there changes nothing
                reply, bare = send(concrete(r), headers=bearer, **body), send(concrete(r), **body)
                assert (reply.status_code, reply.get_json()) == (bare.status_code, bare.get_json()) == (200, {"status": "waiting"})
                # an answer there has no header outside its signature; which AnnZarro it is stands in the signed `hello`
                assert "X-AnnZarro-Instance" not in reply.headers and set(reply.headers.keys()) <= {"Content-Type", "Content-Length", "Cache-Control"}
                continue
            elif kind in ("page", "open", "proof"):
                reply = send(concrete(r), headers=bearer, **body)
                assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"}), (r.rule, method)
            if kind == "page":
                reply = send(concrete(r), **body)
                assert reply.status_code == (401 if auth else 403), (r.rule, method)
            if kind == "agent":
                takes_token = getattr(app.view_functions[r.endpoint], "_annzarro_agent_token")
                if takes_token == "optional":       # /mcp: a request without a token is a JSON-RPC one; a wrong token is refused
                    reply = send(concrete(r), headers=bearer, **body)
                    expected = (401, {"error": "unauthorized"})
                    bare = send(concrete(r), **body)
                    if method == "DELETE":      # ending a session needs the session
                        assert (bare.status_code, bare.get_json()) == (401, {"error": "unauthorized"}), (r.rule, method)
                    else:
                        assert (bare.status_code, bare.get_json()["error"]["code"]) == (400, -32600), (r.rule, method)
                else:
                    reply = send(concrete(r), **body)
                    expected = (401, {"error": "unauthorized"}) if takes_token else (400, {"error": "name_required"})   # pair: a code, not a token
                assert (reply.status_code, reply.get_json()) == expected, (r.rule, method)
                if auth:    # a signed-in browser's cookie is not a token (nor a code)
                    cookie = getattr(alice, method.lower())(concrete(r), headers={"X-AnnZarro-CSRF": ""}, **body)
                    if takes_token == "optional":   # /mcp: the cookie changes nothing, the answer is the one to no credential at all
                        assert (cookie.status_code, cookie.get_json()) == (bare.status_code, bare.get_json()), (r.rule, method)
                    else:
                        assert (cookie.status_code, cookie.get_json()) == expected, (r.rule, method)
            assert reply.headers.get("X-AnnZarro-Instance") == app.extensions["annzarro_agent"].instance
    assert kinds == {"page", "agent", "open", "proof"}, "the walk saw a rule of each guard"


@pytest.mark.parametrize("auth", [True, False])
def test_the_rest_of_the_app_ignores_a_bearer_token_with_agents_on(tmp_path, auth):
    """The rest of the app answers a request that carries a live agent token, of any method, as one that does not. The token is one the
    agent's own route takes (so a route that honoured it would answer differently), and it belongs to alice where login is on."""
    app = make_agent_app(tmp_path, auth=auth)
    token, _ = make_token(app, user="alice" if auth else None)
    plain, bearer = app.test_client(), app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert bearer.post("/mcp", json=ping, headers=headers).status_code == 200, "the token is live"
    checked = 0
    for r in rest_rules(app):
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            body = {"json": {}} if method != "GET" else {}
            without = getattr(plain, method.lower())(concrete(r), **body)
            with_token = getattr(bearer, method.lower())(concrete(r), headers=headers, **body)
            assert (with_token.status_code, with_token.headers.get("Location")) == (without.status_code, without.headers.get("Location")), (r.rule, method)
            checked += 1
    assert checked > 100
    assert bearer.post("/mcp", json=ping, headers=headers).status_code == 200, "and it stayed live through the walk"


def test_the_rest_of_the_app_ignores_a_bearer_token(tmp_path):
    """The half of "the rest of the app ignores bearer tokens" that holds before there are tokens: a GET with an Authorization header
    is answered as the same GET without it, on every route that is not the agent's, signed out (so a bearer that was honoured
    would show as a different answer)."""
    app = make_app(tmp_path)
    plain, bearer = app.test_client(), app.test_client()
    checked = 0
    for r in rest_rules(app):
        if "GET" not in r.methods:
            continue
        path = concrete(r)
        without = plain.get(path)
        with_token = bearer.get(path, headers={"Authorization": "Bearer az_test_token_not_a_secret"})
        assert (with_token.status_code, with_token.headers.get("Location")) == (without.status_code, without.headers.get("Location")), path
        checked += 1
    assert checked > 50
