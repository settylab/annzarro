"""An agent on the signed way for the tests: the client's own library (``annzarro.agent.signed``) over a relay the test can change."""
import json

from annzarro.agent import keys, messages, signed
from annzarro.server.agent import identity
from annzarro.tests.server.agent_keys import Agent, Tab, world

ELSEWHERE = "192.0.2.7"
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}


class Way:
    """What lies between the agent and the page's port. ``out(method, path, headers, body)`` changes a request, ``back(raw)`` an answer;
    ``seen`` is what a reader of the way has: every request and answer as it left its maker."""

    def __init__(self, app, scheme="http"):
        self.app, self.scheme, self.out, self.back, self.seen = app, scheme, None, None, []

    def carry(self, method, path, headers, body):
        reply = self.app.test_client().open(path, method=method, data=body, headers=list(headers), base_url=f"{self.scheme}://192.0.2.1:8000",
                                            environ_overrides={"REMOTE_ADDR": ELSEWHERE})
        return signed.Raw(reply.status_code, list(reply.headers.items()), reply.get_data())

    def __call__(self, method, path, headers, body):
        sent = (method, path, list(headers.items()), body)
        raw = self.carry(*(self.out(*sent) if self.out else sent))
        self.seen.append((sent, raw))
        return self.back(raw) if self.back else raw


class Signer(Agent):
    """An agent whose only way is the page's port."""

    def __init__(self, app, name="Agent A", **way):
        super().__init__(app, name)
        self.way = Way(app, **way)
        self.side = signed.SignedWay(self.way, identity.read(app.config).fingerprint, key=self.key)

    def ask_to_collect(self, invite=""):
        told = self.side.collect(self.name, invite)
        if told.get("status") == "allowed":
            self.side.grant = told["grant"]
        return told

    def call(self, message=CALL):
        return self.side.request("POST", "/mcp", json.dumps(message).encode(), "application/json")

    def made(self, message=CALL, nonce=None):
        """A whole signed request as ``Way.carry`` takes it, not sent: ``(request, the signed message, its nonce)``."""
        body = json.dumps(message).encode()
        kept, caught = self.side._send, []
        if nonce:
            self.side._nonces.insert(0, (float("inf"), nonce))

        def stop(method, path, headers, sent):
            if path != "/mcp":
                return kept(method, path, headers, sent)
            caught.append((method, path, list(headers.items()), sent))
            raise signed.NotSent()
        self.side._send = stop
        try:
            self.side.request("POST", "/mcp", body, "application/json")
        except signed.NotSent:
            pass
        finally:
            self.side._send = kept
        request, = caught
        said = {name: dict(request[2]).get(header, "") for name, header in messages.HEADERS[messages.REQUEST].items()}
        signed_message = messages.signed(messages.REQUEST, {**said, "door": self.side.door, "way": "page", "method": "POST", "path": "/mcp",
                                                            "body-hash": messages.digest(body)})
        return request, signed_message, said["nonce"]


def joined(app, tab, name="Agent A", **way):
    """An agent that was pasted in ``tab`` and collected on the signed way."""
    agent, invite = Signer(app, name, **way), tab.prompt()
    assert tab.paste(agent.code(invite)).status_code == 200
    told = agent.ask_to_collect(invite)
    assert told["status"] == "allowed", told
    return agent


def foreign_signature(message):
    return keys.sign(keys.new_key(), message)


__all__ = ["CALL", "ELSEWHERE", "Signer", "Tab", "Way", "foreign_signature", "joined", "world"]
