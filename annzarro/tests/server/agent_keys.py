"""An agent with a key, and pages that say which they are, for the tests of pairing by request code (contract 0.10.0, section 6).

Requests come as the entrance hands them to the application (``listeners.ENTRANCE``, ``listeners.PEER_CERT``); its sockets have their own
tests in ``test_agent_entrance.py``."""
import base64
import hashlib
import ssl
from urllib.parse import quote

import pytest

from annzarro.agent import fingerprint, keys, messages, wire
from annzarro.server import listeners
from annzarro.server.agent import collect, grants, identity, instance
from annzarro.tests.server.agent_helpers import Page, make_world

API = "/api/v1/agent/"
START = 1_800_000_000.0


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def on(self, seconds):
        self.now += seconds


class Tab(Page):
    """A page with its id and its load, which asks for its state as a page does."""
    opened = None      # the dataset it has open, which it says with every request for its state

    def __init__(self, app, page, user=None, load=None):
        super().__init__(app, user)
        self.page, self.load = page * 16, load * 16 if load else "0" + page * 15          # two ids, as in a browser: a level carries the load's

    def state(self, **kw):
        return self.get(f"state?page={self.page}&load={self.load}{f'&open={quote(self.opened)}' if self.opened else ''}", **kw)

    def put(self, path, body, **kw):
        """A page sends a view of what it has open, and has said so before."""
        if path == "view" and body.get("page") == self.load and body["dataset"] != self.opened:
            self.opened = body["dataset"]
            self.state()
        return super().put(path, body, **kw)

    def poll(self):
        return self.state().get_json()

    def row(self, gid):
        return next((g for g in self.poll()["grants"] if g["id"] == gid), None)

    def prompt(self):
        """The 16 characters of the invitation in this page's prompt."""
        reply = self.post("prompt")
        assert reply.status_code == 200, reply.get_data()
        return fingerprint.read_connect_string(reply.get_json()["connect"])[1]

    def paste(self, code, version=None, **more):
        body = {"request": code, "page": self.page, "datasets": ["a.zarr"], "see_view": True, "replaces": None, **more}
        return self.post("requests", {**body, "version": self.poll()["version"] if version is None else version})

    def bye(self, load=None, **more):
        return self.post(f"pages/{self.page}/bye", {"load": load or self.load, **more})

    def use_here(self, gid, version=None):
        rows = {r["id"]: r["version"] for key in ("grants", "requests") for r in self.poll()[key]}
        return self.post(f"grants/{gid}/page", {"page": self.page, "version": version or rows.get(gid)})


class Agent:
    """What the helper does, in a few lines: a key, a request code, ``collect``, and calls with the certificate it got."""

    def __init__(self, app, name="Agent A"):
        self.app, self.name, self.key, self.certificate = app, name, keys.new_key(), None
        self.spki = keys.spki(self.key.public_key())

    def code(self, invite):
        return messages.request_code(invite, self.spki)

    def ask(self, method, path, certified=True, **kw):
        shown = ssl.PEM_cert_to_DER_cert(self.certificate) if certified and self.certificate else None
        return self.app.test_client().open(path, method=method, environ_overrides={
            listeners.ENTRANCE: True, listeners.PEER_CERT: shown, "REMOTE_ADDR": "127.0.0.1"}, **kw)

    def hello(self, **kw):
        return self.ask("GET", wire.HELLO_PATH, **kw).get_json()

    def body(self, invite="", **change):
        """A signed ``collect``; ``signed_...`` changes what is signed and not what is said."""
        said = {"door": identity.read(self.app.config).fingerprint, "way": wire.WAY_ENTRANCE, "instance": instance.instance_id(self.app.config),
                "invite": invite, "nonce": change.pop("nonce", None) or self.hello(certified=False)["nonce"], "name": self.name}
        signed = {**said, **{k[7:]: v for k, v in change.items() if k.startswith("signed_")}}
        signature = keys.sign(self.key, messages.collect_message(signed["door"], signed["way"], signed["instance"], signed["invite"],
                                                                 signed["nonce"], signed["name"]))
        del said["instance"]
        return {"key": base64.b64encode(self.spki).decode(), **said, "signature": signature,
                **{k: v for k, v in change.items() if not k.startswith("signed_")}}

    def collect(self, invite="", **change):
        reply = self.ask("POST", wire.COLLECT_PATH, certified=False, json=self.body(invite, **change))
        told = reply.get_json()
        if told.get("status") == "allowed":
            self.certificate = told["certificate"]
        return told

    def tool(self, name, **arguments):
        """``(HTTP status, the code of the refusal or None)``."""
        reply = self.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        told = reply.get_json()
        if reply.status_code != 200:
            return reply.status_code, told.get("error")
        content = told["result"]["structuredContent"]
        return 200, content.get("error") if told["result"].get("isError") else None


def world(tmp_path, monkeypatch, **config):
    app = make_world(tmp_path, **config)
    identity.prepare(app.config, instance.instance_id(app.config))
    clock = Clock()
    monkeypatch.setattr(grants, "clock", clock)
    monkeypatch.setattr(collect, "HOLD_S", 0)
    return app, clock


def connected(app, tab, name="Agent A", **more):
    """``(agent, grant id, invitation)`` of an agent that was pasted in ``tab`` and has collected."""
    agent, invite = Agent(app, name), tab.prompt()
    reply = tab.paste(agent.code(invite), **more)
    assert reply.status_code == 200, reply.get_data()
    told = agent.collect(invite)
    assert told["status"] == "allowed", told
    return agent, told["grant"], invite


class Visitor(Tab):
    """A page of a visitor (``agent.visitors``): its proof is the secret it asked for, or ``secret``, another page's of the same browser."""

    def __init__(self, app, page, secret=None, load=None):
        self.app, self.user, self.client = app, None, app.test_client()
        self.page, self.load = page * 16, load * 16 if load else "0" + page * 15
        if secret is None:
            reply = self.client.post(f"{API}visitor")
            assert reply.status_code == 200, reply.get_data()
            secret = reply.get_json()["visitor"]
        self.secret, self.headers = secret, {wire.VISITOR_HEADER: secret}

    @property
    def key(self):
        return grants.VISITOR + hashlib.sha256(self.secret.encode()).hexdigest()[:16]
