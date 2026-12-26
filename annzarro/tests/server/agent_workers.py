"""``annzarro serve`` with three workers, and what the tests of its entrance and of its key ask of them. Nothing is skipped as this file is
loaded: the fixture ``site`` asks for gunicorn, so where there is none (Windows) only the tests that start a server are skipped."""
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

from annzarro.agent import fingerprint, keys
from annzarro.server import atomic_store
from annzarro.server.agent import identity
from annzarro.tests.server.test_agent_entrance import REPO, Served, free_port

LINE = re.compile(r"Agents connect to https://127\.0\.0\.1:(\d+)  key (AZS1-\S+)")


class Site(Served):
    """``annzarro serve`` with three workers, and Served's client for its entrance."""

    def __init__(self, tmp_path, sign_in=False, **env):
        self.page, self.state, self.log = free_port(), tmp_path / "state", tmp_path / "serve.log"
        self.state.mkdir(mode=0o700)
        (tmp_path / "data").mkdir()
        clean = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
        clean.update(HOME=str(tmp_path), PYTHONPATH=REPO, PYTHONUNBUFFERED="1", ANNZARRO_SERVER_HOST="127.0.0.1", ANNZARRO_SERVER_PORT=str(self.page),
                     ANNZARRO_SERVER_WORKERS="3", ANNZARRO_AGENT_CONNECTIONS="1", ANNZARRO_SERVER_STATE_DIR=str(self.state),
                     ANNZARRO_SERVER_DATA_DIR=str(tmp_path / "data"), **({} if sign_in else {"ANNZARRO_AUTH_DISABLED": "1"}), **env)
        with open(self.log, "w", encoding="utf-8") as log:
            self.process = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "serve"], env=clean, stdout=log, stderr=subprocess.STDOUT, cwd=tmp_path)
        self.until(lambda: self.apps() == 3 and self.page_answers(), 90)
        said = LINE.findall(self.log.read_text(encoding="utf-8"))
        self.port, self.key = (int(said[0][0]), said[0][1]) if said else (None, None)
        self.lines = len(said)

    def until(self, what, within):
        deadline = time.monotonic() + within
        while not what():
            assert self.process.poll() is None and time.monotonic() < deadline, self.log.read_text(encoding="utf-8")[-3000:]
            time.sleep(0.1)

    def apps(self):
        """How many workers have made their app so far, the replaced ones included. A pid is in the log before that."""
        return self.log.read_text(encoding="utf-8").count("Registered all routes")

    def workers(self):
        """The pids of the workers that live. A test that asks is skipped where there is no /proc (macOS)."""
        if not os.path.isdir("/proc"):
            pytest.skip("the workers that live, and that they stand still, are read from /proc")
        pids = re.findall(r"Booting worker with pid: (\d+)", self.log.read_text(encoding="utf-8"))
        return [int(pid) for pid in pids if self._lives(pid)]

    @staticmethod
    def _lives(pid):
        """Whether the process is there and no zombie; it may end at any moment, also between the opening and the reading of its file."""
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8") as stat:
                return "Z" not in stat.read().split(")")[1][:3]
        except (FileNotFoundError, ProcessLookupError):
            return False

    def page_answers(self):
        try:
            with socket.create_connection(("127.0.0.1", self.page), timeout=20) as sock:
                sock.sendall(b"GET /api/v1/config HTTP/1.0\r\nHost: localhost\r\n\r\n")
                return sock.recv(100).split(b" ")[1:2] in ([b"200"], [b"401"])          # 401: it is up, with sign-in
        except OSError:
            return False

    def stop(self, sig=signal.SIGTERM, within=40):
        if self.process.poll() is None:
            self.process.send_signal(sig)
        began = time.monotonic()
        try:
            self.process.wait(within)
        except subprocess.TimeoutExpired:
            self.process.kill()
            raise
        return time.monotonic() - began


@pytest.fixture
def site(tmp_path):
    pytest.importorskip("gunicorn")
    made = []

    def start(**kwargs):
        made.append(Site(tmp_path, **kwargs))
        return made[-1]
    yield start
    for one in made:
        one.stop()


def _stop(pids):
    """SIGSTOP, and wait until every thread stands: kill() returns before that, and a worker could still take the next connection with it."""
    for pid in pids:
        os.kill(pid, signal.SIGSTOP)
    deadline = time.monotonic() + 10
    while not all(stat.read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0] == "T" for pid in pids for stat in Path(f"/proc/{pid}/task").glob("*/stat")):
        assert time.monotonic() < deadline, "not stopped"
        time.sleep(0.01)


def _replace_all(served):
    """SIGHUP: gunicorn starts three new workers and stops the old ones. Returns when only new ones are left."""
    old, apps = set(served.workers()), served.apps()
    served.process.send_signal(signal.SIGHUP)
    served.until(lambda: not old & set(served.workers()) and served.apps() == apps + 3, 60)


def _beside(served):
    """The state directory as another process of the user's sees it: the command, or another worker."""
    return types.SimpleNamespace(app=types.SimpleNamespace(config={"state_dir": str(served.state), "auth_enabled": False,
                                                                   "user_file": str(served.state.parent / "users.json")}))


@contextmanager
def _alone(pid, pids):
    others = [p for p in pids if p != pid]
    try:
        _stop(others)
        yield
    finally:
        for other in others:
            os.kill(other, signal.SIGCONT)


def _key_shown(served):
    with served.connect() as sock:
        return fingerprint.of(keys.spki_of(sock.getpeercert(binary_form=True)), "AZS1")


def _come(config):
    """The day of the announced key has come."""
    path = identity.directory(config) / "identity.json"
    with atomic_store.locked(str(path)):
        record = json.loads(path.read_text(encoding="utf-8"))
        record["next"]["from"] = identity._iso(identity.clock() - 1)
        atomic_store.write_json(str(path), record)


def _each(served, pids, what):
    """``what()`` of every worker, asked while the others stand still."""
    out = []
    for pid in pids:
        with _alone(pid, pids):
            out.append(what())
    return out


def _run_file(served):
    return json.loads(next((served.state / "run").glob("agent-*.json")).read_text(encoding="utf-8"))
