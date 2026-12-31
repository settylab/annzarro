"""The desktop app's server side (M3-CONTRACT 10): the lane-host document and the endpoint file, both only where agents are on AND the
server is the app's (``ANNZARRO_ELECTRON_MODE=1``)."""
import ast
import json
import os
import re
import signal
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from annzarro.server import static_versions
from annzarro.server.agent import desktop
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.agent_helpers import make_agent_app, state_dir_of, owner_headers
from annzarro.tests.server.route_reach import agent_rules

INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718"


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(path))
    return path


@pytest.fixture
def app_mode(monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")


@pytest.fixture
def not_app(monkeypatch):
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)


def _endpoint(home):
    return home / ".annzarro" / "agent-endpoint.json"


def _rules(app):
    return {r.rule for r in agent_rules(app)}


def test_the_lane_document_needs_the_owner_header_and_carries_both_policies(tmp_path, home, app_mode):
    app = make_agent_app(tmp_path)
    client = app.test_client()
    refused = client.get("/agent/lane")
    assert (refused.status_code, refused.get_json()) == (403, {"error": "locked"})
    reply = client.get("/agent/lane", headers=owner_headers(app))
    assert reply.status_code == 200
    policy = reply.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in policy and "connect-src 'self'" in policy and "script-src 'self'" in policy
    assert reply.headers["Cache-Control"] == "no-store"


def test_the_lane_document_is_the_lane_and_nothing_else(tmp_path, home, app_mode):
    app = make_agent_app(tmp_path)
    html = app.test_client().get("/agent/lane", headers=owner_headers(app)).get_data(as_text=True)
    assert 'name="annzarro-root"' in html
    assert html.count("<script") - html.count('<script type="importmap">') == 1 and "js/agents/lane-host.js" in html and 'type="module"' in html
    assert "<button" not in html and "<a " not in html and "boot.js" not in html


def test_the_lane_document_names_its_module_under_the_build_token_and_admits_its_import_map(tmp_path, home, app_mode):
    # a stage frame the lane fills with `srcdoc` inherits this policy: the map in it runs only if the lane's policy admits it
    app = make_agent_app(tmp_path)
    reply = app.test_client().get("/agent/lane", headers=owner_headers(app))
    html = reply.get_data(as_text=True)
    found = re.search(r'<script type="importmap">(.*?)</script>', html, re.S)
    assert found, "the lane document carries the import map"
    script_src = next(d for d in reply.headers["Content-Security-Policy"].split(";") if d.strip().startswith("script-src")).split()
    assert script_src == ["script-src", "'self'", static_versions.csp_hash(found.group(1))]
    assert re.search(r'src="/static/v-[^/"]+/js/agents/lane-host\.js"', html), html


def test_on_another_server_the_lane_route_does_not_exist(tmp_path, home, not_app):
    app = make_agent_app(tmp_path)
    assert "/agent/lane" not in _rules(app)
    reply = app.test_client().get("/agent/lane", headers=owner_headers(app))
    assert "js/agents/lane-host.js" not in reply.get_data(as_text=True)


def test_the_app_with_agents_off_has_no_lane_and_no_endpoint_file(tmp_path, home, app_mode):
    (tmp_path / "data").mkdir()
    app = make_app(tmp_path, auth=False, state_dir=str(tmp_path / "state"))
    assert agent_rules(app) == []
    assert not (home / ".annzarro").exists()


def test_a_server_that_is_not_the_apps_writes_no_endpoint_file(tmp_path, home, not_app):
    make_agent_app(tmp_path)
    assert not _endpoint(home).exists()


def test_the_endpoint_file_is_private_points_at_the_state_directory_and_holds_no_address_or_secret(tmp_path, home, app_mode):
    app = make_agent_app(tmp_path)
    path = _endpoint(home)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"instance", "state_dir", "pid", "started", "host"}
    assert data["instance"] == app.extensions["annzarro_agent"].instance
    assert Path(data["state_dir"]) == tmp_path / "state" and data["pid"] == os.getpid()
    assert not {"url", "secret", "token", "key"} & set(data)


def test_a_directory_others_can_read_gets_the_file_and_keeps_its_permissions(tmp_path, home, app_mode):
    """``~/.annzarro`` is 0755 on most installs; the file holds no secret and is 0600 itself."""
    (home / ".annzarro").mkdir(mode=0o755)
    os.chmod(home / ".annzarro", 0o755)
    make_agent_app(tmp_path)
    assert _endpoint(home).is_file() and stat.S_IMODE(_endpoint(home).stat().st_mode) == 0o600
    assert stat.S_IMODE((home / ".annzarro").stat().st_mode) == 0o755


