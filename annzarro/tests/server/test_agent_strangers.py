"""A caller who holds nothing, at every port and address AnnZarro holds (contract 0.10.0: 4.3, 4.4, 4.6, and T3 where ``test_agent_entrance.py``
does not hold it): what it is told, that nothing is written for it, and that a question without a signature does not say whether a key is known.

The walks go over real sockets on loopback. The same from another account of the computer: ``test_agent_two_users.py``."""
import http.client
import io
import json
import os
import sys
import threading

import pytest
from waitress.server import create_server

import annzarro
from annzarro.agent import messages, wire
from annzarro.server import listeners, request_token, static_versions
from annzarro.server.agent import entrance, owner, store
from annzarro.server.agent_text import ON
from annzarro.server.agent_text import ROUTE as TEXT
from annzarro.tests.server.agent_helpers import BEARER, Page, make_agent_app, make_token, state_dir_of
from annzarro.tests.server.agent_keys import Agent, Tab, connected, world
from annzarro.tests.server.route_reach import agent_rules, concrete, guard_kind, rest_rules
from annzarro.tests.server.signed_helpers import ELSEWHERE, Way, foreign_signature
from annzarro.tests.server.test_agent_entrance import LISTED, LISTED_NO_SIGN_IN, certificate, free_port, issued, serve      # noqa: F401  (a fixture)
from annzarro.tests.server.test_listeners import _has_address, _has_v6_loopback

API = "/api/v1/agent/"
#: what a caller without any right may put into a request
CALLERS = {
    "nothing": {},
    "a token of nobody": {"Authorization": f"Bearer {BEARER}"},
    "a session of nobody": {"Mcp-Session-Id": "azmcp_" + "A" * 43},
    "a browser's page": {"Origin": "https://other.example", "Sec-Fetch-Site": "cross-site"},
    "a cookie": {"Cookie": "session=x"},
    "an owner's token of nobody": {owner.HEADER: "azown_" + "A" * 43},
    "a signature of nobody": {wire.SIGNATURE_HEADER: "AAAA", "X-AnnZarro-Grant": "0" * 16, "X-AnnZarro-Nonce": "0" * 64},
    "a signature of nobody under another name": {wire.SIGNATURE_HEADER: "AAAA", "X-AnnZarro-Grant": "0" * 16, "X-AnnZarro-Nonce": "0" * 64,
                                                 "Host": "other.example"},
    "another name": {"Host": "other.example"},
    "marks of the server's own": {"annzarro.entrance": "1", "annzarro.peer_cert": "x", "annzarro.signed": "1"},
}


def written(folder):
    """Every file of the state folder with its time and size; the log is not among them."""
    found = {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(folder.rglob("*")) if p.suffix != ".log"}
    assert len(found) > 3
    return found


def addresses():
    """The loopback addresses, and one more that stands for the machine's own."""
    return ["127.0.0.1", *(["::1"] if _has_v6_loopback() else []), *(["127.0.0.2"] if _has_address("127.0.0.2") else [])]


def held(port):
    """The settings of a server whose page's side holds :func:`addresses`; the entrance then holds them too."""
    return {"port": port, listeners.KEY: {"addresses": addresses(), "port": port, "taken": []}}


@pytest.fixture
def page_side(serve):      # noqa: F811
    """``start(auth)``: ``(served, port)`` with the page's side on every one of :func:`addresses`."""
    opened = []

    def start(auth):
        port = free_port()
        served = serve(auth=auth, **held(port))
        server = create_server(served.app, listen=" ".join(f"[{a}]:{port}" if ":" in a else f"{a}:{port}" for a in addresses()), threads=4)
        threading.Thread(target=server.run, daemon=True).start()
        opened.append(server)
        return served, port
    yield start
    for server in opened:
        server.close()


def ask(address, port, method, path, headers, body=b"{}"):
    connection = http.client.HTTPConnection(address, port, timeout=20)
    try:
        connection.request(method, path, None if method == "GET" else body, {**({} if method == "GET" else {"Content-Type": "application/json"}), **headers})
        reply = connection.getresponse()
        return reply.status, reply.read()
    finally:
        connection.close()


