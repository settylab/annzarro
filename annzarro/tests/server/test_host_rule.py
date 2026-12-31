"""A server without sign-in answers only to its own names."""
import html
import logging
import re

import pytest

from annzarro.server import host_rule
from annzarro.server.core import create_app

LOCAL = {"host": "127.0.0.1"}
SHARED = {"host": "0.0.0.0"}
PAGE = {"Accept": "text/html,application/xhtml+xml"}


@pytest.fixture(autouse=True)
def this_machine(monkeypatch):
    monkeypatch.setattr("socket.gethostname", lambda: "Node17")
    monkeypatch.setattr("socket.getfqdn", lambda: "node17.cluster.example.org")
    host_rule._machine_names.cache_clear()
    yield
    host_rule._machine_names.cache_clear()


@pytest.fixture()
def build(tmp_path):
    def make(**extra):
        (tmp_path / "data").mkdir(exist_ok=True)
        return create_app({"data_dir": str(tmp_path / "data"), "state_dir": str(tmp_path / "state"), "log_file": str(tmp_path / "server.log"),
                           "panel_sets_dir": str(tmp_path / "panel-sets"), "auth_enabled": False, **LOCAL, **extra}).test_client()
    return make


@pytest.mark.parametrize("header", ["localhost", "LocalHost:1", "localhost.", "x.localhost:8000", "127.0.0.1:9", "[::1]:8000", "10.1.2.3:8000", "[2001:db8::1]"])
def test_loopback_names_and_addresses_are_answered(header):
    assert host_rule.allowed_host(LOCAL, header) and host_rule.allowed_host(SHARED, header)


@pytest.mark.parametrize("header", [None, "", ".", "evil.example:8000", "localhost.evil.example", "evillocalhost", "evil.example@localhost",
                                    "localhost:8000@evil.example", "localhost evil.example", "localhost/evil", "localhost\n", "127.1", "[evil.example]",
                                    "localhost,evil.example", "node17.evil.example"])
def test_any_other_name_and_a_missing_one_are_refused(header):
    assert not host_rule.allowed_host(LOCAL, header) and not host_rule.allowed_host(SHARED, header)


@pytest.mark.parametrize("name", ["node17:8080", "NODE17", "node17.cluster.example.org:8080"])
def test_a_shared_server_also_answers_the_computers_names(name):
    assert host_rule.allowed_host(SHARED, name) and host_rule.allowed_host({**LOCAL, "hosted": True}, name)
    assert not host_rule.allowed_host(LOCAL, name)


@pytest.mark.parametrize("base", [LOCAL, SHARED], ids=["local", "shared"])
def test_the_configured_host_and_the_listed_names_are_answered(base):
    config = {**base, "allowed_hosts": ["Atlas.example.org", "other.example.org"]}
    assert host_rule.allowed_host(config, "atlas.example.org:8000") and host_rule.allowed_host(config, "other.example.org")
    assert not host_rule.allowed_host(config, "x.atlas.example.org")
    assert host_rule.allowed_host({"host": "lab.example.org"}, "lab.example.org:8000")


@pytest.mark.parametrize("method,route", [("GET", "/"), ("GET", "/api/v1/datasets"), ("GET", "/api/v1/health"), ("GET", "/static/js/main.js"),
                                          ("POST", "/api/v1/sessions/save"), ("GET", "/no/such/route")])
def test_every_route_refuses_a_foreign_name(build, tmp_path, method, route):
    reply = build().open(route, method=method, json={"name": "injected", "view": {}},
                         headers={"Host": "evil.example:8000", "Origin": "http://evil.example:8000", "Sec-Fetch-Site": "same-origin"})
    assert reply.status_code == 403 and reply.get_json()["reason"] == "unknown_host" and reply.headers["Cache-Control"] == "no-store"
    assert not list(tmp_path.rglob("panel-sets/**/*.json"))


def test_a_person_gets_a_page_whose_lines_open_the_server(build, tmp_path, monkeypatch):
    reply = build().get("/", headers={"Host": "Lab-PC.example.org:8080", **PAGE})
    assert reply.status_code == 403 and reply.mimetype == "text/html"
    [yaml] = [html.unescape(block) for block in re.findall(r"<pre>(.*?)</pre>", reply.get_data(as_text=True), re.S)]
    from annzarro.utils.config_manager import ConfigManager
    (tmp_path / "site.yaml").write_text(yaml)
    (tmp_path / "other.yaml").write_text("server: {port: 8001}")

    def loaded(name):
        manager = ConfigManager()
        manager.load_config(env="production", config_path=str(tmp_path / name))
        return manager.to_flask_config()
    assert host_rule.allowed_host(loaded("site.yaml"), "lab-pc.example.org")
    assert not host_rule.allowed_host(loaded("other.yaml"), "lab-pc.example.org")
    monkeypatch.setenv("ANNZARRO_SERVER_ALLOWED_HOSTS", "lab-pc.example.org")
    assert host_rule.allowed_host(loaded("other.yaml"), "lab-pc.example.org")
    assert loaded("other.yaml").get("host_check", True) is True
    monkeypatch.setenv("ANNZARRO_SERVER_HOST_CHECK", "off")
    assert loaded("other.yaml")["host_check"] is False


