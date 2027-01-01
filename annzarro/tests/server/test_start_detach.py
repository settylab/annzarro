"""``annzarro start --detach`` says that the server started only when the process it started listens on the port itself."""
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time

import psutil
import pytest

from annzarro.server import server


def _env(tmp_path):
    return {**os.environ, "ANNZARRO_HOME": str(tmp_path / "home"), "HOME": str(tmp_path), "PYTHONPATH": os.pathsep.join(sys.path)}


def _annzarro(tmp_path, *args):
    env = _env(tmp_path)
    done = subprocess.run([sys.executable, "-m", "annzarro.cli", *args], env=env, capture_output=True, text=True, timeout=150)
    return done.returncode, done.stdout + done.stderr


def _start(tmp_path, port):
    (tmp_path / "data").mkdir()
    return _annzarro(tmp_path, "start", "--detach", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(tmp_path / "data"), "--no-browser")


def test_a_port_that_another_server_holds_is_said_and_no_server_is_noted(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as other:
        code, said = _start(tmp_path, other.getsockname()[1])
    assert code == 1, said
    assert "The server did not start: it ended with exit code" in said and "Server started" not in said
    assert not list(tmp_path.rglob("server.pid"))


def test_a_started_server_listens_when_the_command_returns_and_stop_ends_it(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    code, said = _start(tmp_path, port)
    try:
        assert code == 0, said
        socket.create_connection(("127.0.0.1", port), timeout=5).close()
        assert _annzarro(tmp_path, "stop")[0] == 0
    finally:
        for pid in map(int, re.findall(r"PID: (\d+)", said)):
            if psutil.pid_exists(pid):
                psutil.Process(pid).kill()


def _ended(process):
    """Also where nobody has asked for its end yet: psutil counts such a process among the living, and it is no child of the test."""
    try:
        return process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


#: the command, saying when it begins to wait and for which process
WAITS = """import sys
from annzarro import cli
from annzarro.server import server
wait = server._wait_until_it_listens
def said(proc, *args, **kwargs):
    print("WAITS FOR", proc.pid, flush=True)
    return wait(proc, *args, **kwargs)
server._wait_until_it_listens = said
sys.exit(cli.main())"""


@pytest.mark.skipif(os.name == "nt", reason="sends SIGINT")
def test_an_interrupted_wait_leaves_no_server_behind(tmp_path, request):
    was = signal.signal(signal.SIGINT, signal.default_int_handler)            # a shell's `&` has its jobs ignore it, and theirs in turn
    request.addfinalizer(lambda: signal.signal(signal.SIGINT, was))
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    (tmp_path / "data").mkdir()
    command = subprocess.Popen([sys.executable, "-c", WAITS, "start", "--detach", "--host", "127.0.0.1", "--port", str(port), "--data-dir",
                                str(tmp_path / "data"), "--no-browser"], env=_env(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    end = threading.Timer(60, command.kill)
    end.start()
    waits = next((line for line in command.stdout if line.startswith("WAITS FOR ")), None)
    end.cancel()
    assert waits, "the command started no server"
    servers = [psutil.Process(int(waits.split()[-1]))]
    command.send_signal(signal.SIGINT)
    assert command.wait(30) != 0
    _, alive = psutil.wait_procs(servers, timeout=10)
    alive = [one for one in alive if not _ended(one)]
    with socket.socket() as asked:
        still = {one.pid: one.cmdline() for one in alive}, "the port listens" if asked.connect_ex(("127.0.0.1", port)) == 0 else "the port does not listen"
    for one in alive:
        one.kill()
    assert not alive and not list(tmp_path.rglob("server.pid")), still


#: the command, interrupted by itself at one moment: "started", the process runs and Popen has not returned; "listens", its number is about to be written;
#: "another", as "listens", and the file for it holds the number of another server; "opened", the file is there and empty; "written", the number stands in it
PRESSED = """import logging, os, signal, subprocess, sys
from annzarro import cli
from annzarro.server import server
from annzarro.utils import paths, private_files
moment, start, file, opens = sys.argv.pop(1), subprocess.Popen.__init__, paths.pid_file, private_files.open_private
def started(self, args, *rest, **named):
    start(self, args, *rest, **named)
    if "start" in args and "--no-browser" in args:
        print("SERVER", self.pid, flush=True)
        moment == "started" and os.kill(os.getpid(), signal.SIGINT)
def noted():
    moment == "listens" and os.kill(os.getpid(), signal.SIGINT)
    return file()
def opened(path, *rest, **named):
    moment == "another" and path == file() and os.kill(os.getpid(), signal.SIGINT)
    out = opens(path, *rest, **named)
    moment == "opened" and path == file() and os.kill(os.getpid(), signal.SIGINT)
    return out
def written(record):
    moment == "written" and record.getMessage().startswith("PID file written") and print("NOTED", file().read_text(), flush=True) is None and os.kill(os.getpid(), signal.SIGINT)
    return True
logging.getLogger("annzarro.server.server").addFilter(written)
if moment == "another":
    file().parent.mkdir(parents=True, exist_ok=True)
    file().write_text("another")
subprocess.Popen.__init__, paths.pid_file, private_files.open_private = started, noted, opened
sys.exit(cli.main())"""


@pytest.mark.skipif(os.name == "nt", reason="sends SIGINT")
@pytest.mark.parametrize("moment", ["started", "listens", "another", "opened", "written"])
def test_an_interrupted_start_leaves_no_server_that_stop_does_not_know(tmp_path, request, moment):
    was = signal.signal(signal.SIGINT, signal.default_int_handler)
    request.addfinalizer(lambda: signal.signal(signal.SIGINT, was))
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    (tmp_path / "data").mkdir()
    command = subprocess.run([sys.executable, "-c", PRESSED, moment, "start", "--detach", "--host", "127.0.0.1", "--port", str(port), "--data-dir",
                              str(tmp_path / "data"), "--no-browser"], env=_env(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=150)
    assert "SERVER " in command.stdout, command.stderr[-600:]
    pid = int(re.search(r"SERVER (\d+)", command.stdout).group(1))
    alive = psutil.pid_exists(pid) and not _ended(psutil.Process(pid))
    if alive:
        psutil.Process(pid).kill()
    assert command.returncode != 0 and not alive, command.stderr[-600:]
    assert (f"NOTED {pid}" in command.stdout) == (moment == "written"), "the case"
    assert [one.read_text() for one in tmp_path.rglob("server.pid")] == (["another"] if moment == "another" else [])


def test_where_nobody_may_look_the_server_is_left_running(monkeypatch):
    def refuse(self, kind="inet"):
        raise psutil.AccessDenied(self.pid)
    monkeypatch.setattr(psutil.Process, "net_connections" if hasattr(psutil.Process, "net_connections") else "connections", refuse)
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        assert server._wait_until_it_listens(sleeper, 1, limit=1) is None
        assert sleeper.poll() is None
        monkeypatch.undo()
        assert "nothing of it listened on port 1 in time" in server._wait_until_it_listens(sleeper, 1, limit=1)
        assert sleeper.poll() is not None
    finally:
        sleeper.kill()
