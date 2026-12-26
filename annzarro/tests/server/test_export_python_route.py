"""``POST /api/v1/export/python``: the dataset's path is in the file only where this user is shown it."""
import os

import pytest

from annzarro.server import access
from annzarro.tests.headless.test_python_script import a_view
from annzarro.tests.server.admin_helpers import PASSWORD, USER
from annzarro.tests.server.test_agent_values_one_person import PROXY, one_account
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (a fixture)
from annzarro.tests.server.rich_store import make_rich_store


def ask(client, dataset, **more):
    body = {"view": a_view(), "panel": "cell-plot-1", "width": 700, "height": 500, "scale": 2, "background": "opaque", **more}
    return client.post("/api/v1/export/python", query_string={"dataset_path": dataset}, json=body)


def test_a_server_of_ones_own_writes_the_path(tmp_path, monkeypatch):
    from annzarro.server.core import create_app
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    store = tmp_path / "data" / "Zürich \"x\".zarr"
    make_rich_store(store)
    app = create_app({"data_dir": str(store.parent), "auth_enabled": False})
    client = app.test_client()
    reply = ask(client, store.name)
    assert reply.status_code == 200, reply.get_json()
    assert reply.get_json()["name"] == "cell-plot-1.py"
    assert f"DATASET = {ascii(str(store))}  #" in reply.get_json()["script"]
    behind = client.post("/api/v1/export/python", query_string={"dataset_path": store.name}, headers={"X-Forwarded-For": "192.0.2.1"},
                         json={"view": a_view(), "panel": "cell-plot-1"})
    assert "DATASET = ''  #" in behind.get_json()["script"], "through a proxy the reader is on another computer"
    assert ask(client, store.name, panel="cell-plot-9").status_code == 400
    assert ask(client, store.name, width="wide").status_code == 400


@pytest.mark.parametrize("user", ["alice", "bob", "carol"], ids=["administrator", "restricted", "user"])
def test_a_server_with_sign_in_writes_no_path(hosted, user):  # noqa: F811
    reply = ask(login(hosted, user), f"{hosted.data}/in.zarr")
    assert reply.status_code == 200, reply.get_json()
    text = reply.get_json()["script"]
    assert "DATASET = ''  #" in text and str(hosted.data) not in text and os.sep + "srv" + os.sep not in text


def test_a_dataset_that_is_not_the_users_is_refused(hosted):  # noqa: F811
    reply = ask(login(hosted, "bob"), f"{hosted.data}/out.zarr")
    assert reply.status_code != 200


def signed_in(app, **headers):
    client = app.test_client()
    assert client.post("/login", data={"username": USER, "password": PASSWORD}).status_code == 302
    return client


def path_in(client, tmp_path, **more):
    """The DATASET line of the file, and the store's path."""
    reply = ask(client, "a.zarr", **more)
    assert reply.status_code == 200, reply.get_json()
    line = next(x for x in reply.get_json()["script"].splitlines() if x.startswith("DATASET = "))
    return line, str(tmp_path / "data" / "a.zarr")


@pytest.mark.parametrize("connections", [True, False], ids=["agents-on", "agents-off"])
def test_the_one_person_of_a_server_with_sign_in_gets_the_path(tmp_path, connections):
    line, store = path_in(signed_in(one_account(tmp_path, agent={"connections": connections})), tmp_path)
    assert line.startswith(f"DATASET = {ascii(store)}  #"), line


@pytest.mark.parametrize("accounts,config", [(2, {}), (1, {"host": "0.0.0.0"}), (1, {"hosted": True}), (1, {"proxy_count": 1})], ids=str)
def test_where_others_may_reach_it_there_is_no_path(tmp_path, accounts, config):
    line, _ = path_in(signed_in(one_account(tmp_path, accounts, **config)), tmp_path)
    assert line.startswith("DATASET = ''  #"), line


#: with agent connections off, a request whose Origin alone shows the proxy is refused (CSRF) before any route sees it
@pytest.mark.parametrize("connections,headers", [(True, PROXY), (False, PROXY), (True, {"Origin": "https://lab.example.org", "Sec-Fetch-Site": "same-origin"})],
                         ids=["agents-on-forwarded", "agents-off-forwarded", "agents-on-origin"])
def test_a_proxy_seen_once_keeps_the_path_out(tmp_path, connections, headers):
    client = signed_in(one_account(tmp_path, agent={"connections": connections}))
    body = {"view": a_view(), "panel": "cell-plot-1"}
    through = client.post("/api/v1/export/python", query_string={"dataset_path": "a.zarr"}, json=body, headers=headers)
    assert "DATASET = ''  #" in through.get_json().get("script", "DATASET = ''  #"), through.get_json()
    line, _ = path_in(client, tmp_path)
    assert line.startswith("DATASET = ''  #"), line


def test_a_restricted_one_person_gets_no_path(tmp_path, monkeypatch):
    client = signed_in(one_account(tmp_path))
    monkeypatch.setattr(access, "is_restricted_requester", lambda: True)
    line, _ = path_in(client, tmp_path)
    assert line.startswith("DATASET = ''  #"), line


def test_where_visitors_may_connect_agents_only_the_unlocked_owner_gets_the_path(tmp_path, monkeypatch):
    """Without sign-in a visitor is served the same routes as the owner: only the owner token tells them apart."""
    from annzarro.server.agent import owner
    from annzarro.server.core import create_app
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    make_rich_store(tmp_path / "data" / "a.zarr")
    app = create_app({"data_dir": str(tmp_path / "data"), "auth_enabled": False, "state_dir": str(tmp_path / "state"),
                      "agent": {"connections": True, "visitors": True}})
    client = app.test_client()
    visitor = client.post("/api/v1/agent/visitor").get_json()["visitor"]
    for headers in ({}, {owner.HEADER: "x" * 43}, {"X-AnnZarro-Visitor": visitor}):
        line = next(x for x in ask_with(client, headers).splitlines() if x.startswith("DATASET = "))
        assert line.startswith("DATASET = ''  #"), headers
    with app.app_context():
        token = owner.issue_token(app.config)
    assert f"DATASET = {ascii(str(tmp_path / 'data' / 'a.zarr'))}  #" in ask_with(client, {owner.HEADER: token})


def ask_with(client, headers):
    reply = client.post("/api/v1/export/python", query_string={"dataset_path": "a.zarr"}, headers=headers, json={"view": a_view(), "panel": "cell-plot-1"})
    assert reply.status_code == 200, reply.get_json()
    return reply.get_json()["script"]
