"""``annzarro start --detach`` says that the server started only when the process it started listens on the port itself."""
import os
import re
import socket
import subprocess
import sys

import psutil


def _annzarro(tmp_path, *args):
    env = {**os.environ, "ANNZARRO_HOME": str(tmp_path / "home"), "HOME": str(tmp_path), "PYTHONPATH": os.pathsep.join(sys.path)}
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
