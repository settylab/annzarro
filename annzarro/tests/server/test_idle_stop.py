"""``--idle-stop MINUTES`` (``server.idle_stop_min``): a server nobody uses ends; a request moves the end; 0 never ends."""
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from annzarro.server import idle_stop


class Fake:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_seconds_reads_the_setting():
    assert idle_stop.seconds(2) == 120 and idle_stop.seconds(0.05) == pytest.approx(3)
    for none in (0, None, "", "x", -3):
        assert idle_stop.seconds(none) == 0


def test_the_clock_counts_from_the_last_touch():
    fake = Fake()
    clock = idle_stop.IdleClock(fake)
    fake.now = 50
    assert clock.idle_s() == 50
    clock.touch()
    fake.now = 60
    assert clock.idle_s() == 10


def test_zero_starts_no_watcher_and_no_hook(tmp_path):
    from flask import Flask
    app = Flask(__name__)
    assert idle_stop.install(app, 0) is None and not app.before_request_funcs
    assert idle_stop.watch(idle_stop.IdleClock(), 0, lambda: pytest.fail("stopped")) is None


def test_watch_stops_after_the_limit_and_not_before():
    fake = Fake()
    clock = idle_stop.IdleClock(fake)
    stopped = []
    thread = idle_stop.watch(clock, 100, lambda: stopped.append(1), poll_s=0.02)
    fake.now = 99
    time.sleep(0.2)
    assert stopped == []
    clock.touch()                       # a request at 99: the limit now ends at 199
    fake.now = 150
    time.sleep(0.2)
    assert stopped == []
    fake.now = 199
    thread.join(2)
    assert stopped == [1]


def test_a_request_touches_the_clock_but_a_health_probe_does_not():
    from flask import Flask
    app = Flask(__name__)

    @app.route("/api/v1/health")
    def health():
        return "ok"

    @app.route("/api/v1/other")
    def other():
        return "ok"

    clock = idle_stop.install(app, 5)
    fake = Fake()
    clock._clock = fake
    http = app.test_client()
    fake.now = 100
    http.get("/api/v1/health")
    assert clock.idle_s() == 100 - clock._last and clock._last != 100          # untouched by the probe
    http.get("/api/v1/other")
    assert clock.idle_s() == 0


# ---- a real server, as `annzarro start --idle-stop` runs it -----------------------------------------------------

def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _get(port, path, timeout=2):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
        return r.status


def _start(tmp_path, *flags):
    port = _free_port()
    (tmp_path / "data").mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANNZARRO_EXIT_WITH_PARENT": str(os.getpid()), "ANNZARRO_HEADLESS": "1"}
    for name in ("ANNZARRO_HOME", "ANNZARRO_SERVER_STATE_DIR"):
        env.pop(name, None)
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--no-browser", "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(tmp_path / "data"), "--state-dir", str(tmp_path / "state"), *flags],
                            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if _get(port, "/api/v1/health") == 200:
                return proc, port
        except OSError:
            time.sleep(0.2)
        if proc.poll() is not None:
            break
    proc.kill()
    pytest.fail("the server did not start")


def _gone_within(proc, seconds):
    try:
        proc.wait(seconds)
        return True
    except subprocess.TimeoutExpired:
        return False


def test_a_quiet_server_stops(tmp_path):
    from annzarro.utils import server_record
    proc, port = _start(tmp_path, "--idle-stop", "0.05")          # 3 seconds
    try:
        record = server_record.read(tmp_path / "state")           # while it runs it says who and where it is
        assert record and record["pid"] == proc.pid and record["port"] == port
        assert _gone_within(proc, 40)
        assert server_record.read(tmp_path / "state") is None     # and a clean end takes the record with it
    finally:
        proc.kill()


def test_a_request_moves_the_stop(tmp_path):
    proc, port = _start(tmp_path, "--idle-stop", "0.05")
    try:
        # more than the limit in total, but never a gap of it: the clock is the last request
        for _ in range(6):
            time.sleep(1.0)
            if proc.poll() is None:
                _get(port, "/api/v1/datasets")
        assert proc.poll() is None
        assert _gone_within(proc, 40)                           # then quiet: it goes
    finally:
        proc.kill()


def test_zero_never_stops(tmp_path):
    proc, port = _start(tmp_path, "--idle-stop", "0")
    try:
        assert not _gone_within(proc, 6)
        assert _get(port, "/api/v1/health") == 200
    finally:
        proc.kill()


def test_the_setting_defaults_to_never_and_takes_the_environment(monkeypatch, tmp_path):
    from annzarro.cli import load_config
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.delenv("ANNZARRO_SERVER_IDLE_STOP_MIN", raising=False)
    assert load_config(env="production", exit_on_invalid=False)["server"]["idle_stop_min"] == 0
    monkeypatch.setenv("ANNZARRO_SERVER_IDLE_STOP_MIN", "120")
    assert load_config(env="production", exit_on_invalid=False)["server"]["idle_stop_min"] == 120
