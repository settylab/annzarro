"""The entrance for agents (annzarro/server/agent/entrance.py; contract 0.10.0: 4.1 to 4.3, 4.6, 8.1; T3 for the entrance, T4, T13).

The server is real: sockets, TLS and threads, in this process. Clients are plain ``ssl``, not AnnZarro's own helper."""
import collections
import contextlib
import datetime
import http.client
import io
import json
import logging
import os
import random
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from annzarro.agent import fingerprint, keys, messages, version1
from annzarro.server import listeners, request_token
from annzarro.server.agent import PROBLEM, certificates, entrance, identity, owner
from annzarro.server.policy import agents as settings
from annzarro.tests.server.agent_helpers import make_agent_app, make_token, state_dir_of
from annzarro.tests.server.route_reach import concrete

REPO = str(Path(__file__).resolve().parents[3])
HELLO = "/api/v1/agent/hello"
#: the whole list (contract 4.3, and the guide of 6.5)
LISTED = {("GET", HELLO), ("POST", "/api/v1/agent/collect"), ("GET", "/api/v1/agent/guide"), ("POST", "/mcp")}
LISTED_NO_SIGN_IN = {("POST", "/api/v1/agent/local/hello"), ("POST", "/api/v1/agent/local/unlock"), ("POST", "/api/v1/agent/local/connect")}


def _system_ports_from():
    """The first port of the range from which the system gives one to a socket that asks for none (a client's, or port 0)."""
    try:
        return int(Path("/proc/sys/net/ipv4/ip_local_port_range").read_text(encoding="utf-8").split()[0])
    except OSError:
        return 49152


#: the last blocks of ports chosen here; more would only be open files
_blocks = collections.deque(maxlen=20)


def free_port():
    """A port that is free with the 3 after it, and stays so until the test uses it: it is below the ports the system gives away, and a UDP
    socket on its number (which keeps no TCP listener off) tells the other test processes that it is taken."""
    top = _system_ports_from()
    for _ in range(200):
        port = random.randrange(20000, top if top > 21000 else 65000, 4)
        block = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            block.bind(("127.0.0.1", port))
        except OSError:
            block.close()
            continue
        if not any(listeners.held_by_another(port + n) for n in range(4)):
            _blocks.append(block)           # the oldest one goes, and is closed with its last reference
            return port
        block.close()
    raise AssertionError("no free ports")


class Served:
    """An app with its entrance open, and a client for it."""

    def __init__(self, tmp_path, **config):
        agent = {"connections": True, **config.pop("agent", {})}
        config.setdefault("port", free_port())
        self.app = make_agent_app(tmp_path, agent=agent, **{listeners.SERVES_ENTRANCE: True}, **config)
        self.entrance = self.app.extensions.get(entrance.EXTENSION)
        self.problem = self.app.extensions.get(PROBLEM)
        if self.entrance:
            self.entrance.start(self.app)
            self.port = self.entrance.port

    def connect(self, cert=None, address="127.0.0.1", timeout=20, **context):
        raw = socket.create_connection((address, self.port), timeout=timeout)
        try:
            return client_context(cert, **context).wrap_socket(raw)
        except BaseException:
            raw.close()
            raise

    def ask(self, method, path, body=None, headers=None, cert=None, address="127.0.0.1"):
        with self.connect(cert, address) as sock:
            head = {"Host": "x", **({"Content-Type": "application/json", "Content-Length": str(len(body))} if body is not None else {}), **(headers or {})}
            sock.sendall(f"{method} {path} HTTP/1.1\r\n".encode() + b"".join(f"{k}: {v}\r\n".encode() for k, v in head.items()) + b"\r\n" + (body or b""))
            reply = http.client.HTTPResponse(sock, method=method)
            reply.begin()
            text = reply.read()
            assert sock.recv(1) == b"", "one request for each connection"
        return Reply(reply, text)


class Reply:
    def __init__(self, reply, text):
        self.status, self.headers, self.text = reply.status, reply.headers, text

    @property
    def json(self):
        return json.loads(self.text)


def client_context(cert=None, newest=ssl.TLSVersion.TLSv1_3):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    context.maximum_version = newest
    if cert:
        context.load_cert_chain(cert)
    return context


@pytest.fixture
def serve(tmp_path):
    made = []

    def start(name="a", **config):
        made.append(Served(tmp_path / name, **config))
        return made[-1]
    yield start
    for served in made:
        if served.entrance:
            served.entrance.close()


