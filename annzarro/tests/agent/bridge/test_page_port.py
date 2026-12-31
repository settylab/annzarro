"""The client's half of the signed way: what it sends on a real connection, what it makes of one that breaks, and how it keeps its nonces.
The far end is a small program that signs with a key of its own; AnnZarro itself is in ``tests/server/test_agent_signed_sockets.py``."""
import base64
import gzip
import json
import threading
import time
import typing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from annzarro.agent import fingerprint, keys, messages, signed, wire
from annzarro.agent.bridge import page_port, transport

NONCE = "{:064x}".format


class Far:
    """A far end that holds AnnZarro's key. ``turn(handler, whole)`` may send something else than ``whole`` (status, headers, body)."""

    def __init__(self):
        self.key, self.asked, self.turn, self.given, self.many = keys.new_key(), [], None, 0, 2
        self.spki = keys.spki(self.key.public_key())
        self.door = fingerprint.of(self.spki, wire.SERVER_KEY_PREFIX)
        far = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                far.asked.append((self.command, self.path, self.headers.items(), body))
                whole = far.hello(self.path) if "challenge=" in self.path else far.reply(self.command, self.path, self.headers, body)
                if far.turn and far.turn(self, whole):
                    return
                self.say(*whole)

            def say(self, status, headers, body):
                self.send_response_only(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            do_GET = do_POST = do_DELETE = answer

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/below"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def nonce(self):
        self.given += 1
        return NONCE(self.given)

    def hello(self, path):
        path = path.removeprefix("/below")
        body = json.dumps({"annzarro": True, "instance": "0" * 32, "versions": [1], "nonce": self.nonce(), "agent": None,
                           "public_key": base64.b64encode(self.spki).decode()}).encode()
        message = messages.signed(messages.HELLO, {"challenge": path.split("challenge=")[1][:32], "path": path, "status": "200", "body-hash": messages.digest(body)})
        return 200, [("Content-Type", "application/json"), (wire.SIGNATURE_HEADER, keys.sign(self.key, message))], body

    def reply(self, method, path, headers, body, said=b'{"done": true}', status=200, next_key="", by=None):
        sent = {name: headers.get(header, "") for name, header in messages.HEADERS[messages.REQUEST].items()}
        asked = messages.signed(messages.REQUEST, {**sent, "door": self.door, "way": "page", "method": method, "path": path.removeprefix("/below"),
                                                   "body-hash": messages.digest(body)})
        values = {"nonce": sent["nonce"], "status": str(status), "content-type": "application/json", "next-nonces": ",".join(self.nonce() for _ in range(self.many)),
                  "next-key": next_key, "versions": "1", "body-hash": messages.digest(said), "request-hash": messages.digest(asked)}
        shown = [(header, values[name]) for name, header in messages.HEADERS[messages.ANSWER].items() if values[name]]
        return status, [*shown, (wire.SIGNATURE_HEADER, keys.sign(by or self.key, messages.signed(messages.ANSWER, values)))], said


@pytest.fixture
def far():
    far = Far()
    yield far
    far.server.shutdown()
    far.server.server_close()


def agent(far, **kw):
    return signed.SignedWay(page_port.sender(far.url, env={}), far.door, key=keys.new_key(), grant="a" * 16, **kw)


def test_what_it_sends_is_the_listed_headers_and_no_other(far):
    side = agent(far)
    answer = side.request("POST", "/mcp", b"{}", "application/json")
    assert answer == (200, "application/json", b'{"done": true}', "1", "") and answer.json() == {"done": True}
    hello, request = far.asked
    framing = {"Host", "Accept-Encoding", "Content-Length"}
    assert {name for name, _ in hello[2]} == {"Host", "Accept-Encoding"}
    assert {name for name, _ in request[2]} == {*messages.HEADERS[messages.REQUEST].values(), wire.SIGNATURE_HEADER, *framing}
    assert dict(request[2])["Accept-Encoding"] == "identity" and request[1] == "/below/mcp"
    side.request("GET", wire.GUIDE_PATH)
    assert "Content-Type" not in dict(far.asked[-1][2]) and "Content-Length" not in dict(far.asked[-1][2])


def test_every_call_follows_a_hello_of_its_own(far):
    side = agent(far)
    for _ in range(12):
        side.request("GET", wire.GUIDE_PATH)
    assert ["challenge=" in path for _, path, _, _ in far.asked] == [True, False] * 12
    used = [dict(headers)["X-AnnZarro-Nonce"] for _, path, headers, _ in far.asked if "challenge=" not in path]
    assert len(used) == len(set(used)) == 12 and side._nonces == []


def test_a_hello_without_a_nonce_ends_the_call_after_one_question(far):
    """What AnnZarro says while its secret for nonces cannot be read."""
    side, far.nonce = agent(far), lambda: None
    with pytest.raises(signed.NoAnswer) as raised:
        side.request("GET", wire.GUIDE_PATH)
    assert not raised.value.may_have_happened and len(far.asked) == 1


@pytest.mark.parametrize("ask", ["request", "collect"])
@pytest.mark.parametrize("waited,hellos", [(signed.PROVED_S - 0.1, 1), (signed.PROVED_S, 2)])
def test_a_hello_counts_for_one_call_and_five_seconds_from_its_arrival(far, ask, waited, hellos):
    now = [0.0]
    side = agent(far, clock=lambda: now[0])
    far.turn = lambda handler, whole: now.__setitem__(0, now[0] + 30)        # the answer is long on its way
    side.hello()
    far.turn = None
    now[0] += waited
    try:
        side.request("GET", wire.GUIDE_PATH) if ask == "request" else side.collect("Agent")
    except signed.SomethingAnswered:
        assert ask == "collect", "this far end signs no answer to it"
    assert ["challenge=" in path for _, path, _, _ in far.asked] == [True] * hellos + [False]


def test_when_the_address_leads_elsewhere_the_next_call_is_not_sent_there(far):
    side, stranger = agent(far), Far()
    try:
        assert side.request("POST", "/mcp", b"MARKER").status == 200
        side._send = page_port.sender(stranger.url, env={})
        with pytest.raises(signed.WrongKey):
            side.request("POST", "/mcp", b"MARKER")
        (method, path, headers, body), = stranger.asked
        assert method == "GET" and "challenge=" in path and body == b"" and {name for name, _ in headers} == {"Host", "Accept-Encoding"}
    finally:
        stranger.server.shutdown()
        stranger.server.server_close()


def test_a_call_goes_to_the_very_address_that_answered_the_hello(far, monkeypatch):
    names, real = [], transport._resolve
    monkeypatch.setattr(transport, "_resolve", lambda host, port: names.append(host) or real(host, port))
    agent(far).request("GET", wire.GUIDE_PATH)
    assert len(far.asked) == 2 and names == ["127.0.0.1"], "the name was asked for once"


@pytest.mark.parametrize("slowly,wakes", [(False, True), (True, True), (False, False)],
                         ids=["silent", "a byte now and then", "silent, and the end of the connection wakes no reader"])
def test_a_hello_is_waited_for_so_long_and_no_longer(far, monkeypatch, slowly, wakes):
    monkeypatch.setattr(page_port, "HELLO_S", 1.0)
    if not wakes:
        monkeypatch.setattr(page_port._Limit, "_end", lambda self: setattr(self, "over", True))

    def turn(handler, whole):
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nX-Long: ")
        for _ in range(100):
            time.sleep(0.05)
            if slowly:
                try:
                    handler.wfile.write(b"a")
                except OSError:
                    break
        return True
    far.turn, begun = turn, time.monotonic()
    with pytest.raises(signed.NoAnswer):
        agent(far).request("POST", "/mcp", b"{}")
    assert 0.9 <= time.monotonic() - begun < 3 and len(far.asked) == 1


def test_what_send_returns_says_its_types():
    assert set(typing.get_type_hints(signed.Raw)) == {"status", "headers", "body", "peer"}


def test_for_an_http_address_a_proxy_of_the_environment_is_not_used(far, monkeypatch):
    monkeypatch.setattr(transport.Target, "is_loopback", False)
    proxy = {"HTTP_PROXY": "http://127.0.0.1:1", "ALL_PROXY": "http://127.0.0.1:1"}
    side = signed.SignedWay(page_port.sender(far.url, env=proxy), far.door)
    assert side.hello()["annzarro"] and page_port.passed_over(far.url, proxy) and not page_port.passed_over(far.url, {})
    for url, how in ((far.url, {"proxy": "http://127.0.0.1:1", "env": {}}), (far.url.replace("http:", "https:"), {"env": proxy})):
        with pytest.raises(signed.NotSent) as raised:
            signed.SignedWay(page_port.sender(url, **how), far.door).hello()
        assert isinstance(raised.value.__cause__, transport.ProxyFailed), "one that was named, and for https the environment's"


def test_parallel_calls_each_use_their_own_nonce(far):
    side, failed = agent(far), []

    def one():
        try:
            side.request("GET", wire.GUIDE_PATH)
        except Exception as error:
            failed.append(error)
    threads = [threading.Thread(target=one) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    used = [dict(headers)["X-AnnZarro-Nonce"] for _, path, headers, _ in far.asked if "challenge=" not in path]
    assert not failed and len(used) == len(set(used)) == 20


@pytest.mark.parametrize("how", ["closed", "half an answer", "no http", "too large", "not gzip"])
def test_an_answer_that_is_lost_is_reported_and_nothing_is_sent_again(far, how, monkeypatch):
    side = agent(far)
    side.hello()
    monkeypatch.setattr(page_port, "MAX_ANSWER", 1000)

    def turn(handler, whole):
        handler.close_connection = True
        status, headers, body = whole
        if how == "half an answer":
            handler.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nhalf")
        elif how == "no http":
            handler.wfile.write(b"nothing of the kind\r\n\r\n")
        elif how == "too large":
            handler.say(status, headers, b"x" * 1001)
        elif how == "not gzip":
            handler.say(status, [*headers, ("Content-Encoding", "gzip")], body)
        return True
    far.turn = turn
    before = len(far.asked)
    with pytest.raises(signed.MayHaveHappened) as raised:
        side.request("POST", "/mcp", b"{}", "application/json")
    assert raised.value.may_have_happened and len(far.asked) == before + 1


def test_a_refused_nonce_is_a_lost_answer_and_drops_all_nonces(far):
    side = agent(far)
    side.request("GET", wire.GUIDE_PATH)
    real = far.reply
    far.reply = lambda *args: real(*args, said=b'{"error": "nonce_refused"}', status=401)
    with pytest.raises(signed.MayHaveHappened):
        side.request("GET", wire.GUIDE_PATH)
    assert side._nonces == []
    far.reply = real
    side.request("GET", wire.GUIDE_PATH)
    assert sum("challenge=" in path for _, path, _, _ in far.asked) == 3


def test_a_proxys_own_page_is_not_annzarros(far):
    side = agent(far)
    side.hello()
    far.turn = lambda handler, whole: handler.say(502, [("Content-Type", "text/html")], b"<h1>Bad Gateway</h1>") or True
    with pytest.raises(signed.SomethingAnswered) as raised:
        side.request("GET", wire.GUIDE_PATH)
    assert raised.value.status == 502 and "Bad Gateway" not in str(raised.value)


def test_a_redirect_is_not_followed(far):
    side = agent(far)
    side.hello()
    far.turn = lambda handler, whole: handler.say(307, [("Location", far.url + "/elsewhere")], b"") or True
    with pytest.raises(signed.SomethingAnswered):
        side.request("GET", wire.GUIDE_PATH)
    assert not any("elsewhere" in path for _, path, _, _ in far.asked)


def test_a_body_a_proxy_packed_is_read_as_annzarro_made_it(far):
    side = agent(far)
    far.turn = lambda handler, whole: handler.say(whole[0], [*whole[1], ("Content-Encoding", "gzip")], gzip.compress(whole[2])) or True
    assert side.request("GET", wire.GUIDE_PATH).json() == {"done": True}


def test_a_packed_body_cannot_grow_without_end(far, monkeypatch):
    side = agent(far)
    side.hello()
    monkeypatch.setattr(page_port, "MAX_ANSWER", 100_000)
    far.turn = lambda handler, whole: handler.say(200, [("Content-Encoding", "gzip")], gzip.compress(b"0" * 10_000_000)) or True
    with pytest.raises(signed.MayHaveHappened):
        side.request("GET", wire.GUIDE_PATH)


def test_a_header_that_comes_twice_on_the_wire_is_refused(far):
    side = agent(far)
    side.hello()
    far.turn = lambda handler, whole: handler.say(whole[0], [*whole[1], ("x-annzarro-versions", "1")], whole[2]) or True
    with pytest.raises(signed.SomethingAnswered):
        side.request("GET", wire.GUIDE_PATH)


def test_another_key_gets_nothing_of_the_agent(far):
    stranger = Far()
    try:
        side = signed.SignedWay(page_port.sender(stranger.url, env={}), far.door, key=keys.new_key(), grant="a" * 16)
        for ask in (side.hello, lambda: side.request("POST", "/mcp", b"{}"), lambda: side.collect("Agent")):
            with pytest.raises(signed.WrongKey) as raised:
                ask()
            assert not raised.value.may_have_happened and not raised.value.older
        assert all(path.startswith("/below" + wire.HELLO_PATH) and body == b"" for _, path, _, body in stranger.asked) and len(stranger.asked) == 3
    finally:
        stranger.server.shutdown()
        stranger.server.server_close()


def test_an_annzarro_before_this_one_is_told_apart(far):
    far.turn = lambda handler, whole: handler.say(200, [], json.dumps({"annzarro": True, "protocol": 1}).encode()) or True
    with pytest.raises(signed.WrongKey) as raised:
        agent(far).hello()
    assert raised.value.older


def test_nothing_listens_there():
    side = signed.SignedWay(page_port.sender("http://127.0.0.1:1", env={}), "AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV", key=keys.new_key())
    with pytest.raises(signed.NotSent) as raised:
        side.request("GET", wire.GUIDE_PATH)
    assert not raised.value.may_have_happened and isinstance(raised.value.__cause__, transport.ConnectionFailed)


def test_an_announced_key_is_handed_to_the_caller_and_counts_once_it_is_accepted(far):
    side, new = agent(far), keys.new_key()
    real = far.reply
    far.reply = lambda *args: real(*args, next_key='{"from": "later"}')
    assert side.request("GET", wire.GUIDE_PATH).next_key == '{"from": "later"}'
    far.reply = lambda *args: real(*args, by=new)
    with pytest.raises(signed.SomethingAnswered):
        side.request("GET", wire.GUIDE_PATH)
    door = side.accept(keys.spki(new.public_key()))
    assert side.request("GET", wire.GUIDE_PATH).status == 200 and side.door == door


def test_a_record_with_a_next_key_takes_a_hello_by_either(far):
    other = fingerprint.of(keys.spki(keys.new_key().public_key()), wire.SERVER_KEY_PREFIX)
    side = signed.SignedWay(page_port.sender(far.url, env={}), other, next_door=far.door, key=keys.new_key())
    assert side.hello()["annzarro"] and side.door == far.door
