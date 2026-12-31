"""The signed way on the page's port (contract 0.10.0: 7.3, 4.4): what it answers, in what order, and what a nonce is good for."""
import json
import re
import subprocess
import sys
import threading
import time

import pytest

from annzarro.agent import signed, wire
from annzarro.server import atomic_store, request_token
from annzarro.server.agent import collect, guard, identity, key_check, limits, nonces, owner, signed_way, store, tools
from annzarro.tests.server.agent_helpers import make_agent_app
from annzarro.tests.server.signed_helpers import CALL, ELSEWHERE, Signer, Tab, foreign_signature, joined, world


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    return app, clock, Tab(app, "a")


@pytest.fixture
def ran(monkeypatch):
    """Every tool call that was carried out."""
    calls, real = [], tools.call
    monkeypatch.setattr(tools, "call", lambda ctx, name, arguments: calls.append((ctx.grant["id"], name)) or real(ctx, name, arguments))
    return calls


def files(app):
    folder = owner.run_dir(app.config).parent
    return {str(p): p.read_bytes() for p in folder.rglob("*") if p.is_file() and not p.name.endswith(".lock")}


def spent(app):
    return atomic_store.read_json(str(owner.run_dir(app.config) / nonces.SPENT_FILE), {})


# ---- the way, end to end ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("auth", [False, True])
def test_an_agent_pairs_and_works_over_plain_http_from_another_computer(tmp_path, monkeypatch, auth):
    app, _ = world(tmp_path, monkeypatch, auth=auth)
    tab = Tab(app, "a", "alice" if auth else None)
    agent, invite = Signer(app), tab.prompt()
    assert agent.side.hello(invite)["agent"] is None
    assert agent.ask_to_collect(invite) == {"status": "waiting"}
    tab.paste(agent.code(invite))
    told = agent.ask_to_collect(invite)
    assert (told["status"], told["certificate"], told["user"], told["page"]) == ("allowed", None, "alice" if auth else None, "open")
    answer = agent.call()
    assert answer.status == 200 and not answer.json()["result"]["isError"] and (answer.versions, answer.next_key) == ("1", "")
    row = tab.row(told["grant"])
    assert (row["way"], row["connected"]["address"]) == ("http", ELSEWHERE)
    me = agent.side.request("GET", f"{wire.HELLO_PATH}?invite={invite}").json()["agent"]
    assert (me["grant"], me["name"], me["page"], me["user"]) == (told["grant"], "Agent A", "open", True)
    guide = agent.side.request("GET", wire.GUIDE_PATH)
    assert guide.status == 200 and guide.json()["next"] == "use_tools"


def test_one_grant_serves_both_ways_and_the_row_names_the_last(made):
    app, _, tab = made
    agent = joined(app, tab)
    gid = agent.side.grant
    assert tab.row(gid)["way"] == "http"
    agent.certificate = agent.collect("")["certificate"]
    assert agent.tool("whoami") == (200, None) and tab.row(gid)["way"] == "encrypted"
    assert agent.call().status == 200
    row = tab.row(gid)
    assert row["way"] == "http" and row["connected"]["what"] == "readable"


def test_behind_a_sites_https_the_row_says_so(tmp_path, monkeypatch):
    app, _ = world(tmp_path, monkeypatch, proxy_count=1, url_prefix="/explore", agent={"connections": True, "plain_http": False})
    tab = Tab(app, "a")
    tab.headers = {**tab.headers, "X-Forwarded-Proto": "https", "X-Forwarded-For": ELSEWHERE}
    agent, invite = Signer(app), tab.prompt()
    plain = agent.way.carry

    def proxied(method, path, headers, body):
        return plain(method, "/explore" + path, [*headers, ("X-Forwarded-Proto", "https"), ("X-Forwarded-For", ELSEWHERE)], body)
    agent.way.carry = proxied
    tab.paste(agent.code(invite))
    assert agent.ask_to_collect(invite)["status"] == "allowed"
    assert agent.call().status == 200 and tab.row(agent.side.grant)["way"] == "https"


def test_plain_http_can_be_closed_and_the_answer_is_signed(tmp_path, monkeypatch):
    app, _ = world(tmp_path, monkeypatch)
    tab = Tab(app, "a")
    agent, waiting, invite = joined(app, tab), Signer(app, "Agent B"), tab.prompt()
    waiting.side.hello()
    agent.side.hello()
    app.config["agent"] = {"connections": True, "plain_http": False}
    tab.paste(waiting.code(invite))
    assert waiting.ask_to_collect(invite) == {"error": "plain_http_off"}
    answer = agent.call()
    assert (answer.status, answer.json()) == (403, {"error": "plain_http_off"})
    with pytest.raises(signed.WayOff):
        agent.side.hello()


