"""``server.proxy_count`` under ``annzarro start``: a real server behind a real reverse proxy that ends TLS. The server sees the visitor's own
address and https, for as many proxies as the setting says, and nothing a visitor claims about itself."""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from annzarro.server import server as server_module
from annzarro.server.auth import AuthManager
from annzarro.tests.browser.loading_helpers import free_port
from annzarro.tests.integration.forwarding_proxy import ForwardingProxy, Visitor, make_pem

pytestmark = pytest.mark.integration
needs_openssl = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl makes the proxy's certificate")
needs_addresses = pytest.mark.skipif(sys.platform == "darwin", reason="a Mac has no second loopback address by default")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PASSWORD = "the-right-password-1"


@contextmanager
def annzarro_start(folder, proxy_count, server=""):
    """``annzarro start`` with login on and one user, alice, and more lines of the ``server`` section; yields (port, the server's log)."""
    for name in ("home", "data"):
        (folder / name).mkdir()
    users, log, port = folder / "users.json", folder / "server.log", free_port()
    assert AuthManager(str(users)).create_user("alice", PASSWORD)
    site = folder / "site.yaml"
    site.write_text(f"server:\n  data_dir: \"{folder / 'data'}\"\n  log_file: \"{log}\"\n  proxy_count: {proxy_count}\n{server}"
                    f"auth:\n  enabled: true\n  user_file: \"{users}\"\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
    env.update(ANNZARRO_HOME=str(folder / "home"), ANNZARRO_HEADLESS="1", ANNZARRO_EXIT_WITH_PARENT=str(os.getpid()),
               PYTHONPATH=REPO + os.pathsep + env.get("PYTHONPATH", ""))
    with open(folder / "out", "wb") as out:
        proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--config", str(site), "--port", str(port), "--no-browser"],
                                cwd=REPO, env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + 90
        while True:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=2).close()
                break
            except OSError:
                assert proc.poll() is None and time.monotonic() < end, (folder / "out").read_text()[-3000:]
                time.sleep(0.2)
        yield port, lambda: log.read_text() + (folder / "out").read_text()
    finally:
        proc.terminate()
        proc.wait(20)


@contextmanager
def proxy(*args, **kwargs):
    it = ForwardingProxy(*args, **kwargs)
    try:
        yield it
    finally:
        it.close()


@needs_addresses
@pytest.mark.parametrize("proxies", [1, 2])
def test_wrong_passwords_count_for_the_visitor_who_typed_them(tmp_path, proxies):
    """One visitor is locked out, whatever address it claims; another, behind the same proxies, signs in."""
    with annzarro_start(tmp_path, proxies) as (port, log), proxy(port) as inner, proxy(inner.port) as outer:
        door = (inner if proxies == 1 else outer).port
        wrong, other = Visitor(door, address="127.0.0.2"), Visitor(door, address="127.0.0.3")
        for claimed in ("203.0.113.0", "203.0.113.1, 203.0.113.2", '"x', "unknown", ""):
            assert wrong.sign_in("not the password", {"X-Forwarded-For": claimed})[0] == 200
        assert "locked for 127.0.0.2 " in log(), "the address in the log is the visitor's"
        assert wrong.sign_in(PASSWORD, {"X-Forwarded-For": "203.0.113.99"})[0] == 200, "still locked, under any address it claims"
        assert other.sign_in(PASSWORD)[0] == 302
        assert "203.0.113." not in log()


@needs_openssl
def test_https_at_the_proxy_is_https_for_the_server(tmp_path):
    """The login cookie is marked Secure, and a change made on the page is taken."""
    pem = make_pem(tmp_path)
    with annzarro_start(tmp_path, 1) as (port, log), proxy(port, pem) as front:
        visitor = Visitor(front.port, pem[0])
        status, headers, _ = visitor.sign_in(PASSWORD)
        cookie = [v for n, v in headers if n.lower() == "set-cookie" and v.startswith("session=")]
        assert status == 302 and len(cookie) == 1
        assert "; Secure" in cookie[0]
        token = visitor.ask("GET", "/logout")[2].split('name="csrf_token" value="')[1].split('"')[0]
        assert visitor.ask("POST", "/logout", {"csrf_token": token})[0] == 302, log()[-1500:]


