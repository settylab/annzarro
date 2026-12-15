"""The two guards, ``hello`` and the instance id (design 0.10.0 M2, step 1; amendments 1, 2 and 4).

Every test here is written to fail when the rule it names is removed: the mutations that show it are in the lane report.
"""
import json
import os
import stat

import pytest
from werkzeug.test import EnvironBuilder, run_wsgi_app

from annzarro.server.agent import guard, instance, owner
from annzarro.tests.server.admin_helpers import csrf_of, login, unsafe_headers
from annzarro.tests.server.agent_helpers import BEARER, OTHER_SITE, make_agent_app, make_token, owner_headers

REMOTE = {"REMOTE_ADDR": "203.0.113.7"}
REMOTE_TLS = {"REMOTE_ADDR": "203.0.113.7"}      # with base_url="https://..."


# ---- page_guard, login off: the owner header and nothing else -------------------------------------------------------------

@pytest.mark.parametrize("method", ["get", "post"])
def test_login_off_a_page_route_is_locked_without_the_owner_header(tmp_path, method):
    client = make_agent_app(tmp_path, probes=True).test_client()
    reply = getattr(client, method)("/api/v1/agent/_probe_page")
    assert reply.status_code == 403 and reply.get_json() == {"error": "locked"}


def test_login_off_a_wrong_owner_token_is_locked(tmp_path):
    app = make_agent_app(tmp_path, probes=True)
    owner_headers(app)
    for bad in ("azown_nope", "", "A" * 20, owner.TOKEN_PREFIX):
        reply = app.test_client().get("/api/v1/agent/_probe_page", headers={owner.HEADER: bad})
        assert reply.status_code == 403, bad


def test_login_off_a_cookie_never_substitutes_for_the_header(tmp_path):
    app = make_agent_app(tmp_path, probes=True)
    token = owner_headers(app)[owner.HEADER]
    client = app.test_client()
    for name in ("annzarro_owner", "X-AnnZarro-Owner", "owner", "session"):
        client.set_cookie(name, token)
    reply = client.get("/api/v1/agent/_probe_page")
    assert reply.status_code == 403 and reply.get_json() == {"error": "locked"}


def test_login_off_the_owner_header_opens_a_page_route_as_the_owner(tmp_path):
    app = make_agent_app(tmp_path, probes=True)
    headers = owner_headers(app)
    for method in ("get", "post"):
        reply = getattr(app.test_client(), method)("/api/v1/agent/_probe_page", headers=headers)
        assert reply.status_code == 200 and reply.get_json() == {"user": None}


def test_a_bearer_token_is_refused_on_a_page_route_whatever_else_is_sent(tmp_path):
    app = make_agent_app(tmp_path, probes=True)
    headers = owner_headers(app)
    reply = app.test_client().get("/api/v1/agent/_probe_page", headers={**headers, "Authorization": f"Bearer {BEARER}"})
    assert reply.status_code == 403 and reply.get_json() == {"error": "bearer_not_accepted"}
    for scheme in ("bearer", "BEARER abc", "Bearer"):       # the scheme is matched whatever its case, token or none
        reply = app.test_client().get("/api/v1/agent/_probe_page", headers={**headers, "Authorization": scheme})
        assert reply.get_json() == {"error": "bearer_not_accepted"}, scheme


def test_other_authorization_schemes_are_ignored_on_a_page_route_so_a_basic_auth_proxy_still_works(tmp_path):
    """C2: a proxy in front that uses HTTP Basic sends it on every request; the Agents panel must work behind it (login off and on)."""
    for auth in (False, True):
        app = make_agent_app(tmp_path / str(auth), auth=auth, probes=True)
        client = login(app, "alice") if auth else app.test_client()
        headers = {} if auth else owner_headers(app)
        reply = client.get("/api/v1/agent/_probe_page", headers={**headers, "Authorization": "Basic Zm9vOmJhcg=="})
        assert reply.status_code == 200, auth
        assert app.test_client().get("/api/v1/agent/hello", headers={"Authorization": "Basic Zm9vOmJhcg=="}).status_code == 200


# ---- page_guard, login on: the session and its forgery check ---------------------------------------------------------------

