"""A wait through the real bridge: ``annzarro start``, ``agent connect --local`` and ``mcp --connect`` as three processes, the wait running
its full length on a real server, and the slot freed when the client goes."""
import http.client
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse

import pytest

from annzarro.agent.bridge import local, tokens
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_desktop_start import Server
from annzarro.tests.server.test_agent_mcp import DOC
from annzarro.tests.server.test_agent_stop_process import _secrets, start_detached

pytestmark = pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")
FULL_WAIT_S = 24          # the server's longest wait is 25 s; a wait that ran it took at least this


class Bridge:
    """``annzarro mcp --connect URL`` as an MCP client runs it: one line in, one line out."""

    def __init__(self, server, state):
        self.proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "mcp", "--connect", server.url, "--state-dir", str(state)],
                                     env=server.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.n = 0

    def call(self, name, **arguments):
        self.n += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": "tools/call",
                                          "params": {"name": name, "arguments": arguments}}) + "\n")
        self.proc.stdin.flush()
        guard = threading.Timer(90, self.proc.kill)
        guard.start()
        try:
            line = self.proc.stdout.readline()
        finally:
            guard.cancel()
        reply = json.loads(line)
        assert "result" in reply, reply
        return reply["result"]["structuredContent"], reply["result"]["isError"]

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(30)


def _post(url, path, body, headers=None, timeout=30):
    parts = urllib.parse.urlsplit(url)
    conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout)
    conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
    return conn


@pytest.fixture
def running(tmp_path, request):
    data = tmp_path / "data"
    data.mkdir()
    make_rich_store(data / "a.zarr", zarr2=True)
    # today's way with a token, which ``--local`` takes where there is no entrance: its Allow names no page, and a drawing is asked in any
    server = Server(tmp_path, {}, "agent:\n  connections: true\n  entrance: false\n")
    state = tmp_path / "state"
    detached = getattr(request, "param", None) == "detached"
    try:
        if detached:
            start_detached(server, tmp_path)
        made = server.cli("agent", "connect", "--local", "--state-dir", str(state), "--name", "Waiter")
        assert made.returncode == 0, made.stderr
        with local.LocalSession(local.read_run_file(str(state))) as session:
            session.verify_server()
            key = session.unlock_key()["key"]
        conn = _post(server.url, "/api/v1/agent/owner", {"key": key})
        owner = {"X-AnnZarro-Owner": json.loads(conn.getresponse().read())["token"]}
        conn = http.client.HTTPConnection("127.0.0.1", urllib.parse.urlsplit(server.url).port, timeout=30)
        conn.request("GET", "/api/v1/agent/state", headers=owner)
        grant = json.loads(conn.getresponse().read())["grants"][0]
        conn = _post(server.url, f"/api/v1/agent/grants/{grant['id']}/allow", {"datasets": [str(data / "a.zarr")], "version": grant["version"]}, owner)
        assert conn.getresponse().status == 200
        yield server, state
    finally:
        if detached:
            server.cli("stop", "--state-dir", str(state))
        server.stop()


def _full_wait_then_another(bridge, name, argument):
    started = time.monotonic()
    first, failed = bridge.call(name, **argument)
    assert not failed, first
    assert time.monotonic() - started >= FULL_WAIT_S, "the wait ran its full length"
    second, failed = bridge.call(name, **argument)
    assert not failed, second


def test_a_drawing_wait_runs_its_full_length_through_the_bridge_and_the_next_one_is_not_refused(running):
    server, state = running
    bridge = Bridge(server, state)
    try:
        made, failed = bridge.call("render", dataset="a.zarr", set=DOC, reason="To look.")
        assert not failed and made["status"] == "waiting_for_user", made
        _full_wait_then_another(bridge, "wait_for_render", {"id": made["id"]})
    finally:
        bridge.close()


def test_a_decision_wait_runs_its_full_length_through_the_bridge_and_the_next_one_is_not_refused(running):
    server, state = running
    bridge = Bridge(server, state)
    try:
        made, failed = bridge.call("propose_view", dataset="a.zarr", set=DOC, mode="replace", description="d", reason="r")
        assert not failed, made
        _full_wait_then_another(bridge, "wait_for_decision", {"proposal": made["proposal"]})
    finally:
        bridge.close()


@pytest.mark.parametrize("tool", ["wait_for_render", "wait_for_decision"])
def test_the_wait_slot_is_freed_when_the_client_goes_away(running, tool):
    server, state = running
    bridge = Bridge(server, state)
    try:
        if tool == "wait_for_render":
            made, failed = bridge.call("render", dataset="a.zarr", set=DOC, reason="To look.")
            argument = {"id": made["id"]}
        else:
            made, failed = bridge.call("propose_view", dataset="a.zarr", set=DOC, mode="replace", description="d", reason="r")
            argument = {"proposal": made["proposal"]}
        assert not failed, made
    finally:
        bridge.close()
    record = tokens.load(local.read_run_file(str(state)).instance, os.path.join(server.env["HOME"], ".annzarro"))
    headers = {"Authorization": f"Bearer {record['token']}", "Accept": "application/json"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": argument}}
    gone = _post(server.url, "/mcp", body, headers)
    time.sleep(2)                                      # the server is waiting now
    gone.close()
    time.sleep(3)                                      # it asks its probe twice a second
    again = _post(server.url, "/mcp", body, headers, timeout=3)
    try:
        refusal = again.getresponse().read()           # a refused wait answers at once; an accepted one is silent until it ends
    except TimeoutError:
        refusal = None
    finally:
        again.close()
    assert refusal is None, refusal


@pytest.mark.parametrize("running", ["detached"], indirect=True)
def test_annzarro_stop_while_an_agent_waits_still_removes_the_run_file(running):
    """The request thread of the wait holds the server's shutdown for some seconds; `stop` must not kill it before its exit handlers."""
    server, state = running
    bridge = Bridge(server, state)
    made, failed = bridge.call("render", dataset="a.zarr", set=DOC, reason="To look.")
    assert not failed, made
    waiting = threading.Thread(target=lambda: bridge.proc.communicate(json.dumps(
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "wait_for_render", "arguments": {"id": made["id"]}}})
        + "\n", timeout=60), daemon=True)
    waiting.start()
    time.sleep(3)                                      # the server is waiting now
    stopped = server.cli("stop", "--state-dir", str(state))
    assert stopped.returncode == 0, stopped.stderr
    assert _secrets(state) == []
    waiting.join(60)