def test_without_the_setting_nobody_is_believed(tmp_path):
    """proxy_count 0: what a visitor or a proxy says about address, https and path changes nothing."""
    claims = {"X-Forwarded-For": "203.0.113.5", "X-Forwarded-Proto": "https", "X-Forwarded-Host": "lab.example.org", "X-Forwarded-Prefix": "/explore"}
    with annzarro_start(tmp_path, 0) as (port, log):
        visitor = Visitor(port)
        status, headers, _ = visitor.ask("GET", "/", headers=claims)
        assert status == 302 and dict(headers)["Location"].startswith("/login")
        for _ in range(5):
            assert visitor.sign_in("not the password", claims)[0] == 200
        assert "locked for 127.0.0.1 " in log() and "203.0.113." not in log()


@pytest.mark.parametrize("configured, dropped", [(None, True), (0, True), (1, False), (2, False)])
def test_the_headers_reach_the_app_only_where_a_proxy_is_trusted(configured, dropped):
    seen = {}

    def app(environ, start_response):
        seen.update(environ)
        return []

    claims = {"HTTP_" + name: "x" for name in ("X_FORWARDED_FOR", "X_FORWARDED_HOST", "X_FORWARDED_PROTO", "X_FORWARDED_PORT", "X_FORWARDED_BY",
                                               "FORWARDED")}
    with patch("waitress.serve") as serve:
        server_module._serve_with_waitress(app, "127.0.0.1", 0, proxy_count=configured)
    assert serve.call_args.kwargs["clear_untrusted_proxy_headers"] is False, "waitress would drop them without a word"
    list(serve.call_args.args[0]({**claims, "HTTP_HOST": "here"}, None))
    assert {name: seen.get(name) for name in claims} == ({name: None for name in claims} if dropped else claims)
    assert seen["HTTP_HOST"] == "here"


def test_a_visitor_behind_an_unknown_proxy_is_not_local(tmp_path):
    """What is meant for this computer is given to a caller on it, and not to a visitor of the proxy."""
    with annzarro_start(tmp_path, 0, "  metrics_enabled: true\n") as (port, _), proxy(port) as front:
        assert "annzarro_process_resident_memory_bytes" in Visitor(port).ask("GET", "/metrics")[2]
        assert "annzarro_process" not in Visitor(front.port).ask("GET", "/metrics")[2]


def test_the_memory_of_this_computer_is_not_told_to_a_visitor_behind_a_proxy(tmp_path):
    """The page plans with that number: it is right for a browser on this computer only."""
    with annzarro_start(tmp_path, 0) as (port, _), proxy(port) as front:
        told = {}
        for name, door in (("here", port), ("through the proxy", front.port)):
            visitor = Visitor(door)
            assert visitor.sign_in(PASSWORD)[0] == 302
            status, _, text = visitor.ask("GET", "/api/v1/config")
            assert status == 200
            told[name] = "host_memory_bytes" in ((json.loads(text).get("ui") or {}).get("memory") or {})
        assert told == {"here": True, "through the proxy": False}


@needs_addresses
def test_the_visitors_address_is_read_whatever_the_header_holds(tmp_path):
    """Behind one proxy the server sees the visitor's address."""
    with annzarro_start(tmp_path, 1, "  metrics_enabled: true\n  metrics_allow: [\"127.0.0.1/32\"]\n") as (port, _), proxy(port) as front:
        assert "annzarro_process" in Visitor(port).ask("GET", "/metrics")[2]
        visitor = Visitor(front.port, address="127.0.0.2")
        for claimed in ('"1.1.1.1', '1.1.1.1"', '"'):
            assert "annzarro_process" not in visitor.ask("GET", "/metrics", headers={"X-Forwarded-For": claimed})[2], claimed
