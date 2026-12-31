"""T16 of contract 0.10.0, the helper's half that ``test_key_ways.py`` leaves: somebody between the agent's computer and the page's port adds
every header name there is, ends the TLS of a real site, gives the answer of another question, or says that the name is not known. What the
helper prints and what it keeps is what it would be without them."""
import base64
import functools
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from waitress.server import create_server

from annzarro.agent import keys, messages, signed, wire
from annzarro.agent.bridge import key_connect, page_port, records, sentences
from annzarro.server.agent import store
from annzarro.tests.agent.bridge import key_world
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import CODE, INITIALIZE, REPO, WHOAMI
from annzarro.tests.agent.bridge.stub import make_ca
from annzarro.tests.server.test_agent_signed_fields import ANSWER_HEADERS, REQUEST_HEADERS, names, value_for

UNKNOWN_HOST = signed.Raw(403, [("Content-Type", "application/json")], json.dumps({"error": "unknown_host", "message": "MARKER"}).encode())


@pytest.fixture
def way(monkeypatch):
    """``way.change``: what lies between the helper and the page's port, ``change(method, path, headers, body, send)``; None: nothing."""
    real, between = page_port.sender, SimpleNamespace(change=None)

    def sender(*args, **kwargs):
        send = real(*args, **kwargs)
        return lambda *asked, **to: between.change(*asked, lambda *what: send(*what, **to)) if between.change else send(*asked, **to)
    monkeypatch.setattr(page_port, "sender", sender)
    return between


def _added(of_the_message):
    return [(name, value_for(name)) for name in names(of_the_message.values())]


# ---- headers of somebody else --------------------------------------------------------------------------------------------------------

def test_two_hundred_header_names_added_both_ways_change_neither_output_nor_record(site, way, monkeypatch):      # noqa: F811
    """Each step runs twice from the same files, without and with them: what is printed and what is kept is the same, byte for byte."""
    to_requests, to_answers, added = _added(REQUEST_HEADERS), _added(ANSWER_HEADERS), []
    assert len(to_requests) >= 200 and len(to_answers) >= 200
    now = time.time()
    monkeypatch.setattr(key_connect, "time", SimpleNamespace(time=lambda: now))
    folder, copy = records.agents_dir(site.home), site.folder / "copy"

    def add(method, path, headers, body, send):
        held = {name.lower() for name in headers}
        raw = send(method, path, {**headers, **{name: value for name, value in to_requests if name.lower() not in held}}, body)
        held = {name.lower() for name, _ in raw.headers}
        more = [(name, value) for name, value in to_answers if name.lower() not in held]
        added.append((path.partition("?")[0], len(more)))
        return signed.Raw(raw.status, [*more[::2], *raw.headers, *more[1::2]], raw.body)

    def kept():
        return {path.name: path.read_bytes() for path in folder.iterdir() if path.suffix != ".lock"}

    def both(step):
        """``(what it gave, what is kept)`` without them, after the same with them gave the same."""
        shutil.rmtree(copy, ignore_errors=True)
        shutil.copytree(folder, copy)
        found = []
        for change in (add, None):
            shutil.rmtree(folder)
            shutil.copytree(copy, folder)
            way.change, count = change, len(added)
            found.append((json.dumps(step()), kept()))
            assert (len(added) > count) == (change is not None)
        assert found[0][0] == found[1][0]
        assert found[0][1] == found[1][1]
        return found[1]

    text = site.prompt(port=0)
    code = site.code(text)
    assert code in both(lambda: site.connect(text))[0], "a request that waits"
    site.paste(code)
    said, files = both(lambda: site.connect(text))
    assert "Connected as 'Agent A'" in said and "Not encrypted (http)" in said and [n for n in files if n.endswith("Agent A.json".lower().replace(" ", "-"))]
    assert "Already connected" in both(lambda: site.connect(text))[0]
    assert "a.zarr" in both(lambda: site.whoami())[0]
    assert sentences.MOVED_UP not in both(lambda: site.mcp().forward(INITIALIZE))[0]
    assert {path for path, _ in added} == {wire.HELLO_PATH, wire.COLLECT_PATH, wire.MCP_PATH, wire.GUIDE_PATH}
    row = site.row()
    assert (row["way"], row["name"]) == ("http", "Agent A") and not {"next_server_key"} & {k for k, v in site.found().record.items() if v}


# ---- a site whose proxy ends TLS ------------------------------------------------------------------------------------------------------

