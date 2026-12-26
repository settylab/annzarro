"""The entrance for agents under ``annzarro serve`` (contract 0.10.0: 4.5, T9): real gunicorn, three workers, one port."""
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

pytest.importorskip("gunicorn")

from annzarro.agent import fingerprint, keys
from annzarro.agent.bridge import local, transport
from annzarro.server import listeners
from annzarro.server.agent import entrance, grants, key_grants, store, workers
from annzarro.tests.server.agent_keys import Agent
from annzarro.tests.server.test_agent_entrance import HELLO, REPO, Served, allowed_agent, free_port, removed, serve      # noqa: F401  (a fixture)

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
        with open(self.log, "w") as log:
            self.process = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "serve"], env=clean, stdout=log, stderr=subprocess.STDOUT, cwd=tmp_path)
        self.until(lambda: self.apps() == 3 and self.page_answers(), 90)
        said = LINE.findall(self.log.read_text())
        self.port, self.key = (int(said[0][0]), said[0][1]) if said else (None, None)
        self.lines = len(said)

    def until(self, what, within):
        deadline = time.monotonic() + within
        while not what():
            assert self.process.poll() is None and time.monotonic() < deadline, self.log.read_text()[-3000:]
            time.sleep(0.1)

    def apps(self):
        """How many workers have made their app so far, the replaced ones included. A pid is in the log before that."""
        return self.log.read_text().count("Registered all routes")

    def workers(self):
        """The pids of the workers that live. A test that asks is skipped where there is no /proc (macOS)."""
        if not os.path.isdir("/proc"):
            pytest.skip("the workers that live, and that they stand still, are read from /proc")
        pids = re.findall(r"Booting worker with pid: (\d+)", self.log.read_text())
        return [int(pid) for pid in pids if self._lives(pid)]

    @staticmethod
    def _lives(pid):
        """Whether the process is there and no zombie; it may end at any moment, also between the opening and the reading of its file."""
        try:
            with open(f"/proc/{pid}/stat") as stat:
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
    while not all(stat.read_text().rsplit(")", 1)[1].split()[0] == "T" for pid in pids for stat in Path(f"/proc/{pid}/task").glob("*/stat")):
        assert time.monotonic() < deadline, "not stopped"
        time.sleep(0.01)


def _replace_all(served):
    """SIGHUP: gunicorn starts three new workers and stops the old ones. Returns when only new ones are left."""
    old, apps = set(served.workers()), served.apps()
    served.process.send_signal(signal.SIGHUP)
    served.until(lambda: not old & set(served.workers()) and served.apps() == apps + 3, 60)


def test_every_worker_answers_with_the_key_the_start_named(site):
    served = site()
    assert served.lines == 1 and served.port, "the start says it once, not once for each worker"
    pids, answered = served.workers(), []
    assert len(pids) == 3
    for pid in pids:
        others = [p for p in pids if p != pid]
        try:
            _stop(others)
            with served.connect() as sock:
                assert fingerprint.of(keys.spki_of(sock.getpeercert(binary_form=True)), "AZS1") == served.key
            answered.append(served.ask("GET", HELLO).status)
        finally:
            for other in others:
                os.kill(other, signal.SIGCONT)
    assert answered == [200, 200, 200]


def test_a_removed_agent_is_refused_by_every_worker_at_the_next_request(site, tmp_path):
    """T5: the grant is made and ended by another process, as by a worker that is not the one the agent reaches."""
    served = site()
    here = types.SimpleNamespace(app=types.SimpleNamespace(config={"state_dir": str(served.state), "auth_enabled": False}))
    cert, gid = allowed_agent(here, tmp_path)
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
    pids = served.workers()
    assert len(pids) == 3

    def told():
        answers = []
        for pid in pids:
            others = [p for p in pids if p != pid]
            try:
                _stop(others)
                reply = served.ask("POST", "/mcp", body=call, cert=cert)
                answers.append((reply.status, reply.json.get("why")))
            finally:
                for other in others:
                    os.kill(other, signal.SIGCONT)
        return answers
    assert told() == [(200, None)] * 3
    removed(here, gid)
    assert told() == [(401, "removed")] * 3


def test_way_a_works_before_and_after_every_worker_was_replaced_and_the_port_is_free_after_the_stop(site):
    served = site()
    record = json.loads(next((served.state / "run").glob("agent-*.json")).read_text())
    assert (record["entrance"], record["server_key"]) == (f"https://127.0.0.1:{served.port}", served.key)
    assert local.unlock(str(served.state))["key"]
    _replace_all(served)
    assert local.unlock(str(served.state))["key"], "the new workers have the key and the run secret"
    assert served.ask("GET", HELLO).status == 200
    served.stop()
    assert not listeners.held_by_another(served.port) and not list((served.state / "run").glob("agent-*.json"))


def test_no_request_is_reset_while_every_worker_is_replaced(site):
    """T9 under load: four clients ask without pause, each request a connection of its own."""
    served, wrong, counts, going = site(), [], [0] * 4, threading.Event()

    def ask(n):
        while not going.is_set():
            try:
                with transport.Connection(f"https://127.0.0.1:{served.port}", served.key) as conn:
                    status = conn.request("GET", HELLO).status
                if status != 200:
                    wrong.append(status)
            except Exception as error:          # noqa: BLE001  (whatever it is, it is a request that was not answered)
                wrong.append(repr(error))
            counts[n] += 1
    clients = [threading.Thread(target=ask, args=(n,)) for n in range(4)]
    for client in clients:
        client.start()
    try:
        for _ in range(2):
            before = sum(counts)
            _replace_all(served)
            served.until(lambda: sum(counts) > before + 40, 60)
    finally:
        going.set()
        for client in clients:
            client.join(60)
    assert wrong == [] and min(counts) > 10, counts