def test_ways_of_today_are_left_alone(made):
    app, _, _ = made
    client = app.test_client()
    assert "public_key" not in client.get(wire.HELLO_PATH).get_json() and client.get(wire.HELLO_PATH).get_json()["protocol"] == 1
    assert client.get(wire.GUIDE_PATH).status_code in (401, 404)
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200


# ---- what the agent is told --------------------------------------------------------------------------------------------------------

def test_an_ended_a_paused_and_an_unknown_agent_are_told_so_signed(made):
    app, _, tab = made
    agent = joined(app, tab)
    tab.post(f"grants/{agent.side.grant}/pause")
    look = {**CALL, "params": {"name": "describe_dataset", "arguments": {"dataset": "a.zarr"}}}
    assert agent.call(look).json()["result"]["structuredContent"]["error"] == "paused"
    tab.post(f"grants/{agent.side.grant}/revoke")
    answer = agent.call()
    assert (answer.status, answer.json()["error"]) == (401, "ended")
    store.update(app.config, lambda data: data["grants"].clear())
    answer = agent.call()
    assert (answer.status, answer.json()) == (401, {"error": "unknown_agent"})


def test_a_signature_by_another_key_gets_an_answer_without_one_and_writes_nothing(made, ran):
    app, _, tab = made
    agent = joined(app, tab)
    (method, path, headers, body), message, _ = agent.made()
    forged = [(n, foreign_signature(message) if n == wire.SIGNATURE_HEADER else v) for n, v in headers]
    before = files(app)
    raw = agent.way.carry(method, path, forged, body)
    assert raw.status == 401 and wire.SIGNATURE_HEADER not in dict(raw.headers) and files(app) == before and ran == []


def test_a_stranger_makes_the_server_write_nothing(made):
    app, _, tab = made
    joined(app, tab)
    stranger, invite = Signer(app, "Nobody"), tab.prompt()
    tab.poll()
    stranger.side.hello()
    stranger.side.grant = "0" * 16
    request, _, _ = stranger.made()
    asked = json.dumps(stranger.body(invite, way="page", signed_way="page")).encode()
    before = files(app)
    for _ in range(1000):
        assert stranger.way.carry(*request).status == 401
        assert json.loads(stranger.way.carry("POST", wire.COLLECT_PATH, [], asked).body) == {"status": "waiting"}
    assert files(app) == before


# ---- nonces -----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("meanwhile", ["nothing", "61 seconds", "a restart", "the agent removed", "the way closed"])
def test_a_request_sent_again_is_done_once_and_never_called_refused(made, ran, meanwhile):
    app, clock, tab = made
    agent = joined(app, tab)
    request, _, _ = agent.made()
    assert agent.way.carry(*request).status == 200 and len(ran) == 1
    if meanwhile == "61 seconds":
        clock.on(61)
    elif meanwhile == "a restart":
        nonces.start(app.config)
    elif meanwhile == "the agent removed":
        tab.post(f"grants/{agent.side.grant}/revoke")
    elif meanwhile == "the way closed":
        agent.side.hello()                  # asked before it closed: afterwards AnnZarro says so and the call is not sent
        app.config["agent"] = {"connections": True, "plain_http": False}
    if meanwhile in ("61 seconds", "a restart"):
        agent.side._nonces = []             # they ended with the clock or the start; the new call has a nonce of its own
        agent.side.hello()
    agent.way.back = lambda raw: agent.way.carry(*agent.way.seen[-1][0])        # the true answer is kept, the second one handed over
    with pytest.raises(signed.MayHaveHappened):
        agent.call()
    again = agent.way.carry(*request)
    assert (again.status, json.loads(again.body)) == (401, {"error": "nonce_refused"}) and wire.SIGNATURE_HEADER in dict(again.headers)
    assert len(ran) == (2 if meanwhile in ("nothing", "61 seconds", "a restart") else 1), "each request at most once"


def test_a_repeat_counts_for_no_budget(made):
    app, _, tab = made
    agent = joined(app, tab)
    request, _, _ = agent.made()
    agent.way.carry(*request)
    counted = (owner.run_dir(app.config) / limits.FILE).read_bytes()
    for _ in range(3):
        assert agent.way.carry(*request).status == 401
    assert (owner.run_dir(app.config) / limits.FILE).read_bytes() == counted


