"""An agent that asks to connect again replaces its own pending request (lane ev-ux): the list does not fill with copies of one agent,
and only the newest token, the one the agent saved, is alive."""
import os

import pytest

from annzarro.server.agent import grants, limits
from annzarro.tests.server.agent_helpers import Page, make_world, kept
from annzarro.tests.server.test_agent_mcp import rpc


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


@pytest.fixture
def page(tmp_path):
    return Page(make_world(tmp_path, auth=False), "alice")


def _status(page):
    return {g["id"]: g["status"] for g in page.get("state").get_json()["grants"]}


def test_the_newest_request_of_one_name_from_one_address_is_the_one_waiting(page):
    _, first = page.pair(name="Claude Code")
    _, other = page.pair(name="Codex")
    _, again = page.pair(name="Claude Code")
    rows = _status(page)
    assert first not in [i for i, s in rows.items() if s == "pending"]
    assert rows[other] == "pending" and rows[again] == "pending"
    said = [r["text"] for r in page.get("state").get_json()["activity_tail"]]
    assert any(t.endswith('"Claude Code" asked to connect again; its earlier request was dropped.') for t in said), said


def test_repeated_requests_do_not_use_up_the_places_for_agents(page):
    for _ in range(grants.MAX_AGENTS + 2):
        limits.reset()
        _, gid = page.pair(name="Claude Code")
    assert [i for i, s in _status(page).items() if s == "pending"] == [gid]


def test_an_agent_already_allowed_is_not_replaced(page):
    _, first = page.pair(name="Claude Code")
    assert page.post(f"grants/{first}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
    _, again = page.pair(name="Claude Code")
    rows = _status(page)
    assert rows[first] == "allowed" and rows[again] == "pending"


def test_a_request_from_another_address_is_another_agent(tmp_path):
    import time
    data = {"grants": {}, "tokens": {}, "paused": {}}
    now = time.time()
    a, token_a = grants.create(data, "alice", "Claude Code", "10.0.0.1", now, via="code")
    b, _ = grants.create(data, "alice", "Claude Code", "10.0.0.2", now, via="code")
    assert a["status"] == b["status"] == "pending"
    c, token_c = grants.create(data, "alice", "Claude Code", "10.0.0.1", now, via="local")
    assert a["status"] == "denied" and b["status"] == "pending" and c["replaced"] == 1
    assert grants.token_hash(token_a) not in data["tokens"] and grants.token_hash(token_c) in data["tokens"]


def test_the_page_is_told_what_each_dataset_is_called(page):
    token, gid = page.pair(name="Claude Code")
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
    body = page.get("state").get_json()
    assert body["dataset_names"] == {kept(page, "a.zarr"): "a.zarr"}
    assert set(page.get("activity").get_json()) == {"records", "before", "dataset_names"}


# ---- what a replaced request can still do: nothing (review F6, the reviewer's probes) --------------------------------------

def _whoami(client, token):
    return rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, token=token).status_code


def test_a_replaced_token_is_refused_by_the_tools_and_its_request_cannot_be_allowed(page):
    old_token, old = page.pair(name="Claude Code")
    client = page.app.test_client()
    assert _whoami(client, old_token) == 200
    new_token, new = page.pair(name="Claude Code")
    limits.reset()
    assert _whoami(client, old_token) == 401 and _whoami(client, new_token) == 200
    assert page.post(f"grants/{old}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 409
    assert page.post(f"grants/{new}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200


def test_the_code_of_a_replaced_request_stays_spent(page):
    code = page.post("pairing").get_json()["code"]
    client = page.app.test_client()
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "Claude Code"}).status_code == 200
    page.pair(name="Claude Code")
    limits.reset()
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "Claude Code"}).status_code == 403


def test_another_users_request_of_the_same_name_and_address_stays():
    data = {"grants": {}, "tokens": {}, "paused": {}}
    now = grants.clock()
    a, _ = grants.create(data, "user:alice", "Claude Code", "10.0.0.1", now, via="code")
    b, _ = grants.create(data, "user:bob", "Claude Code", "10.0.0.1", now, via="code")
    grants.create(data, "user:alice", "Claude Code", "10.0.0.1", now, via="local")
    assert a["status"] == "denied" and b["status"] == "pending"


# ---- what the page calls each dataset (review F2) --------------------------------------------------------------------------

def _files(tmp_path, monkeypatch, *names):
    """``datasets.shown`` over real files whose name, as ``names()`` would give it, is the file's own."""
    from annzarro.server.agent import datasets
    monkeypatch.setattr(datasets, "_name", lambda config, user_name, stored: os.path.basename(stored))
    paths = []
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        paths.append(str(path))
    return datasets, paths


def test_two_datasets_of_one_name_are_told_apart_by_their_folders_in_any_order(tmp_path, monkeypatch):
    datasets, (x, y, other) = _files(tmp_path, monkeypatch, "one/x/a.zarr", "two/y/a.zarr", "b.zarr")
    said = datasets.shown({"data_dir": str(tmp_path)}, None, [x, y, other])
    assert said == {x: "x/a.zarr", y: "y/a.zarr", other: "b.zarr"}
    assert datasets.shown({"data_dir": str(tmp_path)}, None, [other, y, x]) == said


def test_two_spellings_of_one_dataset_are_one_name(tmp_path, monkeypatch):
    datasets, (path,) = _files(tmp_path, monkeypatch, "a.zarr")
    assert datasets.shown({"data_dir": str(tmp_path)}, None, ["a.zarr", path]) == {"a.zarr": "a.zarr", path: "a.zarr"}


def test_a_restricted_user_is_not_told_a_folder_above_their_grant(tmp_path, monkeypatch):
    from annzarro.server import access
    datasets, (x, y) = _files(tmp_path, monkeypatch, "secret-lab/g/a.zarr", "other-lab/g/a.zarr")
    monkeypatch.setattr(access, "is_restricted", lambda user: True)
    monkeypatch.setattr(access, "is_admin", lambda user: False)
    said = datasets.shown({"data_dir": str(tmp_path)}, "carol", [x, y])
    assert sorted(said.values()) == ["a.zarr", "a.zarr (2)"] and "lab" not in " ".join(said.values())
    assert datasets.shown({"data_dir": str(tmp_path)}, "carol", [y, x]) == said


def test_the_start_says_how_to_unlock_a_page():
    from annzarro.server import agent
    assert "run `annzarro agent unlock` and paste the key into the page." in agent.UNLOCK


def test_a_later_account_of_the_same_name_replaces_nothing_of_the_earlier_one():
    data = {"grants": {}, "tokens": {}, "paused": {}}
    now = grants.clock()
    a, ta = grants.create(data, "user:alice", "Claude Code", "10.0.0.1", now, via="code", account="first")
    b, _ = grants.create(data, "user:alice", "Claude Code", "10.0.0.1", now, via="code", account="second")
    assert a["status"] == "pending" and b["replaced"] == 0 and b["account"] == "second"
    assert grants.token_hash(ta) in data["tokens"]
    c, _ = grants.create(data, "user:alice", "Claude Code", "10.0.0.1", now, via="code", account="second")
    assert b["status"] == "denied" and c["replaced"] == 1 and c["account"] == "second" and a["status"] == "pending"