class Proxy:
    """A proxy on this computer that holds a site's certificate and speaks plain http to AnnZarro, with the headers such a proxy adds.
    ``out(head, body)`` and ``back(head, body)`` may give others in their place; ``seen`` is every pair it could read."""

    def __init__(self, cert, key, port):
        self.to, self.out, self.back, self.seen = port, None, None, []
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(cert, key)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(sock,), daemon=True).start()

    def _one(self, sock):
        try:
            sock.settimeout(60)
            with self.tls.wrap_socket(sock, server_side=True) as inside:
                asked = _message(inside)
                if not asked:
                    return
                head, body = self.out(*asked) if self.out else asked
                answer = self.carry(head, body)
                self.seen.append((*asked, *answer))
                inside.sendall(_whole(*(self.back(*answer) if self.back else answer)))
        except OSError:
            pass

    def carry(self, head, body):
        """AnnZarro's answer ``(head, body)`` to this request, as it comes through a site's proxy."""
        first, _, rest = head.partition(b"\r\n")
        more = b"X-Forwarded-For: 192.0.2.7\r\nX-Forwarded-Proto: https\r\nX-Forwarded-Host: 127.0.0.1\r\nConnection: close\r\n"
        with socket.create_connection(("127.0.0.1", self.to), timeout=60) as to:
            to.sendall(_whole(first + b"\r\n" + more + rest, body))
            return _message(to)

    def close(self):
        self.listener.close()


def _message(sock):
    """``(head, body)`` of one HTTP message, by its ``Content-Length`` or up to the end; None where nothing came."""
    data = b""
    while b"\r\n\r\n" not in data:
        more = sock.recv(65536)
        if not more:
            return None
        data += more
    head, _, body = data.partition(b"\r\n\r\n")
    length = re.search(rb"(?im)^content-length: *(\d+)", head)
    while length is None and not head.startswith((b"GET ", b"DELETE ")) or length and len(body) < int(length.group(1)):
        more = sock.recv(65536)
        if not more:
            break
        body += more
    return head, body


def _whole(head, body):
    """The message with the length its body has now."""
    if body or re.search(rb"(?im)^content-length:", head):
        head = re.sub(rb"(?im)^content-length:[^\r]*\r?\n?", b"", head + b"\r\n").rstrip(b"\r\n") + b"\r\nContent-Length: " + str(len(body)).encode()
    return head + b"\r\n\r\n" + body


@pytest.fixture
def behind(make, monkeypatch, tmp_path):      # noqa: F811
    """A site that counts one proxy (``server.proxy_count``), and that proxy in front of it. Its server hands the proxy's headers on, as
    gunicorn does; waitress takes them away unless it is told."""
    monkeypatch.setattr(key_world, "make_world", functools.partial(key_world.make_world, proxy_count=1))
    site = make()      # noqa: F811
    site.tab.headers.update({"X-Forwarded-For": "192.0.2.8", "X-Forwarded-Proto": "https"})          # the user's page comes through it too
    served = create_server(site.app, host="127.0.0.1", port=0, threads=4, clear_untrusted_proxy_headers=False)
    threading.Thread(target=served.run, daemon=True).start()
    ca, cert, key = make_ca(tmp_path)
    proxy = Proxy(cert, key, served.effective_port)
    yield site, proxy, ca
    proxy.close()
    served.close()


def test_behind_a_real_proxy_that_ends_tls_the_agent_works_and_what_is_changed_there_is_refused(behind):
    """With the helper as the program an agent starts, which is told the site's own authority."""
    site, proxy, ca = behind      # noqa: F811
    address = f"https://127.0.0.1:{proxy.port}"
    env = {name: value for name, value in os.environ.items() if not name.startswith("ANNZARRO_") and not name.lower().endswith("_proxy")}
    env.update(PYTHONPATH=REPO, ANNZARRO_AGENT_HOME=site.home, HOME=str(site.folder))

    def helper(*args, stdin=""):
        out = subprocess.run([sys.executable, "-m", "annzarro.cli", *args, "--name", "Agent A"], input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=60,
                             env=env, cwd=site.folder)
        return out.stdout or out.stderr

    def connect():
        return helper("agent", "connect", address, text, "--ca", ca)

    def call():
        told = json.loads(helper("mcp", "--connect", address, stdin=json.dumps(WHOAMI) + "\n"))
        return told["error"]["message"] if "error" in told else told["result"]["structuredContent"]

    def kept():
        return {name: data for name, (data, _) in site.files().items()}

    # it reads
    text = site.prompt(port=0)
    said = connect()
    assert "This connection goes through the site's https: the site can read it." in said and CODE.search(said), said
    site.paste(CODE.search(said).group())
    said = connect()
    assert said.startswith("Connected as 'Agent A'") and "Through the site's https" in said, said
    plain, files = call(), kept()
    assert plain["datasets"] == ["a.zarr"] and site.row()["way"] == "https"
    calls = [(head, body, answer) for head, body, _, answer in proxy.seen if head.startswith(b"POST /mcp ")]
    assert b'"whoami"' in calls[-1][1] and b"a.zarr" in calls[-1][2], "the site can read what is asked and answered"
    secret = [line.encode() for name, data in files.items() if name.endswith(".key") for line in data.decode().splitlines()[1:-1]]
    assert secret and not [part for part in secret for one in proxy.seen if part in b"".join(one)]
    assert proxy.carry(*calls[-1][:2])[0].split()[1] == b"401", "and cannot ask it again"
    # it adds
    more = b"".join(f"\r\n{name}: {value}".encode() for name, value in _added(REQUEST_HEADERS) if not name.lower().startswith(("x-forwarded", "connection", "expect")))
    answered = b"".join(f"\r\n{name}: {value}".encode() for name, value in _added(ANSWER_HEADERS)[:60])
    proxy.out, proxy.back = lambda head, body: (head + more, body), lambda head, body: (head + answered, body)
    assert call() == plain and kept() == files
    # it changes a question, then an answer
    done = []
    proxy.out, proxy.back = lambda head, body: (head, body.replace(b"whoami", b"whoamI")), lambda head, body: done.append(head) or (head, body)
    assert call() == sentences.something_answered(401).text
    refused = [answered for head, _, answered, _ in proxy.seen if head.startswith(b"POST /mcp ")][-1]
    assert refused.split()[1] == b"401" and kept() == files, "the changed question is refused; only a public hello follows, to name the reason"
    proxy.out, proxy.back = None, lambda head, body: (head, body.replace(b"a.zarr", b"b.zarr"))
    assert call() == sentences.something_answered(200).text and kept() == files
    # it is as before
    proxy.back = None
    assert call() == plain and kept() == files


