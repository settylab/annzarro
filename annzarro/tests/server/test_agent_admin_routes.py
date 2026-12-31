"""The administrator's agent routes (C9): the list of every user's agents, and ending one."""
import json
import os

import pytest

from annzarro.server.agent import grants, limits
from annzarro.tests.server.agent_helpers import Page, make_world


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def test_the_administrator_lists_every_users_grants_without_token_material_and_revokes_one(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob, root = Page(app, "alice"), Page(app, "bob"), Page(app, "root")
    ta, ga = alice.pair(name="Alice's")
    tb, gb = bob.pair(name="Bob's")
    page = root.client.get("/api/v1/admin/agents")
    assert page.status_code == 200
    rows = {r["id"]: r for r in page.get_json()["agents"]}
    assert set(rows) == {ga, gb} and rows[ga]["user"] == "alice" and rows[gb]["user"] == "bob"
    blob = page.get_data(as_text=True)
    assert ta not in blob and tb not in blob and grants.token_hash(ta) not in blob and "token_hash" not in blob
    from annzarro.tests.server.admin_helpers import unsafe_headers
    ended = root.client.post(f"/api/v1/admin/agents/{ga}/revoke", headers=unsafe_headers(root.client), data="{}")
    assert ended.status_code == 200 and ended.get_json()["status"] == "revoked"
    assert alice.get("state").get_json()["grants"][0]["status"] == "revoked"
    assert bob.get("state").get_json()["grants"][0]["status"] == "pending"
    from annzarro.server.agent import tokens
    assert tokens.authenticate(app.config, ta, "x") is None and tokens.authenticate(app.config, tb, "x")
    from annzarro.server.admin import audit, state_dir
    assert audit.verify(state_dir(app.config))["ok"]
    rows = [json.loads(l) for l in open(os.path.join(state_dir(app.config), "audit.jsonl"), encoding="utf-8")]
    mine = [r for r in rows if r["action"] == "agent.admin_revoke"]
    assert len(mine) == 1 and mine[0]["actor"] == "root" and mine[0]["target"] == ga
    assert root.client.post("/api/v1/admin/agents/nope/revoke", headers=unsafe_headers(root.client), data="{}").status_code == 404
    again = root.client.post(f"/api/v1/admin/agents/{ga}/revoke", headers=unsafe_headers(root.client), data="{}")
    assert again.status_code == 409


def test_the_administrator_routes_refuse_everyone_but_an_administrator_and_a_bearer_token(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice = Page(app, "alice")
    token, gid = alice.pair()
    from annzarro.tests.server.admin_helpers import unsafe_headers
    assert alice.client.get("/api/v1/admin/agents").status_code == 403
    assert alice.client.post(f"/api/v1/admin/agents/{gid}/revoke", headers=unsafe_headers(alice.client), data="{}").status_code == 403
    signed_out = (401, {"error": "Authentication required", "reason": "login_required"})
    for headers in ({}, {"Authorization": f"Bearer {token}"}):      # a bearer token is no sign-in: the same answer with it
        reply = app.test_client().get("/api/v1/admin/agents", headers=headers)
        assert (reply.status_code, reply.get_json()) == signed_out, headers
    assert alice.get("state").get_json()["grants"][0]["status"] == "pending"


def test_the_administrator_routes_exist_only_where_agents_are_on(tmp_path):
    from annzarro.tests.server.agent_helpers import make_agent_app
    on = make_agent_app(tmp_path / "a", auth=True)
    off = make_agent_app(tmp_path / "b", auth=True, agent={"connections": False})
    assert [r.rule for r in on.url_map.iter_rules() if r.rule.startswith("/api/v1/admin/agents")]
    assert not [r for r in off.url_map.iter_rules() if r.rule.startswith("/api/v1/admin/agents")]


def test_the_administrators_list_is_ordered_oldest_first_and_paused_means_the_grants_or_its_users_pause_all(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob, root = Page(app, "alice"), Page(app, "bob"), Page(app, "root")
    _, first = alice.pair(name="first")
    _, second = bob.pair(name="second")
    _, third = alice.pair(name="third")
    bob.post("pause-all")
    alice.post(f"grants/{third}/pause")
    rows = root.client.get("/api/v1/admin/agents").get_json()["agents"]
    assert [r["id"] for r in rows] == [first, second, third]
    assert [r["paused"] for r in rows] == [False, True, True]
    assert set(rows[0]) == {"id", "name", "status", "created", "last_used", "last_address", "datasets", "level", "level_page", "max_level", "see_view", "scopes", "paused", "expires", "every", "user"}


def test_the_administrator_routes_refuse_a_bearer_header_even_from_a_signed_in_administrator(tmp_path):
    from annzarro.tests.server.admin_helpers import unsafe_headers
    app = make_world(tmp_path, auth=True)
    alice, root = Page(app, "alice"), Page(app, "root")
    token, gid = alice.pair()
    bearer = {"Authorization": f"Bearer {token}"}
    reply = root.client.get("/api/v1/admin/agents", headers=bearer)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"})
    reply = root.client.post(f"/api/v1/admin/agents/{gid}/revoke", headers={**unsafe_headers(root.client), **bearer}, data="{}")
    assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"})
    assert alice.get("state").get_json()["grants"][0]["status"] == "pending", "nothing was revoked"
    assert root.client.get("/api/v1/admin/agents", headers={"Authorization": "Basic eDp5"}).status_code == 200, "other schemes pass (C2)"
