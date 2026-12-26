"""The agent's certificate goes to AnnZarro and to nobody else: what another program at the encrypted door's address receives."""
import socket
import ssl
import threading
import time

import pytest
from cryptography import x509

from annzarro.agent import keys, version1
from annzarro.agent.bridge import transport
from annzarro.server.agent import certificates, identity, key_grants
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)

PURPOSE = x509.ExtendedKeyUsage


class Far:
    """A program with this certificate, which asks for the agent's. ``got``: for each connection whether one came, and the bytes after it."""

    def __init__(self, authority, certificate, key, folder):
        (folder / "far.pem").write_bytes(keys.to_pem(key) + certificate)
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        version1.restrict(self.context)
        self.context.num_tickets = 0            # as AnnZarro's own: one sent to a client that has left can end the handshake as failed on Windows
        self.context.load_cert_chain(folder / "far.pem")
        self.context.verify_mode = ssl.CERT_OPTIONAL
        self.context.load_verify_locations(authority)
        self.listener, self.got = socket.create_server(("127.0.0.1", 0)), []
        self.listener.settimeout(0.1)
        self.port, self.ended = self.listener.getsockname()[1], False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.ended:
            try:
                raw = self.listener.accept()[0]
            except TimeoutError:
                continue
            raw.settimeout(10)
            certificate, data = None, b""
            try:
                with self.context.wrap_socket(raw, server_side=True) as sock:
                    certificate = sock.getpeercert(True)
                    data = sock.recv(65536)
            except OSError:
                pass
            self.got.append((bool(certificate), data))

    def close(self):
        self.ended = True
        self.thread.join(15)
        self.listener.close()


def _neighbour(site):      # noqa: F811
    """The certificate and the key of another agent that this AnnZarro allowed."""
    key = keys.new_key()
    return certificates.issue(site.app.config, key_grants.key_of(keys.spki(key.public_key())), "b" * 16, time.time() + 86400).encode(), key


def _stranger(site):      # noqa: F811
    """A key of its own in a certificate that looks like AnnZarro's."""
    key = keys.new_key()
    return identity._certificate(key, site.found().files.instance), key


@pytest.mark.parametrize("who", ["a stranger", "a neighbour", "a neighbour without the purpose line"])
def test_another_program_at_the_doors_address_receives_no_certificate_and_no_byte(site, tmp_path, monkeypatch, who):      # noqa: F811
    site.connected()
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    if who.endswith("purpose line"):                    # the control: this far end does receive one where nothing stops it
        real = x509.CertificateBuilder.add_extension
        monkeypatch.setattr(x509.CertificateBuilder, "add_extension",
                            lambda self, extension, critical: self if isinstance(extension, PURPOSE) else real(self, extension, critical))
    far = Far(identity.read(site.app.config).certificate_file, *(_stranger if who == "a stranger" else _neighbour)(site), tmp_path)
    fw.side.url = f"https://127.0.0.1:{far.port}"
    told = site.whoami(fw=fw)
    far.close()
    assert isinstance(told, str) and "whoami" not in told
    assert [data for _, data in far.got] == [b""] * len(far.got), "no request, whoever it is"
    if who.endswith("purpose line"):
        assert far.got[0][0], "the control"
    else:
        assert far.got and len(far.got) <= 3 and not any(came for came, _ in far.got), far.got


def test_annzarros_key_in_a_new_certificate_is_learned_once_and_the_call_is_done(site, monkeypatch):      # noqa: F811
    site.connected()
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    found = identity.read(site.app.config)
    before = fw.side._shown
    other = identity._certificate(keys.from_pem(found.key_file.read_bytes()), site.found().files.instance)
    fw.side._shown = ssl.PEM_cert_to_DER_cert(other.decode())
    assert fw.side._shown != before
    opened, real = [], transport.wrap_version1
    monkeypatch.setattr(transport, "wrap_version1", lambda *a, **k: opened.append(bool(k["certificate"])) or real(*a, **k))
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    assert opened == [True, False, True] and fw.side._shown == before
    opened.clear()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"] and opened == [True]


def test_a_certificate_is_never_shown_without_annzarros_own():
    with pytest.raises(ValueError):
        transport.wrap_version1(None, transport.parse_url("https://h"), "key", certificate=("c", "k"))