def certificate(folder, issuer_key, issuer_name, name="agent"):
    """A file with a new P-384 key and its certificate, signed by ``issuer_key`` (None: by itself)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    key = keys.new_key()
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer_name or subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(issuer_key or key, hashes.SHA384()))
    path = folder / f"{name}.pem"
    path.write_bytes(keys.to_pem(key) + cert.public_bytes(serialization.Encoding.PEM))
    return str(path)


def issued(served, folder, name="agent"):
    """A certificate this AnnZarro issued."""
    from cryptography import x509
    found = identity.read(served.app.config)
    return certificate(folder, keys.from_pem(found.key_file.read_bytes()),
                       x509.load_pem_x509_certificate(found.certificate_file.read_bytes()).subject, name)


def allowed_agent(served, folder, name="agent"):
    """``(certificate file, grant id)`` of an agent the user allowed, paired as the helper and the page do it."""
    from annzarro.server.agent import grants, key_check, key_grants, store
    config, key, invite = served.app.config, keys.new_key(), "A" * 16
    mine = key_grants.key_of(keys.spki(key.public_key()))

    def run(data):
        now = grants.clock()
        data.setdefault("invitations", {})[grants.OWNER] = {"account": None, "live": [{"invite": invite, "ends_ts": now + 60}]}
        row = key_grants.paste(data, grants.OWNER, None, messages.request_code(invite, mine.spki), "a" * 16, grants.given([], False, "on", {}),
                               key_grants.paste_version(data, grants.OWNER, messages.request_code(invite, mine.spki)), None, now)
        return dict(key_grants.collect(data, row, mine, name, key_check.ENCRYPTED, "127.0.0.1", "0" * 64, now, False)[0])
    grant = store.update(config, run)
    path = folder / f"{name}.pem"
    path.write_bytes(keys.to_pem(key) + certificates.issue(config, mine, grant["id"], grant["expires_ts"]).encode())
    return str(path), grant["id"]


def ended(sock, within):
    """Seconds until the other side ended ``sock``; fails where it does not ``within`` that time."""
    began = time.monotonic()
    sock.settimeout(within)
    try:
        while sock.recv(1024):
            pass
    except TimeoutError:
        pytest.fail("still open")
    except OSError:
        pass
    return time.monotonic() - began


# ---- what it is --------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("auth", [True, False])
def test_hello_says_what_it_is_and_nothing_secret(serve, auth):
    served = serve(auth=auth)
    reply = served.ask("GET", HELLO)
    assert reply.status == 200 and reply.headers["Cache-Control"] == "no-store"
    instance = served.app.extensions["annzarro_agent"].instance
    told = reply.json
    assert len(told.pop("nonce")) == 64
    assert told == {"annzarro": True, "instance": instance, "versions": [1], "min_version": 1, "hybrid": ssl.OPENSSL_VERSION_INFO >= (3, 5),
                          "sign_in": auth, "next_key": None, "agent": None}
    assert "mcp" in served.app.test_client().get(HELLO).get_json(), "the page's side answers as before"


def test_it_is_tls_1_3_with_annzarros_key_and_one_suite(serve):
    from cryptography import x509
    served = serve()
    with served.connect() as sock:
        assert (sock.version(), sock.cipher()[0]) == ("TLSv1.3", "TLS_AES_256_GCM_SHA384")
        shown = x509.load_der_x509_certificate(sock.getpeercert(binary_form=True))
    assert fingerprint.of(keys.spki(shown.public_key()), "AZS1") == served.entrance.fingerprint == identity.read(served.app.config).fingerprint


def test_tls_1_2_is_refused(serve):
    with pytest.raises(OSError):
        serve().connect(newest=ssl.TLSVersion.TLSv1_2).close()


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs the openssl program")
def test_another_suite_is_hung_up_on(serve):
    """Python cannot say which suite a client offers before 3.15; the openssl program can."""
    served = serve()

    def ask(suite):
        command = ["openssl", "s_client", "-connect", f"127.0.0.1:{served.port}", "-tls1_3", "-ciphersuites", suite, "-quiet", "-ign_eof"]
        return subprocess.run(command, input=f"GET {HELLO} HTTP/1.1\r\nHost: x\r\n\r\n".encode(), capture_output=True, timeout=30)
    if b"nknown option" in ask("TLS_AES_256_GCM_SHA384").stderr:
        pytest.skip("this openssl program has no TLS 1.3")
    assert b"200 OK" in ask("TLS_AES_256_GCM_SHA384").stdout
    assert ask("TLS_AES_128_GCM_SHA256").stdout == b""


def test_no_connection_is_resumed(serve):
    served = serve()
    with served.connect() as sock:
        sock.sendall(f"GET {HELLO} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        while sock.recv(4096):
            pass
        assert not sock.session.has_ticket


def test_a_start_after_the_certificate_is_gone_serves_with_the_same_key(serve):
    first = serve()
    first.entrance.close()
    identity.read(first.app.config).certificate_file.unlink()
    again = serve()
    assert again.ask("GET", HELLO).status == 200 and again.entrance.fingerprint == first.entrance.fingerprint


class _Context:
    """What :mod:`ssl` of another Python would be asked."""

    def __init__(self, *can):
        self.asked = {}
        for name in can:
            setattr(self, name, lambda value, name=name: self.asked.update({name: value}))


@pytest.mark.parametrize("openssl,can,asked", [
    ((3, 5, 0), ["set_ecdh_curve"], {}),
    ((3, 4, 9), ["set_ecdh_curve"], {"set_ecdh_curve": "secp384r1"}),
    ((1, 1, 1), ["set_ecdh_curve"], {"set_ecdh_curve": "secp384r1"}),
    ((3, 5, 0), ["set_ecdh_curve", "set_groups", "set_ciphersuites"],
     {"set_groups": "X25519MLKEM768:secp384r1", "set_ciphersuites": "TLS_AES_256_GCM_SHA384"}),
    ((3, 4, 9), ["set_ecdh_curve", "set_groups", "set_ciphersuites"], {"set_groups": "secp384r1", "set_ciphersuites": "TLS_AES_256_GCM_SHA384"}),
])
def test_the_key_exchange_is_the_one_of_version_1_as_far_as_this_python_can_say_it(monkeypatch, openssl, can, asked):
    monkeypatch.setattr(ssl, "OPENSSL_VERSION_INFO", openssl)
    context = _Context(*can)
    version1.restrict(context)
    assert context.asked == asked and context.minimum_version == context.maximum_version == ssl.TLSVersion.TLSv1_3


@pytest.mark.parametrize("suite,group,good", [("TLS_AES_256_GCM_SHA384", "X25519MLKEM768", True), ("TLS_AES_256_GCM_SHA384", "secp384r1", True),
                                              ("TLS_AES_256_GCM_SHA384", "x25519", False), ("TLS_CHACHA20_POLY1305_SHA256", "secp384r1", False)])
def test_what_was_agreed_is_looked_at(suite, group, good):
    sock = type("Sock", (), {"cipher": lambda self: (suite, "TLSv1.3", 256), "group": lambda self: group})()
    assert version1.agreed(sock) is good


# ---- T4: the route list ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("auth", [True, False])
def test_the_entrance_passes_the_listed_routes_and_no_other(serve, auth, monkeypatch):
    """Every rule of the application with every method, asked at the entrance: the filter lets exactly the listed ones through."""
    served = serve(auth=auth)
    passed = []

    def application(environ, start_response):
        passed.append((environ["REQUEST_METHOD"], environ["PATH_INFO"]))
        start_response("200 OK", [])
        return [b""]
    filtered = entrance._filter(application, auth)
    asked = 0
    methods = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "get")
    paths = {concrete(r) for r in served.app.url_map.iter_rules()} | {p for _, p in LISTED | LISTED_NO_SIGN_IN}
    for path in sorted(paths | {p + "/" for p in paths} | {"/" + p for p in paths} | {"/explore" + p for p in paths} | {"", "*"}):
        for method in methods:
            answer = []
            body = b"".join(filtered({"REQUEST_METHOD": method, "PATH_INFO": path, "REMOTE_ADDR": "127.0.0.1"}, lambda s, h, e=None: answer.append(s)))
            asked += 1
            if not passed or passed[-1] != (method, path):
                assert answer == ["404 NOT FOUND"] and body in (b'{"error": "not_found"}\n', b"")
    assert asked > 1000 and set(passed) == LISTED | (set() if auth else LISTED_NO_SIGN_IN) and len(passed) == len(set(passed))


@pytest.mark.parametrize("auth", [True, False])
def test_the_filter_is_the_one_that_serves(serve, auth):
    served = serve(auth=auth)
    for method, path in LISTED | LISTED_NO_SIGN_IN:
        reply = served.ask(method, path, body=b"{}" if method == "POST" else None)
        absent = auth and (method, path) in LISTED_NO_SIGN_IN
        assert (reply.status == 404) == absent, (method, path, reply.text)
    for method, path in (("GET", "/"), ("GET", "/api/v1/config"), ("POST", "/api/v1/agent/pair"), ("POST", "/api/v1/agent/prove"),
                         ("GET", "/api/v1/agent/state"), ("GET", "/mcp"), ("POST", "/api/v1/agent/requests"), ("GET", "/static/css/main.css")):
        reply = served.ask(method, path, body=b"{}" if method == "POST" else None)
        assert (reply.status, reply.text) == (404, b'{"error": "not_found"}\n'), (method, path)


@pytest.mark.parametrize("header", ["Origin", "Sec-Fetch-Site"])
def test_a_browser_is_refused(serve, header):
    served = serve()
    for path in (HELLO, "/"):
        reply = served.ask("GET", path, headers={header: "null"})
        assert (reply.status, reply.json) == (403, {"error": "browser_request"})


def _seen(app):
    """What the application sees of its last request, before anything of its own looks at it."""
    from flask import request
    seen = {}

    def look():
        seen.update(environ=dict(request.environ), address=request.remote_addr, root=request.script_root, secure=request.is_secure,
                    headers={k.lower(): v for k, v in request.headers.items()})
    app.before_request_funcs.setdefault(None, []).insert(0, look)
    return seen


FORGED = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "http", "X-Forwarded-Host": "evil.example", "X-Forwarded-Prefix": "/evil",
          "X-Forwarded-Port": "1", "Forwarded": "for=203.0.113.9;proto=http", "X-Real-IP": "203.0.113.9", "Cookie": "session=abc",
          "Authorization": "Bearer azagt_" + "A" * 43, "X-AnnZarro-Token": "t", "annzarro.entrance": "0", "annzarro.peer_cert": "x"}


def test_nothing_the_page_side_believes_is_believed_here(serve):
    """With a declared proxy and a mount point, which are the page's."""
    served = serve(proxy_count=1, url_prefix="/explore")
    seen = _seen(served.app)
    assert served.ask("GET", HELLO, headers=FORGED).status == 200
    assert (seen["address"], seen["root"], seen["secure"]) == ("127.0.0.1", "", True)
    assert set(seen["headers"]) <= {"host", "annzarro.entrance", "annzarro.peer-cert"} and seen["headers"]["host"] == "x"
    assert seen["environ"][listeners.ENTRANCE] is True and seen["environ"][listeners.PEER_CERT] is None
    assert served.ask("GET", "/explore" + HELLO).status == 404
    page, through = served.app.test_client(), {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}
    assert page.get("/explore" + HELLO, headers=through).get_json()["mcp"] == "/explore/mcp", "the page's side keeps both: its mount point"
    tried = page.post("/explore/api/v1/agent/pair", json={"code": "AAAA-AAAA-AAAA-AAAA", "name": "x"}, headers=through)
    assert tried.get_json() == {"error": "invalid_code"}, "...and https from elsewhere, where a code may be tried"