# ---- the page's port ---------------------------------------------------------------------------------------------------------------------

def beside(app):
    """What is about agents and is no agent route: the text for agents, and the administrator's routes."""
    return [r for r in rest_rules(app) if r.rule == TEXT or r.rule.startswith("/api/v1/admin/agents")]


def may_be_told(kind, path, caller, auth):
    """The answers AnnZarro has for a caller without a right, as ``(status, its word)``; None where the answer is no refusal (4.4).
    Under a name that is not this server's, without sign-in nothing is answered, and with it no agent route that a program calls."""
    judged = {wire.COLLECT_PATH} | ({wire.HELLO_PATH} if "signature" in caller else set())
    if "another name" in caller and (not auth or kind in ("agent", "proof") or path in judged):
        return {(403, "unknown_host")}
    if path == TEXT:
        return None
    if kind is None:                                 # the administrator's, who is somebody signed in
        return {(401, "login_required")} if auth else {(404, "admin_requires_login")}
    if path in (wire.LOCAL_HELLO_PATH, wire.LOCAL_UNLOCK_PATH, wire.LOCAL_CONNECT_PATH):
        return {(404, "not_found")}                  # they are the entrance's
    if caller == "a token of nobody" and path not in (wire.MCP_PATH, wire.COLLECT_PATH, wire.GUIDE_PATH, API + "pair"):
        return {(403, "bearer_not_accepted")}
    if kind == "page":
        return {(401, "login_required")} if auth else {(403, "locked")}
    if path == wire.HELLO_PATH and caller == "a signature of nobody":
        return {(401, "unknown_agent")}
    if path in (wire.HELLO_PATH, wire.COLLECT_PATH):
        return None                                  # they tell everybody the same; below
    if path == API + "owner" and caller != "a browser's page":
        return {(403, "invalid_key")}
    return {(400, "bad_request"), (400, "name_required"), (401, "no_certificate"), (401, "unauthorized"), (401, "unknown_agent"), (400, -32600),
            (403, "browser_request"), (403, "insecure_transport"), (403, "bad_proof"), (403, "bad_key"), (404, "not_found")}


@pytest.mark.parametrize("auth", [True, False])
def test_at_the_pages_port_a_stranger_is_refused_by_every_agent_route_and_nothing_is_written(page_side, auth, tmp_path):
    """Every agent route and method, at every address, for every kind of caller."""
    served, port = page_side(auth)
    folder = state_dir_of(tmp_path / "a")
    ask("127.0.0.1", port, "GET", wire.HELLO_PATH, {})
    before, asked, wrong = written(folder), 0, []
    for rule in agent_rules(served.app) + beside(served.app):
        kind, path = guard_kind(served.app, rule), concrete(rule)
        for method in sorted(rule.methods - {"OPTIONS"} - ({"HEAD"} if path != TEXT else set())):
            for address in addresses():
                for caller, headers in CALLERS.items():
                    status, text = ask(address, port, method, path, headers)
                    asked += 1
                    told = json.loads(text) if text[:1] == b"{" else {}
                    word = told.get("reason") or told.get("error")
                    word = word.get("code") if isinstance(word, dict) else word
                    allowed = may_be_told(kind, path, caller, auth)
                    if allowed is None:
                        good = status == 200 and (text.decode() == ("" if method == "HEAD" else ON) if path == TEXT else
                                                  told == {"status": "waiting"} if path == wire.COLLECT_PATH else told.get("annzarro") is True)
                    elif method == "HEAD":           # it has no body to say why
                        good = status in {code for code, _ in allowed} and text == b""
                    else:
                        good = (status, word) in allowed
                    if not good:
                        wrong.append((method, path, address, caller, status, text[:80]))
    assert not wrong, "\n".join(map(str, wrong[:20]))
    assert asked > 300 * len(addresses()) and written(folder) == before


