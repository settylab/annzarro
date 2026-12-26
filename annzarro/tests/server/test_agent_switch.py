"""The administrator's switch for agents: ``agent.connections`` in the admin page. Off holds at once, in every worker, as if there were no agent interface;
on again, every agent is paused and nothing that waited comes back."""
import json
import os
import re
import threading
import time

import pytest

from annzarro.agent import wire
from annzarro.server.admin import overlay
from annzarro.server.agent import datasets, grants, proposal_tools, store, switch
from annzarro.server.policy import agents
from annzarro.tests.server import agent_keys
from annzarro.tests.server.admin_helpers import ADMIN, USER, login, make_app, unsafe_headers
from annzarro.tests.server.test_agent_entrance import ended, serve  # noqa: F401
from annzarro.tests.server.agent_keys import Tab, connected
from annzarro.tests.server.test_agent_proposals import doc

KEY = "agent.connections"
POLICY = "/api/v1/admin/policy"


@pytest.fixture
def app(tmp_path, monkeypatch):
    return agent_keys.world(tmp_path, monkeypatch, auth=True)[0]


@pytest.fixture
def admin(app):
    return login(app, ADMIN)


def put(client, value):
    return client.put(POLICY, data=json.dumps({KEY: value}), headers=unsafe_headers(client))


def entry(client):
    return next(k for k in client.get(POLICY).get_json()["keys"] if k["name"] == KEY)


def test_off_every_agent_route_answers_as_an_unknown_address(app, admin):
    page = Tab(app, "a", USER)
    agent, _, _ = connected(app, page)
    assert put(admin, False).status_code == 200
    unknown = admin.get("/api/v1/some/unknown")
    rules = [(r.rule, m) for r in app.url_map.iter_rules() if r.endpoint.startswith("agent.") for m in r.methods - {"HEAD", "OPTIONS"}]
    assert len(rules) > 30
    for rule, method in rules:
        path = re.sub(r"<[^>]+>", "a" * 16, rule)
        reply = page.client.open(path, method=method, json={} if method != "GET" else None)
        assert (reply.status_code, reply.get_json()) == (404, unknown.get_json()), (method, rule)
        assert not [h for h in reply.headers.keys() if "annzarro" in h.lower() and h.lower() != "x-annzarro-csrf"], rule
    assert agent.hello() == unknown.get_json()
    assert agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 404


def test_off_the_page_has_no_agent_script_and_on_again_it_has(app, admin):
    client = login(app, USER)
    assert "js/agents/boot.js" in client.get("/").get_data(as_text=True)
    put(admin, False)
    assert "js/agents" not in client.get("/").get_data(as_text=True)
    assert "Agents are off" in client.get("/agent").get_data(as_text=True)
    put(admin, True)
    assert "js/agents/boot.js" in client.get("/").get_data(as_text=True)


def test_a_call_under_way_brings_no_answer_once_agents_are_off(app, admin, monkeypatch):
    page = Tab(app, "a", USER)
    agent, _, _ = connected(app, page)
    assert agent.tool("whoami") == (200, None)
    real = datasets.note_told

    def meanwhile(*args):               # the answer is being put together
        real(*args)
        switch_off(app)
    monkeypatch.setattr(datasets, "note_told", meanwhile)
    reply = agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}})
    assert (reply.status_code, reply.get_json()) == (404, {"error": "Not found"})
    assert agents.turned_off(app.config)


def propose(agent):
    assert agent.tool("propose_view", dataset="a.zarr", set=doc(), mode="replace", description="d", reason="r") == (200, None)