def test_a_declared_proxy_changes_nothing_of_what_counts_as_https(serve):
    """``local/unlock`` with the right proof, where the server declares a proxy and the headers speak of plain http from elsewhere."""
    served = serve(proxy_count=1)
    key = _unlock(served, headers=FORGED)
    assert owner.exchange_key(served.app.config, key)[0] == "ok"


@pytest.mark.parametrize("value", ["1", "True", "true"])
def test_no_header_makes_a_request_of_the_page_side_one_of_the_entrance(tmp_path, value):
    app = make_agent_app(tmp_path)
    seen = []
    app.before_request(lambda: seen.append((listeners.on_entrance(__import__("flask").request.environ), listeners.PEER_CERT in __import__("flask").request.environ)))
    names = ("annzarro.entrance", "annzarro-entrance", "annzarro_entrance", "HTTP_annzarro.entrance", "annzarro.peer_cert", "annzarro-peer-cert")
    reply = app.test_client().get(HELLO, headers={name: value for name in names})
    assert "mcp" in reply.get_json() and seen == [(False, False)]
    assert not listeners.on_entrance({listeners.ENTRANCE: value}), "only the server's own mark, which is no text"


def test_the_apps_token_check_and_the_host_rule_let_an_entrance_request_pass(serve, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv(request_token.ENV, "the app's token")
    served = serve()
    assert served.ask("GET", HELLO, headers={"Host": "a.name.nobody.knows"}).status == 200
    assert served.ask("POST", "/api/v1/agent/local/hello", body=json.dumps({"nonce": "0" * 32}).encode(), headers={"Host": "a.name.nobody.knows"}).status == 200
    assert served.app.test_client().get(HELLO).status_code == 403, "the page's side still asks for the token"


def test_the_host_rule_of_a_server_without_sign_in_stays_the_page_sides(serve):
    served = serve()
    assert served.ask("GET", HELLO, headers={"Host": "a.name.nobody.knows"}).status == 200
    assert served.app.test_client().get(HELLO, headers={"Host": "a.name.nobody.knows"}).status_code == 403


# ---- T3: a stranger ----------------------------------------------------------------------------------------------------------------

def test_mcp_needs_a_certificate_and_no_token_or_session_id_replaces_it(serve, tmp_path):
    served = serve()
    token, _ = make_token(served.app)
    ping = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
    bearer = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    assert served.app.test_client().post("/mcp", data=ping, headers=bearer).status_code == 200, "the token is live on the page's side"
    cert = issued(served, tmp_path)
    for headers in ({}, bearer, {"Mcp-Session-Id": "azmcp_" + "A" * 43}):
        for shown, code in ((None, "no_certificate"), (cert, "unknown_agent")):
            reply = served.ask("POST", "/mcp", body=ping, headers=headers, cert=shown)
            assert (reply.status, reply.json) == (401, {"error": code}), headers
            assert served.ask("DELETE", "/mcp", headers=headers, cert=shown).status == 404, "a session is the page's side's alone"


def test_a_certificate_annzarro_did_not_issue_ends_the_handshake(serve, tmp_path):
    from cryptography import x509
    served, other = serve("one"), serve("two")
    found = identity.read(served.app.config)
    name = x509.load_pem_x509_certificate(found.certificate_file.read_bytes()).subject
    strangers = [certificate(tmp_path, None, None, "self-made"), certificate(tmp_path, keys.new_key(), name, "in its name"), issued(other, tmp_path, "another")]
    for cert in strangers:
        with pytest.raises(OSError):
            served.ask("GET", HELLO, cert=cert)
    assert served.ask("GET", HELLO, cert=issued(served, tmp_path, "its own")).json["agent"] is None


def _unlock(served, headers=None):
    """The handshake of ``annzarro agent unlock`` over the entrance: a key for a page."""
    instance = served.app.extensions["annzarro_agent"].instance
    record = owner.read_run(served.app.config, instance)
    first = served.ask("POST", "/api/v1/agent/local/hello", headers=headers, body=json.dumps({"nonce": "0" * 32}).encode())
    assert first.status == 200, first.text
    nonce = first.json["nonce"]
    proof = owner.mac(record, "client", instance, nonce, "unlock")
    reply = served.ask("POST", "/api/v1/agent/local/unlock", headers=headers, body=json.dumps({"nonce": nonce, "proof": proof}).encode())
    assert reply.status == 200, reply.text
    return reply.json["key"]


def test_local_routes_are_for_programs_of_this_computer_alone(serve):
    served = serve()
    assert _unlock(served)
    filtered = entrance._filter(served.app, False)
    for address, status in (("127.0.0.1", "200 OK"), ("127.8.8.8", "200 OK"), ("::1", "200 OK"), ("192.0.2.7", "404 NOT FOUND"), ("2001:db8::1", "404 NOT FOUND")):
        body, answer = json.dumps({"nonce": "0" * 32}).encode(), []
        environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/api/v1/agent/local/hello", "SCRIPT_NAME": "", "QUERY_STRING": "", "SERVER_NAME": "x",
                   "SERVER_PORT": "1", "SERVER_PROTOCOL": "HTTP/1.1", "HTTP_HOST": "x", "wsgi.url_scheme": "https", "wsgi.input": io.BytesIO(body),
                   "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/json", "REMOTE_ADDR": address, listeners.ENTRANCE: True, listeners.PEER_CERT: None}
        b"".join(filtered(environ, lambda s, h, e=None: answer.append(s)))
        assert answer == [status], address


