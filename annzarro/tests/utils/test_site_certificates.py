"""The certificate of a web site is judged as the computer judges it: by the certificates of its system, wherever a Python looks for them.

The Python here finds none (as uv's on macOS 26), and the system's file holds a test authority. Linux only: on a Mac and on Windows the
system itself is asked, which the CI does with a public site.
"""
import contextlib
import datetime
import functools
import http.server
import importlib
import json
import logging
import os
import socket
import ssl
import subprocess
import sys
import threading
import time

import pytest

from annzarro.agent.bridge import transport
from annzarro.headless import sources
from annzarro.server import update_check
from annzarro.tests.agent.bridge.stub import make_ca
from annzarro.utils import site_certificates

API = importlib.import_module("truststore._api")          # not an attribute of truststore
on_linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the certificates of a Linux system are a file")


@pytest.fixture
def no_roots(monkeypatch, tmp_path):
    """This Python finds no root certificate. ``no_roots(ca)``: the system has a file with that one, where this Python does not look."""
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "empty"))
    site_certificates.shared_site_context.cache_clear()          # made by a test before, with that test's certificates
    yield lambda ca: monkeypatch.setattr("truststore._openssl._CA_FILE_CANDIDATES", [ca])
    site_certificates.shared_site_context.cache_clear()


@pytest.fixture
def site(tmp_path):
    """``site(cert, key, folder)``: the address of an https server."""
    made = []

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    def start(cert, key, folder=tmp_path):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return f"https://localhost:{server.server_address[1]}"
    yield start
    for server in made:
        server.shutdown()
        server.server_close()


def ask_helper(address, tmp_path, monkeypatch):
    target = transport.parse_url(address)
    transport.wrap_tls(transport.connect_socket(target, None), target, None).close()


def ask_panel_set(address, tmp_path, monkeypatch):
    (tmp_path / "set.json").write_text("{}")
    assert sources._fetch(address + "/set.json")[0] == b"{}"


def ask_update(address, tmp_path, monkeypatch):
    (tmp_path / "pypi.json").write_text(json.dumps({"info": {"version": "99.0.0"}}))
    monkeypatch.setattr(update_check, "PYPI_URL", address + "/pypi.json")
    said = []
    monkeypatch.setattr(update_check.logger, "debug", lambda text, *values: said.append(text % values))
    if update_check.fetch_latest() != "99.0.0":
        raise OSError(said)


def ask_dataset(address, tmp_path, monkeypatch):
    pytest.importorskip("aiohttp")
    from annzarro.core import remote
    from annzarro.tests.integration.test_remote_http_store import _write_store
    if not (tmp_path / "web.zarr").exists():
        _write_store(tmp_path / "web.zarr")
    group = remote.open_remote_group(address + "/web.zarr", remote.RemotePolicy.from_config({"remote_stores": "allow"}, {}))
    assert group["X/data"][:].size


ASKS = pytest.mark.parametrize("ask", [ask_helper, ask_panel_set, ask_update, ask_dataset])


@on_linux
@ASKS
def test_a_site_the_system_trusts_is_trusted_where_python_finds_no_certificates(ask, no_roots, site, tmp_path, monkeypatch):
    ca, cert, key = make_ca(tmp_path)
    no_roots(ca)
    ask(site(cert, key), tmp_path, monkeypatch)


@on_linux
@ASKS
def test_a_site_of_another_authority_is_refused(ask, no_roots, site, tmp_path, monkeypatch):
    _, cert, key = make_ca(tmp_path)
    no_roots(make_ca(tmp_path, name="other")[0])
    with pytest.raises((transport.TlsFailed, OSError, RuntimeError, sources.InputError), match="(?i)certificate"):
        ask(site(cert, key), tmp_path, monkeypatch)


@on_linux
@pytest.mark.parametrize("how, why", [({"lasts": datetime.timedelta(minutes=-1)}, "certificate has expired"),
                                      ({"names": ("elsewhere.example",)}, "the certificate names another host")])
def test_a_trusted_authority_does_not_make_up_for_a_date_or_a_name(how, why, no_roots, site, tmp_path, monkeypatch):
    ca, cert, key = make_ca(tmp_path, **how)
    no_roots(ca)
    with pytest.raises(transport.TlsFailed) as refused:
        ask_helper(site(cert, key), tmp_path, monkeypatch)
    assert f"is not trusted here ({why})" in refused.value.message and "--ca" not in refused.value.message


