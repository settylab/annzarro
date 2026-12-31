"""The run file and the owner tokens go when a real server process stops: by SIGTERM (a service manager, ``kill``) and by ``annzarro stop``
(amendment 4: "removed at a clean stop"). A call of ``owner.stop_run`` proves neither."""
import os
import signal
import subprocess
import sys
import time

import pytest

from annzarro.tests.server.test_agent_desktop_start import Server, _get

pytestmark = pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")
AGENTS = "agent:\n  connections: true\n"


def _secrets(state):
    return sorted(p.name for p in (state / "run").glob("agent-*.json")) + [n for n in ("owner-tokens.json",) if (state / "run" / n).exists()]


def start_detached(server, tmp_path):
    """``server`` (stopped first) as ``annzarro start --detach`` runs it, on the same address and folders; returns once it answers."""
    server.stop()
    port = server.url.rsplit(":", 1)[1]
    started = server.cli("start", "--detach", "--host", "127.0.0.1", "--port", port, "--data-dir", str(tmp_path / "data"),
                         "--state-dir", str(tmp_path / "state"), "--auth-disabled", "--no-browser")
    assert started.returncode == 0, started.stderr
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if _get(server.url + "/api/v1/config")[0] == 200:
                return
        except OSError:
            time.sleep(0.2)
    pytest.fail("the detached server did not answer")


def test_sigterm_removes_the_run_file_and_the_owner_tokens(tmp_path):
    server = Server(tmp_path, {}, AGENTS)
    try:
        assert len(_secrets(tmp_path / "state")) == 2, "the run file and the tokens exist while the server runs"
    finally:
        code = server.stop()
    assert code == 0, server.log.read_text(encoding="utf-8")[-2000:]
    assert _secrets(tmp_path / "state") == []


def test_annzarro_stop_removes_the_run_file_and_the_owner_tokens(tmp_path):
    server = Server(tmp_path, {}, AGENTS)            # only for its environment, address and folders
    state = tmp_path / "state"
    try:
        start_detached(server, tmp_path)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and len(_secrets(state)) < 2:
            time.sleep(0.2)
        assert len(_secrets(state)) == 2, "the run file and the tokens exist while the server runs"
    finally:
        stopped = server.cli("stop", "--state-dir", str(state))
    assert stopped.returncode == 0, stopped.stderr
    assert _secrets(state) == []


def test_a_second_sigterm_does_not_cut_the_shutdown_short():
    code = ("import atexit, os, signal, sys, time\n"
            "from annzarro.utils.process import exit_on_sigterm\n"
            "def cleanup():\n"
            "    os.kill(os.getpid(), signal.SIGTERM); time.sleep(0.2); print('cleaned', flush=True)\n"
            "atexit.register(cleanup); exit_on_sigterm(); os.kill(os.getpid(), signal.SIGTERM); time.sleep(30)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert (out.returncode, out.stdout.split()) == (0, ["cleaned"]), out.stderr


LOST = """
import atexit, os, signal, time
from annzarro.utils.process import exit_on_sigterm
def cleanup():
    print('cleaning', flush=True)
    os.kill(os.getpid(), signal.SIGTERM)
    time.sleep(0.2)
    print('cleaned', flush=True)
class Goes:
    def __del__(self):
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(0.2)
atexit.register(cleanup)
exit_on_sigterm()
gone = Goes()
del gone
print('still here', flush=True)
for _ in range(100):
    time.sleep(0.1)
print('never stopped', flush=True)
"""


def test_a_stop_that_python_drops_leaves_the_next_one_working():
    """Python drops an exception raised in a ``__del__``, so also the exit of a stop that comes there. The next stop ends the process, and
    the exit handlers run once, to their end, whatever comes while they do."""
    child = subprocess.Popen([sys.executable, "-c", LOST], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    try:
        assert child.stdout.readline().strip() == "still here"
        child.send_signal(signal.SIGTERM)
        said, _ = child.communicate(timeout=30)
    finally:
        child.kill()
    assert said.split("\n") == ["cleaning", "cleaned", ""] and child.returncode == 0, said


def test_a_second_stop_before_the_exit_handlers_begin_still_lets_them_run_once():
    code = ("import atexit, os, signal, time\n"
            "from annzarro.utils.process import exit_on_sigterm\n"
            "atexit.register(lambda: print('cleaned', flush=True)); exit_on_sigterm()\n"
            "try:\n"
            "    os.kill(os.getpid(), signal.SIGTERM); time.sleep(30)\n"
            "finally:\n"
            "    print('leaving', flush=True); os.kill(os.getpid(), signal.SIGTERM); time.sleep(0.2)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert (out.returncode, out.stdout.split()) == (0, ["leaving", "cleaned"]), out.stderr
