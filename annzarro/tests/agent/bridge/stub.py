"""Test doubles for the bridge: a test CA, a stub AnnZarro server, a stub HTTP proxy and a stub SOCKS5 server.

The stub speaks only the routes the bridge calls (``hello``, ``pair``, ``local/*``, ``/mcp``), records every request
it receives (so a test can assert that a code, a proof or a token was *not* sent) and can be switched into the
shapes the check table names: a sign-in wall, a server without AnnZarro, agents off, a copied instance id without
the secret. Addresses, ids and secrets are synthetic.
"""
from __future__ import annotations

import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import ssl
import threading
from annzarro.utils import process
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718"
OTHER_INSTANCE = "a81b00000000000000000000000000ff"
SECRET = bytes(range(32))
CODE = "K7QF-2MXD-9HRT-W4PC"


def make_ca(tmp_path, names=("localhost", "stub.example"), name="ca", with_ip=True):
    """A test CA and a server certificate it signed. Returns (ca_pem, cert_pem, key_pem, leaf_sha256)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = datetime.datetime.now(datetime.timezone.utc)

    def subject(cn):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])

    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_cert = (x509.CertificateBuilder().subject_name(subject("Test CA " + name)).issuer_name(subject("Test CA " + name))
               .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=1))
               .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
               .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
               .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    sans = [x509.DNSName(n) for n in names] + ([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))] if with_ip else [])
    cert = (x509.CertificateBuilder().subject_name(subject(names[0])).issuer_name(ca_cert.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName(sans), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    paths = []
    for stem, data in (("ca", ca_cert.public_bytes(serialization.Encoding.PEM)),
                       ("cert", cert.public_bytes(serialization.Encoding.PEM)),
                       ("key", key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption()))):
        p = tmp_path / f"{name}-{stem}.pem"
        p.write_bytes(data)
        paths.append(str(p))
    return (*paths, hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest())


def write_run(state, stub, secret=SECRET, instance=INSTANCE, pid=None, mode=0o600, dir_mode=0o700, url=None, request_token=None, machine=True, host="node01"):
    """The run file of amendment 4 in ``state`` (a pathlib directory), naming ``stub``'s port."""
    run = state / "run"
    run.mkdir(parents=True, exist_ok=True)
    os.chmod(run, dir_mode)
    path = run / f"agent-{instance}.json"
    path.write_text(json.dumps({"instance": instance, "url": url or f"http://127.0.0.1:{stub.port}", "port": stub.port,
                                "pid": os.getpid() if pid is None else pid, "started": "2030-01-01T00:00:00Z",
                                "secret": secret.hex(), **({"request_token": request_token} if request_token else {}),
                                **({"machine": process.machine_id() if machine is True else machine, "host": host} if machine else {})}))
    os.chmod(path, mode)
    return path


def grant_proof(token, instance, grant, nonce):
    """What a real server answers to ``prove`` (amendment 5): HMAC(K, "grant\0" + instance + "\0" + grant + "\0" + nonce)."""
    k = hmac.new(token.encode(), b"annzarro server proof v1", hashlib.sha256).digest()
    return hmac.new(k, b"\0".join(x.encode() for x in ("grant", instance, grant, nonce)), hashlib.sha256).hexdigest()