def switch_off(app):
    """As another worker's administrator does it."""
    path = overlay.path(app.config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"version": 1}
    data.setdefault("policy", {})[KEY] = False
    with open(path + ".new", "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(path + ".new", path)


def test_a_wait_ends_when_agents_go_off(app, monkeypatch):
    page = Tab(app, "a", USER)
    agent, _, _ = connected(app, page)
    propose(agent)
    waiting = page.poll()["proposals"][0]["id"]
    monkeypatch.setattr(proposal_tools, "WAIT_MAX_S", 20)
    threading.Timer(0.5, switch_off, args=(app,)).start()
    began = time.monotonic()
    assert agent.tool("wait_for_decision", proposal=waiting) == (404, "Not found")
    assert time.monotonic() - began < 8


@pytest.mark.parametrize("content", ["{", "[]", '{"version": 1, "policy": []}', '{"version": 1, "policy": {"agent.connections": "no"}}'])
def test_a_file_that_does_not_say_it_clearly_is_off(app, content):
    assert not agents.turned_off(app.config)
    path = overlay.path(app.config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    try:
        assert agents.turned_off(app.config)
    finally:
        os.unlink(path)
    assert not agents.turned_off(app.config)


def test_on_again_every_agent_is_paused_and_nothing_that_waited_is_there(app, admin):
    page = Tab(app, "a", USER)
    agent, _, _ = connected(app, page)
    propose(agent)
    page.prompt()
    assert page.poll()["proposals"] and not page.poll()["paused"]
    put(admin, False)
    switched = put(admin, True)
    assert switched.status_code == 200
    state = page.poll()
    assert state["paused"] is True and [g["status"] for g in state["grants"]] == ["allowed"]
    told = [r["text"] for r in page.client.get("/api/v1/agent/activity").get_json()["records"]]
    assert len([t for t in told if t.startswith("An administrator turned agents off.")]) == 1
    assert [p for p in state["proposals"] if p["status"] == "pending"] == [] and not state["requests"]


@pytest.mark.parametrize("back", [True, None])
def test_the_agents_are_paused_before_the_gate_opens(app, admin, monkeypatch, back):
    page = Tab(app, "a", USER)
    connected(app, page)
    put(admin, False)
    seen, real = [], switch.quiet

    def looked(config):
        real(config)
        seen.append((agents.turned_off(config), store.read(config)["paused"].get(grants.user_key(USER))))
    monkeypatch.setattr(switch, "quiet", looked)
    put(admin, back)
    assert seen == [(True, True)]


def test_a_failure_to_pause_leaves_agents_off(app, admin, monkeypatch):
    put(admin, False)

    def broken(config):
        raise OSError("no room")
    monkeypatch.setattr(switch, "quiet", broken)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert put(admin, True).status_code >= 500
    assert agents.turned_off(app.config)


def test_another_setting_pauses_nobody(app, admin):
    page = Tab(app, "a", USER)
    connected(app, page)
    admin.put(POLICY, data=json.dumps({"panel.gene-set.links": False}), headers=unsafe_headers(admin))
    put(admin, True)
    assert page.poll()["paused"] is False


@pytest.mark.parametrize("agent", [{}, {"agent": {"connections": False}}])
def test_the_page_cannot_open_what_the_file_does_not(tmp_path, agent):
    app = make_app(tmp_path, **agent)
    admin = login(app, ADMIN)
    assert entry(admin)["value"] is False
    reply = put(admin, True)
    assert reply.status_code == 409 and reply.get_json()["errors"] == {KEY: "config_ceiling"}
    assert put(admin, False).status_code == 200
    assert put(admin, None).status_code == 200


def test_only_an_administrator_and_a_line_in_the_log(app, admin):
    user = login(app, USER)
    assert put(user, False).status_code == 403
    assert not agents.turned_off(app.config)
    put(admin, False)
    lines = admin.get("/api/v1/admin/audit").get_json()["records"]
    assert [r for r in lines if r["action"] == "policy.update" and r["actor"] == ADMIN and KEY in json.dumps(r)]


def test_off_quiets_at_once_also_where_the_file_that_says_so_is_lost(app, admin):
    page = Tab(app, "a", USER)
    agent, _, _ = connected(app, page)
    propose(agent)
    put(admin, False)
    os.unlink(overlay.path(app.config))
    state = page.poll()
    assert state["paused"] is True and [p for p in state["proposals"] if p["status"] == "pending"] == []
    assert agent.tool("get_proposal", proposal="x" * 16)[0] in (200, 403)


def test_a_decision_made_before_does_not_count_after(app, admin):
    page = Tab(app, "a", USER)
    connected(app, page)
    old = page.poll()["version"]
    put(admin, False), put(admin, True)
    assert page.post("pause-all", {"paused": False, "version": old}).status_code == 409
    assert page.poll()["paused"] is True
    assert page.post("pause-all", {"paused": False, "version": page.poll()["version"]}).status_code == 200
    assert page.poll()["paused"] is False


def test_the_encrypted_port_ends_what_is_open_and_takes_nobody_until_agents_are_on_again(serve):  # noqa: F811
    """The port stays AnnZarro's own; it answers nobody."""
    served = serve(auth=True)
    assert served.ask("GET", wire.HELLO_PATH).status == 200
    with served.connect() as waiting:
        switch_off(served.app)
        assert ended(waiting, 5) < 3, "long before the time a connection has to send its request"
        with pytest.raises(OSError):
            served.connect(timeout=5).close()
        os.unlink(overlay.path(served.app.config))
        assert served.ask("GET", wire.HELLO_PATH).status == 200
