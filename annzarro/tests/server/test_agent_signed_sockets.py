"""The signed way through the servers AnnZarro runs under: waitress (``annzarro start``) and gunicorn with several workers (``annzarro
serve``), with the client's library on real connections and somebody on the way who sends raw bytes."""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

from annzarro.agent import fingerprint, signed, wire
from annzarro.agent.bridge import page_port
from annzarro.server.agent import identity, instance, nonces, owner
from annzarro.tests.server.agent_keys import Agent, Tab
from annzarro.tests.server.agent_helpers import make_world

CALL = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}).encode()
#: a server of several processes on the state folder of the test's own application
GUNICORN = """
import os
from annzarro.tests.server.agent_helpers import make_agent_app
from pathlib import Path
def application():
    return make_agent_app(Path(os.environ["WORLD"]))
"""


def made_world(tmp_path):
    app = make_world(tmp_path)
    identity.prepare(app.config, instance.instance_id(app.config))
    return app


def waitress_at(app):
    from waitress.server import create_server
    server = create_server(app, host="127.0.0.1", port=0, threads=4)
    threading.Thread(target=server.run, daemon=True).start()
    return server.effective_port, server.close


def gunicorn_at(app, tmp_path, workers=3):
    """The workers are the AnnZarro of this state folder: they write its run file and its secrets, and ``app`` only reads them, as one more
    worker would."""
    owner.run_file(app.config, instance.instance_id(app.config)).unlink()
    (owner.run_dir(app.config) / owner.VIEWS_MARK).unlink()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    (tmp_path / "served.py").write_text(GUNICORN, encoding="utf-8")
    env = {**os.environ, "WORLD": str(tmp_path), "PYTHONPATH": os.pathsep.join([str(tmp_path), *sys.path])}
    log = open(tmp_path / "gunicorn.log", "w", encoding="utf-8")
    child = subprocess.Popen([sys.executable, "-m", "gunicorn", "-w", str(workers), "-k", "gthread", "--threads", "4", "-b", f"127.0.0.1:{port}",
                              "served:application()"], env=env, stdout=log, stderr=log)
    end = time.monotonic() + 90
    while time.monotonic() < end:
        if child.poll() is not None or (tmp_path / "gunicorn.log").read_text(encoding="utf-8").count("Agent connections are on") >= workers:
            break
        time.sleep(0.2)
    said = (tmp_path / "gunicorn.log").read_text(encoding="utf-8")
    assert said.count("Agent connections are on") >= workers and "Agent features are off" not in said, said[-3000:]

    def stop():
        child.send_signal(signal.SIGTERM)
        child.wait(30)
        log.close()
    return port, stop


def paired(app, port, tab):
    """``(the client's library, its send)`` of an agent that was allowed over the page's port."""
    send = page_port.sender(f"http://127.0.0.1:{port}", env={})
    agent = Agent(app)
    side = signed.SignedWay(send, identity.read(app.config).fingerprint, key=agent.key)
    invite = tab.prompt()
    side.hello(invite)
    assert tab.paste(agent.code(invite)).status_code == 200
    told = side.collect("Agent A", invite)
    assert told["status"] == "allowed", told
    side.grant = told["grant"]
    return side, send


@pytest.fixture
def served(tmp_path):
    app = made_world(tmp_path)
    port, stop = waitress_at(app)
    yield app, port, Tab(app, "a")
    stop()


def raw(port, data):
    """One answer to raw bytes: ``(status, body)``."""
    with socket.create_connection(("127.0.0.1", port), timeout=20) as sock:
        sock.sendall(data)
        sock.shutdown(socket.SHUT_WR)
        got = b"".join(iter(lambda: sock.recv(65536), b""))
    head, _, body = got.partition(b"\r\n\r\n")
    return int(head.split()[1]), head, body


def caught(side):
    """A whole request of the library that was not sent: ``(method, path, headers, body)``."""
    side.hello()
    kept, taken = side._send, []

    def stop(*request, **to):
        taken.append(request)
        raise signed.NotSent()
    side._send = stop
    with pytest.raises(signed.NotSent):
        side.request("POST", "/mcp", CALL, "application/json")
    side._send = kept
    return taken[0]


def written(request, *more):
    method, path, headers, body = request
    lines = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1", "Connection: close", *(f"{n}: {v}" for n, v in headers.items()), *more, f"Content-Length: {len(body)}"]
    return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


def test_an_agent_works_over_the_pages_port(served):
    app, port, tab = served
    side, _ = paired(app, port, tab)
    for _ in range(5):
        assert side.request("POST", "/mcp", CALL, "application/json").json()["result"]["isError"] is False
    assert side.request("GET", wire.GUIDE_PATH).json()["next"] == "use_tools" and tab.row(side.grant)["way"] == "http"
    notified = side.request("POST", "/mcp", b'{"jsonrpc": "2.0", "method": "notifications/initialized"}', "application/json")
    assert (notified.status, notified.body) == (202, b"")


def test_raw_headers_doubled_on_the_way_are_refused_and_others_ignored(served):
    app, port, tab = served
    side, _ = paired(app, port, tab)
    request = caught(side)
    for name in ("Content-Type", "X-AnnZarro-Grant", "X-AnnZarro-Nonce", "X-AnnZarro-Versions", wire.SIGNATURE_HEADER):
        status, head, body = raw(port, written(request, f"{name}: {request[2][name]}"))
        assert status == 401 and json.loads(body)["error"] in ("unknown_agent", "bad_request"), name
    added = ["Origin: https://other.example", "Cookie: session=x", "X-Forwarded-For: 10.0.0.1", "Authorization: Basic eDp5", "X_AnnZarro_Grant: " + "0" * 16]
    assert raw(port, written(request, *added))[0] == 200
    assert raw(port, written(request))[0] == 401, "the nonce was spent by the one above"


def test_several_workers_do_a_request_once(tmp_path):
    """Forty copies of each request at once, so that every worker has some: one is answered, whichever worker it was."""
    pytest.importorskip("gunicorn")
    app = made_world(tmp_path)
    port, stop = gunicorn_at(app, tmp_path)
    try:
        tab = Tab(app, "a")
        side, _ = paired(app, port, tab)
        for _ in range(3):
            data, found = written(caught(side)), []
            threads = [threading.Thread(target=lambda: found.append(raw(port, data))) for _ in range(40)]
            [t.start() for t in threads]
            [t.join() for t in threads]
            assert sorted(status for status, _, _ in found) == [200] + [401] * 39
            assert all(json.loads(body) == {"error": "nonce_refused"} for status, _, body in found if status == 401)
        assert (owner.run_dir(app.config) / nonces.SPENT_FILE).exists()
        assert fingerprint.read(side.door) == identity.read(app.config).fingerprint
    finally:
        stop()
