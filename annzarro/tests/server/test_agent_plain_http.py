"""Agents over plain HTTP (operator ruling on item 13): a server with sign-in takes pairing and tokens there, as it takes the sign-in
itself, and gives such a grant a shorter lifetime (``agent.http_max_age_h``, ``agent.http_idle_h``); ``hello`` and the pair result
say the transport. A server without sign-in, and one whose ``auth.cookie_secure`` is forced on, refuse it as before."""
import time

import pytest

from annzarro.server.agent import grants, limits, pairing, store, tokens
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_token, make_world
from annzarro.tests.server.test_agent_mcp import rpc
from annzarro.tests.server.test_agent_owner_settings import _loaded
from annzarro.utils.config_manager import ConfigManager

AGE, IDLE = "agent.http_max_age_h", "agent.http_idle_h"
HOUR, DAY = 3600, 86400
FAR = {"environ_base": {"REMOTE_ADDR": "203.0.113.7"}}          # plain HTTP from another machine
HTTPS = {**FAR, "base_url": "https://localhost"}
LOOPBACK = {}


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


@pytest.fixture
def clock(monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(grants, "clock", lambda: now[0])
    return now


def world(tmp_path, **config):
    return make_world(tmp_path, auth=True, **config)


def send_pair(app, code, how):
    return app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "Claude"}, **how)


def paired(app, how, allow=True):
    """Pair as ``how`` reaches the server, then (``allow``) Allow in the page: ``(page, token, grant id, pair result)``."""
    page = Page(app, "alice")
    reply = send_pair(app, page.post("pairing").get_json()["code"], how)
    assert reply.status_code == 200, reply.get_data()
    body = reply.get_json()
    if allow:
        assert page.post(f"grants/{body['grant']}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    return page, body["token"], body["grant"], body


def whoami(app, token, how):
    return rpc(app.test_client(), "tools/call", {"name": "whoami", "arguments": {}}, token, **how).status_code


def row(page, gid):
    (found,) = [g for g in page.get("state").get_json()["grants"] if g["id"] == gid]
    return found


def hello(app, how):
    return app.test_client().get("/api/v1/agent/hello", **how).get_json()


def stored_code(app, user="alice"):
    """A live pairing code put into the store, where the page cannot be used (a forced ``Secure`` cookie does not travel over HTTP)."""
    key = grants.user_key(user)
    return store.update(app.config, lambda data: pairing.make(data, key, grants.clock(), account=tokens.account_of(app.config, key)))["code"]


def mcp_pair(app, how):
    """``initialize`` and the ``pair`` tool: ``(client, session id, page, the tool's answer)``."""
    page = Page(app, "alice")
    client = app.test_client()
    start = rpc(client, "initialize", {"protocolVersion": "2025-06-18"}, **how)
    assert start.status_code == 200, start.get_data()
    session = start.headers["Mcp-Session-Id"]
    code = page.post("pairing").get_json()["code"]
    reply = rpc(client, "tools/call", {"name": "pair", "arguments": {"code": code, "name": "Claude"}}, session=session, **how)
    assert reply.status_code == 200, reply.get_data()
    result = reply.get_json()["result"]
    assert result["isError"] is False, result
    return client, session, page, result["structuredContent"]


def session_whoami(client, session, how):
    return rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, session=session, **how).status_code


def is_note(text):
    return (isinstance(text, str) and "--cert-sha256" in text and "SSH tunnel" in text and "plain HTTP" in text
            and "with an MCP client only" in text)      # `agent connect` sends no code through a tunnel (Q8)


# ---- with sign-in, plain HTTP is taken -------------------------------------------------------------------------------------

def test_pairing_over_plain_http_with_sign_in_works_and_the_token_then_works(tmp_path):
    app = world(tmp_path)
    page, token, gid, body = paired(app, FAR)
    assert body["status"] == "pending"
    assert whoami(app, token, FAR) == 200
    assert row(page, gid)["status"] == "allowed"