def test_login_on_a_page_route_needs_a_signed_in_user(tmp_path):
    app = make_agent_app(tmp_path, auth=True, probes=True)
    reply = app.test_client().get("/api/v1/agent/_probe_page")
    assert reply.status_code == 401 and reply.get_json() == {"error": "login_required"}
    alice = login(app, "alice")
    reply = alice.get("/api/v1/agent/_probe_page")
    assert reply.status_code == 200 and reply.get_json() == {"user": "alice"}


def test_login_on_the_owner_header_does_not_replace_the_session(tmp_path):
    """The owner token belongs to servers without login: with login on, only a session counts."""
    app = make_agent_app(tmp_path, auth=True, probes=True)
    headers = owner_headers(app)
    assert app.test_client().get("/api/v1/agent/_probe_page", headers=headers).status_code == 401


def test_login_on_a_change_needs_the_csrf_token_and_a_same_origin_request(tmp_path):
    app = make_agent_app(tmp_path, auth=True, probes=True)
    alice = login(app, "alice")
    url = "/api/v1/agent/_probe_page"
    assert alice.post(url, data="{}", headers={"X-AnnZarro-CSRF": "", "Content-Type": "application/json"}).status_code == 403
    assert alice.post(url, data="{}", headers={"X-AnnZarro-CSRF": "wrong", "Content-Type": "application/json"}).status_code == 403
    assert alice.post(url, data="{}", headers=unsafe_headers(alice, Origin=OTHER_SITE)).status_code == 403
    assert alice.post(url, data="{}", headers=unsafe_headers(alice, **{"Sec-Fetch-Site": "cross-site"})).status_code == 403
    assert alice.post(url, data="{}", headers=unsafe_headers(alice)).status_code == 200
    assert alice.post(url, data="{}", headers=unsafe_headers(alice, Origin="http://localhost")).status_code == 200


def test_login_on_a_bearer_token_is_refused_even_with_a_valid_session(tmp_path):
    app = make_agent_app(tmp_path, auth=True, probes=True)
    alice = login(app, "alice")
    reply = alice.get("/api/v1/agent/_probe_page", headers={"Authorization": f"Bearer {BEARER}"})
    assert reply.status_code == 403 and reply.get_json() == {"error": "bearer_not_accepted"}


# ---- agent_guard -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer ", "bearer " + BEARER[7:], "Basic " + BEARER, BEARER,
                                    "Bearer azagt_short", "Bearer " + BEARER + "x", "Bearer az_" + "A" * 43, "Bearer " + BEARER + " extra"])
def test_agent_route_needs_a_well_formed_bearer_token(tmp_path, header):
    headers = {} if header is None else {"Authorization": header}
    reply = make_agent_app(tmp_path, probes=True).test_client().get("/mcp/_probe", headers=headers)
    assert reply.status_code == 401 and reply.get_json() == {"error": "unauthorized"}


def test_agent_route_takes_the_bearer_token_from_the_header_only(tmp_path):
    app = make_agent_app(tmp_path, probes=True)
    token, gid = make_token(app)
    client = app.test_client()
    assert client.get(f"/mcp/_probe?token={token}&access_token={token}").status_code == 401
    assert client.post("/mcp/_probe", json={"token": token}).status_code == 401
    reply = client.get("/mcp/_probe", headers={"Authorization": f"Bearer {token}"})
    assert reply.status_code == 200 and reply.get_json()["bearer"] == token and reply.get_json()["grant"] == gid


def test_agent_route_refuses_a_well_formed_token_that_belongs_to_no_grant(tmp_path):
    reply = make_agent_app(tmp_path, probes=True).test_client().get("/mcp/_probe", headers={"Authorization": f"Bearer {BEARER}"})
    assert reply.status_code == 401 and reply.get_json() == {"error": "unauthorized"}


@pytest.mark.parametrize("header", [{"Origin": OTHER_SITE}, {"Origin": "http://localhost"}, {"Origin": "null"},
                                    {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}])