@pytest.mark.parametrize("host", ["<script>alert(1)</script>", "a\"b", "$(id)", "-rf", "a" * 254, "\xfc.example"])
def test_what_is_no_host_name_is_not_repeated(build, host, tmp_path):
    client = build()
    page = client.get("/", environ_overrides={"HTTP_HOST": host}, headers=PAGE)
    api = client.get("/api/v1/datasets", environ_overrides={"HTTP_HOST": host})
    assert page.status_code == api.status_code == 403
    assert host not in page.get_data(as_text=True) + api.get_json()["error"] + (tmp_path / "server.log").read_text()


def test_the_log_says_the_line_to_add(build, tmp_path):
    build().get("/", headers={"Host": "lab.example.org:8080"})
    for handler in logging.getLogger().handlers:
        handler.flush()
    assert (tmp_path / "server.log").read_text().count("ANNZARRO_SERVER_ALLOWED_HOSTS=lab.example.org") == 1


def test_the_setting_off_and_sign_in_let_every_name_in(build, tmp_path):
    client = build(host_check=False)
    for route in ("/", "/api/v1/datasets", "/static/js/main.js"):
        assert client.get(route, headers={"Host": "evil.example:8000"}).status_code == 200, route
    client = build(auth_enabled=True, user_file=str(tmp_path / "users.json"))
    assert client.get("/login", headers={"Host": "evil.example"}).status_code == 200
    assert client.get("/api/v1/datasets", headers={"Host": "evil.example"}).status_code == 401


@pytest.mark.parametrize("hosted", [False, True], ids=["local", "shared"])
def test_behind_a_proxy_both_names_must_be_known(build, hosted):
    def ask(client, arrived, forwarded):
        return client.get("/api/v1/datasets", headers={"Host": arrived, "X-Forwarded-Host": forwarded}).status_code
    client = build(proxy_count=1, hosted=hosted, allowed_hosts=["atlas.example.org"])
    assert ask(client, "127.0.0.1", "atlas.example.org") == 200 and ask(client, "atlas.example.org", "atlas.example.org") == 200
    assert ask(client, "127.0.0.1", "evil.example") == 403
    assert ask(client, "evil.example", "localhost") == 403 and ask(client, "evil.example", "atlas.example.org") == 403
    client = build(hosted=hosted, allowed_hosts=["atlas.example.org"])       # no proxy declared: the forwarded name counts for nothing
    assert ask(client, "evil.example", "atlas.example.org") == 403 and ask(client, "127.0.0.1", "evil.example") == 200


def test_the_address_for_agents_is_a_name_of_the_server_and_its_routes_say_the_code(build):
    client = build(agent={"connections": True, "public_url": "https://public.example.org/a"})
    assert client.get("/api/v1/datasets", headers={"Host": "public.example.org:8000"}).status_code == 200
    for path in ("/api/v1/agent/hello", "/mcp"):
        reply = client.open(path, method="POST" if path == "/mcp" else "GET", headers={"Host": "evil.example", **PAGE})
        assert (reply.status_code, reply.get_json()) == (403, {"error": "unknown_host"}), path


def test_the_body_of_a_refused_request_is_never_read(tmp_path):
    """The rule is before every other hook: a chunked body is otherwise read up to the cap to find its length."""
    from werkzeug.test import EnvironBuilder, run_wsgi_app
    reads = []

    class Body:
        def read(self, *a):
            reads.append(a)
            return b""
    app = create_app({**LOCAL, "auth_enabled": False, "data_dir": str(tmp_path), "state_dir": str(tmp_path / "state"), "max_request_mb": 1})
    environ = EnvironBuilder(path="/api/v1/datasets", method="POST", headers={"Host": "evil.example", "Transfer-Encoding": "chunked"}).get_environ()
    environ.pop("CONTENT_LENGTH", None)
    environ["wsgi.input"] = Body()
    _, status, _ = run_wsgi_app(app, environ, buffered=True)
    assert status.startswith("403") and not reads


def test_the_rule_is_installed_once_and_before_every_other_hook(build):
    hooks = build().application.before_request_funcs[None]
    ours = [n for n, hook in enumerate(hooks) if hook.__module__ == "annzarro.server.host_rule"]
    assert ours == [0], [f"{hook.__module__}.{hook.__name__}" for hook in hooks]
