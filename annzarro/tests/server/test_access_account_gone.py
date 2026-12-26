"""Who asks is settled once for a request: an account that is removed while its own request runs is told of nothing it was not granted.

And which addresses answer somebody who is not signed in: all others ask for the sign-in, whether or not a path is named."""
import itertools
import os
import re
import time

import pytest

from annzarro.server import access, permissions
from annzarro.tests.server import agent_keys
from annzarro.tests.server.agent_keys import Tab, connected
from annzarro.tests.server.test_agent_every_dataset import EVERYTHING, granted_folders, no_kept_walk  # noqa: F401
from annzarro.tests.server.test_data_access_matrix import RESTRICTED, _client, app, layout  # noqa: F401

LISTINGS = ("/api/v1/datasets", "/api/v1/datasets/folder", "/api/v1/core/datasets", "/api/v1/datasets/search?q=zarr", "/api/v1/datasets/search?q=out",
            "/api/v1/sessions/list", "/api/v1/auth/me")
#: What answers without a sign-in, agents on: a new one is written here on purpose or not at all.
OPEN = {("GET", "/login"), ("POST", "/login"), ("GET", "/logout"), ("GET", "/api/v1/health"), ("GET", "/robots.txt"), ("GET", "/.well-known/security.txt"),
        # what these two say without an agent's key holds nothing of anybody's: the tools there are, or what is wrong with the request
        ("POST", "/api/v1/agent/pair"), ("POST", "/mcp"),
        ("GET", "/site/<kind>"), ("GET", "/static/<path:filename>"), ("GET", "/agent"), ("GET", "/api/v1/agent/hello"), ("POST", "/api/v1/agent/collect"),
        # share links: the page and the opening say nothing without a link's token, the view nothing without its cookie
        ("GET", "/share"), ("POST", "/api/v1/share/open"), ("GET", "/api/v1/share/view")}


class Leaves:
    """``name`` is removed from the users at the ``nth`` time its account is looked up."""

    def __init__(self, monkeypatch, app, name):      # noqa: F811
        self.name, self.nth, self.asked = name, None, 0
        real = app.auth_manager.get_user

        def get_user(username):
            if username == name:
                self.asked += 1
            return None if username == name and self.gone else real(username)
        monkeypatch.setattr(app.auth_manager, "get_user", get_user)
        # with the account its entry in access.json goes
        monkeypatch.setattr(access, "_read", self._without(access._read))

    @property
    def gone(self):
        return self.nth is not None and self.asked >= self.nth

    def _without(self, read):
        def without(config=None):
            principals, error = read(config)
            return ({k: v for k, v in principals.items() if not (self.gone and k == f"user:{self.name}")}, error)
        return without

    def at(self, nth):
        self.nth, self.asked = nth, 0


@pytest.mark.parametrize("url", LISTINGS)
def test_an_account_removed_during_its_request_is_told_of_nothing_it_was_not_granted(app, layout, monkeypatch, url):      # noqa: F811
    data = str(layout / "data")
    with app.app_context():
        access.set_restricted(app.config, RESTRICTED, True)
        access.add_grant(app.config, RESTRICTED, "store", os.path.join(data, "in.zarr"))
    leaves = Leaves(monkeypatch, app, RESTRICTED)
    client = _client(app, RESTRICTED)
    leaves.at(None)
    assert client.get(url).status_code == 200
    seen, times = set(), leaves.asked
    assert times >= 2
    for nth in range(1, times + 3):
        leaves.at(None)
        client = _client(app, RESTRICTED)
        leaves.at(nth)
        reply = client.get(url)
        told = reply.get_data(as_text=True)
        assert "out.zarr" not in told and "deep.zarr" not in told and data not in told, (nth, told)
        seen.add(reply.status_code)
    assert seen <= {200, 401, 404} and 401 in seen
    assert client.get(url).status_code == 401, "the next one"


@pytest.mark.parametrize("url", LISTINGS)
def test_a_session_that_ends_during_its_request_changes_nothing_in_the_answer(app, layout, monkeypatch, url):      # noqa: F811
    data = str(layout / "data")
    with app.app_context():
        access.set_restricted(app.config, RESTRICTED, True)
        access.add_grant(app.config, RESTRICTED, "store", os.path.join(data, "in.zarr"))
    client, answers = _client(app, RESTRICTED), iter([True])
    whole = client.get(url)
    monkeypatch.setattr(app.auth_manager, "session_is_current", lambda *a: next(answers, False))      # a new password, set while it runs
    reply = client.get(url)
    assert reply.status_code == whole.status_code == 200 and data not in reply.get_data(as_text=True)
    assert client.get(url).status_code == 401


def test_an_agents_call_during_which_its_account_goes_names_no_folder_above_the_granted(granted_folders, monkeypatch):      # noqa: F811
    app, tab, paths, _, _ = granted_folders      # noqa: F811
    agent, _, _ = connected(app, tab, datasets=paths, every=True)
    leaves = Leaves(monkeypatch, app, "bob")
    call = {"json": {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}}
    leaves.at(None)
    told = agent.ask("POST", "/mcp", **call).get_data(as_text=True)
    assert "lab/x.zarr" in told and "top" not in told
    for nth in range(1, leaves.asked + 2):
        leaves.at(nth)
        told = agent.ask("POST", "/mcp", **call).get_data(as_text=True)
        leaves.at(None)
        assert "top/" not in told and "top\\" not in told, (nth, told)


def test_only_these_addresses_answer_without_a_sign_in(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent=EVERYTHING)      # noqa: F811
    data = app.config["data_dir"]
    found = {}
    for who in ("nobody", "an account that is not there"):
        for rule in app.url_map.iter_rules():
            for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
                url = re.sub(r"<(?:[a-z]+:)?([a-z_]+)>", "a.zarr", rule.rule)
                # as a program asks, and as a browser on the page does: some addresses take only the one, some only the other
                for named, sent in itertools.product(({}, {"dataset_path": "a.zarr", "dir": data, "path": data}), ({}, {"Origin": "http://localhost"})):
                    client = app.test_client()
                    if who != "nobody":
                        with client.session_transaction() as session:
                            session.update(user_id="ghost", is_admin=True, login_at=time.time(), last_activity=time.time())
                    reply = client.open(url, method=method, query_string=named, json={} if method != "GET" else None, headers=sent)
                    if "/login" in reply.headers.get("Location", ""):
                        continue            # it holds the address that was asked for
                    assert data not in reply.get_data(as_text=True), (who, method, rule.rule)
                    if reply.status_code not in (401, 403):
                        found.setdefault(who, set()).add((method, rule.rule))
    assert found["nobody"] == found["an account that is not there"] == OPEN
    asked = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}
    assert app.test_client().post("/mcp", json=asked).status_code == 401


def test_without_a_sign_in_nobody_is_the_one_user(layout):      # noqa: F811
    from annzarro.server.core import create_app
    alone = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(layout / "data"), "auth_enabled": False, "state_dir": str(layout / "state")})
    told = alone.test_client().get("/api/v1/datasets").get_data(as_text=True)
    assert "in.zarr" in told and "out.zarr" in told
    with alone.test_request_context("/"):
        assert permissions.current_user() == (None, False) and not access.is_restricted_requester()