def test_agent_route_refuses_a_request_a_browser_made(tmp_path, header):
    reply = make_agent_app(tmp_path, probes=True).test_client().get(
        "/mcp/_probe", headers={"Authorization": f"Bearer {BEARER}", **header})
    assert reply.status_code == 403 and reply.get_json() == {"error": "browser_request"}


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "localhost.evil.example", "xn--lab.example", ""])
def test_agent_route_refuses_a_name_that_is_not_the_servers_own_as_unknown_host(tmp_path, host):
    """DNS rebinding needs a name the attacker controls and that resolves to us: refused, and the answer names the real cause (C3)."""
    app = make_agent_app(tmp_path, probes=True)
    # the environ is handed to the app as it is: some versions of Werkzeug's test client fail to IDNA-decode a Host before the app runs
    environ = EnvironBuilder(path="/mcp/_probe", headers={"Authorization": f"Bearer {make_token(app)[0]}"},
                             environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_environ()
    environ["HTTP_HOST"] = host
    body, status, _ = run_wsgi_app(app, environ, buffered=True)
    assert (status.split()[0], json.loads(b"".join(body))) == ("403", {"error": "unknown_host"})


@pytest.mark.parametrize("host", ["10.0.0.5:8765", "[::2]:80", "192.0.2.9", "[2001:db8::1]:443"])
def test_agent_route_takes_any_ip_literal_because_an_address_is_not_a_rebinding_name(tmp_path, host):
    app = make_agent_app(tmp_path, probes=True)
    reply = app.test_client().get("/mcp/_probe", headers={"Authorization": f"Bearer {make_token(app)[0]}", "Host": host})
    assert reply.status_code == 200


@pytest.mark.parametrize("host", ["localhost", "localhost:8765", "127.0.0.1", "127.0.0.1:9", "[::1]:8765", "LOCALHOST"])
def test_agent_route_accepts_the_loopback_names(tmp_path, host):
    app = make_agent_app(tmp_path, probes=True)
    reply = app.test_client().get("/mcp/_probe", headers={"Authorization": f"Bearer {make_token(app)[0]}", "Host": host})
    assert reply.status_code == 200


def test_agent_route_knows_the_configured_name_the_machine_the_public_url_and_a_declared_proxys_forwarded_host(tmp_path, monkeypatch):
    from annzarro.server.agent import guard as guard_module
    monkeypatch.setattr(guard_module, "_MACHINE", {"node7", "node7.lab.example"})

    def status(app, host, **extra):
        token = make_token(app)[0]
        return app.test_client().get("/mcp/_probe", headers={"Authorization": f"Bearer {token}", "Host": host, **extra},
                                     environ_base=REMOTE_TLS, base_url=f"https://{host}").status_code
    lab = make_agent_app(tmp_path / "a", probes=True, host="lab.example.org")
    assert status(lab, "lab.example.org") == 200, "the configured host, when it is a name"
    assert status(lab, "node7") == 200 and status(lab, "NODE7.lab.example:8765") == 200, "the machine's own names, port ignored"
    assert status(lab, "other.example.org") == 403
    wild = make_agent_app(tmp_path / "w", probes=True, host="0.0.0.0")
    assert status(wild, "0.0.0.0") == 200 and status(wild, "evil.example") == 403, "a wildcard bind is not a name that is ours"
    public = make_agent_app(tmp_path / "b", probes=True, host="127.0.0.1", hosted=True,      # behind a proxy it says so (3h item 4)
                            agent={"connections": True, "public_url": "https://az.example.org/x"})
    assert status(public, "az.example.org") == 200 and status(public, "other.example.org") == 403
    plain = make_agent_app(tmp_path / "c", probes=True)
    assert status(plain, "front.example.org", **{"X-Forwarded-Host": "front.example.org"}) == 403, "undeclared: nothing is forwarded to trust"
    proxied = make_agent_app(tmp_path / "d", probes=True, proxy_count=1)
    assert status(proxied, "front.example.org", **{"X-Forwarded-Host": "front.example.org"}) == 403, "the header admits nothing (3c, 1)"
    assert status(proxied, "front.example.org") == 403, "a declared proxy that forwards no host leaves the Host rules"


# ---- the transport rule, an undeclared proxy (C4) ---------------------------------------------------------------------------

PROXY_HEADERS = [{"X-Forwarded-For": "203.0.113.7"}, {"X-Forwarded-Proto": "http"}, {"X-Forwarded-Host": "x.example"}, {"Forwarded": "for=203.0.113.7"}]


@pytest.mark.parametrize("header", PROXY_HEADERS)
def test_an_undeclared_proxy_makes_the_request_not_loopback_for_every_token_route(tmp_path, header):
    app = make_agent_app(tmp_path, probes=True)
    good = {"Authorization": f"Bearer {make_token(app)[0]}"}
    assert app.test_client().get("/mcp/_probe", headers=good).status_code == 200
    reply = app.test_client().get("/mcp/_probe", headers={**good, **header})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})
    assert app.test_client().get("/api/v1/agent/hello", headers=header).get_json()["pairing"] == "insecure"