@pytest.mark.parametrize("auth", [True, False])
def test_a_stranger_makes_the_server_write_nothing(serve, auth, tmp_path):
    served = serve(auth=auth)
    state = state_dir_of(tmp_path / "a")

    def files():
        return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(state.rglob("*")) if p.suffix != ".log"}
    served.ask("GET", HELLO)
    before = files()
    assert len(before) > 3
    for path in sorted({concrete(r) for r in served.app.url_map.iter_rules()})[::7] + [p for _, p in LISTED | LISTED_NO_SIGN_IN]:
        for method, body in (("GET", None), ("POST", b"{}"), ("DELETE", None)):
            for headers in ({}, {"Cookie": "session=x"}, {"Origin": "https://evil.example"}, {"Authorization": "Bearer azagt_" + "A" * 43}):
                reply = served.ask(method, path, body=body, headers=headers)
                assert reply.status in ((200, 400, 401, 403, 404) if (method, path) in LISTED | LISTED_NO_SIGN_IN else (403, 404)), (method, path)
    assert files() == before


# ---- the limits --------------------------------------------------------------------------------------------------------------------

def test_the_limits_are_the_contracts():
    assert (entrance.HEADER_DEADLINE_S, entrance.MAX_CONNECTIONS, entrance.MAX_STRANGERS, entrance.STRANGER_BODY) == (10, 64, 48, 4096)


DEADLINE = 3


@pytest.fixture
def quick(monkeypatch):
    """The deadline of the tests below: 3 s in place of 10."""
    monkeypatch.setattr(entrance, "HEADER_DEADLINE_S", DEADLINE)


def _first_bytes():
    """The start of a real handshake, 5 bytes of a record's head included."""
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    half = client_context().wrap_bio(incoming, outgoing)
    with pytest.raises(ssl.SSLWantReadError):
        half.do_handshake()
    return outgoing.read()


class _Drips(threading.Thread):
    """Sends one byte of ``data`` on each of ``socks`` every 0.25 s until told to stop; a socket that ended is passed over."""

    def __init__(self, socks, data):
        super().__init__(daemon=True)
        self.socks, self.data, self.over = socks, data, threading.Event()

    def run(self):
        for at in range(len(self.data)):
            for sock in self.socks:
                try:
                    sock.send(self.data[at:at + 1])
                except OSError:
                    pass
            if self.over.wait(0.25):
                return


def ask_when_a_place_is_free(served, until):
    """The far end sees its connection end a moment before the thread that served it gives the place back."""
    while True:
        try:
            return served.ask("GET", HELLO)
        except OSError:
            if time.monotonic() >= until:
                raise
            time.sleep(0.05)


def test_64_that_drip_48_are_let_in_each_for_its_time_and_16_are_closed_at_once(serve, quick):
    """One byte every 0.25 s, so a limit on silence would never end one."""
    served = serve()
    began = time.monotonic()
    socks = [socket.create_connection(("127.0.0.1", served.port)) for _ in range(64)]
    drips = _Drips(socks, _first_bytes())
    drips.start()
    try:
        at = {}
        while len(at) < 64 and time.monotonic() - began < DEADLINE + 5:
            for n, sock in enumerate(socks):
                if n not in at:
                    sock.setblocking(False)
                    try:
                        if sock.recv(100) == b"":
                            at[n] = time.monotonic() - began
                    except BlockingIOError:
                        pass
                    except OSError:
                        at[n] = time.monotonic() - began
            time.sleep(0.02)
        assert len(at) == 64, "every one was ended"
        early = [n for n, when in at.items() if when < DEADLINE / 2]
        assert len(early) == 16 and all(DEADLINE - 0.1 <= when <= DEADLINE + 2 for n, when in at.items() if n not in early), sorted(at.values())
        assert ask_when_a_place_is_free(served, began + DEADLINE + 4).status == 200, "an agent is answered soon after"
    finally:
        drips.over.set()
        for sock in socks:
            sock.close()


@pytest.mark.parametrize("sent,dripped", [
    (b"", f"GET {HELLO} HTTP/1.1\r\nX-Long: {'a' * 200}".encode()),
    (b"POST /api/v1/agent/local/hello HTTP/1.1\r\nHost: x\r\nContent-Length: 4000\r\n\r\n", b" " * 200),
], ids=["headers", "body"])
def test_a_request_that_arrives_byte_by_byte_is_ended_at_the_deadline(serve, quick, sent, dripped):
    served = serve()
    began = time.monotonic()
    sock = served.connect()
    sock.sendall(sent)
    drips = _Drips([sock], dripped)
    drips.start()
    while not served_empty(served) and time.monotonic() - began < DEADLINE + 5:
        time.sleep(0.05)
    took = time.monotonic() - began
    drips.over.set()
    drips.join()
    sock.close()
    assert DEADLINE - 0.1 <= took <= DEADLINE + 2


def served_empty(served):
    return not served.entrance._servers[0].places._held


def test_48_that_never_send_a_byte_give_their_places_back_at_the_deadline(serve, quick):
    """As those that drip do."""
    served = serve()
    began = time.monotonic()
    silent = [socket.create_connection(("127.0.0.1", served.port)) for _ in range(48)]
    try:
        while len(served.entrance._servers[0].places._held) < 48 and time.monotonic() - began < DEADLINE / 2:
            time.sleep(0.02)
        assert len(served.entrance._servers[0].places._held) == 48
        assert ask_when_a_place_is_free(served, began + DEADLINE + 4).status == 200
        assert time.monotonic() - began >= DEADLINE - 0.1, "until then there was none"
        while not served_empty(served) and time.monotonic() - began < DEADLINE + 4:
            time.sleep(0.02)
        assert served_empty(served)
    finally:
        for sock in silent:
            sock.close()


@pytest.fixture
def nobody_wakes(monkeypatch):
    """A thread that waits in a read is not woken from outside, as on a system where a shutdown of its socket does not do that."""
    monkeypatch.setattr(entrance._Places, "end_late", lambda self: None)


@pytest.mark.parametrize("shaken,sent,late", [
    (False, b"", b""), (False, _first_bytes()[:20], _first_bytes()[20:21]), (True, b"", b""), (True, b"GET", b" "),
    (True, b"POST /api/v1/agent/local/hello HTTP/1.1\r\nHost: x\r\nContent-Length: 4000\r\n\r\n", b" "),
], ids=["no byte", "in the handshake", "after the handshake", "in the headers", "in the body"])
def test_a_silent_one_gives_its_place_back_at_the_deadline_also_when_nobody_wakes_its_thread(serve, quick, nobody_wakes, shaken, sent, late):
    """``late``: one more byte just before the deadline brings no new time. The place is looked at, not the far end, which can see an end earlier."""
    served = serve()
    began = time.monotonic()
    with served.connect() if shaken else socket.create_connection(("127.0.0.1", served.port)) as sock:
        sock.sendall(sent)
        time.sleep(DEADLINE - 0.3)
        early = served_empty(served)
        assert not (early and time.monotonic() < began + DEADLINE), "given back too early"      # a look that ends later, on a machine that stood still, says nothing
        with contextlib.suppress(OSError):          # there the connection may be closed already
            sock.sendall(late)
        while not served_empty(served) and time.monotonic() - began < DEADLINE + 2:
            time.sleep(0.02)
        assert served_empty(served) and time.monotonic() - began >= DEADLINE - 0.1