def test_the_pair_tool_over_plain_http_with_sign_in_binds_the_session(tmp_path):
    app = world(tmp_path)
    client, session, page, told = mcp_pair(app, FAR)
    assert told["status"] == "pending" and told.get("transport") == "http" and is_note(told.get("transport_note"))
    assert page.post(f"grants/{told['grant']}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    assert session_whoami(client, session, FAR) == 200


def test_a_token_over_plain_http_is_not_spent_where_the_sign_in_is_taken_there(tmp_path):
    app = world(tmp_path)
    page = Page(app, "alice")
    token, gid = make_token(app, "alice", datasets=["a.zarr"])
    assert [whoami(app, token, FAR), whoami(app, token, FAR), whoami(app, token, LOOPBACK)] == [200, 200, 200]
    state = page.get("state").get_json()
    assert state["grants"][0]["status"] == "allowed"
    assert not any("unprotected" in line["text"] for line in state["activity_tail"])


# ---- what the server says of the transport ---------------------------------------------------------------------------------

TRANSPORTS = [(FAR, "http"), (HTTPS, "https"), (LOOPBACK, "loopback")]


@pytest.mark.parametrize("how,transport", TRANSPORTS, ids=[t for _, t in TRANSPORTS])
def test_hello_says_the_transport_and_the_sentence_only_over_plain_http(tmp_path, how, transport):
    told = hello(world(tmp_path), how)
    assert told["pairing"] == "open" and told.get("transport") == transport
    if transport == "http":
        assert is_note(told.get("transport_note"))
    else:
        assert "transport_note" not in told


@pytest.mark.parametrize("how,transport", TRANSPORTS, ids=[t for _, t in TRANSPORTS])
def test_the_pair_result_says_the_transport_over_http_and_over_mcp(tmp_path, how, transport):
    app = world(tmp_path)
    _, _, _, body = paired(app, how, allow=False)
    _, _, _, told = mcp_pair(app, how)
    for result in (body, told):
        assert result.get("transport") == transport
        assert is_note(result.get("transport_note")) if transport == "http" else "transport_note" not in result


# ---- where it is still refused ---------------------------------------------------------------------------------------------

def test_without_sign_in_plain_http_from_beyond_loopback_is_refused_as_before(tmp_path):
    app = make_world(tmp_path, auth=False)
    told = hello(app, FAR)
    assert told["pairing"] == "insecure" and told.get("transport") == "http" and "transport_note" not in told
    assert hello(app, LOOPBACK).get("transport") == "loopback"
    page = Page(app)
    reply = send_pair(app, page.post("pairing").get_json()["code"], FAR)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})
    assert page.get("state").get_json()["pairing"] is None, "the code crossed a network: it is voided"
    token, _ = make_token(app, datasets=["a.zarr"])
    assert whoami(app, token, FAR) == 403
    assert whoami(app, token, LOOPBACK) == 401, "and the token is ended"


@pytest.mark.parametrize("forced", [True, "true"], ids=["bool", "string"])
def test_with_the_secure_cookie_forced_a_sign_in_server_refuses_plain_http(tmp_path, forced):
    app = world(tmp_path, cookie_secure=forced)
    told = hello(app, FAR)
    assert told["pairing"] == "insecure" and told.get("transport") == "http" and "transport_note" not in told
    code = stored_code(app)
    reply = send_pair(app, code, FAR)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})
    assert send_pair(app, code, HTTPS).get_json() == {"error": "invalid_code"}, "the code crossed a network: it is voided"
    token, _ = make_token(app, "alice", datasets=["a.zarr"])
    assert whoami(app, token, FAR) == 403
    assert whoami(app, token, LOOPBACK) == 401


# ---- the shorter lifetimes -------------------------------------------------------------------------------------------------

