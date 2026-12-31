"""The helper's connections, step by step: name, connection, proxy, TLS. Each failure has its own sentence, and a site's certificate is always
verified."""
import socket
import ssl
import sys
import threading

import pytest

from annzarro.agent.bridge import transport
from annzarro.tests.agent.bridge.stub import StubAnnZarro, StubProxy, StubSocks5, make_ca, refusing_port


def dial(url, proxy=None, ca=None):
    """A connection as the page's port gets it: through the proxy, and with TLS where the address is https."""
    target = transport.parse_url(url)
    sock = transport.connect_socket(target, transport.parse_proxy(proxy) if proxy else None)
    return transport.wrap_tls(sock, target, ca) if target.scheme == "https" else sock


def refused(kind, url, **how):
    with pytest.raises(kind) as error:
        dial(url, **how)
    return error.value.message


class Echo:
    """Sends back the first line it is sent, over TLS where it has a certificate. ``got``: the lines."""

    def __init__(self, cert=None, key=None):
        self.got, self.context = [], None
        if cert:
            self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.context.load_cert_chain(cert, key)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            try:
                sock.settimeout(20)
                with self.context.wrap_socket(sock, server_side=True) if self.context else sock as inside:
                    line = inside.recv(100)
                    if line:
                        self.got.append(line)
                        inside.sendall(line)
            except OSError:
                pass


def talks(sock):
    with sock:
        sock.sendall(b"hello")
        return sock.recv(100) == b"hello"


@pytest.fixture
def echo():
    made = []

    def start(*args):
        made.append(Echo(*args))
        return made[-1]
    yield start
    for one in made:
        one.listener.close()


@pytest.fixture
def pki(tmp_path):
    ca, cert, key = make_ca(tmp_path)
    return {"ca": ca, "cert": cert, "key": key, "other_ca": make_ca(tmp_path, name="other")[0]}


# ---- name, connection, proxy -------------------------------------------------------------------------------------------------------------

def test_name_step_fails_first_with_its_sentence():
    assert refused(transport.NameFailed, "https://no-such-host.invalid/annzarro") == (
        "`no-such-host.invalid` does not resolve from this machine. It may be a name that exists only on the user's network.")


def test_connection_step_names_the_address():
    with refusing_port() as port:
        said = refused(transport.ConnectionFailed, f"http://127.0.0.1:{port}")
    assert said.startswith(f"Nothing answers at `127.0.0.1:{port}` from this machine")


def test_proxy_step_http_proxy_refusing_connection_is_the_proxys_sentence():
    with refusing_port() as port:
        said = refused(transport.ProxyFailed, "http://stub.example/", proxy=f"http://127.0.0.1:{port}")
    assert said.startswith(f"The proxy `http://127.0.0.1:{port}` did not accept the connection")


def test_proxy_step_http_proxy_answering_403_to_connect(echo):
    far = echo()
    proxy = StubProxy(far.port, status=403)
    assert "it answered 403" in refused(transport.ProxyFailed, "http://stub.example/", proxy=f"http://127.0.0.1:{proxy.port}")
    assert far.got == []


def test_proxy_credentials_never_appear_in_a_message():
    with refusing_port() as port:
        said = refused(transport.ProxyFailed, "http://stub.example/", proxy=f"http://alice:hunter2@127.0.0.1:{port}")
    assert "hunter2" not in said and "alice" not in said


def test_a_working_http_proxy_carries_the_connection(echo):
    far = echo()
    proxy = StubProxy(far.port)
    assert talks(dial(f"http://stub.example:{far.port}", proxy=f"http://127.0.0.1:{proxy.port}"))
    assert proxy.connects == [f"CONNECT stub.example:{far.port} HTTP/1.1"]


@pytest.mark.parametrize("env,expected", [
    ({"HTTPS_PROXY": "http://127.0.0.1:1"}, "http://127.0.0.1:1"),
    ({"https_proxy": "http://127.0.0.1:2"}, "http://127.0.0.1:2"),
    ({"ALL_PROXY": "socks5h://127.0.0.1:3"}, "socks5h://127.0.0.1:3"),
    ({"HTTPS_PROXY": "http://127.0.0.1:1", "ALL_PROXY": "socks5h://127.0.0.1:3"}, "http://127.0.0.1:1"),
    ({"HTTP_PROXY": "http://127.0.0.1:4"}, None),  # HTTP_PROXY is for http:// addresses only
    ({"HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": "lab.example.org"}, None),
    ({"HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": ".example.org"}, None),
])
def test_proxy_comes_from_the_environment(env, expected):
    t = transport.parse_url("https://lab.example.org/annzarro")
    p = transport.proxy_from_environment(t, env)
    assert (p.shown if p else None) == expected


