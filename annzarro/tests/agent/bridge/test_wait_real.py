"""A wait through the real helper: ``annzarro start``, ``agent connect`` and ``mcp --connect`` as three processes, the wait running its full
length on a real server, and the slot freed when the client goes."""
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from annzarro.tests.agent.bridge.prompt_world import CODE, Started
from annzarro.tests.server.test_agent_mcp import DOC
from annzarro.tests.server.test_agent_stop_process import _secrets

pytestmark = pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")
FULL_WAIT_S = 24          # the server's longest wait is 25 s; a wait that ran it took at least this


class Bridge:
    """``annzarro mcp --connect ADDRESS`` as an MCP client runs it: one line in, one line out."""

    def __init__(self, started):
        self.proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "mcp", "--connect", started.address],
                                     env=started.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n = 0

    def ask(self, name, **arguments):
        self.n += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": "tools/call",
                                          "params": {"name": name, "arguments": arguments}}) + "\n")
        self.proc.stdin.flush()

    def call(self, name, **arguments):
        self.ask(name, **arguments)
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

    def kill(self):
        self.proc.kill()
        self.proc.wait(30)


@pytest.fixture
def running(tmp_path, request):
    started = Started(tmp_path / "one", **getattr(request, "param", {}))
    try:
        text = started.prompt()
        started.paste(CODE.search(started.connect(text, "Waiter").stdout).group())
        assert "Connected as 'Waiter'" in started.connect(text, "Waiter").stdout
        yield started
    finally:
        started.stop()


def _full_wait_then_another(bridge, name, argument):
    started = time.monotonic()
    first, failed = bridge.call(name, **argument)
    assert not failed, first
    assert time.monotonic() - started >= FULL_WAIT_S, "the wait ran its full length"
    second, failed = bridge.call(name, **argument)
    assert not failed, second


def test_a_drawing_wait_runs_its_full_length_through_the_bridge_and_the_next_one_is_not_refused(running):
    bridge = Bridge(running)
    try:
        made, failed = bridge.call("render", dataset="a.zarr", set=DOC, reason="To look.")
        assert not failed and made["status"] == "waiting_for_user", made
        _full_wait_then_another(bridge, "wait_for_render", {"id": made["id"]})
    finally:
        bridge.close()


def test_a_decision_wait_runs_its_full_length_through_the_bridge_and_the_next_one_is_not_refused(running):
    bridge = Bridge(running)
    try:
        made, failed = bridge.call("propose_view", dataset="a.zarr", set=DOC, mode="replace", description="d", reason="r")
        assert not failed, made
        _full_wait_then_another(bridge, "wait_for_decision", {"proposal": made["proposal"]})
    finally:
        bridge.close()


@pytest.mark.parametrize("running", [{"ANNZARRO_AGENT_ENTRANCE": "false"}], indirect=True, ids=["at the page's port"])
@pytest.mark.parametrize("tool", ["wait_for_render", "wait_for_decision"])
def test_the_wait_slot_is_freed_when_the_client_goes_away(running, tool):
    """At the page's port: inside TLS nothing says that a client has gone (``client_gone``), so at the entrance a slot is held until its wait ends."""
    gone, again = Bridge(running), Bridge(running)
    try:
        if tool == "wait_for_render":
            made, failed = gone.call("render", dataset="a.zarr", set=DOC, reason="To look.")
            argument = {"id": made["id"]}
        else:
            made, failed = gone.call("propose_view", dataset="a.zarr", set=DOC, mode="replace", description="d", reason="r")
            argument = {"proposal": made["proposal"]}
        assert not failed, made
        gone.ask(tool, **argument)
        time.sleep(3)                                  # the server is waiting now
        gone.kill()
        time.sleep(3)                                  # it asks its probe twice a second
        told = []
        reader = threading.Thread(target=lambda: told.append(again.call(tool, **argument)), daemon=True)
        started = time.monotonic()
        reader.start()
        reader.join(60)
        assert told and not told[0][1], told
        assert time.monotonic() - started >= FULL_WAIT_S, f"a refused wait answers at once: {told}"
    finally:
        gone.kill()
        again.kill()


def test_annzarro_stop_while_an_agent_waits_still_removes_the_run_file(running):
    """The request thread of the wait holds the server's shutdown for some seconds; `stop` must not kill it before its exit handlers."""
    running.stop()                                     # `stop` is for a server that was started with --detach
    started = running.helper("start", "--detach", "--no-browser", **running.settings)
    assert started.returncode == 0, started.stderr
    running.detached = True
    running.unlock()
    running.poll()                                     # the page is open again, so its agent may draw
    bridge = Bridge(running)
    try:
        made, failed = bridge.call("render", dataset="a.zarr", set=DOC, reason="To look.")
        assert not failed and _secrets(running.state), made
        bridge.ask("wait_for_render", id=made["id"])
        time.sleep(3)                                  # the server is waiting now
    finally:
        stopped = running.helper("stop", "--state-dir", str(running.state))
        bridge.kill()
    assert stopped.returncode == 0, stopped.stderr
    assert _secrets(running.state) == []