def test_another_agent_cannot_spend_a_nonce_it_saw(made, ran):
    app, _, tab = made
    agent, other = joined(app, tab), joined(app, tab, "Agent B")
    request, _, nonce = agent.made()
    theirs, _, _ = other.made(nonce=nonce)
    assert dict(theirs[2])["X-AnnZarro-Nonce"] == nonce and other.way.carry(*theirs).status == 200
    assert agent.way.carry(*request).status == 200 and [gid for gid, _ in ran] == [other.side.grant, agent.side.grant]


def test_the_signature_is_verified_before_a_nonce_is_refused(made):
    app, clock, tab = made
    agent = joined(app, tab)
    (method, path, headers, body), message, _ = agent.made()
    clock.on(61)
    forged = [(n, foreign_signature(message) if n == wire.SIGNATURE_HEADER else v) for n, v in headers]
    raw = agent.way.carry(method, path, forged, body)
    assert json.loads(raw.body) == {"error": "unknown_agent"} and wire.SIGNATURE_HEADER not in dict(raw.headers)
    assert json.loads(agent.way.carry(method, path, headers, body).body) == {"error": "nonce_refused"}


def test_a_nonce_that_cannot_be_written_down_refuses_the_request(made, ran, monkeypatch):
    app, _, tab = made
    agent = joined(app, tab)
    agent.side.hello()

    def full(*args, **kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(nonces.atomic_store, "write_json", full)
    with pytest.raises(signed.MayHaveHappened):
        agent.call()
    assert ran == []


def test_a_spent_list_that_cannot_be_read_refuses_the_request(made, ran):
    app, _, tab = made
    agent = joined(app, tab)
    (owner.run_dir(app.config) / nonces.SPENT_FILE).write_text("{", encoding="utf-8")
    with pytest.raises(signed.MayHaveHappened):
        agent.call()
    assert ran == []


def test_the_spent_list_forgets_what_is_too_old_to_be_used(made):
    app, clock, tab = made
    agent = joined(app, tab)
    for _ in range(3):
        agent.call()
    assert len(spent(app)[agent.side.grant]) == 3
    clock.on(nonces.KEEP_S + 1)
    agent.side._nonces = []
    agent.call()
    assert len(spent(app)[agent.side.grant]) == 1


def test_a_clock_set_back_gives_no_nonce_a_second_use(made, ran):
    app, clock, tab = made
    agent = joined(app, tab)
    request, _, _ = agent.made()
    assert agent.way.carry(*request).status == 200
    clock.on(61)
    agent.side._nonces = []
    agent.call()
    clock.on(-60)
    assert agent.way.carry(*request).status == 401 and len(ran) == 2


SPEND = ("import sys, json; from annzarro.server.agent import grants, nonces; grants.clock = lambda: float(sys.argv[2]); "
         "print(nonces.spend(json.loads(sys.argv[1]), 'g', sys.argv[3]))")


def test_of_several_workers_one_spends_a_nonce(made):
    """Processes of their own, which share nothing but the state folder."""
    app, clock, _ = made
    nonce = nonces.make(app.config)
    config = json.dumps({"state_dir": str(app.config["state_dir"])})
    workers = [subprocess.Popen([sys.executable, "-c", SPEND, config, str(clock()), nonce], stdout=subprocess.PIPE, text=True, encoding="utf-8") for _ in range(3)]
    said = [w.communicate(timeout=100)[0].strip() for w in workers]
    assert sorted(said) == ["False", "False", "True"] and not nonces.spend(app.config, "g", nonce)


def test_twenty_calls_at_once_use_twenty_nonces(made, ran):
    app, _, tab = made
    agent, failed = joined(app, tab), []

    def one():
        try:
            assert agent.call().status == 200
        except Exception as error:
            failed.append(error)
    threads = [threading.Thread(target=one) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    used = [dict(sent[2]).get("X-AnnZarro-Nonce") for sent, _ in agent.way.seen if sent[1] == "/mcp"]
    assert not failed and len(used) == len(set(used)) == 20 and len(ran) == 20


def test_a_call_that_waits_is_answered_though_its_nonce_is_old_by_then(made, monkeypatch):
    app, clock, tab = made
    agent, real = joined(app, tab), tools.call
    monkeypatch.setattr(tools, "call", lambda *args: clock.on(90) or real(*args))
    assert agent.call().status == 200


# ---- collect ------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("what", ["a nonce that is not ASCII", "a path with a NUL"])
def test_what_cannot_be_part_of_a_signed_message_is_refused_without_an_error(made, what):
    """Anybody can send these, with a key of their own or none."""
    app, _, _ = made
    stranger, before = Signer(app, "Nobody"), files(app)
    try:
        if what == "a path with a NUL":
            reply = app.test_client().get(wire.HELLO_PATH, environ_overrides={"QUERY_STRING": f"challenge={'0' * 32}&invite=\0"})
            got, expected = (reply.status_code, reply.get_json()), (400, {"error": "bad_request"})
        else:
            body = stranger.body("", nonce="\u00e9" * 4, way="page", signed_way="page")
            raw = stranger.way.carry("POST", wire.COLLECT_PATH, [], json.dumps(body).encode())
            assert wire.SIGNATURE_HEADER not in dict(raw.headers)
            got, expected = (raw.status, json.loads(raw.body)), (200, {"status": "waiting"})
    except ValueError as error:
        pytest.fail(f"the caller gets a server error and the log a traceback: {error}")
    assert got == expected and files(app) == before


@pytest.mark.parametrize("signed_for,handed_in", [("entrance", "page"), ("page", "entrance")])
def test_a_collect_for_one_way_is_none_on_the_other(made, signed_for, handed_in):
    app, _, tab = made
    agent, invite = Signer(app), tab.prompt()
    tab.paste(agent.code(invite))
    tab.poll()
    for said in (signed_for, handed_in):
        body = agent.body(invite, way=said, signed_way=signed_for)
        before = files(app)
        if handed_in == "entrance":
            told = agent.ask("POST", wire.COLLECT_PATH, certified=False, json=body)
            assert told.get_json() == {"status": "waiting"}
        else:
            raw = agent.way.carry("POST", wire.COLLECT_PATH, [], json.dumps(body).encode())
            assert json.loads(raw.body) == {"status": "waiting"} and wire.SIGNATURE_HEADER not in dict(raw.headers)
        assert files(app) == before


def test_a_collect_sent_again_is_refused_and_a_new_one_answered(made):
    app, _, tab = made
    agent = joined(app, tab)
    (sent, _), = [pair for pair in agent.way.seen if pair[0][1] == wire.COLLECT_PATH]
    assert json.loads(agent.way.carry(*sent).body) == {"error": "nonce_refused"}
    assert agent.ask_to_collect("")["status"] == "allowed"


def test_on_the_pages_port_only_a_pasted_key_waits_and_within_the_room(made, monkeypatch):
    app, _, tab = made
    monkeypatch.setattr(collect, "HOLD_S", 0.4)
    monkeypatch.setattr(collect, "HOLD_POLL_S", 0.05)
    marks = []
    real = limits.begin_wait
    monkeypatch.setattr(limits, "begin_wait", lambda *args: marks.append(args[1:]) or real(*args))
    agent, stranger, invite = Signer(app), Signer(app, "Nobody"), tab.prompt()
    assert stranger.ask_to_collect(invite) == {"status": "waiting"} and marks == [], "an invitation alone holds nothing"
    tab.paste(agent.code(invite))
    began = time.monotonic()
    assert agent.ask_to_collect("") == {"status": "waiting"} and time.monotonic() - began >= 0.4 and len(marks) == 1
    monkeypatch.setattr(limits, "wait_room", lambda config: 0)
    monkeypatch.setattr(collect.time, "sleep", lambda s: pytest.fail("it waited without room"))
    assert agent.ask_to_collect("") == {"status": "waiting"}


# ---- what it does not depend on ----------------------------------------------------------------------------------------------------

def test_the_apps_token_is_not_asked_for_and_an_unknown_host_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_REQUIRE_TOKEN", "t" * 20)
    app, _ = world(tmp_path, monkeypatch)
    agent = Signer(app)
    assert agent.side.hello()["annzarro"] is True
    assert agent.way.carry("GET", "/", [], None).status == 403 and agent.way.carry("POST", "/mcp", [], b"{}").status == 403
    raw = agent.way.carry("GET", f"{wire.HELLO_PATH}?challenge={'0' * 32}", [("Host", "other.example")], None)
    assert (raw.status, json.loads(raw.body)) == (403, {"error": "unknown_host"})


def behind_a_proxy(tmp_path, monkeypatch, **config):
    """``(app, tab)`` of a server on a loopback address without sign-in and with one declared proxy."""
    app, _ = world(tmp_path, monkeypatch, proxy_count=1, **config)
    tab = Tab(app, "a")
    tab.headers = {**tab.headers, "X-Forwarded-Proto": "https", "X-Forwarded-For": ELSEWHERE}
    return app, tab


FORGED = (("Host", "evil.test"), ("X-Forwarded-Host", "localhost"))        # a page can set the second itself


@pytest.mark.parametrize("config,false_name", [({}, (("Host", "other.example:8000"),)), ({"proxy_count": 1}, FORGED)], ids=["no proxy", "a name said to be forwarded"])
@pytest.mark.parametrize("method,path", [*sorted(signed_way.ROUTES), ("POST", wire.COLLECT_PATH), ("GET", f"{wire.HELLO_PATH}?challenge={'0' * 32}")])
def test_a_host_this_server_does_not_know_is_refused_before_anything_else(tmp_path, monkeypatch, ran, method, path, config, false_name):
    """A page whose name was rebound to this computer has that name in ``Host``. The request is whole and signed: only the name is wrong."""
    app, tab = behind_a_proxy(tmp_path, monkeypatch) if config else (world(tmp_path, monkeypatch)[0], None)
    tab = tab or Tab(app, "a")
    agent = joined(app, tab)
    agent.side.hello()

    def ask(*more):
        agent.way.out = lambda method, path, headers, body: (method, path, [*headers, *more], body)
        if path == wire.COLLECT_PATH:
            agent.ask_to_collect("")
        elif "challenge" in path:
            agent.way(method, path, {}, None)
        else:
            agent.side.request(method, path, *([json.dumps(CALL).encode(), "application/json"] if method == "POST" else []))
    before = files(app)
    try:
        ask(*false_name)
    except signed.SignedWayError:
        pass                                  # what the library makes of it is the client's matter
    raw = agent.way.seen[-1][1]
    assert (raw.status, json.loads(raw.body)) == (403, {"error": "unknown_host"})
    assert wire.SIGNATURE_HEADER not in dict(raw.headers) and files(app) == before and ran == [], "nothing was signed, spent or done"
    ask()
    raw = agent.way.seen[-1][1]
    assert raw.status != 403 and wire.SIGNATURE_HEADER in dict(raw.headers), "the same question under a name it knows has a signed answer"


def test_a_shared_server_behind_a_proxy_judges_both_names_as_on_every_route(tmp_path, monkeypatch):
    app, _ = behind_a_proxy(tmp_path, monkeypatch, hosted=True)
    way = Signer(app).way
    for path, word in ((f"{wire.HELLO_PATH}?challenge={'0' * 32}", "error"), (wire.HELLO_PATH, "error"), ("/api/v1/config", "reason")):
        assert way.carry("GET", path, [("Host", "127.0.0.1:8000"), ("X-Forwarded-Host", "localhost")], None).status == 200, path
        for names in ([("Host", "localhost"), ("X-Forwarded-Host", "evil.test")], FORGED):
            raw = way.carry("GET", path, names, None)
            assert (raw.status, json.loads(raw.body)[word]) == (403, "unknown_host"), path


@pytest.mark.parametrize("config,arrived", [({}, "127.0.0.1:8000"), ({"hosted": True}, "127.0.0.1:8000"), ({"hosted": True}, "lab.example.org")])
def test_behind_a_proxy_with_a_name_in_public_url_an_agent_works(tmp_path, monkeypatch, config, arrived):
    app, tab = behind_a_proxy(tmp_path, monkeypatch, agent={"connections": True, "public_url": "https://lab.example.org"}, **config)
    agent, invite = Signer(app), tab.prompt()
    agent.way.out = lambda method, path, headers, body: (method, path, [
        *headers, ("Host", arrived), ("X-Forwarded-Host", "lab.example.org"), ("X-Forwarded-Proto", "https"), ("X-Forwarded-For", ELSEWHERE)], body)
    assert tab.paste(agent.code(invite)).status_code == 200
    assert agent.ask_to_collect(invite)["status"] == "allowed" and agent.call().status == 200


def test_in_the_desktop_app_a_signature_opens_the_signed_ways_own_routes_and_no_other(tmp_path, monkeypatch, ran):
    """Every route and method the app's server has, without the app's token: with a signature header of no meaning, and signed by an agent the
    user allowed. And nothing of what does answer may be read by a page of another origin."""
    first, _ = world(tmp_path, monkeypatch)
    agent = joined(first, Tab(first, "a"))
    monkeypatch.setenv("ANNZARRO_REQUIRE_TOKEN", "t" * 20)
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv("HOME", str(tmp_path))                  # the endpoint file is written under the home folder
    app = agent.way.app = make_agent_app(tmp_path)             # the same AnnZarro, started again by the desktop app
    assert app.extensions[request_token.EXTENSION]["desktop"]
    agent.side._nonces = []
    other = [("Origin", "https://other.example"), ("Sec-Fetch-Site", "cross-site")]
    tried, way = 0, agent.way
    assert agent.call().status == 200 and len(ran) == 1, "the agent itself works without the app's token"
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<[^>]*>", "1", rule.rule)
        for method in sorted(rule.methods | {"OPTIONS", "HEAD", "GET", "POST", "DELETE"}):
            own = (method, path) in signed_way.ROUTES
            if (method, path) == ("POST", wire.COLLECT_PATH):
                assert json.loads(way.carry(method, path, other, b"{}").body) == {"status": "waiting"}
                continue
            raw = way.carry(method, path, [("X-AnnZarro-Grant", agent.side.grant), (wire.SIGNATURE_HEADER, "AAAA"), *other], None)
            if own:
                assert (raw.status, json.loads(raw.body)) == (401, {"error": "unknown_agent"}), (method, path)
            else:
                assert raw.status == 403, (method, path)
                with pytest.raises(signed.SomethingAnswered) as raised:
                    agent.side.request(method, path)
                assert raised.value.status == 403, (method, path)
            tried += 1
    assert tried > 400 and len(ran) == 1
    hello = way.carry("GET", f"{wire.HELLO_PATH}?challenge={'0' * 32}", other, None)
    assert set(json.loads(hello.body)) == {"annzarro", "instance", "versions", "min_version", "hybrid", "sign_in", "next_key", "nonce", "agent", "public_key"}
    for _, raw in way.seen:
        assert not [name for name, _ in raw.headers if name.lower().startswith("access-control-")]
    assert not [name for name, _ in hello.headers if name.lower().startswith("access-control-")]


def test_without_a_key_nothing_is_signed_and_nothing_believed(made):
    app, _, _ = made
    agent = Signer(app)
    (identity.directory(app.config) / identity.RECORD_FILE).unlink()
    with pytest.raises(signed.WrongKey) as raised:
        agent.side.hello()
    assert raised.value.status == 503


def test_a_query_no_route_defines_and_a_body_too_long_are_refused(made, ran):
    app, _, tab = made
    agent = joined(app, tab)
    for path in ("/mcp?x=1", "/mcp?invite=A"):
        answer = agent.side.request("POST", path, json.dumps(CALL).encode(), "application/json")
        assert (answer.status, answer.json()) == (400, {"error": "bad_request"})
    with pytest.raises(signed.SomethingAnswered) as raised:
        agent.side.request("POST", "/mcp", b" " * (1 << 20) + b"{}", "application/json")
    assert raised.value.status == 413 and ran == []
    challenge = "0" * 32
    for query in (f"challenge={challenge}&challenge={challenge}", f"challenge={challenge}&x=1", "challenge=", f"challenge={challenge}0"):
        assert agent.way.carry("GET", f"{wire.HELLO_PATH}?{query}", [], None).status == 400


def test_no_header_makes_a_request_a_signed_one(made):
    app, _, _ = made
    reply = app.test_client().get(wire.GUIDE_PATH, headers={"annzarro.signed": "1", "annzarro-signed": "1"})
    assert reply.status_code in (401, 404)


def test_the_words_of_the_way_come_from_the_connection(made):
    app, _, _ = made
    for scheme, count, forwarded, word in (("http", 0, "https", key_check.HTTP), ("https", 0, None, key_check.SITE_HTTPS),
                                           ("https", 0, "https", key_check.HTTP), ("https", 1, "https", key_check.SITE_HTTPS)):
        environ = {"wsgi.url_scheme": scheme, **({"HTTP_X_FORWARDED_PROTO": forwarded} if forwarded else {})}
        assert guard.way_of(environ, {"proxy_count": count}) == word
        assert signed_way.off({"agent": {"plain_http": False}}, word) is (word == key_check.HTTP)
