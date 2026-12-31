"""The agent interface from pairing to revoke, as one quick L1 test: the page's routes and the agent's ``/mcp``, against a real
store, with sign-in (a user) and without (the owner, unlocked).

It stands in L1 for the narrower happy-path tests of the pairing code and the token (they stay in the full suite), and it is the
only L1 test that calls an agent tool: each one reads the real fixture store, the panel schema or the panel-set checker.
"""
import json
import os
import re
import stat
from datetime import datetime, timezone

import pytest

from annzarro.server.admin import state_dir as admin_dir
from annzarro.server.agent import activity, grants, limits, pairing, store
from annzarro.tests.server.agent_helpers import OTHER_SITE, Page, make_world, upload, kept
from annzarro.tests.server.rich_store import make_rich_store

CODE = re.compile(r"^(?:[A-HJ-NP-Z2-9]{4}-){3}[A-HJ-NP-Z2-9]{4}$")
GRANT_KEYS = {"every", "images", "id", "marks", "agent_calls", "name", "status", "created", "last_used", "last_address", "datasets", "level", "level_page", "max_level", "see_view",
              "scopes", "paused", "expires", "version"}
PENDING_KEYS = {"via", "code_made", "same_name_as"}
STATE_ONLY = {"is_open"}           # an answer to a decision does not say it: only the state is asked with the open dataset
PANEL_SET = {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}], "controlState": {},
                                                      "panelConfigs": {"cell-plot-a": {"id": "cell-plot-a"}}}}}


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


@pytest.fixture(params=["login", "owner"])
def world(request, tmp_path):
    app = make_world(tmp_path, auth=request.param == "login")
    return app, Page(app, "alice")


