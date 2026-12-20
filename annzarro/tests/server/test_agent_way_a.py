"""Way A over the entrance (contract 0.10.0: 4.5, 6.4, T1 without its second computer): the run file names the entrance and AnnZarro's key,
and ``annzarro agent unlock`` goes there and nowhere else. The AnnZarro is real; ``Door`` stands for whatever else may answer."""
import json
import os
import socket
import ssl
import sys
import threading

import pytest

from annzarro.agent import fingerprint, keys
from annzarro.agent.bridge import connect, local, mcp_stdio, tokens, transport
from annzarro.server import listeners
from annzarro.server.agent import entrance, owner
from annzarro.tests.agent.bridge.stub import INSTANCE, SECRET, StubAnnZarro, write_run
from annzarro.tests.server.agent_helpers import state_dir_of
from annzarro.tests.server.test_agent_entrance import Served, certificate, serve      # noqa: F401  (a fixture)

ENTRANCE_FIELDS = {"entrance", "server_key", "versions"}


def _record(served):
    return json.loads(next((state_dir_of_served(served) / "run").glob("agent-*.json")).read_text())


def state_dir_of_served(served):
    return owner.run_dir(served.app.config).parent


def _change(served, **fields):
    path = next((state_dir_of_served(served) / "run").glob("agent-*.json"))
    path.write_text(json.dumps({k: v for k, v in {**json.loads(path.read_text()), **fields}.items() if v is not None}))


class Door:
    """A TLS server on loopback. ``pems``: the key and certificate of each connection in turn, the last one for all that follow.
    ``answer(request)`` gives the body of a 200; ``got`` holds the bytes each connection sent after its handshake."""

    def __init__(self, *pems, answer=None, change=None):
        self.got, self.answer = [], answer
        self.contexts = []
        for pem in pems:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(pem)
            if change:
                change(context)
            self.contexts.append(context)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.tries = 0
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while True:
            try:
                raw, _ = self.listener.accept()
            except OSError:
                return
            self.tries += 1
            if not self.contexts:
                raw.close()
                continue
            raw.settimeout(10)
            data = b""
            try:
                with self.contexts[min(self.tries, len(self.contexts)) - 1].wrap_socket(raw, server_side=True) as sock:
                    try:
                        while chunk := sock.recv(65536):
                            data += chunk
                            head, _, body = data.partition(b"\r\n\r\n")
                            length = [int(line.split(b":")[1]) for line in head.split(b"\r\n") if line.lower().startswith(b"content-length:")]
                            if self.answer and length and len(body) == length[0]:
                                reply = json.dumps(self.answer(json.loads(body))).encode()
                                sock.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: %d\r\n\r\n%s" % (len(reply), reply))
                                break
                    finally:
                        self.got.append(data)
            except OSError:
                pass

    def close(self):
        if self.listener.fileno() == -1:
            return
        self.listener.shutdown(socket.SHUT_RDWR)
        self.listener.close()
        self.thread.join(15)


@pytest.fixture
def door():
    made = []

    def start(*args, **kwargs):
        made.append(Door(*args, **kwargs))
        return made[-1]
    yield start
    for one in made:
        one.close()


def _key_of(pem):
    return fingerprint.of(keys.spki_of(ssl.PEM_cert_to_DER_cert(open(pem).read()[open(pem).read().index("-----BEGIN CERT"):])), "AZS1")


def _says_hello(request, secret=SECRET):
    return {"instance": INSTANCE, "nonce": "5" * 32, "proof": local.proof(secret, "server", INSTANCE, request["nonce"])}


def _run_to(tmp_path, stub_port, port, key, **more):
    """A run file whose entrance is at ``port``."""
    path = write_run(tmp_path / "state", type("Stub", (), {"port": stub_port}), **more)
    path.write_text(json.dumps({**json.loads(path.read_text()), "entrance": f"https://127.0.0.1:{port}", "server_key": key, "versions": [1]}))
    (tmp_path / "state").chmod(0o700)
    return str(tmp_path / "state")


# ---- what the run file says ----------------------------------------------------------------------------------------------------------

def test_the_run_file_names_the_entrance_and_annzarros_key(serve):      # noqa: F811
    served = serve()
    record = _record(served)
    assert record["entrance"] == f"https://127.0.0.1:{served.port}" and record["versions"] == [1]
    assert record["server_key"] == served.entrance.fingerprint
    assert {"instance", "url", "port", "pid", "host", "started", "secret"} <= set(record), "and what it said before"


def test_without_an_entrance_the_run_file_says_nothing_of_one(serve):      # noqa: F811
    served = serve(agent={"entrance": False})
    assert served.entrance is None and not ENTRANCE_FIELDS & set(_record(served))


@pytest.mark.parametrize("addresses,url", [(["127.0.0.1", "::1"], "https://127.0.0.1:5"), (["::1"], "https://[::1]:5"), (["0.0.0.0"], "https://127.0.0.1:5"),
                                           (["10.1.2.3"], None)])
