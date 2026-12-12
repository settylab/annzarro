"""A server without sign-in answers only to its own names (M2-CONTRACT 3h item 4: the DNS-rebinding rule)."""
import socket

import pytest

from annzarro.server import host_rule
from annzarro.server.core import create_app

LOCAL = {"auth_enabled": False, "host": "127.0.0.1"}
SHARED = {"auth_enabled": False, "host": "0.0.0.0"}

SERVED = ["localhost", "localhost:8000", "LocalHost:1", "x.localhost", "x.localhost:8000", "127.0.0.1", "127.0.0.1:9", "[::1]", "[::1]:8000",
          "10.1.2.3:8000", "[2001:db8::1]"]
REFUSED = [None, "", "evil.example", "evil.example:8000", "localhost.evil.example", "evillocalhost", "evil.example@localhost",
           "localhost@evil.example", "localhost:8000@evil.example", "localhost evil.example", "localhost/evil", "::1", "127.1", "[evil.example]"]


@pytest.mark.parametrize("header", SERVED)
def test_loopback_names_and_addresses_are_answered(header):
    assert host_rule.allowed_host(LOCAL, header)
    assert host_rule.allowed_host(SHARED, header)


@pytest.mark.parametrize("header", REFUSED)
def test_any_other_name_and_a_missing_one_are_refused(header):
    assert not host_rule.allowed_host(LOCAL, header)
    assert not host_rule.allowed_host(SHARED, header)


def test_a_shared_server_also_answers_its_own_names_and_a_local_one_does_not():
    names = {"atlas.example.org", socket.gethostname(), "lab.example.org", "public.example.org"}
    config = {**SHARED, "allowed_hosts": ["atlas.example.org"], "agent": {"public_url": "https://public.example.org/a"}}
    for name in names - {"lab.example.org"}:
        assert host_rule.allowed_host(config, f"{name}:8000"), name
    assert host_rule.allowed_host({**config, "host": "lab.example.org"}, "lab.example.org")
    for name in names - {socket.gethostname().lower()}:
        assert not host_rule.allowed_host({**config, "host": "127.0.0.1"}, name), name
    assert not host_rule.allowed_host(config, "other.example.org")
    assert host_rule.allowed_host({**config, "allowed_hosts": "one.example.org"}, "one.example.org")


def test_sign_in_makes_the_rule_unneeded():
    assert host_rule.allowed_host({"auth_enabled": True, "host": "0.0.0.0"}, "evil.example")


@pytest.fixture()
def build(tmp_path):
    def make(**extra):
        config = {"data_dir": str(tmp_path / "data"), "state_dir": str(tmp_path / "state"),
                  "panel_sets_dir": str(tmp_path / "panel-sets"), "auth_enabled": False, "host": "127.0.0.1", **extra}
        (tmp_path / "data").mkdir(exist_ok=True)
        return create_app(config)
    return make


ROUTES = [("GET", "/"), ("GET", "/api/v1/datasets"), ("GET", "/api/v1/data/dataset_structure?dataset_path=x"),
          ("GET", "/api/v1/config"), ("GET", "/api/v1/health"), ("GET", "/static/js/main.js"), ("POST", "/api/v1/sessions/save"),
          ("GET", "/no/such/route")]


@pytest.mark.parametrize("method,route", ROUTES)
def test_every_route_refuses_a_foreign_name(build, method, route):
    client = build().test_client()
    reply = client.open(route, method=method, headers={"Host": "evil.example:8000", "Origin": "http://evil.example:8000",
                                                       "Sec-Fetch-Site": "same-origin"}, json={"name": "injected"})
    assert reply.status_code == 403 and reply.get_json() == {"error": "unknown_host"}
    assert reply.headers["Cache-Control"] == "no-store"


def test_the_rebinding_write_leaves_nothing_behind(build, tmp_path):
    client = build().test_client()
    client.post("/api/v1/sessions/save", json={"name": "injected", "view": {}},
                headers={"Host": "evil.example", "Origin": "http://evil.example", "Sec-Fetch-Site": "same-origin"})
    folder = tmp_path / "panel-sets"
    assert not folder.exists() or not list(folder.rglob("*.json"))


def test_own_names_are_served_and_a_missing_host_is_not(build):
    client = build().test_client()
    for host in ("localhost", "127.0.0.1:8000", "[::1]:8000", "a.localhost"):
        assert client.get("/api/v1/datasets", headers={"Host": host}).status_code == 200, host
    environ_without = client.get("/api/v1/datasets", environ_overrides={"HTTP_HOST": ""})
    assert environ_without.status_code == 403


def test_a_local_server_judges_the_host_as_it_arrived(build):
    """With a declared proxy on a loopback server, a page can send X-Forwarded-Host itself: it admits nothing there."""
    client = build(proxy_count=1).test_client()
    reply = client.get("/api/v1/datasets", headers={"Host": "evil.example", "X-Forwarded-Host": "localhost"})
    assert reply.status_code == 403
    assert client.get("/api/v1/datasets", headers={"Host": "127.0.0.1:8000"}).status_code == 200


def test_a_shared_server_behind_a_declared_proxy_judges_the_forwarded_name(build):
    client = build(proxy_count=1, host="0.0.0.0", allowed_hosts=["atlas.example.org"]).test_client()
    ask = lambda name: client.get("/api/v1/datasets", headers={"Host": "127.0.0.1", "X-Forwarded-Host": name}).status_code
    assert ask("atlas.example.org") == 200 and ask("evil.example") == 403


def test_the_body_of_a_refused_request_is_never_read(tmp_path):
    """The rule is before every other hook: a chunked body is otherwise read up to the cap to find its length."""
    from werkzeug.test import EnvironBuilder, run_wsgi_app
    reads = []

    class Body:
        def read(self, *a):
            reads.append(a)
            return b""
    app = create_app({**LOCAL, "data_dir": str(tmp_path), "max_request_mb": 1})
    environ = EnvironBuilder(path="/api/v1/datasets", method="POST", headers={"Host": "evil.example", "Transfer-Encoding": "chunked"}).get_environ()
    environ.pop("CONTENT_LENGTH", None)
    environ["wsgi.input"] = Body()
    _, status, _ = run_wsgi_app(app, environ, buffered=True)
    assert status.startswith("403") and not reads