# ---- answers that are not this agent's ---------------------------------------------------------------------------------------------------

def _collect_of_a_stranger(site, asked, send):      # noqa: F811
    """AnnZarro's true answer to a question of somebody else's key, with the agent's nonce and for an invitation that nobody has."""
    key, said = keys.new_key(), json.loads(asked)
    instance, invite = site.found().files.instance, "ABCDEFGHJKMNPQRS"
    signature = keys.sign(key, messages.collect_message(said["door"], said["way"], instance, invite, said["nonce"], said["name"]))
    body = {**said, "invite": invite, "key": base64.b64encode(keys.spki(key.public_key())).decode("ascii"), "signature": signature}
    return send("POST", wire.COLLECT_PATH, {"Accept-Encoding": "identity"}, json.dumps(body).encode())


@pytest.mark.parametrize("by", ["connect", "mcp"])
def test_the_answer_to_a_strangers_question_with_the_agents_nonce_leaves_the_request_waiting(site, way, by):      # noqa: F811
    text = site.prompt(port=0)
    code, given = site.code(text), []

    def swap(method, path, headers, body, send):
        if path != wire.COLLECT_PATH:
            return send(method, path, headers, body)
        given.append(_collect_of_a_stranger(site, body, send))
        return given[-1]
    way.change, before = swap, site.files()
    said = site.connect(text)[0] if by == "connect" else site.whoami()
    assert [(raw.status, json.loads(raw.body)) for raw in given] == [(200, {"status": "invitation_ended"})], "a true answer, which would end the request"
    assert site.files() == before
    assert said.startswith(sentences.something_answered(200).text), said
    way.change = None
    site.paste(code)
    assert site.connect(text)[0].startswith("Connected as 'Agent A'") and site.whoami()["datasets"] == ["a.zarr"]


def test_an_agent_whose_row_is_gone_is_told_so_by_the_helper_on_the_signed_way(site):      # noqa: F811
    site.connected(port=0)
    running, files = site.mcp(), site.files()
    assert site.whoami(fw=running)["datasets"] == ["a.zarr"]
    store.update(site.app.config, lambda data: data["grants"].pop(site.found().record["grant"]))
    for agent in (running, site.mcp()):
        assert site.whoami(fw=agent) == sentences.UNKNOWN.text
    assert site.files() == files


@pytest.mark.parametrize("where, by", [("every question", "mcp"), ("the collect alone", "mcp"), ("the collect alone", "connect")])
def test_a_name_that_is_not_known_leaves_a_request_waiting_and_the_next_call_is_answered(site, way, by, where):      # noqa: F811
    """``connect`` at ``hello`` is in ``test_key_ways.py``. The refusal is not signed, so somebody on the way can give it as well."""
    text = site.prompt(port=0)
    code, before = site.code(text), site.files()
    way.change = lambda method, path, headers, body, send: UNKNOWN_HOST if where == "every question" or path == wire.COLLECT_PATH else send(method, path, headers, body)
    said = site.connect(text)[0] if by == "connect" else site.whoami()
    assert said.startswith(sentences.unknown_host(site.address, asked_only=where == "every question").text) and "MARKER" not in said, said
    assert ("Nothing was sent." in said) == (where == "every question"), "a question for the request was sent"
    assert site.files() == before
    way.change = None
    site.paste(code)
    if by == "connect":
        assert site.connect(text)[0].startswith("Connected as 'Agent A'")
    assert site.whoami()["datasets"] == ["a.zarr"]
