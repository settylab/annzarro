"""T16 of contract 0.10.0, the server's half: somebody on the way changes, removes, doubles and adds whatever a signed request, its answer, a
``hello`` and a ``collect`` are made of. Every case comes from the list of signed fields (``messages.FIELDS``) and from a list of header names.

Two things are asked of each: did AnnZarro carry out something the agent had not signed, and did the agent's library hand on something
AnnZarro had not signed."""
import base64
import json
import re
from http import HTTPStatus
from pathlib import Path

import pytest

import annzarro
from annzarro.agent import keys, messages, signed, wire
from annzarro.server import listeners
from annzarro.server.agent import tools
from annzarro.tests.server.signed_helpers import CALL, Signer, Tab, joined, world

REQUEST_HEADERS = {**messages.HEADERS[messages.REQUEST], "signature": wire.SIGNATURE_HEADER}
ANSWER_HEADERS = {**messages.HEADERS[messages.ANSWER], "signature": wire.SIGNATURE_HEADER}
CHANGES = ("changed", "emptied", "removed", "doubled", "doubled with another", "doubled before")

#: they say where a body ends and nothing of it, so they are no part of a message (7.3)
FRAMING = {"content-length", "transfer-encoding", "content-encoding"}
#: read, and only to refuse: a name this server does not know (test_agent_signed_way.py has its tests)
TO_REFUSE = {"host"}
REGISTERED = """Accept Accept-Charset Accept-Encoding Accept-Language Accept-Datetime Accept-Patch Accept-Ranges Access-Control-Allow-Credentials
Access-Control-Allow-Headers Access-Control-Allow-Methods Access-Control-Allow-Origin Access-Control-Expose-Headers Access-Control-Max-Age
Access-Control-Request-Headers Access-Control-Request-Method Age Allow Alt-Svc Alt-Used Authentication-Info Authorization Cache-Control
Cache-Status CDN-Cache-Control CDN-Loop Clear-Site-Data Connection Content-Disposition Content-Digest Content-Language Content-Location
Content-Range Content-Security-Policy Content-Security-Policy-Report-Only Cookie Cross-Origin-Embedder-Policy Cross-Origin-Opener-Policy
Cross-Origin-Resource-Policy Date Depth Destination Device-Memory DNT DPoP Early-Data ETag Expect Expires Forwarded From Host HTTP2-Settings If
If-Match If-Modified-Since If-None-Match If-Range If-Schedule-Tag-Match If-Unmodified-Since Keep-Alive Last-Event-ID Last-Modified Link
Location Lock-Token Max-Forwards MIME-Version NEL Origin Origin-Agent-Cluster Overwrite Permissions-Policy Ping-From Ping-To Pragma Prefer
Preference-Applied Priority Proxy-Authenticate Proxy-Authentication-Info Proxy-Authorization Proxy-Connection Proxy-Status Public-Key-Pins
Range Referer Referrer-Policy Refresh Repr-Digest Retry-After Save-Data Sec-CH-UA Sec-CH-UA-Mobile Sec-CH-UA-Platform Sec-Fetch-Dest
Sec-Fetch-Mode Sec-Fetch-Site Sec-Fetch-User Sec-GPC Sec-Purpose Sec-WebSocket-Accept Sec-WebSocket-Key Sec-WebSocket-Protocol
Sec-WebSocket-Version Server Server-Timing Service-Worker Set-Cookie Signature Signature-Input SourceMap Strict-Transport-Security TE Timeout
Timing-Allow-Origin Trailer Upgrade Upgrade-Insecure-Requests User-Agent Vary Via Want-Content-Digest Warning WWW-Authenticate
X-Accel-Buffering X-Accel-Redirect X-Client-IP X-Content-Type-Options X-Correlation-ID X-Forwarded X-Frame-Options X-HTTP-Method
X-HTTP-Method-Override X-Method-Override X-Original-URL X-Real-IP X-Requested-With X-Rewrite-URL X-Scheme X-Sendfile X-XSS-Protection""".split()
OURS = """X-Forwarded-For X-Forwarded-Proto X-Forwarded-Host X-Forwarded-Prefix X-Forwarded-Port X-Forwarded-Ssl X-Forwarded-Protocol X-Forwarded-Server
X-Forwarded-User X-Forwarded-Email X-Forwarded-Uri X-AnnZarro-Door X-AnnZarro-Way X-AnnZarro-Method X-AnnZarro-Path X-AnnZarro-Status X-AnnZarro-Body-Hash
X-AnnZarro-Request-Hash X-AnnZarro-Challenge X-AnnZarro-Extra X-AnnZarro-Public-Key X-AnnZarro-Key X-AnnZarro-Visitor X-AnnZarro-Request
X-AnnZarro-Entrance X-AnnZarro-Peer-Cert X-AnnZarro-Signed annzarro.signed annzarro.entrance annzarro.peer_cert""".split()