def test_an_allowed_agent_whose_read_comes_back_after_the_deadline_is_ended_without_an_error_in_the_log(serve, quick, nobody_wakes, monkeypatch, tmp_path):
    served, late = serve(), []
    cert = allowed_agent(served, tmp_path)[0]
    real = entrance._Reads.readinto

    def readinto(self, buffer):
        late.append(self._place.agent)
        time.sleep(max(0, self._place.deadline - time.monotonic()) + 0.05)
        return real(self, buffer)
    monkeypatch.setattr(entrance._Reads, "readinto", readinto)
    with _said("%(levelname)s") as said, served.connect(cert):
        until = time.monotonic() + DEADLINE + 2
        while not (late and served_empty(served)) and time.monotonic() < until:
            time.sleep(0.02)
    assert late and all(late), "an allowed agent's read"
    assert served_empty(served)
    assert [line for line in said if line.startswith(("ERROR", "CRITICAL"))] == []


def test_a_request_that_is_complete_while_the_late_ones_are_looked_for_does_not_end_the_entrance(serve):
    """Its own thread takes the deadline away, also between two looks at it; an error in the accept loop would end the loop."""
    served, seen = serve(), []

    class Completes(entrance._Place):
        deadline = property(lambda self: None if seen else seen.append(1) or time.monotonic() - 1, lambda self, value: None)

    places, (ours, theirs) = served.entrance._servers[0].places, socket.socketpair()
    with ours, theirs:
        place = Completes(ours)
        places._held.add(place)
        until = time.monotonic() + 5
        while not seen and time.monotonic() < until:
            time.sleep(0.01)
        assert seen, "the loop looked at it"
        places.end_late()               # returns when the loop's own look is over
        places.leave(place)
    assert served.ask("GET", HELLO).status == 200


@pytest.mark.parametrize("agent", [False, True])
def test_the_answer_has_the_time_of_an_answer_not_what_was_left_for_the_request(serve, quick, monkeypatch, tmp_path, agent):
    served, limits = serve(), []
    real = entrance._Handler.make_environ
    monkeypatch.setattr(entrance._Handler, "make_environ", lambda self: limits.append(self.connection.gettimeout()) or real(self))
    assert served.ask("GET", HELLO, cert=allowed_agent(served, tmp_path)[0] if agent else None).status == 200
    assert limits == [entrance.SILENCE_S]


def test_one_that_goes_on_sending_after_its_answer_is_not_listened_to(serve, quick):
    """Werkzeug's own server reads up to 10 GB that follow a request; the place would be taken as long as bytes come."""
    served = serve()
    began = time.monotonic()
    with served.connect() as sock:
        sock.sendall(f"GET {HELLO} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        sock.sendall(b"more")
        while not served_empty(served) and time.monotonic() - began < DEADLINE:
            time.sleep(0.02)
        assert time.monotonic() - began < 1.5


def test_silent_connections_do_not_keep_an_agent_out(serve):
    served = serve()
    silent = [socket.create_connection(("127.0.0.1", served.port)) for _ in range(5)]
    began = time.monotonic()
    assert served.ask("GET", HELLO).status == 200 and time.monotonic() - began < 2
    for sock in silent:
        sock.close()


def test_a_request_with_a_certificate_goes_on_while_strangers_hold_every_place_they_can_get(serve, quick, monkeypatch, tmp_path):
    """Its body comes slowly, past the deadline; its place is none of the strangers', who have a longer one here and hold theirs to the end."""
    served = serve()
    places = served.entrance._servers[0].places

    def held(agent):
        return sum((p.agent is not None) is agent for p in list(places._held))
    with served.connect(allowed_agent(served, tmp_path)[0]) as sock:
        sock.sendall(b"POST /mcp HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\n\r\n{")
        until = time.monotonic() + 10
        while not held(agent=True) and time.monotonic() < until:
            time.sleep(0.01)
        monkeypatch.setattr(entrance, "HEADER_DEADLINE_S", 60)
        strangers = [socket.create_connection(("127.0.0.1", served.port)) for _ in range(49)]
        ended(strangers[-1], 20)            # turned away, however late a busy machine comes to it: one that is let in stays for a minute
        assert (held(agent=False), held(agent=True)) == (48, 1)
        for _ in range(3):
            time.sleep((DEADLINE + 1) / 3)
            sock.sendall(b" ")
        assert sock.recv(100).startswith(b"HTTP/1.1 400 ")          # its key is known, its body is no JSON
        assert held(agent=False) == 48
    for stranger in strangers:
        stranger.close()


def test_a_certificate_does_not_lengthen_the_time_for_the_headers(serve, quick, tmp_path):
    served = serve()
    with served.connect(allowed_agent(served, tmp_path)[0]) as sock:
        sock.sendall(b"POST /mcp HTTP/1.1\r\n")
        assert DEADLINE - 1 < ended(sock, DEADLINE + 3)


def removed(served, gid):
    from annzarro.server.agent import grants, store
    store.update(served.app.config, lambda data: grants.revoke(data, grants.OWNER, gid) and None)


def test_an_agent_the_user_removed_is_a_stranger_with_a_certificate(serve, quick, tmp_path):
    """It still holds a certificate AnnZarro issued: no longer time, no larger body and none of the agents' places come with it."""
    served = serve()
    cert, gid = allowed_agent(served, tmp_path)
    assert served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400
    removed(served, gid)
    with served.connect(cert) as sock:
        sock.sendall(b"POST /mcp HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\n\r\n{")
        assert DEADLINE - 1 < ended(sock, DEADLINE + 3)
    reply = served.ask("POST", "/mcp", headers={"Content-Length": "4097"}, cert=cert)          # its body is not waited for
    assert (reply.status, reply.json) == (401, {"error": "ended", "why": "removed"})


def test_one_agent_holds_twelve_places_at_most(serve, tmp_path):
    served = serve()
    cert, other = allowed_agent(served, tmp_path)[0], allowed_agent(served, tmp_path, "other")[0]
    held = [served.connect(cert) for _ in range(entrance.MAX_OF_ONE_KEY)]
    deadline = time.monotonic() + 8
    places = served.entrance._servers[0].places
    while sum(p.agent is not None for p in list(places._held)) < len(held) and time.monotonic() < deadline:
        time.sleep(0.01)
    with served.connect(cert) as sock:
        assert ended(sock, 5) < 3
    assert served.ask("GET", HELLO, cert=other).json["agent"]["name"] == "other"
    for sock in held:
        sock.close()


@pytest.mark.parametrize("headers,status", [({"Content-Length": "4097"}, 413), ({"Content-Length": "9" * 40}, 400), ({"Content-Length": "-1"}, 400),
                                            ({"Content-Length": "x"}, 400), ({"Transfer-Encoding": "chunked"}, 411)])
def test_a_body_that_is_too_large_or_of_no_known_length_is_refused_unread(serve, headers, status):
    assert serve().ask("POST", "/api/v1/agent/local/hello", headers=headers).status == status


def test_a_place_is_given_back_when_no_thread_can_be_had(serve, monkeypatch):
    served = serve()
    real = threading.Thread.start

    def start(self):
        if self.name == "agent-connection":
            raise RuntimeError("can't start new thread")
        real(self)
    monkeypatch.setattr(threading.Thread, "start", start)
    for _ in range(60):
        with socket.create_connection(("127.0.0.1", served.port)) as sock:
            ended(sock, 5)
    monkeypatch.undo()
    assert served.ask("GET", HELLO).status == 200


# ---- the port ----------------------------------------------------------------------------------------------------------------------

def test_a_port_chosen_for_a_test_is_given_to_nobody_else(monkeypatch):
    """Not by the system, which gives a socket without a port any of its own range, and not by :func:`free_port` in another test process."""
    port, draw = free_port(), random.randrange
    if _system_ports_from() > 21000:
        assert port + 3 < _system_ports_from()
    drawn = [port]
    monkeypatch.setattr(random, "randrange", lambda *a: drawn.pop() if drawn else draw(*a))
    assert free_port() != port and not drawn, "it was drawn again, and another one chosen"


def test_it_holds_the_addresses_of_the_page_on_one_port(serve):
    port = free_port()
    sockets, declared = listeners.hold("127.0.0.1", port)
    try:
        served = serve(port=port, **{listeners.KEY: declared})
        assert served.entrance.addresses == declared["addresses"] and served.port == port + 1
        for address in declared["addresses"]:
            assert served.ask("GET", HELLO, address=address).status == 200
        assert served.entrance.line() == f"Agents connect to https://127.0.0.1:{port + 1}  key {served.entrance.fingerprint}"
    finally:
        for sock in sockets:
            sock.close()


@pytest.mark.parametrize("held,opened", [
    (["10.1.2.3"], ["10.1.2.3", "127.0.0.1", "::1"]), (["127.0.0.1"], ["127.0.0.1", "::1"]), (["127.0.0.1", "::1"], ["127.0.0.1", "::1"]),
    (["0.0.0.0"], ["0.0.0.0", "::1"]), (["::"], ["::", "127.0.0.1"]), (["0.0.0.0", "::"], ["0.0.0.0", "::"])])
def test_the_loopback_addresses_are_always_among_them(monkeypatch, held, opened):
    monkeypatch.setattr(listeners, "_wildcard_covers_loopback", lambda: True)
    assert listeners.and_loopbacks(held) == opened


def test_where_a_wildcard_does_not_keep_others_off_loopback_both_are_opened(monkeypatch):
    monkeypatch.setattr(listeners, "_wildcard_covers_loopback", lambda: False)         # not Linux
    assert listeners.and_loopbacks(["0.0.0.0", "::"]) == ["0.0.0.0", "::", "127.0.0.1", "::1"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="other systems have 127.0.0.1 alone of 127/8")
def test_a_page_that_is_not_on_loopback_has_an_entrance_there(serve):
    """As with ``--host`` and the machine's own address: 127.0.0.2 stands for it. Programs on this computer find the door."""
    port = free_port()
    served = serve(port=port, auth=True, **{listeners.KEY: {"addresses": ["127.0.0.2"], "port": port, "taken": []}})
    assert served.entrance.addresses[:2] == ["127.0.0.2", "127.0.0.1"] and served.entrance.local_url() == f"https://127.0.0.1:{served.port}"
    for address in ("127.0.0.2", "127.0.0.1"):
        assert served.ask("GET", HELLO, address=address).status == 200


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="other systems have 127.0.0.1 alone of 127/8")
def test_the_port_must_be_free_on_loopback_too(serve):
    port = free_port()
    page = {listeners.KEY: {"addresses": ["127.0.0.2"], "port": port, "taken": []}}
    with _taken(port + 1):
        refused = serve(port=port, auth=True, agent={"connections": True, "port": port + 1}, **page)
        assert refused.entrance is None and f"the agent port {port + 1} is in use" in refused.problem
        assert serve(port=port, auth=True, **page).port == port + 2, "with no port set the next free one is taken"