def test_a_grant_made_over_plain_http_ends_after_two_hours_unused(tmp_path, clock):
    app = world(tmp_path)
    page, token, gid, _ = paired(app, FAR)
    _, pending, _, _ = paired(app, FAR, allow=False)
    for _ in range(2):
        clock[0] += 2 * HOUR - 60
        assert whoami(app, token, FAR) == 200, "used within two hours of the last use"
    assert whoami(app, pending, FAR) == 401, "one never used ends two hours after it was made"
    clock[0] += 2 * HOUR + 1
    assert whoami(app, token, FAR) == 401


def test_a_grant_made_over_plain_http_ends_after_a_day_though_it_is_in_use(tmp_path, clock):
    app = world(tmp_path)
    start = clock[0]
    page, token, gid, _ = paired(app, FAR)
    assert row(page, gid)["expires"] == grants.iso(start + DAY)
    for hours in range(1, 24):
        clock[0] = start + hours * HOUR
        assert whoami(app, token, FAR) == 200, hours
    clock[0] = start + DAY - 60
    assert whoami(app, token, FAR) == 200
    clock[0] = start + DAY + 1
    assert whoami(app, token, FAR) == 401


def test_a_grant_made_over_https_takes_the_shorter_lifetimes_from_its_first_use_over_plain_http(tmp_path, clock):
    """The absolute time counts from that first use, not from the pairing: here the use comes three days later."""
    app = world(tmp_path)
    start = clock[0]
    page, token, gid, _ = paired(app, HTTPS)
    assert row(page, gid)["expires"] == grants.iso(start + 30 * DAY) and "plain_http" not in row(page, gid)
    clock[0] = start + 3 * DAY
    assert whoami(app, token, HTTPS) == 200
    clock[0] += 5 * HOUR
    assert whoami(app, token, HTTPS) == 200, "the normal idle time before"
    clock[0] += 5 * HOUR
    first = clock[0]
    assert whoami(app, token, FAR) == 200
    assert row(page, gid)["expires"] == grants.iso(first + DAY) and row(page, gid).get("plain_http") is True
    for hours in range(1, 24):
        clock[0] = first + hours * HOUR
        assert whoami(app, token, HTTPS if hours % 2 else FAR) == 200, hours
    clock[0] = first + DAY + 1
    assert whoami(app, token, HTTPS) == 401


def test_after_one_use_over_plain_http_the_two_hours_unused_hold_over_https_too(tmp_path, clock):
    app = world(tmp_path)
    page, token, gid, _ = paired(app, HTTPS)
    assert whoami(app, token, FAR) == 200
    clock[0] += 60
    assert whoami(app, token, HTTPS) == 200
    clock[0] += 2 * HOUR + 1
    assert whoami(app, token, HTTPS) == 401


