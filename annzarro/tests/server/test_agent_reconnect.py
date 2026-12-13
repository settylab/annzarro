"""An agent that asks to connect again replaces its own pending request (lane ev-ux): the list does not fill with copies of one agent,
and only the newest token, the one the agent saved, is alive."""
import pytest

from annzarro.server.agent import grants, limits
from annzarro.tests.server.agent_helpers import Page, make_world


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
    assert body["dataset_names"] == {"a.zarr": "a.zarr"}
    assert set(page.get("activity").get_json()) == {"records", "before", "dataset_names"}
