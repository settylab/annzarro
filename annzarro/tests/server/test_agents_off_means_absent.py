"""``agent.connections`` is off by default, and off means absent (design 0.10.0, HANDOVER section 3 and amendment 4, "Off means absent").

Off: no agent route in the URL map (none registered, not merely refused), no Agents button or any agent word in the served
page, no run file or agent folder in the state directory. M1 declares the switch with nothing behind it, so the same holds when it is
switched on: that assertion was the one M2 replaced when the connection came: the page then loads exactly the agent script and style (``test_on_the_page_loads_the_agent_script_and_style_and_nothing_else_of_agents``).
"""
import os
import re

import pytest

from annzarro.server.policy import REGISTRY, load_declarations
from annzarro.server.policy import agents
from annzarro.server.agent import activity, desktop, instance, limits, owner, proposals, renders, store
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.route_reach import agent_rules

load_declarations()
AGENT_WORD = re.compile(r"agents?\b", re.I)


def _tree(root):
    """Every file and folder under ``root``, relative."""
    out = []
    for d, dirs, names in os.walk(root):
        out += [os.path.relpath(os.path.join(d, n), root) for n in dirs + names]
    return sorted(out)


def _page(app):
    client = app.test_client()
    if app.config.get("auth_enabled"):
        page = client.get("/login").get_data(as_text=True)
        token = re.search(r'name="login_csrf" value="([^"]+)"', page).group(1)
        assert client.post("/login", data={"username": "alice", "password": "correct horse battery", "login_csrf": token}).status_code == 302
    response = client.get("/")
    assert response.status_code == 200
    return client, response.get_data(as_text=True)


def test_the_key_is_declared_off_and_alone():
    key = REGISTRY.get("agent.connections")
    assert key is not None and key.default is False and key.scope == "server" and key.combine == "restrict"
    assert key.client is False, "the page is not told about a switch that has no page behaviour"


def test_off_is_the_default_of_a_server(tmp_path):
    assert agents.enabled(make_app(tmp_path).config) is False


@pytest.mark.parametrize("value", [False, None, "on", "true", 1, "yes"])
def test_only_a_true_boolean_turns_it_on(tmp_path, value):
    """YAML's own `on` is already a boolean by the time it gets here; a string or number is not an operator's yes."""
    assert agents.enabled({"agent": {"connections": value}}) is False


def test_a_true_boolean_turns_it_on():
    assert agents.enabled({"agent": {"connections": True}}) is True
    assert agents.enabled({}) is False


def test_off_the_url_map_has_no_agent_rule(tmp_path):
    app = make_app(tmp_path)
    assert agent_rules(app) == []
    assert "agent" not in app.blueprints and not [b for b in app.blueprints if "agent" in b.lower() or "mcp" in b.lower()]
    # one address answers: the fixed text that tells an agent with a prompt that agents are off (test_agent_text.py)
    assert [r.rule for r in app.url_map.iter_rules() if AGENT_WORD.search(r.rule) or r.rule.startswith("/mcp")] == ["/agent"]
    assert [r.endpoint for r in app.url_map.iter_rules() if AGENT_WORD.search(r.endpoint) or "mcp" in r.endpoint.lower()] == []


@pytest.mark.parametrize("auth", [True, False])
def test_off_the_served_page_has_no_agent_ui(tmp_path, auth):
    app = make_app(tmp_path, auth=auth)
    _, html = _page(app)
    assert AGENT_WORD.findall(html) == [], "no Agents button, lock icon, label or script of agents in the page"
    sources = re.findall(r'<(?:script|link)\b[^>]*\b(?:src|href)="([^"]+)"', html)
    assert sources and [s for s in sources if re.search(r"agent|mcp", s, re.I)] == []


#: every name the agent modules give a file or folder of their own, from the modules, and anything else that says agent or mcp
AGENT_NAMES = (instance.FILE_NAME, store.FILE, limits.FILE, activity.FILE, desktop.ENDPOINT_FILE, renders.STORE_FILE,
               renders.DIR, proposals.DIR, owner.TOKENS_FILE, owner.HANDSHAKE_FILE)
AGENT_FILE = re.compile(r"agent|mcp|(^|/)%s(/|$)|(^|/)(%s)" % (owner.RUN_DIR, "|".join(map(re.escape, AGENT_NAMES))), re.I)