def test_the_address_is_a_loopback_literal_or_there_is_none(addresses, url):
    one = entrance.Entrance([], 5, type("Found", (), {"fingerprint": "x"}))
    one.addresses = addresses
    assert one.local_url() == url


# ---- unlock ---------------------------------------------------------------------------------------------------------------------------

def test_unlock_goes_to_the_entrance_and_its_key_opens_a_page(serve):      # noqa: F811
    """Nothing listens at the page's own address here, so the answer can only have come through the entrance."""
    served = serve()
    data = connect.unlock(str(state_dir_of_served(served)))
    assert data["port"] == _record(served)["port"] != served.port, "the page's port: there the key is pasted"
    reply = served.app.test_client().post("/api/v1/agent/owner", json={"key": data["key"]}, headers={"Sec-Fetch-Site": "same-origin"})
    assert reply.status_code == 200, reply.text


def test_a_relay_that_passes_the_bytes_on_reads_nothing(serve):      # noqa: F811
    served, seen = serve(), []
    listener = socket.create_server(("127.0.0.1", 0))

    def pump(source, sink):
        try:
            while data := source.recv(65536):
                seen.append(data)
                sink.sendall(data)
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def relay():
        while True:
            try:
                near, _ = listener.accept()
            except OSError:
                return
            far = socket.create_connection(("127.0.0.1", served.port))
            for pair in ((near, far), (far, near)):
                threading.Thread(target=pump, args=pair, daemon=True).start()
    threading.Thread(target=relay, daemon=True).start()
    _change(served, entrance=f"https://127.0.0.1:{listener.getsockname()[1]}")
    data = connect.unlock(str(state_dir_of_served(served)))
    listener.shutdown(socket.SHUT_RDWR)
    listener.close()
    passed = b"".join(seen)
    assert len(passed) > 1000
    for word in (data["key"], _record(served)["instance"], "nonce", "proof", "/api/v1/agent"):
        assert word.encode() not in passed, word


def test_a_door_with_another_key_gets_no_byte_of_a_request(serve, door, tmp_path):      # noqa: F811
    served = serve()
    other = door(certificate(tmp_path, None, None))
    _change(served, entrance=f"https://127.0.0.1:{other.port}")
    with pytest.raises(local.LocalError, match="^This is not the AnnZarro that wrote the file. Nothing was sent.$"):
        connect.unlock(str(state_dir_of_served(served)))
    other.close()
    assert other.got == [b""]


def test_a_refusal_at_the_entrance_is_said_as_one(serve):      # noqa: F811
    """AnnZarro's own key answered, so it is the AnnZarro of the run file, whatever kept it from an answer."""
    served = serve()
    folder, run = state_dir_of_served(served), _record(served)
    session = local.LocalSession(local.read_run_file(str(folder)))
    os.unlink(folder / "run" / f"agent-{run['instance']}.json")
    with pytest.raises(local.LocalError) as refused:
        session.verify_server()
    assert str(refused.value) == (f"AnnZarro at `{run['entrance']}` refused the first question (status 404). Its log says why. "
                                  "Your proof was not sent.")


def test_the_second_connection_is_to_the_same_key_or_gets_nothing(door, tmp_path):
    """Between hello and unlock another program took the port: the proof for unlock is not for it."""
    ours, theirs = certificate(tmp_path, None, None, "ours"), certificate(tmp_path, None, None, "theirs")
    other = door(ours, theirs, answer=_says_hello)
    with pytest.raises(local.LocalError, match="not the AnnZarro that wrote the file"):
        connect.unlock(_run_to(tmp_path, 9, other.port, _key_of(ours)))
    other.close()
    assert len(other.got) == 2 and b"local/hello" in other.got[0] and other.got[1] == b""


def test_the_right_key_without_the_run_secret_gets_no_proof(door, tmp_path):
    """A copy of AnnZarro's folder holds its key. The secret of this run is asked for as before."""
    ours = certificate(tmp_path, None, None)
    other = door(ours, answer=lambda request: _says_hello(request, bytes(32)))
    with pytest.raises(local.LocalError, match="not the AnnZarro that wrote the file"):
        connect.unlock(_run_to(tmp_path, 9, other.port, _key_of(ours)))
    other.close()
    assert len(other.got) == 1 and b"local/unlock" not in other.got[0]


def test_the_apps_request_token_is_not_sent_to_the_entrance(door, tmp_path):
    ours = certificate(tmp_path, None, None)
    other = door(ours, answer=_says_hello)
    state = _run_to(tmp_path, 9, other.port, _key_of(ours), request_token="a-token-of-the-app")
    assert local.read_run_file(state).request_token == "a-token-of-the-app"
    with pytest.raises(local.LocalError, match="no unlock key"):
        connect.unlock(state)
    other.close()
    assert len(other.got) == 2 and not any(b"a-token-of-the-app" in got or b"X-AnnZarro-Token" in got for got in other.got)


def _tls12(context):
    context.maximum_version = ssl.TLSVersion.TLSv1_2


