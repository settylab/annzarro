"""``--host localhost`` on a machine whose hosts file names ``::1`` although it has no IPv6 loopback: the server starts on
the address there is."""
import errno
import socket

import pytest

from annzarro.server import listeners, server

#: stands in for the ``::1`` of a machine without one: a documentation address, which no machine can bind
GONE = "2001:db8::1"


@pytest.fixture
def no_ipv6_loopback(monkeypatch):
    real = socket.getaddrinfo

    def resolve(host, port, *args, **kwargs):
        if host != "localhost":
            return real(host, port, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", int(port or 0))),
                (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (GONE, int(port or 0), 0, 0))]
    monkeypatch.setattr(socket, "getaddrinfo", resolve)


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_a_start_on_localhost_serves_where_there_is_no_ipv6_loopback(no_ipv6_loopback, monkeypatch, tmp_path):
    served = []
    monkeypatch.setattr(server, "_serve_with_waitress", lambda app, host, port, *args, **kwargs: served.append(host))
    monkeypatch.setenv("ANNZARRO_HEADLESS", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    server.run_server(config={"auth_enabled": False, "agent": {"connections": False}}, host="localhost", port=_free_port(), data_dir=str(tmp_path),
                      no_browser=True)
    assert served == ["127.0.0.1"]


def test_a_host_that_can_be_served_whole_or_not_at_all_is_left_alone(no_ipv6_loopback, monkeypatch):
    assert listeners.servable("localhost") == "127.0.0.1"
    assert listeners.servable("127.0.0.1") == "127.0.0.1" and listeners.servable("0.0.0.0") == "0.0.0.0"
    assert listeners.servable(GONE) == GONE, "nothing of it can be served: the start fails and says so"
    assert listeners.servable("a..b") == "a..b", "no host name at all: left to the start to say"

    def taken(family, sockaddr):
        raise OSError(errno.EADDRINUSE, "Address already in use")
    monkeypatch.setattr(listeners, "_listen", taken)
    assert listeners.servable("localhost") == "localhost"