def test_a_directory_others_can_write_gets_no_file_and_keeps_its_permissions(tmp_path, home, app_mode, monkeypatch):
    said = []
    monkeypatch.setattr(desktop.logger, "warning", lambda text, *args: said.append(text % args))
    (home / ".annzarro").mkdir(mode=0o775)
    os.chmod(home / ".annzarro", 0o775)
    make_agent_app(tmp_path, state_dir=str(state_dir_of(tmp_path)))
    assert not _endpoint(home).exists()
    assert stat.S_IMODE((home / ".annzarro").stat().st_mode) == 0o775
    assert any("agent-endpoint.json" in line and "0775" in line for line in said), said


def _plant(home, **record):
    (home / ".annzarro").mkdir(mode=0o700, exist_ok=True)
    _endpoint(home).write_text(json.dumps(record), encoding="utf-8")
    os.chmod(_endpoint(home), 0o600)


def _dead_pid():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def test_a_file_left_by_a_stopped_server_is_replaced_and_a_live_servers_is_kept(tmp_path, home):
    _plant(home, instance="a" * 32, state_dir="/data/proj-x", pid=_dead_pid(), started="x")
    assert desktop.write_endpoint(INSTANCE, "/data/proj-y") is None
    assert json.loads(_endpoint(home).read_text(encoding="utf-8"))["instance"] == INSTANCE
    _plant(home, instance="a" * 32, state_dir="/data/proj-x", pid=os.getppid(), started="x")
    assert desktop.write_endpoint(INSTANCE, "/data/proj-y")
    assert json.loads(_endpoint(home).read_text(encoding="utf-8"))["instance"] == "a" * 32


def test_a_clean_stop_removes_only_its_own_file(home):
    assert desktop.write_endpoint(INSTANCE, "/data/proj-x") is None
    desktop.remove_endpoint("b" * 32)
    assert _endpoint(home).exists()
    desktop.remove_endpoint(INSTANCE)
    assert not _endpoint(home).exists()


STOPPED = """
import sys, time
from annzarro.server import static_versions
from annzarro.server.agent import desktop
desktop.write_endpoint(sys.argv[1], "/data/proj-x")
desktop.stop_cleanly(sys.argv[1])
print("ready", flush=True)
for _ in range(600):
    time.sleep(0.1)          # one long sleep can miss a signal that comes just before it
"""


@pytest.mark.skipif(not hasattr(signal, "SIGTERM") or os.name == "nt", reason="POSIX signals")
def test_the_stop_the_app_sends_is_a_clean_one(home):
    """The app stops its server with SIGTERM, which by default ends Python with no exit handler run."""
    child = subprocess.Popen([sys.executable, "-c", STOPPED, INSTANCE], stdout=subprocess.PIPE, text=True, encoding="utf-8",
                             env={**os.environ, "HOME": str(home)})
    try:
        assert child.stdout.readline().strip() == "ready" and _endpoint(home).exists()
        child.send_signal(signal.SIGTERM)
        assert child.wait(30) == 0
    finally:
        child.kill()
        child.stdout.close()
    assert not _endpoint(home).exists()


def test_no_agent_sentence_says_server_but_through_the_words_of_the_host():
    """M3-CONTRACT 10.4: the app never says "server" about itself, so an agent sentence takes the word from utils/host_words."""
    words = re.compile(r"\b(servers?|upload\w*|host(ed|s)?|remote)\b", re.I)
    bad = []
    for path in sorted(Path(desktop.__file__).parent.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        unseen = set()
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                unseen.add(id(body[0].value))                                  # a docstring
            if isinstance(node, ast.Call) and getattr(getattr(node.func, "value", None), "id", "") == "logger":
                unseen.update(id(part) for part in ast.walk(node))             # the log is not the app's text
        bad += [f"{path.name}:{n.lineno}: {n.value}" for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in unseen and " " in n.value and words.search(n.value)]
    assert bad == []


@pytest.mark.parametrize("app,word", [(False, "This server does not let agents"), (True, "AnnZarro does not let agents")])
def test_the_drawing_refusal_uses_the_word_of_its_host(monkeypatch, app, word):
    from annzarro.server.agent import render_tools
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    if app:
        monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    assert render_tools.sentence("images_not_offered").startswith(word)