def test_the_apps_own_server_tells_a_stranger_the_text_for_agents_and_nothing_else(tmp_path, monkeypatch):
    """Every route and method without the app's token: GET and HEAD of the text, and ``collect``, which tells everybody
    the same; for the rest one refusal. ``/desktop/enter`` asks for a ticket of its own, and the rest of the signed way for a signature."""
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv("HOME", str(tmp_path))                  # the endpoint file is written under the home folder
    monkeypatch.setenv(request_token.ENV, "t" * 43)
    app = make_agent_app(tmp_path / "app")
    client, base = app.test_client(), "http://127.0.0.1:39562"
    before, answered = written(state_dir_of(tmp_path / "app")), set()
    for path in sorted({concrete(rule) for rule in app.url_map.iter_rules()} - {request_token.ENTER_ROUTE}):
        for method in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            reply = client.open(path, method=method, base_url=base)
            if reply.status_code != 403:
                answered.add((method, path, reply.status_code))
    assert answered == {("GET", TEXT, 200), ("HEAD", TEXT, 200), ("POST", wire.COLLECT_PATH, 200)}
    assert client.post(wire.COLLECT_PATH, base_url=base).get_json() == {"status": "waiting"}
    assert client.get(TEXT, base_url=base).get_data(as_text=True) == ON
    assert client.get(TEXT, base_url="http://other.example:39562").status_code == 403
    assert written(state_dir_of(tmp_path / "app")) == before


# ---- the entrance ------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("auth", [True, False])
def test_at_every_address_of_the_entrance_a_stranger_gets_the_listed_answers_and_nothing_is_written(serve, auth, tmp_path):      # noqa: F811
    """The whole URL map at each address. The callers take turns over the routes that are not listed; each listed route meets them all."""
    served = serve(auth=auth, **held(free_port()))
    assert set(served.entrance.addresses) == set(addresses())
    known = issued(served, tmp_path, "nobody")                  # AnnZarro's own issue for a key no user allowed
    folder, listed = state_dir_of(tmp_path / "a"), LISTED | (set() if auth else LISTED_NO_SIGN_IN)
    callers, turn = list(CALLERS.values()), 0
    served.ask("GET", wire.HELLO_PATH)
    before = written(folder)
    for address in addresses():
        for path in sorted({concrete(rule) for rule in served.app.url_map.iter_rules()} - {p for _, p in listed}):
            for method in ("GET", "POST", "DELETE"):
                turn += 1
                headers = callers[turn % len(callers)]
                reply = served.ask(method, path, body=b"{}" if method == "POST" else None, headers=headers, address=address)
                status, word = (403, "browser_request") if "Origin" in headers else (404, "not_found")
                assert reply.status == status and reply.json == {"error": word}, (address, method, path, reply.status)
        for method, path in sorted(listed):
            for cert in (None, known):
                for caller, headers in CALLERS.items():
                    reply = served.ask(method, path, body=b"{}" if method == "POST" else None, headers=headers, cert=cert, address=address)
                    said = (reply.status, reply.json.get("error"))
                    if "Origin" in headers:
                        assert said == (403, "browser_request"), (address, method, path, caller)
                    elif path == wire.HELLO_PATH:
                        assert reply.status == 200 and reply.json["agent"] is None
                    elif path == wire.COLLECT_PATH:
                        assert (reply.status, reply.json) == (200, {"status": "waiting"})
                    elif path in (wire.MCP_PATH, wire.GUIDE_PATH):
                        assert said == (401, "unknown_agent" if cert else "no_certificate"), (address, method, path, caller)
                    else:
                        assert reply.status in (400, 403), (address, method, path, caller, reply.text)
    assert turn > 300 and written(folder) == before


