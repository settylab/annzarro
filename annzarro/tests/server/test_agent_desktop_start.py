"""A real ``annzarro start`` as the desktop app runs it (M3-CONTRACT 10.0, 10.1, 10.4; review of the lane, B1): the arguments of
``serverArgs`` and the variables of desktop/electron/server-env.json, no ``--agents``. The configuration layer, the
registration of the routes, the endpoint file, ``--app`` and a stop by SIGTERM, together: a test that reads the merged dictionary or
builds the app from one does not ask the policy resolver what the server asks it."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = str(Path(__file__).resolve().parents[3])
# the variables the app sets, from the file the app reads (desktop/electron/server-env.json), as scripts/smoke_server.py loads them
APP = json.loads((Path(REPO) / "annzarro" / "desktop" / "electron" / "server-env.json").read_text(encoding="utf-8"))
pytestmark = pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as reply:
            return reply.status, reply.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


class Server:
    def __init__(self, tmp_path, env_extra, user_yaml=None, ready=(200,)):
        home, xdg, data, state = (tmp_path / name for name in ("home", "xdg", "data", "state"))
        for folder in (home, xdg / "annzarro", data, state):
            folder.mkdir(parents=True, exist_ok=True)
        os.chmod(home, 0o700)
        os.chmod(state, 0o700)
        if user_yaml:
            (xdg / "annzarro" / "config.yaml").write_text(user_yaml, encoding="utf-8")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = {name: value for name, value in os.environ.items() if not name.startswith("ANNZARRO_")}
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(xdg), PYTHONIOENCODING="utf-8", PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""), **env_extra)
        self.env, self.url, self.endpoint = env, f"http://127.0.0.1:{port}", home / ".annzarro" / "agent-endpoint.json"
        self.log = tmp_path / "server.log"
        with open(self.log, "wb") as out:
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
                 "--state-dir", str(state), "--auth-disabled", "--no-browser"], env=env, cwd=str(tmp_path), stdout=out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and self.proc.poll() is None:
            try:
                if _get(self.url + "/api/v1/config")[0] in ready:
                    return
            except OSError:
                pass
            self.proc_wait(0.2)
        self.proc.kill()
        pytest.fail("the server did not start:\n" + self.log.read_text(encoding="utf-8")[-3000:])

    def proc_wait(self, seconds):
        try:
            self.proc.wait(seconds)
        except subprocess.TimeoutExpired:
            pass

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "annzarro.cli", *args], env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=60)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
        try:
            return self.proc.wait(30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return self.proc.wait()


def test_in_the_app_agents_work_without_a_flag_and_the_endpoint_goes_at_sigterm(tmp_path):
    server = Server(tmp_path, APP)
    try:
        assert _get(server.url + "/api/v1/agent/hello")[0] == 200, "agents are on by default in the app"
        code, body = _get(server.url + "/agent/lane")
        assert code == 403 and "locked" in body, (code, body[:200])
        record = json.loads(server.endpoint.read_text(encoding="utf-8"))
        assert sorted(record) == ["host", "instance", "pid", "started", "state_dir"] and record["pid"] == server.proc.pid, record
        paired = server.cli("agent", "connect", "--app", "--name", "probe")
        assert paired.returncode == 0, (paired.stdout, paired.stderr)
    finally:
        status = server.stop()
    assert status == 0, server.log.read_text(encoding="utf-8")[-3000:]
    assert not server.endpoint.exists(), "the endpoint file was left after SIGTERM"


@pytest.mark.parametrize("how", ["user_file", "env_var", "not_the_app"])
def test_off_is_absent_in_a_real_start(tmp_path, how):
    env = dict(APP)
    if how == "env_var":
        env["ANNZARRO_AGENT_CONNECTIONS"] = "false"
    if how == "not_the_app":
        del env["ANNZARRO_ELECTRON_MODE"]
    server = Server(tmp_path, env, "agent:\n  connections: false\n" if how == "user_file" else None)
    try:
        assert _get(server.url + "/api/v1/agent/hello")[0] == 404
        assert _get(server.url + "/agent/lane")[1] == _get(server.url + "/")[1]
        assert not server.endpoint.parent.exists()
    finally:
        server.stop()


def test_the_apps_server_refuses_a_foreign_host_on_every_kind_of_agent_route(tmp_path):
    """Q18: agents are on in the app from the first start only with the Host rule (a page at another name that resolves to 127.0.0.1
    must get nothing). A real start as the app, agents on by the ``defaults:desktop`` layer alone."""
    server = Server(tmp_path, APP)
    try:
        def ask(path, host, method="GET"):
            headers = {"Content-Type": "application/json", **({"Host": host} if host else {})}
            request = urllib.request.Request(server.url + path, headers=headers, method=method, data=b"{}" if method == "POST" else None)
            try:
                with urllib.request.urlopen(request, timeout=10) as reply:
                    return reply.status, reply.read().decode()
            except urllib.error.HTTPError as error:
                return error.code, error.read().decode()

        routes = [("/api/v1/agent/hello", "GET"), ("/api/v1/agent/state", "GET"), ("/api/v1/agent/pair", "POST"), ("/mcp", "POST"),
                  ("/agent/lane", "GET"), ("/api/v1/agent/local/hello", "POST"), ("/api/v1/agent/local/unlock", "POST")]
        port = server.url.rsplit(":", 1)[1]
        own = ask("/api/v1/agent/hello", None)
        assert own[0] == 200, "the app's own name is answered, so agents really are on"
        for path, method in routes:
            for host in ("evil.example", f"evil.example:{port}"):
                status, body = ask(path, host, method)
                assert (status, json.loads(body)) == (403, {"error": "unknown_host"}), (path, host, status, body)
    finally:
        server.stop()