def test_a_request_that_runs_is_finished_by_the_worker_that_stops(site):
    served = site()
    body = json.dumps({"nonce": "0" * 32}).encode()
    old = set(served.workers())
    with served.connect() as sock:
        sock.sendall(b"POST /api/v1/agent/local/hello HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body[:5]))
        time.sleep(0.5)         # it is read by a worker
        served.process.send_signal(signal.SIGHUP)
        served.until(lambda: len(old & set(served.workers())) == 1, 60)         # the others had nothing to finish
        sock.sendall(body[5:])
        assert sock.recv(100).startswith(b"HTTP/1.1 200")
    served.until(lambda: not old & set(served.workers()), 30)


def test_a_silent_stranger_holds_a_stop_no_longer_than_its_time(site):
    served = site()
    with socket.create_connection(("127.0.0.1", served.port)):
        time.sleep(0.5)
        assert served.stop() < entrance.HEADER_DEADLINE_S + 8


def test_a_question_held_for_the_user_is_answered_when_its_worker_stops(site):
    served = site()
    here = types.SimpleNamespace(config={"state_dir": str(served.state), "auth_enabled": False})
    invite = store.update(here.config, lambda data: key_grants.invitation(data, grants.OWNER, None, grants.clock())["invite"])
    body = json.dumps(Agent(here).body(invite, nonce=served.ask("GET", HELLO).json["nonce"])).encode()
    with served.connect(timeout=2) as sock:
        sock.sendall(b"POST /api/v1/agent/collect HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))
        with pytest.raises(TimeoutError):
            sock.recv(1)            # it is held
        assert served.stop() < 10, "the question kept the worker"
        reply = http.client.HTTPResponse(sock, method="POST")
        reply.begin()
        assert (reply.status, json.loads(reply.read())) == (200, {"status": "waiting"})


def test_with_sign_in_it_is_there_and_local_routes_are_not(site):
    served = site(sign_in=True)
    answer = served.ask("GET", HELLO)
    assert answer.status == 200 and answer.json["sign_in"] is True
    assert served.ask("POST", "/api/v1/agent/local/hello", body=b"{}").status == 404
    assert not list((served.state / "run").glob("agent-*.json"))


def test_where_the_port_is_taken_agents_are_off_and_the_page_is_up(site):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        served = site(ANNZARRO_AGENT_PORT=str(port))
        assert served.port is None and served.page_answers()
        assert f"the agent port {port} is in use" in served.log.read_text()
        assert not list((served.state / "run").glob("agent-*.json"))


def test_with_the_entrance_off_there_is_none(site):
    served = site(ANNZARRO_AGENT_ENTRANCE="false")
    assert served.port is None and served.page_answers() and (served.state / "agent-identity" / "identity.json").exists()
    assert "entrance" not in json.loads(next((served.state / "run").glob("agent-*.json")).read_text())


# ---- the parts -----------------------------------------------------------------------------------------------------------------------

def test_a_connection_another_worker_took_does_not_hold_the_accept_loop(serve):      # noqa: F811
    """Two processes see the same connection, one gets it. The other one's accept() would wait, and its deadlines with it."""
    served = serve()
    for server in served.entrance._servers:
        assert server.socket.getblocking() is False
        server._handle_request_noblock()            # select() had said there is one
    assert served.ask("GET", HELLO).status == 200


def test_a_worker_takes_no_new_connection_from_the_moment_it_stops():
    """Not only when its page connections are done: the others answer meanwhile, and the grace time counts from here."""
    closed = threading.Event()
    opened = types.SimpleNamespace(start=lambda app: None, close=closed.set)
    worker = types.SimpleNamespace(alive=True, wsgi=types.SimpleNamespace(extensions={entrance.EXTENSION: opened}))
    workers.serve(worker)
    assert not closed.wait(3 * workers.WATCH_S)
    worker.alive = False
    assert closed.wait(10) and worker.annzarro_stops <= time.monotonic()


def test_a_worker_told_to_end_at_once_waits_for_nothing():
    said = []
    opened = types.SimpleNamespace(close=lambda: said.append("closed"), finish=lambda until: said.append(until - time.monotonic()))
    worker = types.SimpleNamespace(wsgi=types.SimpleNamespace(extensions={entrance.EXTENSION: opened}), cfg=types.SimpleNamespace(graceful_timeout=30))
    workers.finish(worker)
    assert said[0] == "closed" and 28 < said[1] <= 29, "gunicorn's grace time, less a second"
    said.clear()
    worker.annzarro_stops = time.monotonic() - 20
    workers.finish(worker)
    assert 8 < said[1] <= 9, "counted from the moment it was told"
    said.clear()
    worker.annzarro_at_once = True
    workers.finish(worker)
    assert said == ["closed"]
    workers.finish(types.SimpleNamespace(wsgi=None))         # it never had an app