def test_a_certificate_of_a_stranger_is_refused_at_every_address(serve, tmp_path):      # noqa: F811
    """Its own, and one another AnnZarro issued."""
    served, other = serve("one", **held(free_port())), serve("two")
    before = written(state_dir_of(tmp_path / "one"))
    for cert in (certificate(tmp_path, None, None, "self-made"), issued(other, tmp_path, "another")):
        for address in addresses():
            for method, path in (("GET", wire.HELLO_PATH), ("POST", wire.MCP_PATH), ("POST", wire.COLLECT_PATH)):
                with pytest.raises(OSError):
                    served.ask(method, path, body=b"{}" if method == "POST" else None, cert=cert, address=address)
    assert written(state_dir_of(tmp_path / "one")) == before


# ---- a collect without a signature -------------------------------------------------------------------------------------------------------

ROOT = os.path.dirname(annzarro.__file__)


def work_of(act):
    """``(what act returned, every call of a function of AnnZarro it made, in order)``."""
    calls = []

    def note(frame, event, _):
        if event == "call" and frame.f_code.co_filename.startswith(ROOT) and f"{os.sep}tests{os.sep}" not in frame.f_code.co_filename:
            calls.append((os.path.relpath(frame.f_code.co_filename, ROOT), frame.f_code.co_name))
    sys.setprofile(note)
    try:
        return act(), calls
    finally:
        sys.setprofile(None)


@pytest.mark.parametrize("way", [wire.WAY_ENTRANCE, wire.WAY_PAGE])
def test_without_a_signature_no_answer_and_no_work_says_whether_a_key_is_known(tmp_path, monkeypatch, way):
    """The same answer after the same work, for a key that is awaited, allowed, unknown or removed. What AnnZarro does is compared call by call
    and not by a clock: where nothing is looked up before the signature holds, the time has nothing to tell either."""
    monkeypatch.setattr(static_versions, "CHECKOUT_REUSE_S", 3600)       # a checkout looks at its static files each second, in whatever request comes then
    app, _ = world(tmp_path, monkeypatch)
    tab, invite = Tab(app, "a"), None
    allowed, _, _ = connected(app, tab, "Allowed")
    removed, gid, _ = connected(app, tab, "Removed")
    assert tab.post(f"grants/{gid}/revoke").status_code == 200
    awaited, unknown, invite = Agent(app, "Awaited"), Agent(app, "Unknown"), tab.prompt()
    assert tab.paste(awaited.code(invite)).status_code == 200
    tab.poll()
    page = Way(app)
    folder = owner.run_dir(app.config).parent

    def ask_with(agent, signature=foreign_signature(b"something else")):
        body = agent.body(invite, way=way, signed_way=way, nonce="0" * 64, signature=signature)
        body["name"] = "Agent"
        sent = json.dumps(body).encode()
        assert len(sent) < 4096
        if way == wire.WAY_ENTRANCE:
            def act():
                reply = agent.ask("POST", wire.COLLECT_PATH, certified=False, data=sent, content_type="application/json")
                return reply.status_code, reply.get_data(), sorted(reply.headers.items())
        else:
            def act():
                raw = page.carry("POST", wire.COLLECT_PATH, [], sent)
                return raw.status, raw.body, sorted(raw.headers)
        return work_of(act)
    agents = {"awaited": awaited, "allowed": allowed, "unknown": unknown, "removed": removed}
    ask_with(unknown)                               # what is read once and kept is read now
    monkeypatch.setattr(static_versions, "CHECKOUT_REUSE_S", 3600.0)       # a source checkout reads its files again each second: by the clock, not by the key
    before = written(folder)
    found = {what: ask_with(agent) for what, agent in agents.items()}
    expected = found["unknown"]
    assert expected[0][0] == 200 and json.loads(expected[0][1]) == {"status": "waiting"} and len(expected[1]) > 10
    for what, (answer, work) in found.items():
        assert answer == expected[0], what
        assert work == expected[1], (what, [pair for pair in zip(work, expected[1]) if pair[0] != pair[1]][:3])
    assert ("server/agent/store.py".replace("/", os.sep), "read") not in expected[1], "no agent was looked up"
    assert written(folder) == before
    # the control: the four are different keys to AnnZarro, once each signs
    assert [agent.collect(invite)["status"] for agent in agents.values()] == ["allowed", "allowed", "waiting", "ended"]