def client_proof(secret, instance, sn, purpose):
    return hmac.new(secret, b"\0".join(s.encode() for s in ("client", instance, sn, purpose)), hashlib.sha256).hexdigest()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status, body=None, headers=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if raw is None and body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method):
        s = self.server.stub
        body = self._read()
        s.requests.append({"method": method, "path": self.path, "body": body, "headers": dict(self.headers)})
        path = self.path
        if s.require_token and self.headers.get("X-AnnZarro-Token") != s.require_token:
            return self._send(403, raw=b"forbidden\n", headers={"Content-Type": "text/plain"})
        if s.mode == "wall":
            return self._send(302, headers={"Location": s.wall_location})
        if s.mode == "plain":
            return self._send(200, raw=b"<html>hello</html>", headers={"Content-Type": "text/html"})
        if s.mode == "off":
            return self._send(404, {"error": "not_found"})
        if not path.startswith(s.prefix):
            return self._send(404, {"error": "not_found"})
        path = path[len(s.prefix):]
        hdr = {"X-AnnZarro-Instance": s.header_instance or s.instance}
        if path == "/api/v1/agent/hello" and method == "GET":
            return self._send(200, {"annzarro": True, "instance": s.instance, "mcp": s.prefix + "/mcp",
                                    "pairing": s.pairing, "protocol": 1,
                                    **({"transport": s.transport} if s.transport else {}),
                                    **({"transport_reason": s.why} if s.why else {})}, hdr)
        if path == "/api/v1/agent/pair" and method == "POST":
            req = json.loads(body or b"{}")
            if s.pair_429 > 0:  # a flood on loopback: refused before the code is looked at (M2-CONTRACT 3h item 7)
                s.pair_429 -= 1
                return self._send(429, {"error": "rate_limited"}, dict(hdr, **{"Retry-After": s.retry_after}))
            if s.pair_error:
                return self._send(403, {"error": s.pair_error}, hdr)
            if req.get("code") != CODE:
                return self._send(403, {"error": "bad_code"}, hdr)
            return self._send(200, {"token": s.token, "grant": "g1", "instance": s.pair_instance or s.instance,
                                    "status": "pending",
                                    **({"transport": s.transport} if s.transport and not s.pair_without_transport else {}),
                                    **({"transport_reason": s.why} if s.why else {})}, hdr)
        if path == "/api/v1/agent/local/hello" and method == "POST":
            req = json.loads(body or b"{}")
            sn = s.next_nonce()
            s.issued.add(sn)
            key = s.secret if s.secret is not None else bytes(32)
            ident = s.proof_instance or s.instance
            proof = hmac.new(key, b"\0".join(x.encode() for x in ("server", ident, req["nonce"])), hashlib.sha256).hexdigest()
            return self._send(200, {"instance": s.instance, "nonce": sn, "proof": proof}, hdr)
        if path in ("/api/v1/agent/local/unlock", "/api/v1/agent/local/connect") and method == "POST":
            req = json.loads(body or b"{}")
            purpose = "unlock" if path.endswith("unlock") else "connect"
            sn = req.get("nonce")
            if sn not in s.issued or not hmac.compare_digest(
                    str(req.get("proof")), client_proof(SECRET, s.instance, str(sn), purpose)):
                return self._send(403, {"error": "bad_proof"}, hdr)
            s.issued.discard(sn)  # single use
            if purpose == "unlock":
                return self._send(200, {"key": "K" * 32, "expires": "2030-01-01T00:00:00Z"}, hdr)
            return self._send(200, {"token": s.token, "grant": "g2", "instance": s.instance, "status": "pending"}, hdr)
        if path == "/api/v1/agent/prove" and method == "POST":
            req = json.loads(body or b"{}")
            token = s.token if s.knows_token else "azagt_" + "Z" * 43
            return self._send(200, {"instance": s.instance, "proof": grant_proof(token, s.instance, str(req.get("grant")),
                                                                                  str(req.get("nonce")))}, hdr)
        if path == "/mcp" and method == "POST":
            if s.drop_mcp:
                self.close_connection = True
                return
            if s.mcp_error:
                return self._send(403, {"error": s.mcp_error, **({"reason": s.why} if s.why else {})}, hdr)
            if self.headers.get("Authorization") != f"Bearer {s.token}":
                return self._send(401, {"error": "unauthorized"}, hdr)
            msg = json.loads(body)
            hdr = dict(hdr, **({"Connection": "close"} if s.close_mcp else {}))
            if "id" not in msg:
                return self._send(202, raw=b"", headers=hdr)
            if s.mcp is not None:
                result = s.mcp(msg)
                if result is not None:
                    return self._send(200, {"jsonrpc": "2.0", "id": msg["id"], **result}, hdr)
            return self._send(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {"echo": msg.get("method")}}, hdr)
        return self._send(404, {"error": "not_found"}, hdr)


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True

    def handle_error(self, request, client_address):  # a refused TLS handshake is a test's point, not noise
        pass


