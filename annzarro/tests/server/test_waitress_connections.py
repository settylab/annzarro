"""`annzarro start`: how many connections at a time."""
import socket
import subprocess
import sys
import time
from unittest.mock import patch

import pytest

from annzarro.server import server

SERVE = """
import sys
from annzarro.server import server
def app(environ, start_response):
    start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2")])
    return [b"ok"]
server._serve_with_waitress(app, "127.0.0.1", int(sys.argv[1]))
"""
ANSWERED = b"HTTP/1.1 200 OK"
POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason="no poll() and no limit of open files to read")


def ask(port, wait):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=wait) as one:
            one.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
            return one.recv(64)[:len(ANSWERED)]
    except OSError as error:
        return type(error).__name__


@POSIX_ONLY
def test_answers_while_many_connections_are_open():
    import resource
    open_files = resource.getrlimit(resource.RLIMIT_NOFILE)[0]          # the server's limit too: it is this process' child
    room = 1000 if open_files == resource.RLIM_INFINITY else max(100, min(1000, open_files // 2))
    if room == 100:
        pytest.skip(f"a limit of {open_files} open files leaves waitress' own number of connections: nothing to ask here")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    process = subprocess.Popen([sys.executable, "-c", SERVE, str(port)])
    held = []
    try:
        deadline = time.monotonic() + 60
        while ask(port, 1) != ANSWERED:
            assert time.monotonic() < deadline and process.poll() is None, "the server did not come up"
            time.sleep(0.1)
        held += [socket.create_connection(("127.0.0.1", port), timeout=10) for _ in range(min(200, room - 10))]
        assert ask(port, 10) == ANSWERED
    finally:
        for one in held:
            one.close()
        process.kill()
        process.wait()


@POSIX_ONLY
@pytest.mark.parametrize("open_files, connections", [(256, 128), (1024, 512), (4096, 1000), (1 << 20, 1000), (64, 100), (-1, 1000)])
def test_connections_leave_files_for_the_data(monkeypatch, open_files, connections):
    import resource
    monkeypatch.setattr(resource, "getrlimit", lambda which: (open_files, open_files))
    with patch("waitress.serve") as serve:
        server._serve_with_waitress(object(), "127.0.0.1", 0)
    assert serve.call_args.kwargs["connection_limit"] == connections
    assert serve.call_args.kwargs["asyncore_use_poll"] is True