@pytest.mark.parametrize("code, why", [(-67843, "issuer is not known"), (-67818, "has expired"), (-67602, "names another host"),
                                       (-67819, "not yet valid"), (-67820, "has been revoked"), (0x800B010C, "has been revoked"), (23, "has been revoked"),
                                       (0x800B0109, "issuer is not known"), (0x800B0101, "has expired"), (0x800B010F, "names another host")])
def test_what_a_mac_and_windows_find_is_said_in_the_same_words(code, why, monkeypatch):
    class Judge:
        def wrap_socket(self, sock, server_hostname):
            error = ssl.SSLCertVerificationError("no")
            error.verify_code = code
            raise error
    monkeypatch.setattr(transport, "make_context", lambda ca: Judge())
    with socket.socket() as sock, pytest.raises(transport.TlsFailed) as refused:
        transport.wrap_tls(sock, transport.parse_url("https://h.example"), None)
    assert why in refused.value.message and ("--ca" in refused.value.message) == ("issuer" in why)


def _odd(monkeypatch, how):
    def broken(self, *args, **more):
        raise RuntimeError("odd system")
    if how == "does not load":
        monkeypatch.setitem(sys.modules, "truststore", None)
    elif how == "no version":
        monkeypatch.delattr("truststore.__version__")
    elif how == "cannot make a context":
        monkeypatch.setattr("truststore.SSLContext.__init__", broken)
    elif how == "makes one that does not check":
        monkeypatch.setattr("truststore.SSLContext.check_hostname", False)
    else:
        monkeypatch.setattr("truststore.__version__", how)


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    for kept in (site_certificates._system_class, site_certificates._say_once, site_certificates.shared_site_context):
        kept.cache_clear()
    yield
    for kept in (site_certificates._system_class, site_certificates._say_once, site_certificates.shared_site_context):
        kept.cache_clear()


@pytest.mark.parametrize("how", ["0.10.4", "0.9", "nonsense", "", "no version", "does not load", "cannot make a context", "makes one that does not check"])
def test_whatever_is_odd_about_truststore_pythons_own_check_refuses(how, fresh, site, tmp_path, monkeypatch, caplog):
    """Before 0.10.5 threads that share a context could switch its check off."""
    _odd(monkeypatch, how)
    _, cert, key = make_ca(tmp_path)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            context = site_certificates.site_context()
            assert type(context) is ssl.SSLContext
            port = int(site(cert, key).rpartition(":")[2])
            with socket.create_connection(("127.0.0.1", port), timeout=20) as sock, pytest.raises(ssl.SSLCertVerificationError):
                context.wrap_socket(sock, server_hostname="localhost")
    assert len([r for r in caplog.records if "Python's is" in r.getMessage()]) == 1
    assert site_certificates.who_checks() == "Python's own check"


@pytest.mark.parametrize("version", ["0.10.5", "0.10.10", "1.0"])
def test_a_good_truststore_is_used_with_the_options_of_pythons_own(version, fresh, monkeypatch):
    monkeypatch.setattr("truststore.__version__", version)
    context, own = site_certificates.site_context(), ssl.create_default_context()
    assert type(context) is not ssl.SSLContext and version in site_certificates.who_checks()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert (context.verify_flags, context.options, context.minimum_version) == (own.verify_flags, own.options, own.minimum_version)