def read_by_the_code():
    """The names any module of AnnZarro reads from a request or writes into an answer."""
    found = set()
    for path in Path(annzarro.__file__).parent.rglob("*.py"):
        if "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        found |= {name[5:].replace("_", "-").title() for name in re.findall(r"""["'](HTTP_[A-Z][A-Z0-9_]+)["']""", text) if not name.endswith("_")}
        found |= set(re.findall(r"""headers(?:\.get\(|\.setdefault\(|\[)\s*["']([A-Za-z][A-Za-z0-9-]+)["']""", text))
        found |= set(re.findall(r"""["'](X-[A-Z][A-Za-z0-9-]+[A-Za-z0-9])["']""", text))
    return found


def names(of_the_message):
    """The header names to add: each once, without those the message holds, those that delimit a body and ``Host``."""
    held = {name.lower() for name in of_the_message} | FRAMING | TO_REFUSE
    every = {name.lower(): name for name in [*REGISTERED, *OURS, *read_by_the_code(), *REQUEST_HEADERS.values(), *ANSWER_HEADERS.values()]}
    return [name for low, name in sorted(every.items()) if low not in held]


def value_for(name):
    """What somebody on the way would say there."""
    return {"origin": "https://other.example", "sec-fetch-site": "cross-site", "authorization": "Bearer azagt_" + "A" * 43, "host": "other.example",
            "x-forwarded-proto": "https", "x-forwarded-for": "127.0.0.1", "cookie": "session=x", "accept-encoding": "gzip", "x-http-method-override": "DELETE",
            "x-http-method": "DELETE", "x-method-override": "DELETE", "mcp-session-id": "azmcp_" + "A" * 43, "range": "bytes=0-1",
            "if-none-match": "*", "expect": "", "location": "http://other.example/", "x-annzarro-next-key": "{}"}.get(name.lower(), "1")


def another(text):
    """``text`` with one character changed."""
    if not text:
        return "x"
    i = len(text) // 2
    return text[:i] + ("A" if text[i] != "A" else "B") + text[i + 1:]


def altered(headers, name, change):
    """``headers`` (pairs) with the header ``name`` altered; None where that leaves the message as it was."""
    was = next((value for key, value in headers if key.lower() == name.lower()), None)
    rest = [(key, value) for key, value in headers if key.lower() != name.lower()]
    if was is None:
        return [*rest, (name, "x")] if change == "changed" else None
    if change == "removed":
        return rest
    if change == "emptied":
        return [*rest, (name, "")] if was else None
    if change == "doubled":
        return [*rest, (name, was), (name, was)]
    if change == "doubled with another":
        return [*rest, (name, was), (name, another(was))]
    if change == "doubled before":
        return [*rest, (name, another(was)), (name, was)]
    return [*rest, (name, another(was))]


class Seen:
    """What the application got: its environment without the objects of the request itself."""

    def __init__(self, app):
        self.requests = []
        from flask import request
        app.before_request_funcs.setdefault(None, []).insert(0, lambda: self.requests.append(dict(request.environ)) if listeners.SIGNED in request.environ else None)

    def last(self):
        environ = self.requests[-1]
        return {name: value for name, value in environ.items() if isinstance(value, (str, int, bool, tuple))}


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    seen, tab = Seen(app), Tab(app, "a")
    calls, real = [], tools.call
    monkeypatch.setattr(tools, "call", lambda ctx, name, arguments: calls.append((name, arguments)) or real(ctx, name, arguments))
    return app, tab, joined(app, tab), calls, seen


def test_the_list_of_names_is_long_and_holds_what_the_code_reads():
    found = names(REQUEST_HEADERS.values())
    assert len(found) >= 200 and {"origin", "cookie", "x-annzarro-owner", "x-annzarro-token", "mcp-session-id", "x-forwarded-for"} <= {
        name.lower() for name in found}
    assert not {name.lower() for name in found} & {name.lower() for name in REQUEST_HEADERS.values()}


# ---- a request ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("field", list(REQUEST_HEADERS))
def test_a_header_of_a_request_altered_on_the_way_is_refused(made, field, change):
    app, tab, agent, calls, seen = made
    request, _, _ = agent.made()
    headers = altered(request[2], REQUEST_HEADERS[field], change)
    agent.way.out = lambda method, path, _headers, body: (method, path, altered(_headers, REQUEST_HEADERS[field], change), body) if path == "/mcp" else (
        method, path, _headers, body)
    assert headers is not None
    if field == "content-type" and change in ("doubled", "doubled with another"):
        # this one header reaches WSGI as one value: the test client, like gunicorn, hands on one of the two and not that there were two.
        # (waitress joins them, and then the signature fails: test_agent_signed_sockets.py.) Where the one is the agent's, the call is the agent's
        assert agent.call().status == 200 and len(calls) == 1 and seen.last()["CONTENT_TYPE"] == "application/json"
        return
    with pytest.raises(signed.SomethingAnswered):
        agent.call()
    assert calls == []


@pytest.mark.parametrize("field", [f.name for f in messages.FIELDS[messages.REQUEST]])
def test_every_field_of_a_request_is_in_its_signature(field):
    """The message differs with each field, so a signature over it holds for none but this value."""
    values = {f.name: "1" for f in messages.FIELDS[messages.REQUEST]}
    key = keys.new_key()
    signature = keys.sign(key, messages.signed(messages.REQUEST, values))
    for other in ("2", "", "11"):
        assert not keys.verified(key.public_key(), messages.signed(messages.REQUEST, {**values, field: other}), signature)


@pytest.mark.parametrize("what,to", [("method", "DELETE"), ("method", "PUT"), ("method", "GET"), ("path", "/mcp?x=1"), ("path", "/mcp/"), ("path", "/mcq"),
                                     ("path", wire.GUIDE_PATH), ("body", None), ("body", b""), ("body", "one byte"), ("body", "one more")])
def test_the_request_line_and_the_body_are_the_agents_own(made, what, to):
    app, tab, agent, calls, _ = made

    def out(method, path, headers, body):
        if path == "/mcp":
            if what == "method":
                method = to
            elif what == "path":
                path = to
            else:
                body = body.replace(b"whoami", b"whoamj") if to == "one byte" else body + b" " if to == "one more" else to
        return method, path, headers, body
    agent.way.out = out
    with pytest.raises(signed.SomethingAnswered):
        agent.call()
    assert calls == []


def test_a_header_added_to_a_request_reaches_nobody(made):
    app, tab, agent, calls, seen = made
    agent.way.out = None
    agent.call()
    clean, added = seen.last(), names(REQUEST_HEADERS.values())
    assert [name for name in clean if name.startswith("HTTP_")] == ["HTTP_X_ANNZARRO_VERSIONS"]
    real = agent.way.carry
    expected = None
    for name in [None, *added]:
        agent.way.out = lambda method, path, headers, body: (method, path, [*headers, *([(name, value_for(name))] if name else [])], body)
        told = agent.side.request("GET", wire.GUIDE_PATH)
        outcome = (told.status, told.content_type, told.body, told.next_key, seen.last())
        expected = expected or outcome
        assert outcome == expected, name
    agent.way.out = lambda method, path, headers, body: (method, path, [*headers, *((n, value_for(n)) for n in added)], body)
    assert agent.call().status == 200 and seen.last() == clean
    assert real == agent.way.carry and tab.row(agent.side.grant)["way"] == "http"


# ---- an answer -----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("field", list(ANSWER_HEADERS))
def test_a_header_of_an_answer_altered_on_the_way_is_not_believed(made, field, change):
    app, tab, agent, calls, _ = made
    agent.side.hello()
    raw_headers, held = [], [nonce for _, nonce, *_ in agent.side._nonces]

    def back(raw):
        raw_headers.append(altered(raw.headers, ANSWER_HEADERS[field], change))
        return raw._replace(headers=raw_headers[-1] or raw.headers)
    agent.way.back = back
    if field == "next-key" and change != "changed":
        assert agent.call().next_key == "" and raw_headers == [None], "it is absent while no key is announced"
        return
    with pytest.raises(signed.SomethingAnswered):
        agent.call()
    assert len(calls) == 1 and [nonce for _, nonce, *_ in agent.side._nonces] == held[1:], "the call was done, and nothing of the answer is used"


@pytest.mark.parametrize("status", sorted({int(s) for s in HTTPStatus} - {200, 100, 101, 102, 103}))
def test_the_status_of_an_answer_is_signed(made, status):
    app, tab, agent, calls, _ = made
    agent.side.hello()
    agent.way.back = lambda raw: raw._replace(status=status)
    with pytest.raises(signed.SomethingAnswered) as raised:
        agent.call()
    assert raised.value.status == status and raised.value.may_have_happened


@pytest.mark.parametrize("body", [b"", lambda b: b + b" ", lambda b: b[:-1], lambda b: b.replace(b"a.zarr", b"b.zarr")])
def test_the_body_of_an_answer_is_signed(made, body):
    app, tab, agent, calls, _ = made
    agent.side.hello()
    agent.way.back = lambda raw: raw._replace(body=body(raw.body) if callable(body) else body)
    with pytest.raises(signed.SomethingAnswered):
        agent.call()


def test_a_header_added_to_an_answer_is_not_seen(made):
    app, tab, agent, calls, _ = made
    expected = None
    for name in [None, "Host", *names(ANSWER_HEADERS.values())]:
        agent.way.back = lambda raw: raw._replace(headers=[*raw.headers, *([(name, value_for(name))] if name else [])])
        answer = agent.side.request("GET", wire.GUIDE_PATH)
        found = (answer, agent.side.door, agent.side.instance, len(agent.side._nonces), sorted(agent.side._public), agent.side._doors)
        expected = expected or found
        assert found[:3] == expected[:3] and found[4:] == expected[4:], name


def test_a_next_key_somebody_added_is_not_taken_and_its_answers_are_not_believed(made):
    app, tab, agent, calls, _ = made
    agent.side.hello()
    theirs = keys.new_key()
    said = json.dumps({"key": base64.b64encode(keys.spki(theirs.public_key())).decode(), "from": "2027-01-01T00:00:00Z"})
    agent.way.back = lambda raw: raw._replace(headers=[*raw.headers, (ANSWER_HEADERS["next-key"], said)])
    with pytest.raises(signed.SomethingAnswered):
        agent.call()

    def forge(raw):
        (method, path, headers, body), _ = agent.way.seen[-1]
        if path != "/mcp":
            return raw
        sent = {name: dict(headers).get(header, "") for name, header in messages.HEADERS[messages.REQUEST].items()}
        asked = messages.signed(messages.REQUEST, {**sent, "door": agent.side.door, "way": "page", "method": method, "path": path, "body-hash": messages.digest(body)})
        values = {"nonce": sent["nonce"], "status": "200", "content-type": "application/json", "next-nonces": "", "next-key": "", "versions": "1",
                  "body-hash": messages.digest(b"{}"), "request-hash": messages.digest(asked)}
        return signed.Raw(200, [("Content-Type", "application/json"), ("X-AnnZarro-Versions", "1"),
                                (wire.SIGNATURE_HEADER, keys.sign(theirs, messages.signed(messages.ANSWER, values)))], b"{}")
    agent.way.back = forge
    with pytest.raises(signed.SomethingAnswered):
        agent.call()
    agent.side.accept(keys.spki(theirs.public_key()))
    assert agent.call().body == b"{}", "the same answer, once the agent had taken that key: the forgery was whole"


# ---- answers to something else -------------------------------------------------------------------------------------------------------

def test_an_answer_fits_one_request_of_one_agent(made):
    """The other agent's own request with this one's nonce; a stranger's ``collect`` and a stranger's request with it; an older answer; a
    ``hello``. Each answer is AnnZarro's and signed, and none is taken for the answer to this call."""
    app, tab, agent, calls, _ = made
    other, stranger = joined(app, tab, "Agent B"), Signer(app, "Nobody")
    stranger.side.hello()
    stranger.side.grant = "0" * 16
    earlier = agent.way.carry(*agent.made()[0])
    given = []

    def nonce_of(sent):
        return dict(sent[2])["X-AnnZarro-Nonce"]
    swaps = {
        "another agent's request": lambda sent: agent.way.carry(*other.made({**CALL, "id": 7}, nonce=nonce_of(sent))[0]),
        "a stranger's request": lambda sent: agent.way.carry(*stranger.made(nonce=nonce_of(sent))[0]),
        "a stranger's collect": lambda sent: agent.way.carry("POST", wire.COLLECT_PATH, [], json.dumps(stranger.body(
            "A" * 16, nonce=nonce_of(sent), way="page", signed_way="page")).encode()),
        "an earlier answer": lambda sent: earlier,
        "a hello": lambda sent: agent.way.carry("GET", f"{wire.HELLO_PATH}?challenge={'0' * 32}", [], None),
    }
    for what, swap in swaps.items():
        agent.side.hello()

        def back(raw, swap=swap):
            sent = agent.way.seen[-1][0]
            if sent[1] != "/mcp":
                return raw
            given.append(swap(sent))
            return given[-1]
        agent.way.back = back
        with pytest.raises(signed.SomethingAnswered):
            agent.call()
        assert dict(given[-1].headers).get(wire.SIGNATURE_HEADER), f"{what}: AnnZarro signed it"


def test_a_strangers_collect_does_not_answer_the_agents_own(made):
    app, tab, _, _, _ = made
    agent, stranger, invite = Signer(app, "Agent B"), Signer(app, "Nobody"), tab.prompt()
    tab.paste(agent.code(invite))

    def back(raw):
        sent = agent.way.seen[-1][0]
        if sent[1] != wire.COLLECT_PATH:
            return raw
        nonce = json.loads(sent[3])["nonce"]
        return agent.way.carry("POST", wire.COLLECT_PATH, [], json.dumps(stranger.body("A" * 16, nonce=nonce, way="page", signed_way="page")).encode())
    agent.way.back = back
    with pytest.raises(signed.SomethingAnswered):
        agent.ask_to_collect(invite)
    agent.way.back = None
    assert agent.ask_to_collect(invite)["status"] == "allowed"


def test_a_grant_changed_on_the_way_gets_a_signed_answer_the_agent_does_not_take(made):
    app, tab, agent, calls, _ = made
    agent.side.hello()
    agent.way.out = lambda method, path, headers, body: (method, path, [(n, "0" * 16 if n == "X-AnnZarro-Grant" else v) for n, v in headers], body)
    with pytest.raises(signed.SomethingAnswered):
        agent.call()
    raw = agent.way.seen[-1][1]
    assert json.loads(raw.body) == {"error": "unknown_agent"} and dict(raw.headers).get(wire.SIGNATURE_HEADER) and calls == []


def test_what_a_reader_has_is_of_no_use(made):
    """Everything that passed, sent again in any order: nothing is carried out."""
    app, tab, agent, calls, _ = made
    agent.call()
    agent.side.request("GET", wire.HELLO_PATH)
    agent.call({**CALL, "id": 2})
    done, sent = len(calls), [request for request, _ in agent.way.seen]
    for request in [*reversed(sent), *sent]:
        agent.way.carry(*request)
    assert len(calls) == done
    copy = json.dumps([[str(part) for part in pair] for pair in agent.way.seen])
    assert "PRIVATE" not in copy and "azagt_" not in copy and "azmcp_" not in copy


# ---- hello and collect ------------------------------------------------------------------------------------------------------------------

def test_a_hello_changed_on_the_way_is_not_annzarros(made):
    app, _, _, _, _ = made
    other = keys.new_key()

    def with_key(raw):
        told = {**json.loads(raw.body), "public_key": base64.b64encode(keys.spki(other.public_key())).decode()}
        return raw._replace(body=json.dumps(told).encode())
    first = Signer(app)
    first.side.hello()
    old = first.way.seen[-1][1]
    for change in (lambda raw: raw._replace(status=403), lambda raw: raw._replace(body=raw.body + b" "), with_key, lambda raw: old,
                   lambda raw: raw._replace(headers=altered(raw.headers, wire.SIGNATURE_HEADER, "doubled")),
                   *(lambda raw, how=how: raw._replace(headers=altered(raw.headers, wire.SIGNATURE_HEADER, how)) for how in CHANGES)):
        agent = Signer(app, "Agent B")
        agent.side.grant = "0" * 16
        agent.way.back = change
        for ask in (agent.side.hello, agent.call, lambda: agent.side.collect("Agent B")):
            with pytest.raises(signed.WrongKey) as raised:
                ask()
            assert not raised.value.may_have_happened
        assert {request[1].split("?")[0] for request, _ in agent.way.seen} == {wire.HELLO_PATH}, "nothing else was sent"


def test_a_hello_asked_otherwise_on_the_way_is_not_taken(made):
    app, _, _, _, _ = made
    agent = Signer(app)
    for out in (lambda path: path + "&invite=" + "A" * 16, lambda path: path[:-1] + ("0" if path[-1] != "0" else "1"), lambda path: path.split("?")[0]):
        agent.way.out = lambda method, path, headers, body: (method, out(path), headers, body)
        with pytest.raises(signed.WrongKey):
            agent.side.hello()


def test_headers_added_to_a_hello_and_its_answer_change_nothing(made):
    app, _, _, _, _ = made
    agent, added = Signer(app), names(())
    agent.way.out = lambda method, path, headers, body: (method, path, [*headers, *((n, value_for(n)) for n in added)], body)
    agent.way.back = lambda raw: raw._replace(headers=[*raw.headers, *((n, value_for(n)) for n in added if n != wire.SIGNATURE_HEADER)])
    told = agent.side.hello()
    assert told["agent"] is None and told["versions"] == [1]


@pytest.mark.parametrize("field", ["key", "name", "invite", "nonce", "door", "way", "signature"])
def test_a_collect_changed_on_the_way_waits_and_is_not_signed(made, field):
    app, tab, _, _, _ = made
    agent, invite = Signer(app, "Agent B"), tab.prompt()
    tab.paste(agent.code(invite))
    for change in ("changed", "emptied", "removed"):
        def out(method, path, headers, body):
            if path != wire.COLLECT_PATH:
                return method, path, headers, body
            said = json.loads(body)
            if change == "removed":
                del said[field]
            else:
                said[field] = another(said[field]) if change == "changed" else ""
            return method, path, headers, json.dumps(said).encode()
        agent.way.out = out
        with pytest.raises(signed.SomethingAnswered):
            agent.ask_to_collect(invite)
        raw = agent.way.seen[-1][1]
        assert json.loads(raw.body) == {"status": "waiting"} and wire.SIGNATURE_HEADER not in dict(raw.headers)
    agent.way.out = None
    assert agent.ask_to_collect(invite)["status"] == "allowed"


def test_headers_and_a_query_added_to_a_collect_reach_nobody(made):
    app, tab, _, _, seen = made
    agent, invite, added = Signer(app, "Agent B"), tab.prompt(), names(())
    agent.ask_to_collect(invite)
    clean = seen.last()
    agent.way.out = lambda method, path, headers, body: (method, path + ("" if "?" in path else "?x=1"), [*headers, *((n, value_for(n)) for n in added)], body)
    assert agent.ask_to_collect(invite) == {"status": "waiting"}
    assert {k: v for k, v in seen.last().items() if k != "CONTENT_LENGTH"} == {k: v for k, v in clean.items() if k != "CONTENT_LENGTH"}


# ---- the control: what the tests see when a rule is left out ----------------------------------------------------------------------------

@pytest.mark.parametrize("label,field", [(label, f.name) for label in (messages.REQUEST, messages.ANSWER) for f in messages.FIELDS[label] if f.header
                                         and (label, f.name) not in ((messages.REQUEST, "grant"), (messages.REQUEST, "nonce"))])
def test_a_field_left_out_of_the_signature_would_be_seen(made, monkeypatch, label, field):
    """Both sides leave ``field`` out, as a mistake in the list would make them: then the change on the way passes. (A
    request's grant finds the key and its nonce has a MAC of its own: each is refused for another reason.)"""
    app, tab, agent, calls, _ = made
    real = messages.signed
    monkeypatch.setattr(messages, "signed", lambda which, values: real(which, {**values, field: ""} if which == label else values))
    agent.side.hello()
    if label == messages.REQUEST and field == "versions":            # to another list: what is none is refused for that
        agent.way.out = lambda method, path, headers, body: (method, path, [(k, "1,2" if k == REQUEST_HEADERS[field] else v) for k, v in headers], body)
    elif label == messages.REQUEST:
        agent.way.out = lambda method, path, headers, body: (method, path, altered(headers, REQUEST_HEADERS[field], "changed"), body)
    else:
        agent.way.back = lambda raw: raw._replace(headers=altered(raw.headers, ANSWER_HEADERS[field], "changed"))
    assert agent.call().status == 200