# ---- the run secret from elsewhere -------------------------------------------------------------------------------------------------------

def _at_the_filter(served, path, body, address):
    """The entrance's own filter and application, for a peer at ``address``: nothing has to listen beyond loopback."""
    data, answer = json.dumps(body).encode(), []
    environ = {"REQUEST_METHOD": "POST", "PATH_INFO": path, "SCRIPT_NAME": "", "QUERY_STRING": "", "SERVER_NAME": "x", "SERVER_PORT": "1",
               "SERVER_PROTOCOL": "HTTP/1.1", "HTTP_HOST": "x", "wsgi.url_scheme": "https", "wsgi.input": io.BytesIO(data), "CONTENT_LENGTH": str(len(data)),
               "CONTENT_TYPE": "application/json", "REMOTE_ADDR": address, listeners.ENTRANCE: True, listeners.PEER_CERT: None}
    text = b"".join(entrance._filter(served.app, False)(environ, lambda status, headers, error=None: answer.append(status)))
    return int(answer[0].split()[0]), json.loads(text)


@pytest.mark.parametrize("purpose,path", [(wire.PURPOSE_UNLOCK, wire.LOCAL_UNLOCK_PATH), (wire.PURPOSE_CONNECT, wire.LOCAL_CONNECT_PATH)])
def test_a_right_proof_of_the_run_secret_opens_nothing_for_a_peer_that_is_not_on_this_computer(serve, purpose, path):      # noqa: F811
    """A copied run file is of no use elsewhere: the proof is whole, the peer is not a program of this computer."""
    served = serve()
    agent = Agent(served.app)
    instance = served.app.extensions["annzarro_agent"].instance
    record = owner.read_run(served.app.config, instance)

    def proven():
        status, told = _at_the_filter(served, wire.LOCAL_HELLO_PATH, {"nonce": "0" * 32}, "127.0.0.1")
        assert status == 200
        more = {"name": "Agent A", "key": agent.body("", nonce="0" * 64)["key"]} if purpose == wire.PURPOSE_CONNECT else {}
        return {"nonce": told["nonce"], "proof": owner.mac(record, "client", instance, told["nonce"], purpose), **more}
    for address in ("192.0.2.7", "10.0.0.8", "2001:db8::1", "::ffff:192.0.2.7", "", "127.0.0.1.example"):
        body = proven()
        assert _at_the_filter(served, path, body, address) == (404, {"error": "not_found"}), address
        assert store.read(served.app.config).get("grants", {}) == {}, address
    status, told = _at_the_filter(served, path, body, "127.0.0.1")
    assert status == 200 and ("key" in told or told["status"] == "pending"), "the control: the same proof, unspent, from this computer"


# ---- plain http with sign-in -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("what", ["gives", "takes"])
def test_over_plain_http_with_sign_in_no_route_gives_or_takes_a_token(tmp_path, monkeypatch, what):
    app, _ = world(tmp_path, monkeypatch, auth=True)
    far = {"environ_overrides": {"REMOTE_ADDR": ELSEWHERE}}
    if what == "gives":
        made = Page(app, "alice").post("pairing")
        code = made.get_json()["code"] if made.status_code == 200 else "K7QF-2MXD-9HRT-W4PC"
        reply = app.test_client().post(API + "pair", json={"code": code, "name": "Agent A"}, **far)
        assert "azagt_" not in reply.get_data(as_text=True), "a token passed over plain http"
    else:
        token, _ = make_token(app, "alice")
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        reply = app.test_client().post(wire.MCP_PATH, json=ping, headers={"Authorization": f"Bearer {token}"}, **far)
        assert reply.status_code in (401, 403), "a token was taken over plain http"


def test_a_message_signed_for_nobody_is_what_the_walks_send():
    """The control of ``CALLERS``: its headers are the ones the signed way reads."""
    assert set(CALLERS["a signature of nobody"]) <= {wire.SIGNATURE_HEADER, *messages.HEADERS[messages.REQUEST].values()}