def test_a_pair_tool_session_made_over_https_is_shortened_by_a_use_over_plain_http(tmp_path, clock):
    app = world(tmp_path)
    client, session, page, told = mcp_pair(app, HTTPS)
    assert page.post(f"grants/{told['grant']}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    assert session_whoami(client, session, FAR) == 200
    assert row(page, told["grant"]).get("plain_http") is True
    assert row(page, told["grant"])["expires"] == grants.iso(clock[0] + 12 * HOUR), "never longer than the session's own twelve hours"
    clock[0] += 2 * HOUR + 1
    assert session_whoami(client, session, HTTPS) == 401


@pytest.mark.parametrize("how,transport", [(HTTPS, "https"), (LOOPBACK, "loopback")], ids=["https", "loopback"])
def test_https_and_loopback_keep_the_normal_lifetimes(tmp_path, clock, how, transport):
    app = world(tmp_path)
    start = clock[0]
    page, token, gid, body = paired(app, how)
    assert body.get("transport") == transport
    assert row(page, gid)["expires"] == grants.iso(start + 30 * DAY) and "plain_http" not in row(page, gid)
    clock[0] += 7 * DAY - 60
    assert whoami(app, token, how) == 200
    clock[0] += 7 * DAY + 1
    assert whoami(app, token, how) == 401


@pytest.mark.parametrize("address", ["127.0.0.1", "203.0.113.7"])
def test_an_undeclared_proxy_that_says_https_is_still_plain_http(tmp_path, clock, address):
    app = world(tmp_path)
    how = {"headers": {"X-Forwarded-Proto": "https"}, "environ_base": {"REMOTE_ADDR": address}}
    assert hello(app, how).get("transport") == "http"
    page, token, gid, body = paired(app, how)
    assert body.get("transport") == "http"
    assert row(page, gid)["expires"] == grants.iso(clock[0] + DAY)


@pytest.mark.parametrize("proto,transport,hours", [("https", "https", 30 * 24), ("http", "http", 24)])
def test_behind_a_declared_proxy_the_forwarded_scheme_decides(tmp_path, clock, proto, transport, hours):
    app = world(tmp_path, proxy_count=1, hosted=True)
    how = {"headers": {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": proto}}
    assert hello(app, how).get("transport") == transport
    page, token, gid, body = paired(app, how)
    assert body.get("transport") == transport
    assert row(page, gid)["expires"] == grants.iso(clock[0] + hours * HOUR)


def test_the_record_says_plain_http_while_pending_and_after_allow(tmp_path):
    """What the Allow dialog and the agent's row read: the grant's own record, though the page itself is on loopback here."""
    app = world(tmp_path)
    page, _, gid, _ = paired(app, FAR, allow=False)
    assert row(page, gid)["status"] == "pending" and row(page, gid).get("plain_http") is True
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    assert row(page, gid).get("plain_http") is True
    _, _, other, _ = paired(app, LOOPBACK, allow=False)
    assert "plain_http" not in row(page, other)


# ---- the settings ----------------------------------------------------------------------------------------------------------

def test_the_plain_http_defaults_are_a_day_and_two_hours(tmp_path, monkeypatch):
    from annzarro.server.policy import REGISTRY, load_declarations
    load_declarations()
    assert [getattr(REGISTRY.get(name), "default", None) for name in (AGE, IDLE)] == [24, 2]
    for name in (AGE, IDLE):
        key = REGISTRY.get(name)
        assert key.scope == "config" and key.restart and key.client is False and key.label and key.description, name
    props = ConfigManager()._load_schema()["agent"]["properties"]
    assert [tuple(props.get(name, {}).get(k) for k in ("default", "minimum", "maximum"))
            for name in ("http_max_age_h", "http_idle_h")] == [(24, 1, 720), (2, 1, 168)]
    agent = _loaded(tmp_path, monkeypatch, "agent:\n  connections: true\n").config["agent"]
    assert (agent.get("http_max_age_h"), agent.get("http_idle_h")) == (24, 2)


BAD = [({"http_max_age_h": 0}, AGE), ({"http_max_age_h": 721}, AGE), ({"http_max_age_h": 1.5}, AGE), ({"http_max_age_h": "a day"}, AGE),
       ({"http_max_age_h": True}, AGE), ({"http_idle_h": 0}, IDLE), ({"http_idle_h": 169, "http_max_age_h": 720}, IDLE),
       ({"http_idle_h": -1}, IDLE), ({"http_max_age_h": 12, "http_idle_h": 13}, IDLE), ({"http_max_age_h": 1}, IDLE)]


@pytest.mark.parametrize("values,named", BAD)
def test_a_plain_http_lifetime_out_of_bounds_stops_the_start_and_names_the_key(tmp_path, values, named):
    with pytest.raises(ValueError, match="(^|; )" + named.replace(".", r"\.") + " "):
        world(tmp_path, agent={"connections": True, **values})


@pytest.mark.parametrize("values,hours", [({"http_max_age_h": 1, "http_idle_h": 1}, 1), ({"http_max_age_h": 720, "http_idle_h": 168}, 720),
                                          ({"http_max_age_h": None, "http_idle_h": None}, 24)], ids=["lowest", "highest", "unset"])
def test_the_configured_lifetime_is_the_one_a_plain_http_grant_gets(tmp_path, clock, values, hours):
    app = world(tmp_path, agent={"connections": True, **values})
    page, _, gid, _ = paired(app, FAR)
    assert row(page, gid)["expires"] == grants.iso(clock[0] + hours * HOUR)


@pytest.mark.parametrize("env,want", [({"MAX_AGE": "1", "IDLE": "1"}, (1, 1)), ({"IDLE": "1"}, (24, 1))])
def test_a_plain_http_lifetime_from_the_environment_stays_a_whole_number(tmp_path, monkeypatch, env, want):
    for name, value in env.items():
        monkeypatch.setenv(f"ANNZARRO_AGENT_HTTP_{name}_H", value)
    manager = _loaded(tmp_path, monkeypatch, "agent:\n  connections: true\n")
    got = (manager.config["agent"].get("http_max_age_h"), manager.config["agent"].get("http_idle_h"))
    assert got == want and [type(v) for v in got] == [int, int]
    assert manager.validate_config() == (True, [])


def test_an_environment_value_that_is_no_whole_number_refuses(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_AGENT_HTTP_IDLE_H", "true")
    valid, errors = _loaded(tmp_path, monkeypatch, "agent:\n  connections: true\n").validate_config()
    assert not valid and any(IDLE in error for error in errors), errors


def test_a_changed_setting_holds_for_earlier_grants_from_the_next_start(tmp_path, clock):
    app = world(tmp_path)
    start = clock[0]
    _, token, gid, _ = paired(app, FAR)

    def restarted(hours):
        again = make_agent_app(tmp_path, auth=True, agent={"connections": True, "http_max_age_h": hours, "http_idle_h": 1})
        return again, row(Page(again, "alice"), gid)["expires"]
    longer, expires = restarted(100)
    assert expires == grants.iso(start + 100 * HOUR)
    shorter, expires = restarted(2)
    assert expires == grants.iso(start + 2 * HOUR)
    clock[0] = start + HOUR + 1
    assert whoami(shorter, token, FAR) == 401, "and the new idle time"


# ---- the pair tool's note says the lifetime that applies --------------------------------------------------------------------

@pytest.mark.parametrize("settings,words", [({}, "for at most 12 hours and ends after 2 hours unused."),
                                            ({AGE: 5, IDLE: 1}, "for at most 5 hours and ends after 1 hour unused."),
                                            ({AGE: 1, IDLE: 1}, "for at most 1 hour.")],
                         ids=["defaults", "shorter", "idle-is-the-whole"])
def test_the_pair_tools_note_says_the_plain_http_lifetime(tmp_path, settings, words):
    values = {name.split(".")[1]: value for name, value in settings.items()}
    told = mcp_pair(world(tmp_path, agent={"connections": True, **values}), FAR)[3]
    assert told["note"].startswith("This session is paired " + words + " The user must allow this agent")


@pytest.mark.parametrize("how", [HTTPS, LOOPBACK], ids=["https", "loopback"])
def test_the_pair_tools_note_keeps_the_normal_lifetime_elsewhere(tmp_path, how):
    told = mcp_pair(world(tmp_path), how)[3]
    assert told["note"].startswith("This session is paired for at most 12 hours. The user must allow this agent")


# ---- stricter than the cookie: a scheme that only an undeclared forwarder says does not count -------------------------------

#: what gunicorn hands on once it has believed such a header from a loopback peer: an https request that still carries it
SCHEME_HEADERS = [("X-Forwarded-Proto", "https"), ("X-Forwarded-Protocol", "ssl"), ("X-Forwarded-Ssl", "on")]


@pytest.mark.parametrize("peer", [FAR, LOOPBACK], ids=["far", "loopback"])
@pytest.mark.parametrize("name,value", SCHEME_HEADERS, ids=[n for n, _ in SCHEME_HEADERS])
def test_a_scheme_only_an_undeclared_forwarder_says_is_plain_http(tmp_path, clock, peer, name, value):
    app = world(tmp_path)
    how = {**peer, "base_url": "https://localhost", "headers": {name: value}}
    assert hello(app, how).get("transport") == "http"
    page, token, gid, body = paired(app, how)
    note = body.get("transport_note", "")          # X-Forwarded-Proto is what names an undeclared proxy; the others only downgrade
    assert body.get("transport") == "http" and ("server.proxy_count" in note if name == "X-Forwarded-Proto" else is_note(note))
    assert row(page, gid)["expires"] == grants.iso(clock[0] + DAY)
    clock[0] += 2 * HOUR + 1
    assert whoami(app, token, how) == 401


def test_without_sign_in_a_scheme_only_an_undeclared_forwarder_says_opens_no_pairing(tmp_path):
    app = make_world(tmp_path, auth=False)
    how = {**FAR, "base_url": "https://localhost", "headers": {"X-Forwarded-Proto": "https"}}
    assert hello(app, how).get("pairing") == "insecure"


# ---- an undeclared proxy is said, as advice only -----------------------------------------------------------------------------

SAYS_HTTPS = {"headers": {"X-Forwarded-Proto": "https"}}          # what a TLS proxy adds; server.proxy_count is 0
WHY = "undeclared_proxy"


def test_with_sign_in_the_agent_learns_that_an_undeclared_proxy_shortened_its_lifetime(tmp_path):
    app = world(tmp_path)
    how = {**FAR, **SAYS_HTTPS}
    _, _, _, body = paired(app, how)
    for told in (hello(app, how), body, mcp_pair(app, how)[3]):
        assert told.get("transport") == "http" and told.get("transport_reason") == WHY
        note = told.get("transport_note", "")
        assert "a proxy in front of it is not declared" in note and "server.proxy_count" in note
        assert "connect again over HTTPS" not in note          # the user is on HTTPS already: that would not help


def test_without_sign_in_the_refusal_says_the_proxy_is_not_declared(tmp_path):
    app = make_world(tmp_path, auth=False)
    how = {**FAR, **SAYS_HTTPS}
    said = hello(app, how)
    assert said.get("pairing") == "insecure" and said.get("transport_reason") == WHY
    for reply in (send_pair(app, "A" * 16, how), rpc(app.test_client(), "tools/list", {}, **how)):
        assert reply.status_code == 403 and reply.get_json() == {"error": "insecure_transport", "reason": WHY}


@pytest.mark.parametrize("config,how", [({}, FAR), ({}, {**FAR, "headers": {"X-Forwarded-Proto": "http"}}),
                                        ({"proxy_count": 1, "hosted": True}, {"headers": {"X-Forwarded-For": "203.0.113.7",
                                                                                          "X-Forwarded-Proto": "http"}}),
                                        ({}, {**HTTPS})], ids=["no-header", "says-http", "declared", "own-https"])
def test_no_proxy_reason_where_no_undeclared_proxy_says_https(tmp_path, config, how):
    assert "transport_reason" not in hello(world(tmp_path, **config), how)


def test_the_header_is_advice_and_changes_nothing_else(tmp_path, clock):
    app = world(tmp_path)
    plain, proxied = paired(app, FAR), paired(app, {**FAR, **SAYS_HTTPS})
    assert [row(p, g)["expires"] for p, _, g, _ in (plain, proxied)] == [grants.iso(clock[0] + DAY)] * 2
    said, told = hello(app, FAR), hello(app, {**FAR, **SAYS_HTTPS})
    assert {k for k in told if said.get(k) != told[k]} == {"transport_note", "transport_reason"}


def test_the_server_warns_once_that_a_proxy_is_not_declared(tmp_path, monkeypatch):
    import logging
    from annzarro.server.agent import guard
    said = []
    monkeypatch.setattr(guard, "_warned_undeclared_proxy", False, raising=False)
    monkeypatch.setattr(logging.getLogger("annzarro.server.agent.guard"), "warning", lambda message, *args, **kw: said.append(message % args if args else message))
    app = world(tmp_path)
    hello(app, FAR)
    for _ in range(3):
        hello(app, {**FAR, **SAYS_HTTPS})
    assert len([line for line in said if "server.proxy_count" in line]) == 1, said
