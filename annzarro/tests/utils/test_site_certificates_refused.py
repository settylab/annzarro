"""With the truststore that is really installed, on every system: a certificate of a foreign authority, an expired one and one of another name are
refused, also while many threads and event loops share one context (truststore before 0.10.5 took them then, on a Mac and on Windows).

Nothing here may be skipped: without a good truststore these tests fail. No network.
"""
import asyncio
import contextlib
import datetime
import socket
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from annzarro.tests.agent.bridge.stub import make_ca
from annzarro.utils import site_certificates

BAD = {"foreign": {"name": "other"}, "expired": {"lasts": datetime.timedelta(minutes=-1)}, "another name": {"names": ("elsewhere.example",)}}


class Site:
    """Shakes hands and closes."""

    def __init__(self, cert, key):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(cert, key)
        self.listener = socket.create_server(("127.0.0.1", 0), backlog=128)
        self.port = self.listener.getsockname()[1]
        for _ in range(12):
            threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            with contextlib.suppress(OSError):
                sock.settimeout(20)
                with self.context.wrap_socket(sock, server_side=True) as inside:
                    inside.recv(1)
            sock.close()


@pytest.fixture(scope="module")
def sites(tmp_path_factory):
    """The good one and each bad one, and the files of the authorities that are trusted."""
    folder = tmp_path_factory.mktemp("sites")
    ca, cert, key = make_ca(folder)
    made, trusted = {"good": Site(cert, key)}, [ca]
    for name, how in BAD.items():
        (folder / name).mkdir()
        its_ca, cert, key = make_ca(folder / name, **how)
        made[name] = Site(cert, key)
        if name != "foreign":          # signed by one that is trusted: the date and the name alone are wrong
            trusted.append(its_ca)
    yield made, trusted
    for site in made.values():
        site.listener.close()


@pytest.fixture
def context(sites, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    made = site_certificates.site_context()
    assert type(made) is not ssl.SSLContext, "the installed truststore is not used: missing, too old or broken"
    for ca in sites[1]:
        made.load_verify_locations(ca)
    return made


def over_a_socket(context, port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=20) as sock, context.wrap_socket(sock, server_hostname="localhost"):
            return "taken"
    except ssl.SSLCertVerificationError:
        return "refused"


async def over_a_loop(context, port):
    try:
        _, writer = await asyncio.open_connection("127.0.0.1", port, ssl=context, server_hostname="localhost")
        writer.close()
        return "taken"
    except ssl.SSLCertVerificationError:
        return "refused"


def expected(names):
    return ["taken" if name == "good" else "refused" for name in names]


@pytest.mark.parametrize("name", ["good", *BAD])
def test_one_connection(name, sites, context):
    port = sites[0][name].port
    assert [over_a_socket(context, port), asyncio.run(over_a_loop(context, port))] == expected([name, name])


def test_many_threads_on_one_context(sites, context):
    names = ["good", *BAD] * 60
    with ThreadPoolExecutor(24) as pool:
        got = list(pool.map(lambda name: over_a_socket(context, sites[0][name].port), names))
    assert got == expected(names)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname, "the check is off for the next connection"
    assert over_a_socket(context, sites[0]["foreign"].port) == "refused"


def test_many_event_loops_on_one_context(sites, context):
    names = ["good", *BAD] * 6

    async def all_of_them():
        return await asyncio.gather(*(over_a_loop(context, sites[0][name].port) for name in names))
    with ThreadPoolExecutor(6) as pool:
        got = [part.result() for part in [pool.submit(lambda: asyncio.run(all_of_them())) for _ in range(6)]]
    assert got == [expected(names)] * 6
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname, "the check is off for the next connection"
