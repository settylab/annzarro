"""On Windows the server takes its port for itself, whoever serves: waitress, or Werkzeug for TLS and ``--debug``."""
import errno
import os
import socket
import sys

import pytest
import waitress.server
import werkzeug._reloader
import werkzeug.serving

from annzarro.server import listeners, server

served_by = pytest.mark.parametrize("debug", [False, True], ids=["waitress", "werkzeug"])


def _start(monkeypatch, tmp_path, debug, port, look):
    """Start on ``port`` and call ``look`` with the listening socket in place of serving."""
    monkeypatch.setattr(waitress.server.TcpWSGIServer, "run", lambda self: look(self.socket))
    monkeypatch.setattr(werkzeug.serving.BaseWSGIServer, "serve_forever", lambda self, *args: look(self.socket))
    monkeypatch.setattr(werkzeug.serving.BaseWSGIServer, "server_bind", werkzeug.serving.BaseWSGIServer.server_bind)     # put back at the end
    monkeypatch.setattr(werkzeug._reloader, "run_with_reloader", lambda main, *args, **kwargs: main())
    monkeypatch.setenv("WERKZEUG_SERVER_FD", "")
    monkeypatch.setenv("ANNZARRO_HEADLESS", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    server.run_server(config={"auth_enabled": False, "agent": {"connections": False}, "debug": debug, "threads": 1}, host="127.0.0.1", port=port, data_dir=str(tmp_path), no_browser=True)


def _free_port():
    with socket.create_server(("127.0.0.1", 0)) as free:
        return free.getsockname()[1]


@pytest.fixture
def exclusive(monkeypatch):
    """The option only Windows has; elsewhere another one stands in for it."""
    if os.name != "nt":
        monkeypatch.setattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_KEEPALIVE, raising=False)
    return socket.SO_EXCLUSIVEADDRUSE


@served_by
def test_the_port_is_opened_with_the_option_for_it(debug, exclusive, monkeypatch, tmp_path):
    port, seen = _free_port(), []
    _start(monkeypatch, tmp_path, debug, port, lambda sock: seen.append((sock.getsockname()[1], sock.getsockopt(socket.SOL_SOCKET, exclusive) != 0)))
    assert seen == [(port, True)]


@served_by
@pytest.mark.parametrize("answer", [errno.EADDRINUSE, errno.EACCES])
def test_a_port_that_is_taken_is_said(answer, debug, exclusive, monkeypatch, tmp_path, capsys):
    """Windows has two answers for it."""
    class Taken(socket.socket):
        def bind(self, address):
            raise OSError(answer, "what Windows says")
    port = _free_port()
    monkeypatch.setattr(socket, "socket", Taken)
    with pytest.raises((OSError, SystemExit)) as ended:
        _start(monkeypatch, tmp_path, debug, port, lambda sock: pytest.fail("it serves"))
    assert "Address already in use" in str(ended.value) + capsys.readouterr().err


def test_an_address_keeps_the_number_of_its_interface(exclusive, monkeypatch):
    """A computer's own name can stand for one that is not complete without it."""
    address, opened = ("fe80::1", 8000, 0, 7), []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", address)])
    monkeypatch.setattr(listeners, "_listen", lambda family, sockaddr: opened.append(sockaddr) or socket.socket())
    monkeypatch.setattr("waitress.serve", lambda app, **kwargs: None)
    server._serve_with_waitress(object(), "this-computer", 8000)
    assert opened == [address]


def test_an_open_host_covers_the_loopback_address(exclusive, monkeypatch):
    """Windows refuses the loopback address beside it, to this program too."""
    monkeypatch.setattr(sys, "platform", "win32")
    sockets, declared = listeners.hold("0.0.0.0", _free_port())
    for sock in sockets:
        sock.close()
    assert declared["taken"] == [] and listeners.literal_for(declared) == "127.0.0.1"


@pytest.mark.skipif(os.name != "nt", reason="asks Windows itself")
@served_by
def test_windows_gives_the_port_to_nobody_else(debug, monkeypatch, tmp_path):
    seen = []

    def look(sock):
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with pytest.raises(OSError):
                other.bind(sock.getsockname())
        seen.append(True)
    _start(monkeypatch, tmp_path, debug, _free_port(), look)
    assert seen == [True]
