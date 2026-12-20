"""T16 of contract 0.10.0: a page of another name whose name leads to this computer. The browser takes it for the same site as AnnZarro's port,
so the page may ask anything and read every answer; only the name in ``Host`` says where it is from. Each of the five signed routes refuses a
true signed message under such a name, without a signature and without spending its nonce, and answers the same message under a name it knows.
In the desktop app's server, which asks every page for the app's token, and in an ordinary start.

A small proxy on this computer stands for the name: it passes every request to the one AnnZarro with ``Host`` as it came. It dials nothing else.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import socket
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent import fingerprint, keys, messages, signed, wire  # noqa: E402
from annzarro.tests.agent.bridge.prompt_world import WHOAMI, Started  # noqa: E402
from annzarro.tests.server.test_agent_desktop_start import APP  # noqa: E402

NAME, TOKEN = "other.example", "k" * 43
PAGE = b"<!doctype html><title>another page</title>"
# the browser's own rule about pages that ask this computer is off: the rule here is the server's, for browsers without one
ARGS = ["--no-sandbox", "--proxy-bypass-list=<-loopback>",
        "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,LocalNetworkAccessForWorkers"]
FETCH = """async ([method, path, headers, body]) => {
    const reply = await fetch(path, {method, headers, body: body === null ? undefined : body});
    return [reply.status, [...reply.headers.entries()], await reply.text()];
}"""


class Desktop(Started):
    """The server as the desktop app starts it: its page shows the app's token with every request."""

    @property
    def owner(self):
        return {**self._owner, "X-AnnZarro-Token": TOKEN}

    @owner.setter
    def owner(self, headers):
        self._owner = headers

    def _answers(self):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{self.address}/api/v1/config", headers={"X-AnnZarro-Token": TOKEN}), timeout=5) as reply:
                return reply.status == 200
        except OSError:
            return False


class Names:
    """The proxy of a browser for which every name is this computer. It serves ``/`` itself, the page of whoever holds the name, and passes the
    rest to ``port`` on loopback; what is meant for another port or for TLS is refused."""

    def __init__(self, port):
        self.to, self.hosts = port, []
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
            with sock:
                data = b""
                while b"\r\n\r\n" not in data:
                    more = sock.recv(65536)
                    if not more:
                        return
                    data += more
                head, _, body = data.partition(b"\r\n\r\n")
                first, *lines = head.decode("latin-1").split("\r\n")
                method, url, _ = first.split(" ")
                asked = urlsplit(url)
                if method == "CONNECT" or asked.port != self.to:
                    return sock.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                if asked.path in ("", "/"):
                    return sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(PAGE) + PAGE)
                length = next((int(line.split(":")[1]) for line in lines if line.lower().startswith("content-length:")), 0)
                while len(body) < length:
                    body += sock.recv(65536)
                kept = [line for line in lines if not line.lower().startswith(("connection:", "proxy-"))]
                self.hosts += [(asked.path, line.split(":", 1)[1].strip()) for line in kept if line.lower().startswith("host:")]
                path = asked.path + (f"?{asked.query}" if asked.query else "")
                with socket.create_connection(("127.0.0.1", self.to), timeout=60) as to:
                    to.sendall("\r\n".join([f"{method} {path} HTTP/1.1", *kept, "Connection: close", "", ""]).encode("latin-1") + body)
                    while more := to.recv(65536):
                        sock.sendall(more)
        except OSError:
            pass

    def close(self):
        self.listener.close()


def fetched(page):
    """The requests of the signed way, asked by ``page`` of its own site."""
    def send(method, path, headers, body):
        mine = {name: value for name, value in headers.items() if name.lower() != "accept-encoding"}       # the browser's to say
        status, answered, text = page.evaluate(FETCH, [method, path, mine, None if body is None else body.decode("ascii")])
        return signed.Raw(status, [tuple(pair) for pair in answered], text.encode("utf-8"))
    return send