class StubAnnZarro:
    """``mode``: annzarro | wall | plain | off. ``secret`` None = a server that copied the instance id but lacks the secret."""

    def __init__(self, tls=None, instance=INSTANCE, mode="annzarro", pairing="open", prefix="", secret=SECRET, port=0):
        self.instance, self.mode, self.pairing, self.prefix, self.secret = instance, mode, pairing, prefix, secret
        self.header_instance = self.pair_instance = self.proof_instance = None
        self.transport = None  # ``hello``'s and ``pair``'s ``transport``, where set
        self.why = None  # ``transport_reason`` in ``hello`` and ``pair``, ``reason`` in a refusal
        self.pair_without_transport = False  # something on the path takes ``transport`` out of the ``pair`` answer
        self.knows_token = True  # False: a copy of the id that answers ``prove`` without the token's key
        self.pair_429 = 0  # answer this many ``pair`` requests 429 first
        self.retry_after = "2"
        self.pair_error = None  # an ``error`` word to answer ``pair`` with, status 403
        self.mcp_error = None  # an ``error`` word to answer /mcp with, status 403
        self.drop_mcp = False  # read an /mcp request and hang up without an answer
        self.close_mcp = False  # answer /mcp with ``Connection: close``
        self.mcp = None       # a test's own answer to a JSON-RPC message: fn(msg) -> {"result": ...} | {"error": ...} | None (the echo)
        self.wall_location = "https://login.sso.example/signin"
        self.token = "azagt_" + "T" * 43
        self.require_token = None  # the desktop app's guard: any request without this X-AnnZarro-Token is answered 403
        self.requests: list = []
        self.issued: set = set()
        self._n = 0
        self.httpd = _Server(("127.0.0.1", port), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.stub = self
        if tls:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(tls[0], tls[1])
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.scheme = "https" if tls else "http"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def next_nonce(self):
        self._n += 1
        return f"{self._n:032x}"

    @property
    def url(self):
        return f"{self.scheme}://localhost:{self.port}{self.prefix}"

    def paths(self):
        return [r["path"] for r in self.requests]

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class StubProxy:
    """An HTTP proxy that answers CONNECT by tunnelling every name to ``backend_port`` on loopback."""

    def __init__(self, backend_port, status=200):
        self.backend_port, self.status, self.connects = backend_port, status, []
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(5)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _one(self, c):
        head = b""
        while b"\r\n\r\n" not in head:
            d = c.recv(4096)
            if not d:
                return
            head += d
        self.connects.append(head.split(b"\r\n")[0].decode())
        if self.status != 200:
            c.sendall(f"HTTP/1.1 {self.status} No\r\nContent-Length: 0\r\n\r\n".encode())
            c.close()
            return
        up = socket.create_connection(("127.0.0.1", self.backend_port))
        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        for a, b in ((c, up), (up, c)):
            threading.Thread(target=_pipe, args=(a, b), daemon=True).start()

    def stop(self):
        self.srv.close()


def _pipe(a, b):
    try:
        while True:
            d = a.recv(65536)
            if not d:
                break
            b.sendall(d)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class StubSocks5:
    """A SOCKS5 server that, by ``refuse``, either refuses every CONNECT (reply 5) or tunnels it to ``backend_port``."""

    def __init__(self, backend_port=None, refuse=True):
        self.backend_port, self.refuse, self.requests = backend_port, refuse, []
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(5)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _one(self, c):
        try:
            c.recv(262)
            c.sendall(b"\x05\x00")
            req = c.recv(262)
            if req[3] == 3:
                self.requests.append(req[5:5 + req[4]].decode())
            else:
                self.requests.append("ip")
            if self.refuse:
                c.sendall(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")
                c.close()
                return
            up = socket.create_connection(("127.0.0.1", self.backend_port))
            c.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
            for a, b in ((c, up), (up, c)):
                threading.Thread(target=_pipe, args=(a, b), daemon=True).start()
        except OSError:
            pass

    def stop(self):
        self.srv.close()