def _agent_files(tmp_path):
    """Agent-looking files under the data tree and under the state directory (where the run file of design A4 lives)."""
    from annzarro.utils import paths
    state = paths.user_state_dir()
    return ([p for p in _tree(tmp_path) if AGENT_FILE.search(p)],
            [p for p in _tree(state) if AGENT_FILE.search(p)])


def test_off_nothing_is_written_for_agents(tmp_path):
    from annzarro.utils import paths
    app = make_app(tmp_path)
    client, _ = _page(app)
    for path in ("/api/v1/config", "/api/v1/policy/effective", "/api/v1/auth/me"):
        client.get(path)
    assert _tree(tmp_path), "the app wrote its own files, so the walk saw something"
    assert os.path.isdir(paths.user_state_dir()), "the state directory exists, so the walk below is not vacuous"
    assert _agent_files(tmp_path) == ([], [])


def test_the_walk_sees_a_run_file_planted_in_the_state_directory(tmp_path):
    """Negative control: the state directory is a different temporary directory from tmp_path, and a run file written
    there while the switch is off must be caught by the walk."""
    from annzarro.utils import paths
    make_app(tmp_path)
    run = os.path.join(paths.user_state_dir(), "run")
    os.makedirs(run, exist_ok=True)
    with open(os.path.join(run, "agent-x.json"), "w", encoding="utf-8") as fh:
        fh.write("{}")
    data_side, state_side = _agent_files(tmp_path)
    assert data_side == [] and state_side == ["run", os.path.join("run", "agent-x.json")]


@pytest.mark.parametrize("name", AGENT_NAMES)
def test_the_walk_sees_each_file_the_agent_modules_name(tmp_path, name):
    """Negative control for every name: ``instance-id`` says neither agent nor run."""
    from annzarro.utils import paths
    make_app(tmp_path)
    with open(os.path.join(paths.user_state_dir(), name), "w", encoding="utf-8") as fh:
        fh.write("x")
    assert _agent_files(tmp_path) == ([], [name])


def test_off_an_agent_address_is_answered_as_any_unknown_address(tmp_path):
    """The server answers an unknown address with the page itself (the single-page fallback ``/<path:path>``) or a JSON 404 under
    ``/api``: an agent address gets the same, so nothing answers as an agent interface would, not even a 401 or a hello."""
    client = make_app(tmp_path, auth=False).test_client()
    page = client.get("/").get_data()
    for path in ("/mcp", "/agent/hello", "/some/unknown/address"):
        reply = client.get(path)
        assert (reply.status_code, reply.get_data()) == (200, page), path
        assert client.post(path, json={}).status_code in (404, 405), path
    reply = client.get("/api/v1/agent/hello")
    assert reply.status_code == 404 and reply.get_json() == client.get("/api/v1/some/unknown").get_json()


def test_off_nothing_is_imported_for_the_agent_interface_into_the_url_map_even_with_a_state_directory(tmp_path):
    """A state directory is given and no agent file appears in it: instance id, run folder and grants are written only when on."""
    app = make_app(tmp_path, auth=False, state_dir=str(tmp_path / "state"))
    client, _ = _page(app)
    client.get("/api/v1/agent/hello"), client.post("/mcp", json={})
    assert not (tmp_path / "state").exists() or [p for p in _tree(tmp_path / "state") if re.search(r"agent|instance|run|mcp", p, re.I)] == []


@pytest.mark.parametrize("auth", [True, False])
def test_on_the_agent_set_is_registered_and_off_it_is_not(tmp_path, auth):
    (tmp_path / "on").mkdir(), (tmp_path / "off").mkdir()
    on = make_app(tmp_path / "on", auth=auth, agent={"connections": True}, state_dir=str(tmp_path / "on" / "state"))
    off = make_app(tmp_path / "off", auth=auth, state_dir=str(tmp_path / "off" / "state"))
    from annzarro.tests.server.test_route_reach import DOCUMENTED, DOCUMENTED_LOGIN_OFF
    assert {r.rule for r in agent_rules(on)} == DOCUMENTED | (set() if auth else DOCUMENTED_LOGIN_OFF)
    assert agent_rules(off) == []
    assert "agent" in on.blueprints and "agent" not in off.blueprints