def _taken(port):
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    sock.listen()
    return sock


def test_the_port_after_the_pages_is_tried_first_and_then_the_next(serve):
    port = free_port()
    with _taken(port + 1):
        assert serve(port=port).port == port + 2


def test_the_port_used_last_comes_first_and_is_not_taken_from_the_page(serve):
    page = free_port()
    first = serve(port=page)
    first.entrance.close()
    assert serve(port=free_port()).port == first.port, "the page moved and the agents' address did not"
    again = serve("b", port=page)
    again.entrance.close()
    assert serve("b", port=again.port).port == again.port + 1, "the page has the port that was the agents' before"


def test_a_port_that_is_set_is_the_only_one(serve):
    page, port = free_port(), free_port()
    with _taken(port):
        refused = serve("a", port=page, agent={"port": port})
        assert refused.entrance is None and refused.problem == f"the agent port {port} is in use (`agent.port`)."
        assert refused.app.test_client().get("/api/v1/config").status_code == 200, "the page stays up"
    assert serve("b", port=page, agent={"port": port}).port == port


@pytest.mark.parametrize("auth", [True, False])
def test_the_pages_own_port_is_not_taken(serve, auth):
    """With sign-in the page's port is opened after the entrance's, so the entrance could take it."""
    port = free_port()
    refused = serve(port=port, auth=auth, agent={"port": port})
    assert refused.entrance is None and "is the page's own port" in refused.problem
    assert not listeners.held_by_another(port)


def test_where_no_port_is_free_agents_are_off_and_the_start_says_why(serve, monkeypatch):
    monkeypatch.setattr(listeners, "hold_all", lambda addresses, port: (_ for _ in ()).throw(OSError(98, "in use")))
    refused = serve()
    assert refused.entrance is None and refused.problem == "AnnZarro found no free port for agents. Set `agent.port` to one."


def test_the_app_takes_a_port_from_the_system(serve, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    asked, real = [], listeners.hold_all
    monkeypatch.setattr(listeners, "hold_all", lambda addresses, port: asked.append(port) or real(addresses, port))
    for name in "abcde":                    # the system may give the port to somebody else between the two starts: then once more
        first = serve(name)
        first.entrance.close()
        second = serve(name)
        assert asked[:2] == [0, first.port]
        asked.clear()
        if second.port == first.port:
            return
    raise AssertionError("the port of the last start was never taken again")


def test_the_port_is_given_back_at_the_stop_and_when_agents_stay_off(serve, monkeypatch):
    served = serve()
    assert listeners.held_by_another(served.port)
    served.entrance.close()
    assert not listeners.held_by_another(served.port)
    monkeypatch.setattr(owner, "start_run", lambda *a: owner.Problem("no run file"))
    port = free_port()
    refused = serve("b", agent={"port": port})
    assert refused.problem == "no run file." and entrance.EXTENSION not in refused.app.extensions and not listeners.held_by_another(port)


def test_the_port_is_free_when_the_stop_returns_however_late_the_loops_thread_is(serve, monkeypatch):
    stopped, close = threading.Event(), entrance._Server.server_close

    def late(server):
        if threading.current_thread().name == "agent-entrance":
            stopped.wait(20)
        close(server)
    monkeypatch.setattr(entrance._Server, "server_close", late)
    served = serve()
    try:
        served.entrance.close()
        assert not listeners.held_by_another(served.port)
    finally:
        stopped.set()


class _ClosesInTwoSteps(socket.socket):
    """``socket.close()`` as Python does it: marked closed first, then the system is asked. The loop's thread is held between the two."""

    def __init__(self, sock):
        super().__init__(sock.family, sock.type, fileno=sock.detach())
        self.setblocking(False)
        self.marked = threading.Event()

    def close(self):
        number = self.detach()
        self.marked.set()
        if number >= 0:
            if threading.current_thread().name == "agent-entrance":
                time.sleep(0.5)
            socket.close(number)


def test_the_port_is_free_when_the_loops_thread_is_in_the_middle_of_closing_it(serve, monkeypatch):
    """Two threads close each socket: the loop's own at its end, and the stop. The second finds it marked closed while the port is still open."""
    served, shutdown = serve(), entrance._Server.shutdown
    servers = list(served.entrance._servers)
    for server in servers:
        server.socket = _ClosesInTwoSteps(server.socket)

    def loops_thread_first(server):
        shutdown(server)
        assert server.socket.marked.wait(20)
    monkeypatch.setattr(entrance._Server, "shutdown", loops_thread_first)
    served.entrance.close()
    assert servers and not any(listeners.held_by_another(served.port, address) for address in served.entrance.addresses)


# ---- settings ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name,value", [("entrance", "no"), ("entrance", 0), ("port", "8001"), ("port", 65536), ("port", -1), ("port", True),
                                        ("min_version", 2), ("min_version", 0), ("min_version", "1")])
