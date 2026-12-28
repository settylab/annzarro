"""``annzarro start --detach`` says that the server started only when the process it started listens on the port itself."""
import contextlib
import os
import re
import signal
import socket
import subprocess
import sys
import time

import psutil
import pytest

from annzarro.server import server


def _env(tmp_path):
    return {**os.environ, "ANNZARRO_HOME": str(tmp_path / "home"), "HOME": str(tmp_path), "PYTHONPATH": os.pathsep.join(sys.path)}


def _annzarro(tmp_path, *args):
    env = _env(tmp_path)
    done = subprocess.run([sys.executable, "-m", "annzarro.cli", *args], env=env, capture_output=True, text=True, encoding="utf-8", timeout=150)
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
            with contextlib.suppress(psutil.NoSuchProcess):
                psutil.Process(pid).kill()


@pytest.mark.parametrize("mode", [["--detach"], []], ids=["detach", "foreground"])
def test_a_second_start_on_its_port_leaves_the_running_servers_record(tmp_path, mode):
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    code, said = _start(tmp_path, port)
    record = tmp_path / "home" / "server.json"
    try:
        assert code == 0, said
        before = record.read_text(encoding="utf-8")
        code, again = _annzarro(tmp_path, "start", *mode, "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(tmp_path / "data"), "--no-browser")
        assert code == 1, again
        assert record.exists() and record.read_text(encoding="utf-8") == before
        assert _annzarro(tmp_path, "stop")[0] == 0 and not record.exists()
    finally:
        for pid in map(int, re.findall(r"PID: (\d+)", said)):
            with contextlib.suppress(psutil.NoSuchProcess):
                psutil.Process(pid).kill()


@pytest.mark.skipif(os.name == "nt", reason="sends SIGINT")
def test_an_interrupted_wait_leaves_no_server_behind(tmp_path, request):
    was = signal.signal(signal.SIGINT, signal.default_int_handler)            # a shell's `&` has its jobs ignore it, and theirs in turn
    request.addfinalizer(lambda: signal.signal(signal.SIGINT, was))
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    (tmp_path / "data").mkdir()
    command = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--detach", "--host", "127.0.0.1", "--port", str(port), "--data-dir",
                                str(tmp_path / "data"), "--no-browser"], env=_env(tmp_path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end, servers = time.monotonic() + 60, []
    while not servers and command.poll() is None and time.monotonic() < end:
        for child in psutil.Process(command.pid).children():
            try:
                servers += [child] if "annzarro.cli" in child.cmdline() else []
            except psutil.NoSuchProcess:              # another child of the command, ended meanwhile (ZombieProcess is one of these)
                pass
        time.sleep(0.02)
    assert servers, "the command started no server"
    command.send_signal(signal.SIGINT)
    assert command.wait(30) != 0
    _, alive = psutil.wait_procs(servers, timeout=10)
    for one in alive:
        one.kill()
    assert not alive and not list(tmp_path.rglob("server.pid"))


#: runs the command with a Ctrl+C at one moment that the wait does not cover: while the server is being started, or before its number is noted
AT = """import os, signal, subprocess, sys
from annzarro.utils import private_files
def interrupted_after(of, name, when):
    real = getattr(of, name)
    def call(*args, **kwargs):
        done = real(*args, **kwargs)
        if when(args):
            os.kill(os.getpid(), signal.SIGINT)
        return done
    setattr(of, name, call)
if sys.argv.pop(1) == "started":
    interrupted_after(subprocess.Popen, "_execute_child", lambda args: "annzarro.cli" in args[1])
else:
    from annzarro.utils import paths
    interrupted_after(paths, "pid_file", lambda args: True)
from annzarro.cli import main
sys.exit(main())"""


@pytest.mark.skipif(os.name == "nt", reason="sends SIGINT")
@pytest.mark.parametrize("moment", ["started", "answered"])
def test_an_interrupt_beside_the_wait_leaves_no_server_behind_either(tmp_path, moment):
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    (tmp_path / "data").mkdir()
    done = subprocess.run([sys.executable, "-c", AT, moment, "start", "--detach", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(tmp_path / "data"),
                           "--no-browser"], env=_env(tmp_path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=150)
    left = [one for one in psutil.process_iter() if _is_server_of(one, tmp_path)]
    for one in left:
        one.kill()
    assert done.returncode != 0 and not left and not list(tmp_path.rglob("server.pid"))


def _is_server_of(process, tmp_path):
    with contextlib.suppress(psutil.Error):
        return process.username() == psutil.Process().username() and str(tmp_path / "data") in process.cmdline()
    return False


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


HOLDS = "import socket, sys, time; held = socket.create_server(('127.0.0.1', int(sys.argv[1]))); print('held', flush=True); time.sleep(float(sys.argv[2])); sys.exit('no app')"


def _holds(seconds):
    """A process that listens before it can answer, as a start with agents on does, and ends without an answer."""
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    return subprocess.Popen([sys.executable, "-c", HOLDS, str(port), str(seconds)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT), port


def test_a_server_that_listens_and_ends_before_it_answers_did_not_start():
    process, port = _holds(3)
    try:
        assert process.stdout.readline() == b"held\n"
        said = server._wait_until_it_listens(process, port)
        assert said and "it ended with exit code 1" in said and "no app" in said
    finally:
        process.kill()


def test_a_server_that_listens_and_is_slow_to_answer_is_left_running():
    process, port = _holds(60)
    try:
        assert process.stdout.readline() == b"held\n"
        started = time.monotonic()
        assert server._wait_until_it_listens(process, port, limit=3) is None
        assert process.poll() is None and time.monotonic() - started >= 3
    finally:
        process.kill()