def test_a_door_without_tls_1_3_gets_nothing(door, tmp_path):
    ours = certificate(tmp_path, None, None)
    other = door(ours, change=_tls12)
    with pytest.raises(local.LocalError, match=r"did not agree to protection version 1 \(TLS error\)"):       # it was not even offered
        connect.unlock(_run_to(tmp_path, 9, other.port, _key_of(ours)))
    other.close()
    assert not any(other.got)


def test_a_door_with_another_suite_gets_nothing(door, tmp_path, monkeypatch):
    """This Python cannot limit the offer, so what was agreed is looked at."""
    ours = certificate(tmp_path, None, None)
    other = door(ours)
    monkeypatch.setattr(transport.version1, "SUITE", "TLS_CHACHA20_POLY1305_SHA256")
    with pytest.raises(local.LocalError, match="the cipher suite or the key exchange"):
        connect.unlock(_run_to(tmp_path, 9, other.port, _key_of(ours)))
    other.close()
    assert other.got == [b""]


def test_where_cryptography_cannot_be_loaded_the_sentence_says_so(door, tmp_path, monkeypatch):
    ours = certificate(tmp_path, None, None)
    other, key = door(ours), _key_of(ours)
    monkeypatch.setitem(sys.modules, "cryptography.x509", None)
    with pytest.raises(local.LocalError, match="`cryptography` cannot be loaded here"):
        connect.unlock(_run_to(tmp_path, 9, other.port, key))
    other.close()
    assert other.got == [b""]


def test_a_door_that_closes_at_once_is_tried_three_times(door, tmp_path, monkeypatch):
    other, paused = door(), []
    monkeypatch.setattr(transport.time, "sleep", paused.append)
    with pytest.raises(local.LocalError, match="^AnnZarro's agent door is busy. Try again in a minute.$"):
        connect.unlock(_run_to(tmp_path, 9, other.port, _key_of(certificate(tmp_path, None, None))))
    assert other.tries == 3 and paused == list(transport.BUSY_PAUSES_S)


KEY = "AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV"


@pytest.mark.parametrize("url,key", [("https://127.0.0.1:9", None), (None, KEY), ("http://127.0.0.1:9", KEY), ("https://192.0.2.7:9", KEY),
                                     ("https://localhost:9", KEY), ("https://127.0.0.1:9/x", KEY), ("https://127.0.0.1:9", KEY[:-1] + "W"),
                                     ("https://127.0.0.1:9", "AZA1-3R2D-ZG3B-9E67-MV38-RBPH-V47C-EXM4-FFN6-99A6-KEXC-JK"),
                                     (7, KEY), ("https://127.0.0.1:9", 7), ("https://[", KEY)])
def test_a_run_file_with_a_damaged_entrance_is_refused_and_the_page_is_not_asked(tmp_path, url, key):
    """Taking the page's address in its place would turn a damaged line into an unencrypted connection."""
    stub = StubAnnZarro()
    try:
        path = write_run(tmp_path / "state", stub)
        path.write_text(json.dumps({**json.loads(path.read_text()), "entrance": url, "server_key": key}))
        with pytest.raises(local.LocalError, match="names an address this command does not trust"):
            connect.unlock(str(tmp_path / "state"))
        assert stub.requests == []
    finally:
        stub.stop()


# ---- what stays ----------------------------------------------------------------------------------------------------------------------

def test_connect_local_is_still_at_the_page_until_pairing_goes_there(tmp_path):
    """It answers with a token, and the entrance takes none."""
    stub = StubAnnZarro()
    try:
        state = _run_to(tmp_path, stub.port, 9, KEY)
        assert connect.connect_local(state, "Claude", home=str(tmp_path / "home"))["status"] == "pending"
        assert tokens.load(INSTANCE, str(tmp_path / "home"))["url"] == f"http://127.0.0.1:{stub.port}"
    finally:
        stub.stop()


def test_the_bridge_is_still_at_the_page_until_mcp_goes_to_the_entrance(tmp_path):
    """Its token is for the page's side, and it goes on using the connection on which the server proved itself."""
    stub = StubAnnZarro()
    try:
        state = _run_to(tmp_path, stub.port, 9, KEY)
        record = {"url": f"http://127.0.0.1:{stub.port}", "instance": INSTANCE, "token": stub.token, "grant": "g1"}
        bridge = mcp_stdio.Forwarder(record, env={}, state_dir=state)
        assert bridge.forward({"jsonrpc": "2.0", "id": 1, "method": "ping"})["result"] == {"echo": "ping"}
        assert stub.paths() == ["/api/v1/agent/local/hello", "/mcp"]
    finally:
        stub.stop()


def test_an_annzarro_without_an_entrance_is_asked_as_before(tmp_path):
    stub = StubAnnZarro()
    try:
        write_run(tmp_path / "state", stub)
        assert connect.unlock(str(tmp_path / "state"))["key"] == "K" * 32
        assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/unlock"]
    finally:
        stub.stop()
