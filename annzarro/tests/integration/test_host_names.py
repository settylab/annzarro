"""``annzarro start`` and ``annzarro serve`` without sign-in, opened under different names, directly and through a real reverse proxy."""
import http.client
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from annzarro.tests.browser.loading_helpers import free_port
from annzarro.tests.integration.forwarding_proxy import ForwardingProxy, Visitor

pytestmark = pytest.mark.integration
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def asked(port, name, path="/api/v1/datasets", **headers):
    return Visitor(port).ask("GET", path, headers={"Host": name, **headers})


@pytest.mark.parametrize("command", ["start", "serve"])
def test_a_server_under_its_names(tmp_path, command):
    if command == "serve" and importlib.util.find_spec("gunicorn") is None:
        pytest.skip("annzarro serve needs gunicorn")
    (tmp_path / "data").mkdir()
    port, site = free_port(), tmp_path / "site.json"
    site.write_text(json.dumps({"server": {"data_dir": str(tmp_path / "data"), "workers": 1, "hosted": True, "proxy_count": 1,
                                           "allowed_hosts": ["atlas.example.org"]}, "auth": {"enabled": False}}))
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
    env.update(ANNZARRO_HOME=str(tmp_path / "home"), ANNZARRO_HEADLESS="1", PYTHONPATH=REPO + os.pathsep + env.get("PYTHONPATH", ""))
    with open(tmp_path / "out", "wb") as out:
        proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", command, "--config", str(site), "--port", str(port)],
                                cwd=REPO, env=env, stdout=out, stderr=subprocess.STDOUT)
    front = None
    try:
        end = time.monotonic() + 90
        while True:
            try:
                Visitor(port).ask("GET", "/api/v1/health")
                break
            except (OSError, http.client.BadStatusLine):          # nobody there yet; or the port, free still, was given to this very question, which then reads itself
                assert proc.poll() is None and time.monotonic() < end, (tmp_path / "out").read_text()[-3000:]
                time.sleep(0.2)
        for name in (f"{socket.gethostname()}:{port}", f"{socket.getfqdn()}:{port}", f"127.0.0.1:{port}", "localhost:9999", "atlas.example.org"):
            assert asked(port, name)[0] == 200, name
        status, _, text = asked(port, "alias.example.org:8080", "/", Accept="text/html")
        assert status == 403 and 'allowed_hosts: ["alias.example.org"]' in text
        assert asked(port, "alias.example.org", "/static/js/main.js")[0] == 403
        assert "ANNZARRO_SERVER_ALLOWED_HOSTS=alias.example.org" in (tmp_path / "out").read_text()
        front = ForwardingProxy(port)
        assert asked(front.port, "atlas.example.org")[0] == 200 and asked(front.port, "evil.example")[0] == 403
    finally:
        if front:
            front.close()
        proc.terminate()
        proc.wait(20)