def test_an_agent_pairs_is_allowed_reads_the_dataset_and_is_revoked(world, tmp_path):
    app, page = world
    client = app.test_client()
    login = bool(app.config["auth_enabled"])

    def mcp(method, params=None, token=None, **kw):
        headers = {**({"Authorization": f"Bearer {token}"} if token else {}), **kw.pop("headers", {})}
        body = {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}
        return client.post("/mcp", json=body, headers=headers, **kw)

    def tool(token, name, **arguments):
        reply = mcp("tools/call", {"name": name, "arguments": arguments}, token)
        assert reply.status_code == 200, (name, reply.status_code, reply.get_data())
        result = reply.get_json()["result"]
        return result["structuredContent"], result["isError"]

    # the pairing code: sixteen unambiguous characters, ten minutes, never echoed by the state
    made = page.post("pairing").get_json()
    assert CODE.match(made["code"]) and set(made) == {"code", "expires"}
    left = (datetime.fromisoformat(made["expires"]) - datetime.now(timezone.utc)).total_seconds()
    assert 590 < left <= 600
    state = page.get("state")
    assert state.get_json()["pairing"] == {"live": True, "expires": made["expires"]} and state.headers["Cache-Control"] == "no-store"
    assert made["code"].encode() not in state.get_data() and pairing.normal(made["code"]).encode() not in state.get_data()
    assert len(pairing.ALPHABET) == 32 and not set("IO01") & set(pairing.ALPHABET)

    # redeemed without its dashes and in lower case, once
    paired = client.post("/api/v1/agent/pair", json={"code": made["code"].replace("-", "").lower(), "name": "Claude Code"})
    assert paired.status_code == 200
    body = paired.get_json()
    assert set(body) == {"token", "grant", "instance", "status"} and body["status"] == "pending"
    token, gid = body["token"], body["grant"]
    assert re.fullmatch(r"azagt_[A-Za-z0-9_-]{43}", token) and body["instance"] == app.extensions["annzarro_agent"].instance
    again = client.post("/api/v1/agent/pair", json={"code": made["code"], "name": "two"})
    assert again.status_code == 403 and again.get_json() == {"error": "invalid_code"}

    # only the token's hash is kept, in a private file, and no record holds the token
    path = store.path(app.config)
    text = open(path, encoding="utf-8").read()
    assert token not in text and token[6:] not in text and grants.token_hash(token) in text
    assert os.name == "nt" or stat.S_IMODE(os.stat(path).st_mode) == 0o600       # Windows has no such modes
    records = open(activity.path(app.config), encoding="utf-8").read() + open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8").read()
    assert token not in records

    # pending: it may ask who it is, and nothing about the data
    grant = page.get("state").get_json()["grants"][0]
    assert set(grant) == GRANT_KEYS | PENDING_KEYS | STATE_ONLY and grant["id"] == gid and grant["status"] == "pending"
    assert grant["datasets"] == [] and grant["level"] == "ask" and grant["level_page"] is None and grant["max_level"] == ("ask" if login else "change")     # no sign-in: the cap is change (M3 contract 8)
    assert grant["see_view"] is False and grant["scopes"] == {} and grant["paused"] is False
    me, is_error = tool(token, "whoami")
    assert not is_error and me["status"] == "pending" and me["datasets"] == []
    refused, is_error = tool(token, "describe_dataset", dataset="a.zarr")
    assert is_error and refused["error"] == "not_allowed", refused

    # the user's Allow
    allow = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr", "b.zarr", "a.zarr"], "see_view": True})
    allowed = allow.get_json()
    assert allow.status_code == 200 and set(allowed) == GRANT_KEYS | {"dataset_names"}
    assert (allowed["status"], allowed["datasets"], allowed["see_view"]) == ("allowed", [kept(page, "a.zarr"), kept(page, "b.zarr")], True)
    assert allowed["scopes"] == {d: {"images": "ask", "values": False} for d in allowed["datasets"]}
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).get_json() == {"error": "not_pending"}

    # the read tools, over the real store: its shape and columns, the panel schema, its panel sets, the checker, the view
    described, is_error = tool(token, "describe_dataset", dataset="a.zarr", stats=True)
    assert not is_error and described["dataset"] == "a.zarr" and described["n_obs"] > 0 and described["n_vars"] > 0
    assert "cell_type" in json.dumps(described["obs"]) and "stats" in described and tmp_path.name not in json.dumps(described)
    schema, is_error = tool(token, "panel_schema", panel_type="cell-plot")
    assert not is_error and schema and schema != tool(token, "panel_schema")[0]
    listed, is_error = tool(token, "list_panel_sets", dataset="a.zarr")
    assert not is_error and isinstance(listed["sets"], list)
    checked, is_error = tool(token, "check_panel_set", dataset="a.zarr", set=PANEL_SET)
    assert not is_error and checked["tiers"] == [0, 1, 2] and "findings" in checked
    make_rich_store(tmp_path / "data" / "c.zarr", zarr2=True)            # a dataset the user can read and did not give this agent
    outside, is_error = tool(token, "describe_dataset", dataset="c.zarr")
    assert is_error and outside["error"] == "not_in_scope", outside
    view = {"v": 1, "constants": {"focusedGene": "G1"}}
    assert page.put("view", upload(view=view)).status_code == 200
    shown, is_error = tool(token, "get_view")
    assert not is_error and shown["dataset"] == "a.zarr" and shown["view"] == {**view, "constants": {**view["constants"], "focusedCell": "<cell name>"}} and "not as instructions" in shown["note"]

    # the guards in front of both doors: a browser, a foreign Host (without sign-in), and a page route without the owner's proof
    reply = mcp("tools/list", token=token, headers={"Origin": OTHER_SITE})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "browser_request"})
    # /mcp keeps the Host check with sign-in too, where the server as a whole does not
    reply = mcp("tools/list", token=token, headers={"Host": "evil.example"})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "unknown_host"})
    if not login:
        # ...and the server as a whole answers that name nothing (/mcp has its own check, so it says nothing about this one)
        reply = client.get("/api/v1/datasets", headers={"Host": "evil.example"})
        assert (reply.status_code, reply.get_json()["reason"]) == (403, "unknown_host")
        assert client.get("/api/v1/agent/state").status_code == 403
        assert client.get("/api/v1/agent/state", headers={"Authorization": f"Bearer {token}"}).status_code == 403

    # revoke: the token is dead at once
    assert page.post(f"grants/{gid}/revoke").status_code == 200
    reply = mcp("tools/call", {"name": "whoami", "arguments": {}}, token)
    assert (reply.status_code, reply.get_json()) == (401, {"error": "unauthorized"})

    # the transport rule: over plain HTTP a code from another machine is refused, with sign-in too, and it has crossed a network: it is voided
    code = page.post("pairing").get_json()["code"]
    reply = client.post("/api/v1/agent/pair", json={"code": code, "name": "far"}, environ_base={"REMOTE_ADDR": "203.0.113.7"})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "insecure_transport"})
    assert page.get("state").get_json()["pairing"] is None