class Agent:
    """An allowed agent on the signed way that can also make a true request and not send it."""

    def __init__(self, server, known):
        prompt = fingerprint.read_connect_string(server.prompt())
        self.known, self.kept, self.invite, self.key = known, None, prompt.invitation, keys.new_key()
        self.side = signed.SignedWay(self._send, prompt.fingerprint, key=self.key)
        self.side.hello()
        server.paste(messages.request_code(self.invite, keys.spki(self.key.public_key())))
        told = self.side.collect("Agent A", self.invite)
        assert told["status"] == "allowed", told
        self.side.grant = told["grant"]

    def _send(self, method, path, headers, body):
        if self.kept is not None and not path.startswith(f"{wire.HELLO_PATH}?challenge="):
            self.kept.append((method, path, headers, body))
            raise signed.NotSent()
        return self.known(method, path, headers, body)

    def made(self, ask):
        """What ``ask(side)`` would send."""
        self.kept = []
        try:
            ask(self.side)
        except signed.SignedWayError:
            pass
        (request,), self.kept = self.kept, None
        return request


def the_five(agent):
    """``{route: a true message}``, each with a nonce of its own."""
    return {
        "hello": ("GET", f"{wire.HELLO_PATH}?challenge={'0' * 32}", {}, None),
        "guide": agent.made(lambda side: side.request("GET", wire.GUIDE_PATH)),
        "collect": agent.made(lambda side: side.collect("Agent A", agent.invite)),
        "a call": agent.made(lambda side: side.request("POST", wire.MCP_PATH, json.dumps(WHOAMI).encode("ascii"), "application/json")),
        "the end of a session": agent.made(lambda side: side.request("DELETE", wire.MCP_PATH)),
    }


def files(server):
    return {str(path): path.read_bytes() for path in Path(server.state).rglob("*") if path.is_file() and path.suffix not in (".log", ".lock")}


def refused_there_and_answered_here(server, names, there, here):
    """``there`` and ``here`` send as the page of the other name and as one under a name AnnZarro knows."""
    asked = the_five(Agent(server, here))
    before = files(server)
    for what, request in asked.items():
        raw = there(*request)
        assert (raw.status, json.loads(raw.body)) == (403, {"error": "unknown_host"}), (what, raw)
        assert not [name for name, _ in raw.headers if name.lower().startswith("x-annzarro")], (what, raw.headers)
    assert files(server) == before
    assert [host for _, host in names.hosts[-5:]] == [f"{NAME}:{server.port}"] * 5, "the server got the other name"
    for what, request in asked.items():
        raw = here(*request)
        assert [name for name, _ in raw.headers if name.lower() == wire.SIGNATURE_HEADER.lower()], (what, raw)
        assert raw.status != 403 and b"nonce_refused" not in raw.body, (what, raw)
        if what == "a call":
            assert json.loads(raw.body)["result"]["structuredContent"]["datasets"] == ["a.zarr"]


@pytest.mark.parametrize("kind", ["the desktop app", "an ordinary start"])
def test_a_page_whose_name_leads_to_this_computer_gets_nothing_from_the_signed_routes(tmp_path, kind):
    server = Desktop(tmp_path / "s", **APP, ANNZARRO_REQUIRE_TOKEN=TOKEN) if kind == "the desktop app" else Started(tmp_path / "s")
    names = Names(server.port)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(proxy={"server": f"http://127.0.0.1:{names.port}", "bypass": ""}, args=ARGS)
            pages = []
            for host in (NAME, "127.0.0.1"):
                page = browser.new_page()
                page.goto(f"http://{host}:{server.port}/")
                assert page.title() == "another page" and page.evaluate("location.origin") == f"http://{host}:{server.port}"
                pages.append(fetched(page))
            refused_there_and_answered_here(server, names, *pages)
            browser.close()
    finally:
        names.close()
        server.stop()
