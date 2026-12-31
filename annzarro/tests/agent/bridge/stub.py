"""Test doubles for the helper: a test CA, a stub AnnZarro at its entrance for agents, a stub HTTP proxy and a stub SOCKS5 server.

The stub speaks only the routes of ``--local`` that answer one question (``local/hello``, ``local/unlock``), over TLS with a key of its own, and
records every request it receives, so a test can assert that a proof was *not* sent. Addresses, ids and secrets are synthetic.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from annzarro.agent import fingerprint, keys, wire

INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718"
OTHER_INSTANCE = "a81b00000000000000000000000000ff"
SECRET = bytes(range(32))
PAGE_PORT = 41523          # where the run file says the page is: nothing of the helper dials it


def make_ca(tmp_path, names=("localhost", "stub.example"), name="ca", with_ip=True, lasts=datetime.timedelta(days=1), asks=None, says_server=True):
    """A test CA and a server certificate it signed, good for ``lasts`` from now. ``asks``: the http address it names for its issuer and for
    whether it was revoked. ``says_server``: it carries the mark of a server's certificate. Returns (ca_pem, cert_pem, key_pem)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import AuthorityInformationAccessOID, ExtendedKeyUsageOID, NameOID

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
            .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + lasts)
            .add_extension(x509.SubjectAlternativeName(sans), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False))
    if says_server:          # a Mac's own check takes no other
        cert = cert.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    if asks:
        where = x509.UniformResourceIdentifier(asks)
        cert = cert.add_extension(x509.AuthorityInformationAccess([x509.AccessDescription(kind, where) for kind in (
            AuthorityInformationAccessOID.OCSP, AuthorityInformationAccessOID.CA_ISSUERS)]), critical=False)
    cert = cert.sign(ca_key, hashes.SHA256())
    paths = []
    for stem, data in (("ca", ca_cert.public_bytes(serialization.Encoding.PEM)),
                       ("cert", cert.public_bytes(serialization.Encoding.PEM)),
                       ("key", key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption()))):
        p = tmp_path / f"{name}-{stem}.pem"
        p.write_bytes(data)
        paths.append(str(p))
    return tuple(paths)


def write_run(state, stub, secret=SECRET, instance=INSTANCE, pid=None, mode=0o600, dir_mode=0o700, host="node01", **fields):
    """The run file of amendment 4 in ``state`` (a pathlib directory), naming ``stub``'s entrance and key. ``fields`` replace what it says; None
    leaves the field out."""
    run = state / "run"
    run.mkdir(parents=True, exist_ok=True)
    os.chmod(run, dir_mode)
    path = run / f"agent-{instance}.json"
    said = {"instance": instance, "url": f"http://127.0.0.1:{PAGE_PORT}", "port": PAGE_PORT, "pid": os.getpid() if pid is None else pid,
            "started": "2030-01-01T00:00:00Z", "secret": secret.hex(), "host": host, "entrance": stub.address, "server_key": stub.key, "versions": [1], **fields}
    path.write_text(json.dumps({k: v for k, v in said.items() if v is not None}), encoding="utf-8")
    os.chmod(path, mode)
    return path


def client_proof(secret, instance, sn, purpose):
    return hmac.new(secret, b"\0".join(s.encode() for s in ("client", instance, sn, purpose)), hashlib.sha256).hexdigest()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")             # the entrance answers one request for each connection
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        s = self.server.stub
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        s.requests.append({"path": self.path, "body": body, "headers": dict(self.headers)})
        if s.off:
            return self._send(404, {"error": "not_found"})
        asked = json.loads(body)
        if self.path == wire.LOCAL_HELLO_PATH:
            sn = f"{len(s.requests):032x}"
            s.issued.add(sn)
            key = s.secret if s.secret is not None else bytes(32)
            told = b"\0".join(x.encode() for x in ("server", s.proof_instance or s.instance, asked["nonce"]))
            return self._send(200, {"instance": s.instance, "nonce": sn, "proof": hmac.new(key, told, hashlib.sha256).hexdigest()})
        if self.path == wire.LOCAL_UNLOCK_PATH:
            sn = asked.get("nonce")
            if sn not in s.issued or asked.get("proof") != client_proof(SECRET, s.instance, sn, "unlock"):
                return self._send(403, {"error": "bad_proof"})
            s.issued.discard(sn)                            # single use
            return self._send(200, {"key": "K" * 32, "expires": "2030-01-01T00:00:00Z"})
        return self._send(404, {"error": "not_found"})


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True

    def handle_error(self, request, client_address):  # a refused TLS handshake is a test's point, not noise
        pass


class StubAnnZarro:
    """``secret`` None: a server that has the key and the instance id, but lacks the secret of the run. ``off``: every answer is a 404."""

    def __init__(self, instance=INSTANCE, secret=SECRET):
        from annzarro.tests.server.test_agent_entrance import certificate
        self.instance, self.secret, self.proof_instance, self.off = instance, secret, None, False
        self.requests, self.issued = [], set()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        with tempfile.TemporaryDirectory() as folder:
            pem = Path(certificate(Path(folder), None, None))
            context.load_cert_chain(pem)
            text = pem.read_text(encoding="utf-8")
        self.key = fingerprint.of(keys.spki_of(ssl.PEM_cert_to_DER_cert(text[text.index("-----BEGIN CERT"):])), wire.SERVER_KEY_PREFIX)
        self.httpd = _Server(("127.0.0.1", 0), _Handler)
        self.httpd.daemon_threads, self.httpd.stub = True, self
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.address = f"https://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def paths(self):
        return [r["path"] for r in self.requests]

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@contextlib.contextmanager
def refusing_port():
    """A port at which nobody answers while the block runs: bound, so that no other program gets it, and not listening, so that a connection is refused."""
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        yield held.getsockname()[1]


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