def test_the_http_proxy_variable_serves_http_addresses():
    t = transport.parse_url("http://lab.example.org")
    assert transport.proxy_from_environment(t, {"HTTP_PROXY": "http://127.0.0.1:4"}).port == 4


def test_loopback_never_uses_an_environment_proxy_but_an_explicit_one_applies():
    t = transport.parse_url("http://127.0.0.1:8765")
    assert transport.proxy_from_environment(t, {"ALL_PROXY": "http://127.0.0.1:9"}) is None


def test_proxy_scheme_and_credentials_in_the_address():
    with pytest.raises(ValueError):
        transport.parse_proxy("ftp://x:1")
    with pytest.raises(ValueError):
        transport.parse_url("https://user:pw@host/")


def test_socks_missing_says_which_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "socks", None)  # an import of it raises ImportError
    said = refused(transport.ProxyFailed, "https://lab.example.org", proxy="socks5h://127.0.0.1:1080")
    assert "SOCKS support is not installed" in said and "annzarro[socks]" in said


def test_socks_refusal_is_a_proxy_failure_and_the_name_goes_to_the_proxy_for_socks5h():
    pytest.importorskip("socks")  # PySocks, the optional extra
    proxy = StubSocks5(refuse=True)
    said = refused(transport.ProxyFailed, "https://lab.example.org", proxy=f"socks5h://127.0.0.1:{proxy.port}")
    assert said.startswith(f"The proxy `socks5h://127.0.0.1:{proxy.port}` did not accept the connection")
    assert proxy.requests == ["lab.example.org"]  # socks5h: resolved by the proxy, not here


def test_socks_carries_the_connection_when_it_accepts(echo):
    pytest.importorskip("socks")
    far = echo()
    assert talks(dial(f"http://stub.example:{far.port}", proxy=f"socks5h://127.0.0.1:{StubSocks5(far.port, refuse=False).port}"))


# ---- a site's certificate ----------------------------------------------------------------------------------------------------------------

def test_tls_untrusted_certificate_says_not_to_turn_verification_off(echo, pki):
    far = echo(pki["cert"], pki["key"])
    said = refused(transport.TlsFailed, f"https://localhost:{far.port}")
    assert "is not trusted here (" in said and "Do not turn verification off" in said and "`--ca FILE`" in said and "--cert-sha256" not in said
    assert far.got == []


def test_tls_with_the_authority_file_passes(echo, pki):
    assert talks(dial(f"https://localhost:{echo(pki['cert'], pki['key']).port}", ca=pki["ca"]))


def test_tls_with_the_wrong_authority_file_fails(echo, pki):
    far = echo(pki["cert"], pki["key"])
    refused(transport.TlsFailed, f"https://localhost:{far.port}", ca=pki["other_ca"])
    assert far.got == []


def test_the_hostname_must_match_the_certificate(echo, tmp_path):
    ca, cert, key = make_ca(tmp_path, names=("somewhere.example",), name="named", with_ip=False)
    far = echo(cert, key)
    refused(transport.TlsFailed, f"https://127.0.0.1:{far.port}", ca=ca)
    assert far.got == []


def test_verification_is_never_off():
    context = transport.make_context(None)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_only_the_connection_to_a_known_key_looks_at_no_authority():
    import inspect
    text = inspect.getsource(transport)
    assert text.count("CERT_NONE") == text.count("check_hostname") == 1 and "CERT_NONE" in inspect.getsource(transport.wrap_version1)


# ---- a connection to the entrance --------------------------------------------------------------------------------------------------------

def test_the_transport_never_reopens_a_connection_that_ended():
    stub = StubAnnZarro()
    try:
        ask = ("POST", "/api/v1/agent/local/hello", b'{"nonce": "00"}')
        connection = transport.Connection(stub.address, stub.key)
        with pytest.raises(transport.ConnectionClosed):
            connection.request(*ask)  # never opened
        connection.open()
        assert connection.request(*ask).status == 200
        connection.close()
        with pytest.raises(transport.ConnectionClosed):
            connection.request(*ask)
        assert len(stub.requests) == 1
    finally:
        stub.stop()


def test_a_body_too_deep_to_parse_is_no_json_not_a_crash():
    assert transport.Answer(200, {}, b"[" * 100_000).json() is None