def test_a_wrong_value_leaves_agents_off_with_a_sentence(serve, name, value):
    refused = serve(agent={name: value})
    assert refused.entrance is None and f"`agent.{name}` must be " in refused.problem and repr(value) in refused.problem
    assert refused.app.test_client().get("/api/v1/config").status_code == 200


def test_not_set_is_the_default():
    assert settings.entrance_problems({"agent": {"connections": True, "entrance": None, "port": None, "min_version": None}}) == []
    assert [settings.setting({}, f"agent.{n}") for n in ("entrance", "port", "min_version")] == [True, 0, 1]


def test_the_port_and_the_version_are_numbers_in_the_environment(monkeypatch):
    from annzarro.utils.config_manager import ConfigManager
    monkeypatch.setenv("ANNZARRO_AGENT_PORT", "1")
    monkeypatch.setenv("ANNZARRO_AGENT_MIN_VERSION", "1")
    monkeypatch.setenv("ANNZARRO_AGENT_ENTRANCE", "false")
    manager = ConfigManager()
    manager.load_config(env="production")
    agent = manager.config["agent"]
    assert (agent["port"], agent["min_version"], agent["entrance"]) == (1, 1, False) and agent["port"] is not True


# ---- T13: off means absent ---------------------------------------------------------------------------------------------------------

_START = """
import json, os, sys
from annzarro.server import server
found = {}
def serve(app, *args, **kwargs):
    import socket
    mine = [f"/proc/self/fd/{n}" for n in os.listdir("/proc/self/fd")] if os.path.isdir("/proc/self/fd") else []
    found.update(sockets=sum(os.path.exists(p) and os.readlink(p).startswith("socket:") for p in mine),
                 cryptography="cryptography" in sys.modules, entrance="annzarro.server.agent.entrance" in sys.modules)
server._serve_with_waitress = serve
server.run_server(config=json.loads(sys.argv[1]), no_browser=True)
print("FOUND " + json.dumps(found))
"""


def _start(tmp_path, agent):
    state, data = state_dir_of(tmp_path), tmp_path / "data"
    data.mkdir()
    config = {"host": "127.0.0.1", "port": free_port(), "data_dir": str(data), "state_dir": str(state), "user_file": str(state / "users.json"),
              "auth_enabled": False, "agent": agent}
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
    env.update(HOME=str(tmp_path), PYTHONPATH=REPO)
    out = subprocess.run([sys.executable, "-c", _START, json.dumps(config)], capture_output=True, text=True, encoding="utf-8", env=env, cwd=tmp_path, timeout=120)
    line = [text for text in out.stdout.splitlines() if text.startswith("FOUND ")]
    assert line, out.stderr[-3000:]
    return json.loads(line[0][6:]), out.stdout + out.stderr, sorted(p.name for p in state.rglob("*"))


def test_off_there_is_no_socket_no_key_and_no_cryptography(tmp_path):
    """Agents off: nothing. The entrance alone off: no address, but the key, which agents that sign need."""
    on, said, files = _start(tmp_path / "on", {"connections": True})
    off, said_off, files_off = _start(tmp_path / "off", {"connections": True, "entrance": False})
    none, said_none, files_none = _start(tmp_path / "none", {"connections": False})
    assert on["cryptography"] and on["entrance"] and "agent-identity" in files and said.count("Agents connect to https://127.0.0.1:") == 1
    for found, text, names in ((off, said_off, files_off), (none, said_none, files_none)):
        assert not found["entrance"] and "Agents connect" not in text and entrance.LAST_PORT_FILE not in names
    assert off["cryptography"] and "agent-identity" in files_off
    assert not none["cryptography"] and "agent-identity" not in files_none
    if sys.platform.startswith("linux"):
        assert on["sockets"] == 2 * off["sockets"] > 0 and none["sockets"] == 0


def test_a_start_whose_terminal_is_gone_serves(tmp_path):
    """As after ``annzarro start --detach``: nobody reads what the server says, and its output is a broken pipe."""
    state, data = state_dir_of(tmp_path), tmp_path / "data"
    data.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
    env.update(HOME=str(tmp_path), PYTHONPATH=REPO, ANNZARRO_EXIT_WITH_PARENT=str(os.getpid()))
    page, (reading, writing) = free_port(), os.pipe()
    os.close(reading)
    command = [sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(page), "--data-dir", str(data),
               "--state-dir", str(state), "--auth-disabled", "--no-browser", "--agents"]
    server = subprocess.Popen(command, stdout=writing, stderr=writing, env=env, cwd=tmp_path)
    os.close(writing)
    try:
        deadline, answered = time.monotonic() + 90, False
        while not answered and server.poll() is None and time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", page), timeout=5) as sock:      # the page's side serves after the line is said
                    sock.sendall(b"GET /api/v1/config HTTP/1.0\r\nHost: localhost\r\n\r\n")
                    answered = b" 200 " in sock.recv(100)
            except OSError:
                pass
            answered or time.sleep(0.2)
        assert server.poll() is None and answered
        log = "".join(p.read_text(encoding="utf-8") for p in state.rglob("*.log"))
        assert log.count("Agents connect to https://127.0.0.1:") == 1, "and the line can be found"
    finally:
        server.terminate()
        server.wait(30)


@pytest.mark.parametrize("config,child,serves", [
    ({}, None, True), ({"auth_enabled": True}, None, True), ({"auth_enabled": True, "debug": True}, None, False),
    ({"auth_enabled": True, "debug": True}, "true", True), ({"debug": True}, None, True), ({"agent": {"connections": False}}, None, False)])
def test_one_process_of_a_start_opens_it(tmp_path, monkeypatch, config, child, serves):
    """The reloader of ``--debug`` runs the start twice, with sign-in; without it there is no reloader while agents are on."""
    from annzarro.server import server

    class Made(Exception):
        pass

    def create(made):
        raise Made(made.get(listeners.SERVES_ENTRANCE))
    monkeypatch.setattr(server, "create_app", create)
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    if child:
        monkeypatch.setenv("WERKZEUG_RUN_MAIN", child)
    for detach in (False, True):
        with pytest.raises(Made) as made:
            server.run_server(config={"auth_enabled": False, "port": free_port(), "agent": {"connections": True}, listeners.SERVES_ENTRANCE: True, **config}, detach=detach)
        assert made.value.args == (serves and not detach,)