def test_on_with_login_only_the_instance_id_and_the_empty_run_directory_exist_before_a_page_asks_for_more(tmp_path):
    make_app(tmp_path, auth=True, agent={"connections": True}, state_dir=str(tmp_path / "state"))
    names = _tree(tmp_path / "state")
    assert [n for n in names if not n.startswith("agent-identity/")] == ["agent-identity", "instance-id", "run", "run/collect.key", "run/known-keys.json",
                                                                            "run/views.pid", "run/views.pid.lock"]
    assert "agent-identity/identity.json" in names          # AnnZarro's key, made at every start with agents on


def test_on_without_login_the_run_folder_holds_the_run_file_and_nothing_else_of_the_owner_is_in_the_page(tmp_path):
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    app = make_app(tmp_path, auth=False, agent={"connections": True}, state_dir=str(state))
    names = _tree(state)
    assert "instance-id" in names and "run" in names
    assert [n for n in names if n.startswith("run/")] and all(n.startswith(("run/", "agent-identity/")) or n in ("instance-id", "run", "agent-identity") for n in names)


@pytest.mark.parametrize("auth", [True, False])
def test_on_the_page_loads_the_agent_script_and_style_and_nothing_else_of_agents(tmp_path, auth):
    """On, the page names exactly two agent files, the module that builds the Agents button and its style sheet. The button, the lock
    icon and the panel are built by that module (static/js/agents/), so the served HTML holds no other agent word."""
    app = make_app(tmp_path, auth=auth, agent={"connections": True})
    assert agents.enabled(app.config) is True
    _, html = _page(app)
    assert re.findall(r'<script type="module" src="[^"]*js/agents/boot\.js[^"]*"></script>', html)
    assert re.findall(r'<link rel="stylesheet" href="[^"]*css/agents\.css[^"]*">', html)
    rest = re.sub(r'<script type="module" src="[^"]*js/agents/boot\.js[^"]*"></script>|<link rel="stylesheet" href="[^"]*css/agents\.css[^"]*">', "", html)
    assert AGENT_WORD.findall(rest) == []
    assert "btn-agents" not in html, "the button is made by the script, never shipped in the HTML"


@pytest.mark.parametrize("on", [False, True])
def test_the_admin_page_says_it_has_agents_only_when_they_are_on(tmp_path, on):
    """The Users page asks for the agents only where the page says there are some (a probe of an absent route is a 404 in every
    console). Off, the admin page holds no agent word at all."""
    from annzarro.tests.server.admin_helpers import ADMIN, login, make_app as admin_app
    app = admin_app(tmp_path, agent={"connections": on})
    html = login(app, ADMIN).get("/admin").get_data(as_text=True)
    assert ('name="annzarro-agents"' in html) is on
    if not on:
        assert AGENT_WORD.findall(html) == []


def test_off_there_is_no_proposal_rule_no_proposal_tool_and_no_proposal_store(tmp_path):
    state = tmp_path / "state"
    app = make_app(tmp_path, auth=False, state_dir=str(state))
    client, _ = _page(app)
    client.get("/api/v1/agent/state"), client.get("/api/v1/agent/proposals/" + "0" * 32)
    client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "propose_view", "arguments": {}}})
    assert [r.rule for r in app.url_map.iter_rules() if "proposal" in r.rule] == []
    assert not (state / "agent-proposals").exists()


def test_off_in_the_desktop_app_by_the_users_file_is_absent_too(tmp_path, monkeypatch):
    """The app's default is on (M3-CONTRACT 10.1); a user file saying false gives the same nothing as a server."""
    from annzarro.utils.config_manager import ConfigManager
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    user = tmp_path / "user.yaml"
    user.write_text("agent:\n  connections: false\n", encoding="utf-8")
    monkeypatch.setattr(ConfigManager, "USER_CONFIG_PATH", str(user))
    monkeypatch.delenv("ANNZARRO_AGENT_CONNECTIONS", raising=False)
    manager = ConfigManager()
    manager.load_config(env="production")
    app = make_app(tmp_path, auth=False, agent=manager.config["agent"], state_dir=str(tmp_path / "state"))
    client, html = _page(app)
    assert agent_rules(app) == [] and AGENT_WORD.findall(html) == []
    assert client.get("/agent/lane").get_data() == client.get("/").get_data(), "answered as any unknown address"
    assert not (tmp_path / "home" / ".annzarro" / "agent-endpoint.json").exists()
    assert not (tmp_path / "state").exists() or [p for p in _tree(tmp_path / "state") if AGENT_FILE.search(p)] == []
