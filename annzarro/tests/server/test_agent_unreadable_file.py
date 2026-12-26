"""A file of the agents' state that cannot be read (cut short by a full disk, edited by hand): AnnZarro runs without agents, says which file it is and
leaves it as it is."""
import json
import os

import pytest

from annzarro.server.agent import activity, guides, instance, limits, nonces, owner, pages, proposals, renders, store
from annzarro.server.agent import levels
from annzarro.tests.server import agent_keys
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.agent_keys import Tab, connected
from annzarro.tests.server.test_agent_every_dataset import ask

KEPT = {"agents": store.path, "proposals": proposals._path, "guides": guides._path, "drawings": renders._path, "activity": activity.path}
RUN = {name: lambda config, name=name: str(owner.run_dir(config) / name)
       for name in (pages.FILE, levels.FILE, limits.FILE, nonces.SPENT_FILE, owner.TOKENS_FILE, owner.HANDSHAKE_FILE)}
CUT = '{"grants": {"a1'


def cut(path, text=CUT):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o600)


def start_again(app):
    return make_app(app.config["tmp"], auth=False, state_dir=app.config["state_dir"], agent={"connections": True})


@pytest.fixture
def running(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True, "guides": True})
    app.config["tmp"] = tmp_path
    tab = Tab(app, "a")
    return app, tab, connected(app, tab)[0]


@pytest.mark.parametrize("text", [CUT, "", "[]"], ids=["cut short", "empty", "a list"])
@pytest.mark.parametrize("what", KEPT)
def test_a_start_with_an_unreadable_file_has_agents_off_and_names_it(running, what, text):
    app, _, _ = running
    path = KEPT[what](app.config)
    cut(path, text)
    again = start_again(app)
    assert again.test_client().get("/").status_code == 200, "AnnZarro runs"
    told = again.test_client().get("/api/v1/agent/cannot-start").get_json()
    assert told["cannot_start"] is True and path in told["reason"]
    assert open(path, encoding="utf-8").read() == text, "it is left as it is"


def shut(path):
    """There, and not to be read: the copy belongs to another user, or a folder lies in its place."""
    if os.path.exists(path):
        os.unlink(path)
    os.makedirs(path, mode=0o700)


def without_the_right(path):
    if not hasattr(os, "getuid") or os.getuid() == 0:
        pytest.skip("whoever runs this may read every file")
    cut(path, "{}")
    os.chmod(path, 0)


@pytest.mark.parametrize("how", [without_the_right, shut])
@pytest.mark.parametrize("what", KEPT)
def test_a_file_that_may_not_be_read_keeps_only_the_agents_off(running, what, how):
    app, _, _ = running
    path = KEPT[what](app.config)
    how(path)
    again = start_again(app)
    assert again.test_client().get("/").status_code == 200
    told = again.test_client().get("/api/v1/agent/cannot-start").get_json()
    assert path in told["reason"] and "user AnnZarro runs as" in told["advice"]


@pytest.mark.parametrize("how", [without_the_right, shut])
@pytest.mark.parametrize("what", ["agents", "proposals", "guides"])
def test_the_page_is_told_of_a_file_that_may_not_be_read(running, what, how):
    app, tab, _ = running
    app.config["PROPAGATE_EXCEPTIONS"] = False
    path = KEPT[what](app.config)
    how(path)
    reply = tab.get("state")
    assert (reply.status_code, reply.get_json()["error"]) == (503, "state_unreadable") and path in reply.get_json()["reason"]


def test_another_file_that_may_not_be_read_is_no_word_about_agents(running, monkeypatch):
    app, tab, _ = running
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def refused(*args):
        raise PermissionError(13, "Permission denied", "/some/other/file")
    monkeypatch.setattr(store, "read", refused)
    reply = tab.get("state")
    assert reply.status_code == 500 and "state_unreadable" not in reply.get_data(as_text=True) and "/some/other" not in reply.get_data(as_text=True)


ROWS = {"agents": "grants", "proposals": "proposals", "guides": "guides", "drawings": "requests", "activity": "records"}


def test_a_grant_that_lacks_what_every_grant_has_keeps_only_the_agents_off(running):
    app, _, _ = running
    cut(store.path(app.config), '{"grants": {"x": {"key": "k"}}}')
    assert "agents.json" in start_again(app).test_client().get("/api/v1/agent/cannot-start").get_json()["reason"]


@pytest.mark.parametrize("rows", ["7", '{"x": 7}', "[7]"])
@pytest.mark.parametrize("what", KEPT)
def test_a_file_edited_into_another_form_keeps_only_the_agents_off(running, what, rows):
    app, _, _ = running
    path = KEPT[what](app.config)
    cut(path, f'{{"{ROWS[what]}": {rows}}}')
    assert path in start_again(app).test_client().get("/api/v1/agent/cannot-start").get_json()["reason"]


