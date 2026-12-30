"""A stand-in for the agent's side (contract 0.10.0, 6.3), for the tests of the page.

It is given the command of the page's prompt, as an agent would run it, and does over the real port what the helper does: it reads the connect
string, checks AnnZarro's key behind the port, prints a request code, and collects. The key, the codes and the signed texts are the helper's own
modules (``annzarro/agent``); only the steps are written here."""
import base64
import http.client
import json
import re
import shlex
import socket
import ssl
from urllib.parse import urlsplit

from annzarro.agent import fingerprint, keys, messages, wire
from annzarro.agent.bridge import local

COMMAND = re.compile(r"`(annzarro agent connect [^`]+)`")


class StandIn:
    def __init__(self, prompt, folder, name="Claude Code", key=None):
        words = shlex.split(COMMAND.search(prompt).group(1).replace("<a short name for yourself>", shlex.quote(name)))
        if words[3].startswith("http"):             # the form with one address before the string, which the helper takes too
            words[3:5] = [words[4], "--instance", "", "--at", words[3]]
        assert words[:3] == ["annzarro", "agent", "connect"] and words[4::2] == ["--instance", *["--at"] * (len(words[4::2]) - 2), "--name"] and words[-1] == name, words
        self.addresses, self.name = words[7:-1:2], name
        self.address = self.addresses[0]
        self.server_key, self.invitation, self.port = fingerprint.read_connect_string(words[3])
        self._own(folder, key)

    def _own(self, folder, key=None):
        self.key, self.folder, self.certificate, self.grant = key or keys.new_key(), folder, None, None
        self.spki = keys.spki(self.key.public_key())

    @classmethod
    def here(cls, state_dir, folder, name, key=None):
        """An agent of the user's own account, as with ``annzarro agent connect --local``: it asked, and waits for Allow. ``key``: that of one that asked before."""
        run = local.read_run_file(state_dir)
        self = cls.__new__(cls)
        self.address, self.name, self.server_key, self.invitation, self.port = run.entrance, name, run.server_key, "", urlsplit(run.entrance).port
        self._own(folder, key)
        with local.LocalSession(run) as session:
            session.verify_server()
            self.grant = session.connect_key(name, base64.b64encode(self.spki).decode())["grant"]
        return self

    @property
    def code(self):
        return messages.request_code(self.invitation, self.spki)

    def printed(self):
        """What the user sees of it in the agent's chat."""
        return f"Request code: {self.code}. Give the user this line."

    def ask(self, method, path, body=None):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE        # the key is compared below, no name is
        if self.certificate:
            context.load_cert_chain(self.certificate)
        host = urlsplit(self.address).hostname
        with context.wrap_socket(socket.create_connection((host, self.port), timeout=40)) as sock:
            from cryptography import x509
            shown = keys.spki(x509.load_der_x509_certificate(sock.getpeercert(binary_form=True)).public_key())
            assert fingerprint.matches(self.server_key, shown, wire.SERVER_KEY_PREFIX), "the key behind the port is the one of the prompt"
            text = b"" if body is None else json.dumps(body).encode()
            head = {"Host": host, "Content-Type": "application/json", "Content-Length": str(len(text))}
            sock.sendall(f"{method} {path} HTTP/1.1\r\n".encode() + b"".join(f"{k}: {v}\r\n".encode() for k, v in head.items()) + b"\r\n" + text)
            reply = http.client.HTTPResponse(sock, method=method)
            reply.begin()
            return json.loads(reply.read())

    def collect(self):
        """The server's answer; an allowed agent has its certificate from then on."""
        hello = self.ask("GET", wire.HELLO_PATH)
        signature = keys.sign(self.key, messages.collect_message(self.server_key, wire.WAY_ENTRANCE, hello["instance"], self.invitation, hello["nonce"], self.name))
        told = self.ask("POST", wire.COLLECT_PATH, {"key": base64.b64encode(self.spki).decode(), "door": self.server_key, "way": wire.WAY_ENTRANCE,
                                                    "invite": self.invitation, "nonce": hello["nonce"], "name": self.name, "signature": signature})
        if told.get("status") == "allowed":
            path = self.folder / f"{told['grant']}.pem"
            path.write_bytes(keys.to_pem(self.key) + told["certificate"].encode())
            self.certificate, self.grant = str(path), told["grant"]
        return told

    def tool(self, name, **arguments):
        return self.ask("POST", wire.MCP_PATH, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})["result"]


def connected(root, user, folder, name, page, datasets, see_view=False):
    """An agent of the page with the id ``page``, connected as with the prompt. ``user(method, path, body)``: a call of the user's page."""
    api = "/api/v1/agent"
    connect = user("POST", f"{api}/prompt", {})["connect"]
    agent = StandIn(f"`annzarro agent connect {root} {connect} --name <a short name for yourself>`", folder, name)
    version = user("GET", f"{api}/state?page={page}&load={page}", None)["version"]
    user("POST", f"{api}/requests", {"request": agent.code, "page": page, "datasets": datasets, "see_view": see_view, "replaces": None, "version": version})
    assert agent.collect()["status"] == "allowed"
    return agent


def takes_page(context, instance, page):
    """The first tab of this browser context is the page with the id ``page``: the tab's storage holds it as after a reload."""
    name = json.dumps(f"annzarro-agent-page:{instance}")
    context.add_init_script(f"if (!sessionStorage.getItem({name})) {{ sessionStorage.setItem({name}, {json.dumps(page)}); sessionStorage.setItem({name} + ':left', 'left'); }}")