@pytest.mark.parametrize("config", [{}, {"agent": {"connections": True, "entrance": False}}, {"auth": True, "agent": {"connections": True, "entrance": False}}])
def test_an_app_nobody_serves_opens_none(tmp_path, config):
    """No entrance where the app is only made, or where it is off; AnnZarro's key in both cases."""
    app = make_agent_app(tmp_path, **config)
    assert entrance.EXTENSION not in app.extensions and "annzarro_agent" in app.extensions
    assert identity.read({"state_dir": str(state_dir_of(tmp_path))}).fingerprint.startswith("AZS1-")


def test_without_an_entrance_a_key_that_cannot_be_had_keeps_agents_off_and_the_page_up(tmp_path, monkeypatch):
    def none(config, instance):
        raise identity.IdentityError(owner.Problem("no key"))
    monkeypatch.setattr(identity, "prepare", none)
    app = make_agent_app(tmp_path, agent={"connections": True, "entrance": False})
    assert "annzarro_agent" not in app.extensions and str(app.extensions["annzarro_agent_problem"]).startswith("no key")
    assert app.test_client().get("/api/v1/config").status_code == 200


def test_a_second_start_leaves_agents_off_and_the_page_up(serve, monkeypatch):
    """Another AnnZarro of this state folder runs: nothing of the entrance was opened yet when the start learns it."""
    monkeypatch.setattr(owner, "another_start", lambda config: owner.Problem("another AnnZarro is running"))
    refused = serve()
    assert refused.entrance is None and refused.problem == "another AnnZarro is running."
    assert refused.app.test_client().get("/api/v1/config").status_code == 200


@contextlib.contextmanager
def _said(form=None):
    """What the entrance logs meanwhile. caplog does not see it: AnnZarro's loggers do not hand their lines on."""
    said, handler = [], logging.Handler(logging.INFO)
    handler.emit = lambda record: said.append(logging.Formatter(form).format(record))
    entrance.logger.addHandler(handler)
    try:
        yield said
    finally:
        entrance.logger.removeHandler(handler)


def _send_odd(served, sock, line):
    sock.sendall(line.encode() + b"\r\nHost: x\r\n\r\n")
    ended(sock, 10)
    deadline = time.monotonic() + 10
    while not served_empty(served) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert served.ask("GET", HELLO).status == 200


@pytest.mark.parametrize("line", [f"GET {HELLO}", "GET http://[ HTTP/1.1", "GET http://[x]y/ HTTP/1.1", "GET /%ff%00 HTTP/1.1", "GET * HTTP/1.1"])
def test_no_request_of_a_stranger_writes_a_traceback(serve, line):
    """The log is a file on the user's disk, and anybody who reaches the port could fill it."""
    served = serve()
    with _said() as said, served.connect() as sock:
        _send_odd(served, sock, line)
    assert said == [], sum(map(len, said))


@pytest.mark.parametrize("line", [f"GET {HELLO}", "GET http://[ HTTP/1.1"])
def test_nor_does_such_a_request_with_a_certificate(serve, tmp_path, line):
    served = serve()
    with _said() as said, served.connect(issued(served, tmp_path)) as sock:
        _send_odd(served, sock, line)
    assert said == []


@pytest.mark.parametrize("agent", [False, True])
def test_a_failure_nobody_foresaw_is_in_the_log_only_for_an_agent(serve, monkeypatch, tmp_path, agent):
    served, real = serve(), entrance._Handler._read_body
    monkeypatch.setattr(entrance._Handler, "_read_body", lambda self: 1 / 0 if self.path == "/odd" else real(self))
    with _said() as said, served.connect(allowed_agent(served, tmp_path)[0] if agent else None) as sock:
        _send_odd(served, sock, "GET /odd HTTP/1.1")
    assert len(said) == agent and all("ZeroDivisionError" in text for text in said)


def test_the_headers_have_a_size_together(serve):
    served = serve()
    assert served.ask("GET", HELLO, headers={f"X-{n}": "a" * 6000 for n in range(10)}).status == 200
    answer = b""
    with _said() as said, served.connect() as sock:
        try:
            sock.sendall(f"GET {HELLO} HTTP/1.1\r\n".encode() + b"".join(b"X-%d: %s\r\n" % (n, b"a" * 60000) for n in range(3)) + b"\r\n")
            answer = sock.recv(100)
        except OSError:
            pass            # ended while it was still sending
    assert answer == b"", "each line alone is short enough for Python"
    assert said == [] and served.ask("GET", HELLO).status == 200


def test_a_start_says_when_the_port_for_agents_has_changed(serve):
    first = serve()
    port = first.entrance.port
    first.entrance.close()
    with _said() as said:
        again = serve()
        assert again.entrance.port == port and said == []
        again.entrance.close()
        with _taken(port):
            moved = serve()
    assert moved.entrance.port != port
    assert said == [f"The port for agents was {port} at the last start and is {moved.entrance.port} now. "
                    "Agents that connect by its address need the new one."]


# ---- pairing over it -------------------------------------------------------------------------------------------------------------------

def test_an_agent_pairs_and_works_over_the_entrance(serve, tmp_path):
    """The whole of it on real sockets: hello, a signed collect before and after the paste, the certificate, a call, Revoke."""
    from annzarro.server.agent import collect
    from annzarro.tests.server.agent_keys import Agent, Tab
    served = serve()
    tab, agent = Tab(served.app, "a"), Agent(served.app)
    invite = tab.prompt()
    assert fingerprint.read_connect_string(tab.post("prompt").get_json()["connect"]) == (served.entrance.fingerprint, invite, served.port)

    def ask():
        nonce = served.ask("GET", HELLO).json["nonce"]
        return served.ask("POST", "/api/v1/agent/collect", body=json.dumps(agent.body(invite, nonce=nonce)).encode()).json
    hold, collect.HOLD_S = collect.HOLD_S, 0
    try:
        assert ask() == {"status": "waiting"}
        assert tab.paste(agent.code(invite), datasets=[], version=None).status_code == 400
        from annzarro.server.agent import grants, key_grants, store
        store.update(served.app.config, lambda data: key_grants.paste(
            data, grants.OWNER, None, agent.code(invite), tab.page, grants.given([], False, "on", {}),
            key_grants.paste_version(data, grants.OWNER, agent.code(invite)), None, grants.clock()) and None)
        told = ask()
    finally:
        collect.HOLD_S = hold
    cert = tmp_path / "mine.pem"
    cert.write_bytes(keys.to_pem(agent.key) + told["certificate"].encode())
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}).encode()
    assert served.ask("POST", "/mcp", body=call, cert=str(cert)).status == 200
    assert served.ask("GET", HELLO, cert=str(cert)).json["agent"]["grant"] == told["grant"]
    assert tab.post(f"grants/{told['grant']}/revoke").status_code == 200
    assert served.ask("POST", "/mcp", body=call, cert=str(cert)).json == {"error": "ended", "why": "removed"}