@pytest.mark.parametrize("name", RUN)
def test_a_file_that_every_start_makes_anew_stops_nothing(running, name):
    app, _, _ = running
    cut(RUN[name](app.config))
    assert "annzarro_agent" in start_again(app).extensions


@pytest.mark.parametrize("what", ["agents", "proposals", "guides"])
def test_a_running_server_says_which_file_to_the_page_and_not_to_the_agent(running, what):
    app, tab, agent = running
    app.config["PROPAGATE_EXCEPTIONS"] = False
    path = KEPT[what](app.config)
    cut(path)
    reply = tab.get("state")
    assert (reply.status_code, reply.get_json()["error"]) == (503, "state_unreadable") and path in reply.get_json()["reason"]
    if what == "agents":
        reply = agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}})
        assert (reply.status_code, reply.get_json()) == (503, {"error": "state_unreadable", "message": reply.get_json()["message"]})
        assert os.path.basename(path) not in reply.get_data(as_text=True)
    assert open(path, encoding="utf-8").read() == CUT


WRONG = {"a list": "[]", "null": "null", "rows of another kind": None, "a row without its fields": {"x": {}}, "a row that is a number": {"x": 7}}


@pytest.mark.parametrize("form", WRONG)
@pytest.mark.parametrize("what", ["agents", "proposals", "guides", "activity"])
def test_a_running_server_names_a_file_of_another_form_too(running, what, form):
    app, tab, agent = running
    app.config["PROPAGATE_EXCEPTIONS"] = False
    path, rows = KEPT[what](app.config), WRONG[form]
    if not isinstance(rows, str):
        rows = rows and (list(rows.values()) if what == "activity" else rows)
        rows = json.dumps({ROWS[what]: ({} if what == "activity" else []) if rows is None else rows})
    cut(path, rows)
    reply = tab.get("state")
    assert (reply.status_code, reply.get_json()["error"]) == (503, "state_unreadable") and path in reply.get_json()["reason"]
    if what == "agents":
        reply = agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}})
        assert (reply.status_code, reply.get_json()["error"]) == (503, "state_unreadable")
    assert path in start_again(app).test_client().get("/api/v1/agent/cannot-start").get_json()["reason"], "a start says the same"
    assert open(path, encoding="utf-8").read() == rows, "it is left as it is"


@pytest.mark.parametrize("field, value", [("datasets", "a.zarr"), ("datasets", [7]), ("scopes", []), ("expires_ts", "soon"), ("paused", "no"), ("user", None)])
def test_a_field_of_another_kind_is_not_read_as_if_it_were_right(running, field, value):
    app, tab, agent = running
    app.config["PROPAGATE_EXCEPTIONS"] = False
    path = store.path(app.config)
    whole = json.load(open(path, encoding="utf-8"))
    next(iter(whole["grants"].values()))[field] = value
    cut(path, json.dumps(whole))
    reply = tab.get("state")
    assert (reply.status_code, path in reply.get_json().get("reason", "")) == (503, True)
    assert agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}).status_code == 503
    assert path in start_again(app).test_client().get("/api/v1/agent/cannot-start").get_json()["reason"]


@pytest.mark.parametrize("text", ["[]", "null", '{"x": 7}', '{"x": {"y": 7}}', '{"tokens": 7, "keys": 7}'])
@pytest.mark.parametrize("name", RUN)
def test_a_file_of_the_run_of_another_form_is_no_bare_error(running, name, text):
    app, tab, agent = running
    app.config["PROPAGATE_EXCEPTIONS"] = False
    cut(RUN[name](app.config), text)
    replies = [tab.get("state"), tab.post("prompt", {}), agent.ask("POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}})]
    assert [r.status_code for r in replies if r.status_code == 500] == []


def test_a_user_who_may_not_read_paths_is_told_no_path(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True)
    tab = Tab(app, "a", "alice")
    app.config["PROPAGATE_EXCEPTIONS"] = False
    cut(store.path(app.config))
    reply = tab.get("state")
    assert reply.status_code == 503 and "reason" not in reply.get_json() and "agents.json" not in reply.get_data(as_text=True)


def test_it_goes_on_when_the_file_is_whole_again(running):
    app, tab, agent = running
    app.config["PROPAGATE_EXCEPTIONS"] = False
    path = store.path(app.config)
    whole = open(path, encoding="utf-8").read()
    cut(path)
    assert tab.get("state").status_code == 503
    cut(path, whole)
    assert tab.get("state").status_code == 200 and ask(agent, "whoami")["datasets"] == ["a.zarr"]
    assert instance.state_dir(app.config).is_dir()