def test_a_declared_proxy_or_https_is_not_an_undeclared_proxy(tmp_path):
    declared = make_agent_app(tmp_path / "a", probes=True, proxy_count=1)
    good = {"Authorization": f"Bearer {make_token(declared)[0]}"}
    assert declared.test_client().get("/mcp/_probe", headers={**good, "X-Forwarded-For": "127.0.0.1"}).status_code == 200, "a client the proxy saw on loopback"
    assert declared.test_client().get("/mcp/_probe", headers={**good, "X-Forwarded-For": "203.0.113.7"}).status_code == 403, "a remote one is remote"
    plain = make_agent_app(tmp_path / "b", probes=True)
    good = {"Authorization": f"Bearer {make_token(plain)[0]}"}
    assert plain.test_client().get("/mcp/_probe", headers={**good, "X-Forwarded-For": "203.0.113.7"}, base_url="https://localhost").status_code == 200


@pytest.mark.parametrize("header", PROXY_HEADERS)
def test_the_owner_header_and_the_owner_routes_are_refused_over_plain_http_beyond_loopback(tmp_path, header):
    """C4(b): an owner token can Allow, so it is held to the rule an agent token is."""
    app = make_agent_app(tmp_path, probes=True)
    headers = owner_headers(app)
    assert app.test_client().get("/api/v1/agent/_probe_page", headers=headers).status_code == 200
    assert app.test_client().get("/api/v1/agent/_probe_page", headers=headers, environ_base=REMOTE_TLS, base_url="https://localhost").status_code == 200
    reply = app.test_client().get("/api/v1/agent/_probe_page", headers={**headers, **header})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})
    remote = app.test_client().get("/api/v1/agent/_probe_page", headers=headers, environ_base=REMOTE)
    assert (remote.status_code, remote.get_json()) == (403, {"error": "insecure_transport"})
    assert app.test_client().get("/api/v1/agent/_probe_page", headers=headers).status_code == 403, "the token crossed a network (L2)"
    for route in ("owner", "local/hello", "local/unlock", "local/connect", "_probe_proof"):
        reply = app.test_client().post(f"/api/v1/agent/{route}", json={}, headers=header)
        assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"}), route
        reply = app.test_client().post(f"/api/v1/agent/{route}", json={}, environ_base=REMOTE)
        assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"}), route