def test_ssl_stays_as_it_is_for_everybody_else_and_for_an_annzarro_known_by_its_key():
    code = """if True:
        import ssl
        own = ssl.SSLContext
        from annzarro.agent.bridge import transport
        from annzarro.core import remote
        from annzarro.headless import sources
        from annzarro.server import update_check
        transport.make_context(None), remote.RemotePolicy.from_config({}, {}).storage_options("https://h/x.zarr")
        assert ssl.SSLContext is own and own.__module__ == "ssl" and type(ssl.create_default_context()) is own
        class Seen(Exception):
            pass
        def look(context):
            raise Seen(type(context))
        transport.version1.restrict = look
        try:
            transport.wrap_version1(None, transport.parse_url("https://h"), "key")
        except Seen as seen:
            assert seen.args == (own,)
        else:
            raise SystemExit("no context was made")
    """
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=50)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("trusted", [True, False], ids=["trusted", "of an unknown issuer"])
def test_the_judgement_does_not_wait_long_for_an_address_that_never_answers(trusted, site, tmp_path, monkeypatch, capsys):
    """The system may ask the address that a certificate names (a Mac, Windows), and other reads of web datasets wait meanwhile. 30 s (chosen):
    what a site that falls silent may cost them already (``remote_read_timeout_s``). Of the unknown issuer, where the context is as the program
    makes it, also a second time and with a context of its own: does the system remember that nobody answered?"""
    def judge(context):
        silent.settimeout(0)
        sock = socket.create_connection(("127.0.0.1", port))
        began = time.monotonic()
        with contextlib.nullcontext() if trusted else pytest.raises(ssl.SSLCertVerificationError):
            context.wrap_socket(sock, server_hostname="localhost").close()
        took, asked = time.monotonic() - began, 0
        with contextlib.suppress(BlockingIOError):
            while True:
                silent.accept()[0].close()
                asked += 1
        return took, asked
    with socket.create_server(("127.0.0.1", 0)) as silent:          # it takes a connection and says nothing
        ca, cert, key = make_ca(tmp_path, asks=f"http://127.0.0.1:{silent.getsockname()[1]}/")
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
        context = site_certificates.site_context()
        assert type(context) is not ssl.SSLContext
        if trusted:
            context.load_verify_locations(ca)
        port = int(site(cert, key).rpartition(":")[2])
        judged = {"first": judge(context)}
        if not trusted:
            judged["again"] = judge(context)
            judged["again, a new context"] = judge(site_certificates.site_context())
    with capsys.disabled():
        for when, (took, asked) in judged.items():
            print(f"\n[certificate {'trusted' if trusted else 'refused'} on {sys.platform}, {when}: after {took:.2f} s; the silent address was asked {asked} times]")
    assert max(took for took, _ in judged.values()) < 30


@ASKS
def test_a_name_is_handed_to_the_judge_in_ascii(ask, site, tmp_path, monkeypatch):
    """A Mac's own check takes nothing else. Here the judge is asked for the name it was given."""
    ca, cert, key = make_ca(tmp_path, names=("xn--bcher-kva.example",))
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(API, "_verify_peercerts", lambda sock, server_hostname: judged.append(server_hostname))
    monkeypatch.setattr(API, "_configure_context", trusting(ca))
    resolve = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *more, **how: resolve("127.0.0.1", *more, **how))
    site_certificates.shared_site_context.cache_clear()
    judged = []
    try:
        ask(site(cert, key).replace("localhost", "bücher.example"), tmp_path, monkeypatch)
    finally:
        site_certificates.shared_site_context.cache_clear()
    assert set(judged) == {"xn--bcher-kva.example"}


def trusting(ca):
    @contextlib.contextmanager
    def configure(context):
        context.load_verify_locations(ca)
        yield
    return configure


def test_a_folder_named_for_openssl_is_followed_where_it_holds_something(tmp_path, monkeypatch):
    """A Mac's and Windows' own check do not look into it: who named it would lose a site, or the limit that it sets."""
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    (tmp_path / "empty").mkdir()
    (tmp_path / "certs").mkdir()
    (tmp_path / "certs" / "0123abcd.0").write_text("")
    for folders, own in ((["empty"], False), (["missing"], False), (["certs"], True), (["empty", "certs"], True)):
        monkeypatch.setenv("SSL_CERT_DIR", os.pathsep.join(str(tmp_path / name) for name in folders))
        assert (type(site_certificates.site_context()) is ssl.SSLContext) == own, folders


@pytest.mark.parametrize("given", ["--ca", "SSL_CERT_FILE"])
def test_who_gives_the_authoritys_file_is_not_bound_to_the_systems_rules(given, site, tmp_path, monkeypatch):
    """A lab's own certificate that does not say it is a server's: refused by a Mac's own check, whoever signed it."""
    ca, cert, key = make_ca(tmp_path, says_server=False)
    other_ca = make_ca(tmp_path, name="other")[0]
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    target = transport.parse_url(site(cert, key))
    for file, good in ((ca, True), (other_ca, False)):
        if given == "SSL_CERT_FILE":
            monkeypatch.setenv(given, file)
        named = file if given == "--ca" else None
        assert type(transport.make_context(named)) is ssl.SSLContext
        with contextlib.nullcontext() if good else pytest.raises(transport.TlsFailed, match="is not trusted here"):
            transport.wrap_tls(transport.connect_socket(target, None), target, named).close()
