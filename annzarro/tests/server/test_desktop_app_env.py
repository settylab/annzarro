"""The server started with exactly the variables the desktop app gives it has the desktop-only behaviour on.

The app's variables are annzarro/desktop/electron/server-env.json (state-logic.js ``serverEnv`` adds the instance id). A server
started with ``ANNZARRO_ELECTRON_APP`` alone looked like the desktop app to the update check and the browser opener but not to
the policy, the write-flag routes or the page's ``electron_mode``: those need ``ANNZARRO_ELECTRON_MODE=1``.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote

import pytest

ENV_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "electron", "server-env.json")


def app_env():
    with open(ENV_FILE, encoding="utf-8") as f:
        return json.load(f)


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


@pytest.fixture
def desktop_server(tmp_path):
    port = free_port()
    data = tmp_path / "data"
    data.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
    env.update(app_env(), ANNZARRO_HOME=str(tmp_path / "state"), ANNZARRO_INSTANCE_ID="t")
    cmd = [sys.executable, "-c", "from annzarro.cli import main; main()", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
           "--state-dir", str(tmp_path / "state"), "--auth-disabled", "--no-browser"]
    proc = subprocess.Popen(cmd, env=env, cwd=str(tmp_path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 90
        while True:
            if proc.poll() is not None:
                pytest.fail(f"server exited with {proc.returncode}")
            if time.time() > deadline:
                pytest.fail("server did not answer")
            try:
                get(base + "/api/v1/datasets")
                break
            except OSError:
                time.sleep(0.3)
        yield base, data
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_app_variables_include_the_mode_switch():
    assert app_env()["ANNZARRO_ELECTRON_MODE"] == "1"


def test_server_with_the_apps_variables_is_the_desktop_server(desktop_server):
    base, _ = desktop_server
    status, body = get(base + "/api/v1/config")
    assert status == 200 and json.loads(body)["electron_mode"] is True
    # a desktop-only route answers with its own JSON refusal, not the 404 of a route that does not exist
    status, body = get(base + "/api/v1/dataset/write-flag?path=" + quote("/nonexistent.h5ad"))
    assert "reason" in json.loads(body), (status, body)