def test_login_on_the_session_routes_do_not_need_the_transport_rule(tmp_path):
    app = make_agent_app(tmp_path, auth=True, probes=True)
    assert login(app, "alice").get("/api/v1/agent/_probe_page", headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 200


def test_agent_route_refuses_plain_http_from_beyond_loopback_and_takes_https(tmp_path):
    app = make_agent_app(tmp_path, probes=True)
    client = app.test_client()
    headers = {"Authorization": f"Bearer {make_token(app)[0]}"}
    assert client.get("/mcp/_probe", headers=headers, environ_base=REMOTE_TLS, base_url="https://localhost").status_code == 200
    assert client.get("/mcp/_probe", headers=headers).status_code == 200      # loopback, plain
    reply = client.get("/mcp/_probe", headers=headers, environ_base=REMOTE)       # last: it spends the token (L2)
    assert reply.status_code == 403 and reply.get_json() == {"error": "insecure_transport"}


def test_agent_route_ignores_cookies_and_the_forgery_check(tmp_path):
    """A signed-in browser profile's cookie rides along with a program's request: it is as if it were not there (no session, and no
    CSRF refusal for the missing page token)."""
    app = make_agent_app(tmp_path, auth=True, probes=True)
    alice = login(app, "alice")
    headers = {"Authorization": f"Bearer {make_token(app, 'alice')[0]}"}
    reply = alice.get("/mcp/_probe", headers=headers)
    assert reply.status_code == 200 and reply.get_json()["session_user"] is None
    reply = alice.post("/mcp/_probe", json={}, headers={**headers, "X-AnnZarro-CSRF": ""})   # the test client would add a token
    assert reply.status_code == 200 and reply.get_json()["session_user"] is None
    # and the cookie opens nothing here without the token
    assert alice.get("/mcp/_probe").status_code == 401


def test_every_agent_answer_carries_the_instance_id_and_no_cors_header(tmp_path):
    app = make_agent_app(tmp_path, probes=True, cors_enabled=True, cors_origins="*")
    instance_id = app.extensions["annzarro_agent"].instance
    client = app.test_client()
    good = {"Authorization": f"Bearer {make_token(app)[0]}"}
    replies = [client.get("/mcp/_probe"), client.get("/mcp/_probe", headers={**good, "Origin": OTHER_SITE}),
               client.get("/mcp/_probe", headers=good), client.get("/mcp/_probe", headers={"Authorization": f"Bearer {BEARER}"}),
               client.get("/mcp/_probe", environ_base=REMOTE), client.get("/api/v1/agent/_probe_page"),
               client.get("/api/v1/agent/hello", headers={"Origin": OTHER_SITE})]
    for reply in replies:
        assert reply.headers.get("X-AnnZarro-Instance") == instance_id
        assert [h for h in reply.headers.keys() if h.lower().startswith("access-control-")] == []
    # the same switch does give the data API its CORS headers, so the test above is not vacuous
    assert client.get("/api/v1/config", headers={"Origin": OTHER_SITE}).headers.get("Access-Control-Allow-Origin")


# ---- the proof routes ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("header", [{"Origin": OTHER_SITE}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}])
def test_a_proof_route_refuses_a_request_another_page_made(tmp_path, header):
    reply = make_agent_app(tmp_path, probes=True).test_client().post("/api/v1/agent/_probe_proof", json={}, headers=header)
    assert reply.status_code == 403 and reply.get_json() == {"error": "browser_request"}


def test_a_proof_route_takes_the_pages_own_request_and_a_programs(tmp_path):
    client = make_agent_app(tmp_path, probes=True).test_client()
    assert client.post("/api/v1/agent/_probe_proof", json={}, headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert client.post("/api/v1/agent/_probe_proof", json={}).status_code == 200


# ---- hello -----------------------------------------------------------------------------------------------------------------

def test_hello_says_what_it_is_and_nothing_else(tmp_path):
    app = make_agent_app(tmp_path)
    reply = app.test_client().get("/api/v1/agent/hello")
    assert reply.status_code == 200
    assert reply.get_json() == {"annzarro": True, "instance": app.extensions["annzarro_agent"].instance, "mcp": "/mcp",
                                "pairing": "open", "protocol": 1, "transport": "loopback"}
    assert reply.headers["Cache-Control"] != "public"


def test_hello_names_the_mount_path_in_mcp(tmp_path):
    reply = make_agent_app(tmp_path, url_prefix="/az").test_client().get("/az/api/v1/agent/hello")
    assert reply.get_json()["mcp"] == "/az/mcp"


def test_hello_says_insecure_for_plain_http_from_beyond_loopback_and_still_answers(tmp_path):
    client = make_agent_app(tmp_path).test_client()
    assert client.get("/api/v1/agent/hello", environ_base=REMOTE).get_json()["pairing"] == "insecure"
    assert client.get("/api/v1/agent/hello", environ_base=REMOTE_TLS, base_url="https://localhost").get_json()["pairing"] == "open"


def test_hello_is_the_same_for_everyone_and_ignores_cookies_and_tokens(tmp_path):
    app = make_agent_app(tmp_path, auth=True)
    anonymous = app.test_client().get("/api/v1/agent/hello")
    signed_in = login(app, "alice").get("/api/v1/agent/hello")
    assert anonymous.status_code == signed_in.status_code == 200
    assert anonymous.get_json() == signed_in.get_json()
    # a bearer token is not an identity here: it is refused, not honoured
    assert app.test_client().get("/api/v1/agent/hello", headers={"Authorization": f"Bearer {BEARER}"}).status_code == 403


def test_hello_does_not_exist_when_agents_are_off(tmp_path):
    from annzarro.tests.server.admin_helpers import make_app
    reply = make_app(tmp_path, auth=False).test_client().get("/api/v1/agent/hello")
    assert reply.status_code == 404 and "X-AnnZarro-Instance" not in reply.headers


# ---- the instance id -------------------------------------------------------------------------------------------------------

def test_the_instance_id_is_128_bits_private_and_stable(tmp_path):
    first = make_agent_app(tmp_path)
    ident = first.extensions["annzarro_agent"].instance
    assert len(ident) == 32 and int(ident, 16) >= 0 and ident == ident.lower()
    path = tmp_path / "state" / instance.FILE_NAME
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert make_agent_app(tmp_path).extensions["annzarro_agent"].instance == ident     # a restart, or another worker
    other = make_agent_app(tmp_path / "other")
    assert other.extensions["annzarro_agent"].instance != ident


def test_a_file_that_is_not_an_instance_id_stops_the_start_instead_of_being_replaced(tmp_path):
    (tmp_path / "state").mkdir(mode=0o700)
    (tmp_path / "state" / instance.FILE_NAME).write_text("not an id")
    for auth in (True, False):
        with pytest.raises(RuntimeError):
            make_agent_app(tmp_path, auth=auth)


def test_two_workers_starting_together_agree_on_the_instance_id(tmp_path):
    import threading
    config = {"state_dir": str(tmp_path / "s")}
    found = []
    threads = [threading.Thread(target=lambda: found.append(instance.instance_id(config))) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(found) == 8 and len(set(found)) == 1


# ---- owner tokens and the run directory ------------------------------------------------------------------------------------

def test_owner_tokens_are_stored_hashed_and_end_with_revoke_and_clear(tmp_path):
    app = make_agent_app(tmp_path)
    assert owner.prepare_run_dir(app.config) is None
    token = owner.issue_token(app.config)
    assert token.startswith("azown_") and owner.token_valid(app.config, token)
    stored = (tmp_path / "state" / "run" / owner.TOKENS_FILE).read_text()
    assert token not in stored and token[6:] not in stored
    other = owner.issue_token(app.config)
    assert owner.revoke_token(app.config, token) is True
    assert not owner.token_valid(app.config, token) and owner.token_valid(app.config, other)
    owner.clear_tokens(app.config)
    assert not owner.token_valid(app.config, other)


def test_owner_tokens_are_bounded(tmp_path):
    app = make_agent_app(tmp_path)
    owner.prepare_run_dir(app.config)
    tokens = [owner.issue_token(app.config) for _ in range(owner.MAX_TOKENS + 3)]
    assert not owner.token_valid(app.config, tokens[0]) and owner.token_valid(app.config, tokens[-1])


def test_the_run_directory_is_made_0700_tightened_when_lax_and_the_state_directory_is_never_changed(tmp_path):
    config = {"state_dir": str(tmp_path / "s")}
    assert owner.prepare_run_dir(config) is None
    assert stat.S_IMODE((tmp_path / "s" / "run").stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "s").stat().st_mode) == 0o700
    for lax in (0o750, 0o707):
        os.chmod(tmp_path / "s" / "run", lax)
        assert owner.prepare_run_dir(config) is None
        assert stat.S_IMODE((tmp_path / "s" / "run").stat().st_mode) == 0o700
    for lax in (0o775, 0o707):
        os.chmod(tmp_path / "s", lax)
        problem = owner.prepare_run_dir(config)
        assert problem and f"{lax:04o}" in problem and str(tmp_path / "s") in problem
        assert stat.S_IMODE((tmp_path / "s").stat().st_mode) == lax, "the server never changes the state directory"


# ---- the cache of the agent files ------------------------------------------------------------------------------------------

def test_a_young_file_is_read_again_even_when_its_stamp_did_not_move(tmp_path, monkeypatch):
    """Two writes in one filesystem tick can leave ``(inode, mtime, size)`` equal: a revoked token must not survive in a cache."""
    import time
    from annzarro.server import atomic_store
    from annzarro.server.agent import files
    path = str(tmp_path / "f.json")
    young = (1, int(time.time() * 1e9), 100)
    monkeypatch.setattr(atomic_store, "stamp", lambda p: young)
    atomic_store.write_json(path, {"v": "aaaa"})
    cache = files.Cached(path, {})
    assert cache.get() == {"v": "aaaa"}
    atomic_store.write_json(path, {"v": "bbbb"})
    assert cache.get() == {"v": "bbbb"}, "the stamp is the same, the file is young: it is read again"
    old = (1, int((time.time() - 3600) * 1e9), 100)
    monkeypatch.setattr(atomic_store, "stamp", lambda p: old)
    cache.get()
    atomic_store.write_json(path, {"v": "cccc"})
    assert cache.get() == {"v": "bbbb"}, "an old file with an unmoved stamp is served from the cache (one stat per request)"


# ---- 3c, 1: behind a declared proxy the forwarded host is compared with the same list -------------------------------------------

def _behind_proxy(tmp_path, auth=False, **agent):
    """A loopback listener behind a declared proxy, which says so with ``server.hosted`` (3h item 4): the forwarded name is judged."""
    return make_agent_app(tmp_path, auth=auth, probes=True, proxy_count=1, host="127.0.0.1", hosted=True,
                          agent={"connections": True, **agent})


_TOKENS = {}


def _forwarded(app, forwarded, host="internal.example", path="/mcp/_probe", method="get", token=True, **extra):
    headers = {"Host": host, **extra}
    if forwarded is not None:
        headers["X-Forwarded-Host"] = forwarded
    if token:
        if id(app) not in _TOKENS:
            _TOKENS[id(app)] = make_token(app)[0]
        headers["Authorization"] = f"Bearer {_TOKENS[id(app)]}"
    return getattr(app.test_client(), method)(path, headers=headers, environ_base=REMOTE_TLS, base_url="https://internal.example")


def test_behind_a_declared_proxy_an_unknown_forwarded_host_is_refused_on_every_token_route_and_a_known_one_passes(tmp_path, monkeypatch):
    from annzarro.server.agent import guard as guard_module
    monkeypatch.setattr(guard_module, "_MACHINE", {"node7"})
    app = _behind_proxy(tmp_path, public_url="https://az.example.org/x")
    from annzarro.tests.server.route_reach import agent_rules, concrete, guard_kind
    walk = [r for r in agent_rules(app) if guard_kind(app, r) == "agent"]
    assert len(walk) >= 3, "mcp, pair and the probe"
    for r in walk:
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            evil = _forwarded(app, "evil.example", path=concrete(r), method=method.lower())
            assert (evil.status_code, evil.get_json()) == (403, {"error": "unknown_host"}), (r.rule, method)
            assert _forwarded(app, "az.example.org", path=concrete(r), method=method.lower()).get_json() != {"error": "unknown_host"}, (r.rule, method)
    for name in ("az.example.org", "node7", "203.0.113.9", "localhost", "AZ.example.org:8443"):
        assert _forwarded(app, name).status_code == 200, name


def test_with_several_forwarded_hosts_only_the_one_the_declared_proxy_appended_is_compared(tmp_path):
    app = _behind_proxy(tmp_path, public_url="https://az.example.org")
    assert _forwarded(app, "evil.example, az.example.org").status_code == 200, "the proxy's own value is the last one"
    assert _forwarded(app, "az.example.org, evil.example").get_json() == {"error": "unknown_host"}, "the client's own value is never the one used"


def test_behind_a_declared_proxy_with_no_forwarded_host_the_host_header_is_compared(tmp_path):
    app = _behind_proxy(tmp_path, public_url="https://az.example.org")
    assert _forwarded(app, None, host="evil.example").get_json() == {"error": "unknown_host"}
    assert _forwarded(app, None, host="az.example.org").status_code == 200


def test_hello_says_unknown_host_under_a_refused_name_and_open_under_the_public_one_and_insecure_first(tmp_path):
    off = _behind_proxy(tmp_path / "off", public_url="https://az.example.org")
    refused = _forwarded(off, "evil.example", path="/api/v1/agent/hello", token=False)
    assert (refused.status_code, refused.get_json()) == (403, {"error": "unknown_host"}), "without sign-in the Host rule answers first"
    app = _behind_proxy(tmp_path / "on", auth=True, public_url="https://az.example.org")
    hello = lambda forwarded, **kw: _forwarded(app, forwarded, path="/api/v1/agent/hello", token=False, **kw).get_json()
    assert hello("evil.example")["pairing"] == "unknown_host"
    assert hello("az.example.org")["pairing"] == "open"
    both = {"headers": {"X-Forwarded-Host": "evil.example"}, "environ_base": {"REMOTE_ADDR": "203.0.113.7"}}
    assert app.test_client().get("/api/v1/agent/hello", **both).get_json()["pairing"] == "unknown_host", "sign-in takes plain HTTP (item 13)"
    strict = make_agent_app(tmp_path / "strict", auth=True, probes=True, proxy_count=1, host="127.0.0.1", hosted=True, cookie_secure=True,
                            agent={"connections": True, "public_url": "https://az.example.org"})
    assert strict.test_client().get("/api/v1/agent/hello", **both).get_json()["pairing"] == "insecure", "insecure is said first when both hold"


def test_state_carries_whether_the_name_of_the_request_would_pass(tmp_path):
    from annzarro.tests.server.agent_helpers import make_world, Page
    app = make_world(tmp_path, auth=False, proxy_count=1, hosted=True,
                     agent={"connections": True, "public_url": "https://az.example.org"})
    page = Page(app, None)
    reach = lambda forwarded: page.get("state", headers={"X-Forwarded-Host": forwarded, "X-Forwarded-For": "127.0.0.1"}
                                       ).get_json()["policy"]["reach"]
    assert reach("az.example.org")["host_known"] is True
    refused = page.get("state", headers={"X-Forwarded-Host": "evil.example", "X-Forwarded-For": "127.0.0.1"})
    assert refused.get_json() == {"error": "unknown_host"}


def test_the_start_line_about_public_url_is_logged_once_and_only_where_it_applies(tmp_path):
    import logging
    from annzarro.server import agent as agent_package
    seen = []

    class Keep(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())
    handler, log = Keep(level=logging.DEBUG), agent_package.logger
    before = (log.level, log.disabled)
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    log.disabled = False
    try:
        make_agent_app(tmp_path / "a", proxy_count=1)
        assert [m for m in seen if "agent.public_url" in m] == [
            "Agents: behind the declared proxy, agents can connect by this machine's name or an IP address only. "
            "Set agent.public_url to the address agents should use."]
        seen.clear()
        make_agent_app(tmp_path / "b", proxy_count=1, agent={"connections": True, "public_url": "https://az.example.org"})
        make_agent_app(tmp_path / "c")
        assert not [m for m in seen if "agent.public_url" in m]
    finally:
        log.removeHandler(handler)
        log.setLevel(before[0])
        log.disabled = before[1]


# ---- item 4 and item 7: one list of names for both Host rules (review of 3h-core: `host_known` lacked `server.allowed_hosts`) ----------

@pytest.mark.parametrize("route,body", [("local/hello", {}), ("prove", {"grant": "unknown0", "nonce": "ab" * 16}), ("_probe_proof", {})])
def test_a_hosted_server_answers_the_proof_routes_under_a_listed_name_and_refuses_an_unlisted_one(tmp_path, route, body):
    app = make_agent_app(tmp_path, probes=True, host="127.0.0.1", hosted=True, allowed_hosts=["lab.internal.example"])

    def asked(name):
        reply = app.test_client().post(f"/api/v1/agent/{route}", json=body, environ_base=REMOTE_TLS, base_url=f"https://{name}")
        return reply.status_code, (reply.get_json(silent=True) or {})
    status, said = asked("lab.internal.example:8443")
    assert said.get("error") != "unknown_host", (route, status, said)
    assert asked("Lab.Internal.Example")[1].get("error") != "unknown_host", "case is not a name"
    assert asked("other.internal.example") == (403, {"error": "unknown_host"})


def test_host_known_and_the_host_rule_share_one_list_of_names(tmp_path):
    from annzarro.server import host_rule
    from annzarro.server.agent import guard
    app = make_agent_app(tmp_path, probes=True, host="lab.example.org", hosted=True, allowed_hosts=["a.example", "b.example:9"],
                         agent={"connections": True, "public_url": "https://az.example.org/x"})
    for name in sorted(host_rule._own_names(app.config)):
        assert guard.host_known(app.config, name), name
    assert not guard.host_known(app.config, "c.example")
