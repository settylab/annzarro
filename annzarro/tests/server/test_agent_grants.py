"""Grants, tokens, pairing codes, the page routes, state, activity and audit (design 0.10.0 M2, step 3; amendments 1 and 3).

Every test is written to fail when the rule it names is removed; the mutations that show it are in the lane report.
"""
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone

import pytest

from annzarro.server.admin import audit, state_dir as admin_dir
from annzarro.server.agent import activity, grants, limits, owner, pairing, store, views
from annzarro.tests.server.agent_helpers import OTHER_SITE, PAGE_ID, Page, keep_view, make_token, make_world, upload, view_of

CODE = re.compile(r"^(?:[A-HJ-NP-Z2-9]{4}-){3}[A-HJ-NP-Z2-9]{4}$")
STATE_KEYS = {"policy", "login", "owner_warning", "grants", "pairing", "renders", "drawn", "activity_tail", "paused", "view_held", "proposals"}
GRANT_KEYS = {"id", "name", "status", "created", "last_used", "last_address", "datasets", "level", "level_page", "max_level", "see_view", "scopes", "paused", "expires"}
PENDING_KEYS = {"via", "code_made", "same_name_as"}
REACH_KEYS = {"server_port", "prefix", "https", "listen_loopback", "proxy", "cert_sha256", "machine", "hints", "desktop", "local_connect", "host_known"}


@pytest.fixture(autouse=True)
def _fresh_limits():
    """The limits are in this process's memory: a test starts with an empty minute (``local/hello`` allows 30 a minute per address)."""
    from annzarro.server.agent import limits
    limits.reset()
    yield
    limits.reset()


@pytest.fixture(params=["login", "owner"])
def world(request, tmp_path):
    """The same behaviour with login on (alice, with the session) and with login off (the owner, with an owner token)."""
    app = make_world(tmp_path, auth=request.param == "login")
    return app, Page(app, "alice")


def allowed(page, **kw):
    """Pair, then allow dataset a.zarr: ``(token, grant id)``."""
    token, gid = page.pair(**kw)
    reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False})
    assert reply.status_code == 200, reply.get_data()
    return token, gid


# ---- the state -------------------------------------------------------------------------------------------------------------

def test_state_has_the_documented_shape_before_any_code_exists(world):
    app, page = world
    reply = page.get("state")
    assert reply.status_code == 200 and reply.headers["ETag"] and reply.headers["Cache-Control"] == "no-store"
    body = reply.get_json()
    # without sign-in the state also says until when the page stays unlocked (M3 contract section 11)
    assert set(body) == STATE_KEYS | (set() if app.config["auth_enabled"] else {"owner"})
    assert body["grants"] == [] and body["pairing"] is None and body["renders"] == [] and body["proposals"] == [] and body["drawn"] == [] and body["paused"] is False
    assert body["login"] is bool(app.config["auth_enabled"]) and body["owner_warning"] is (not app.config["auth_enabled"])
    policy = body["policy"]
    assert set(policy) == {"images", "values", "public_url", "reach_note", "reach"}
    assert (policy["images"], policy["values"], policy["public_url"], policy["reach_note"]) == ("on", False, None, None)
    assert set(policy["reach"]) == REACH_KEYS
    assert policy["reach"]["local_connect"] is (not app.config["auth_enabled"]) and policy["reach"]["listen_loopback"] is True


def test_state_machine_name_is_shown_only_where_status_would_show_it(tmp_path):
    login = make_world(tmp_path / "a", auth=True)
    assert Page(login, "alice").get("state").get_json()["policy"]["reach"]["machine"] is None, "a user who is not an admin"
    assert Page(login, "root").get("state").get_json()["policy"]["reach"]["machine"], "an administrator"
    off = make_world(tmp_path / "b", auth=False)
    assert Page(off).get("state").get_json()["policy"]["reach"]["machine"], "no login, loopback"
    wide = make_world(tmp_path / "c", auth=False, host="0.0.0.0")
    assert Page(wide).get("state").get_json()["policy"]["reach"]["machine"] is None, "no login, not loopback only"


def test_state_reach_says_what_the_server_knows(tmp_path, monkeypatch):
    monkeypatch.setenv("SLURM_JOB_ID", "1234567")
    monkeypatch.setenv("SSH_CONNECTION", "192.0.2.1 5 192.0.2.2 22")
    app = make_world(tmp_path, auth=False, port=9123, proxy_count=1, url_prefix="/az")
    reach = Page(app).get("state", base_url="http://localhost/az", headers={"X-Forwarded-For": "127.0.0.1"}).get_json()["policy"]["reach"]
    assert reach["server_port"] == 9123 and reach["proxy"] == "declared" and reach["prefix"] == "/az"
    assert reach["hints"] == ["job", "ssh"] and reach["https"] is False and reach["cert_sha256"] is None
    plain = make_world(tmp_path / "p", auth=True)
    assert Page(plain, "alice").get("state", headers={"X-Forwarded-For": "192.0.2.5"}).get_json()["policy"]["reach"]["proxy"] == "undeclared"


def test_state_policy_follows_the_settings(tmp_path):
    app = make_world(tmp_path, auth=False, agent={"connections": True, "images": "ask", "values": True, "reach_note": "Use the VPN.",
                                                  "public_url": "https://lab.example.org/az"})
    policy = Page(app).get("state").get_json()["policy"]
    assert (policy["images"], policy["values"], policy["reach_note"], policy["public_url"]) == ("ask", True, "Use the VPN.", "https://lab.example.org/az")


def test_state_answers_304_from_the_stamps_and_does_not_build_the_body(world, monkeypatch):
    from annzarro.server.agent import state as state_module
    app, page = world
    first = page.get("state")
    tag = first.headers["ETag"]
    monkeypatch.setattr(state_module, "build", lambda *a, **k: pytest.fail("the body was built for a 304"))
    again = page.get("state", headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.get_data() == b"" and again.headers["ETag"] == tag
    monkeypatch.undo()
    page.post("pairing")
    changed = page.get("state", headers={"If-None-Match": tag})
    assert changed.status_code == 200 and changed.headers["ETag"] != tag


def test_state_tag_changes_with_every_kind_of_change(world):
    app, page = world
    tags = [page.get("state").headers["ETag"]]
    token, gid = page.pair()
    tags.append(page.get("state").headers["ETag"])
    page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]})
    tags.append(page.get("state").headers["ETag"])
    page.post(f"grants/{gid}/pause")
    tags.append(page.get("state").headers["ETag"])
    page.post("pause-all", {"paused": True})
    tags.append(page.get("state").headers["ETag"])
    assert len(set(tags)) == len(tags)


def test_state_shows_only_the_requesters_own_grants_pairing_and_activity(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    token, gid = alice.pair(name="Alice's agent")
    code = alice.post("pairing").get_json()
    seen = bob.get("state").get_json()
    assert seen["grants"] == [] and seen["pairing"] is None and seen["activity_tail"] == []
    mine = alice.get("state").get_json()
    assert [g["id"] for g in mine["grants"]] == [gid] and mine["pairing"] == {"live": True, "expires": code["expires"]}
    assert mine["activity_tail"] and all("Alice" in r["text"] or "pairing" in r["text"] for r in mine["activity_tail"])


# ---- pairing codes ---------------------------------------------------------------------------------------------------------

def test_a_code_is_sixteen_unambiguous_characters_and_lives_ten_minutes(world):
    app, page = world
    made = page.post("pairing").get_json()
    assert CODE.match(made["code"]) and set(made) == {"code", "expires"}
    left = (datetime.fromisoformat(made["expires"]) - datetime.now(timezone.utc)).total_seconds()
    assert 590 < left <= 600
    state = page.get("state")
    assert state.get_json()["pairing"] == {"live": True, "expires": made["expires"]} and state.headers["Cache-Control"] == "no-store"
    assert made["code"].encode() not in state.get_data() and pairing.normal(made["code"]).encode() not in state.get_data()
    assert len(pairing.ALPHABET) == 32 and not set("IO01") & set(pairing.ALPHABET)


def test_one_live_code_per_user_and_the_new_one_voids_the_old(world):
    app, page = world
    first = page.post("pairing").get_json()["code"]
    second = page.post("pairing").get_json()["code"]
    assert first != second
    client = app.test_client()
    assert client.post("/api/v1/agent/pair", json={"code": first, "name": "x"}).status_code == 403
    assert client.post("/api/v1/agent/pair", json={"code": second, "name": "x"}).status_code == 200


def test_a_code_works_once(world):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    client = app.test_client()
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "one"}).status_code == 200
    again = client.post("/api/v1/agent/pair", json={"code": code, "name": "two"})
    assert again.status_code == 403 and again.get_json() == {"error": "invalid_code"}


def test_a_code_is_read_without_dash_and_in_any_case(world):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    reply = app.test_client().post("/api/v1/agent/pair", json={"code": code.replace("-", "").lower(), "name": "x"})
    assert reply.status_code == 200


def test_a_code_expires_after_ten_minutes(world, monkeypatch):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    real = grants.clock
    monkeypatch.setattr(grants, "clock", lambda: real() + pairing.TTL_S + 1)
    assert app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "x"}).status_code == 403
    assert page.get("state").get_json()["pairing"] is None


# ---- what a wrong try costs (3h item 7): the caller's own tries, nobody else's and never the code ----------------------------

def _try(client, code, address="127.0.0.1", **kw):
    return client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base={"REMOTE_ADDR": address}, **kw)


def _wrong(code, n):
    """A well-formed code that is not ``code`` and has its first half (else it would find nothing): one character of the second changed."""
    at = pairing.FINDER + n % pairing.FINDER
    plain = pairing.normal(code)
    other = pairing.ALPHABET[(pairing.ALPHABET.index(plain[at]) + 1 + n // 8 % 31) % 32]
    return plain[:at] + other + plain[at + 1:]


@pytest.mark.usefixtures("one_minute")
def test_no_number_of_wrong_tries_voids_the_code(world, monkeypatch):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    client = app.test_client()
    answers = {_try(client, _wrong(code, n), "203.0.113.9", base_url="https://localhost").status_code for n in range(100)}
    assert answers == {403, 429}, "that code's tries were stopped"
    assert page.get("state").get_json()["pairing"]["live"] is True
    real = limits.clock()
    monkeypatch.setattr(limits, "clock", lambda: real + 60)
    assert _try(client, code, "198.51.100.1", base_url="https://localhost").status_code == 200, "and the user's agent still pairs"


@pytest.mark.usefixtures("one_minute")
def test_tries_of_one_code_are_limited_from_wherever_they_come(world, monkeypatch):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    hashed, real = [], pairing.digest
    monkeypatch.setattr(pairing, "digest", lambda *a, **k: hashed.append(a) or real(*a, **k))
    for n in range(limits.CODE_TRIES):
        assert _try(client, _wrong(code, n), f"203.0.113.{n}", base_url="https://localhost").status_code == 403
    assert len(hashed) == limits.CODE_TRIES
    limited = _try(client, code, "198.51.100.1", base_url="https://localhost")
    assert limited.status_code == 429 and limited.get_json() == {"error": "rate_limited"}
    assert 0 < int(limited.headers["Retry-After"]) <= 60
    assert len(hashed) == limits.CODE_TRIES, "a limited try costs no hash"
    real_clock = limits.clock
    monkeypatch.setattr(limits, "clock", lambda: real_clock() + 61)
    assert _try(client, code, "203.0.113.9", base_url="https://localhost").status_code == 200, "a minute later it may"


def test_a_code_that_finds_nothing_costs_no_slow_hash(world, monkeypatch):
    """3j: only a try that names a live code is hashed slowly, so the time of an answer says something only to who has its first half."""
    app, page = world
    client = app.test_client()
    hashed, real = [], pairing.digest
    monkeypatch.setattr(pairing, "digest", lambda *a: hashed.append(1) or real(*a))
    assert _try(client, "AAAA-AAAA-AAAA-AAAA").status_code == 403
    assert hashed == [], "no code has ever been made"
    code = page.post("pairing").get_json()["code"]
    del hashed[:]
    assert _try(client, _wrong(code, 0)).status_code == 403
    assert len(hashed) == 1
    assert _try(client, "not a code").status_code == 403 and len(hashed) == 1


def test_no_slow_hash_is_computed_under_the_store_lock(world, monkeypatch):
    from annzarro.server import atomic_store
    app, page = world
    held, real = [], pairing.digest
    monkeypatch.setattr(pairing, "digest", lambda *a: held.append(set(getattr(atomic_store._held, "paths", ()) or ())) or real(*a))
    code = page.post("pairing").get_json()["code"]
    code = page.post("pairing").get_json()["code"]
    assert _try(app.test_client(), code).status_code == 200
    assert len(held) == 3 and not any(held), held


def test_two_first_codes_made_at_once_share_the_salt_that_was_written_first():
    data = {"codes": {}}
    first, second = pairing.prepare(data), pairing.prepare(data)     # both read a store without a salt
    one, two = pairing.make(data, "user:a", 0.0, first), pairing.make(data, "user:b", 0.0, second)
    for user, made in (("user:a", one), ("user:b", two)):
        assert pairing.look(data, made["code"], 1.0)[0] == user


def test_a_pair_body_over_sixteen_kibibytes_is_refused_before_anything_else(world):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    reply = client.post("/api/v1/agent/pair", json={"code": code, "name": "x", "junk": "y" * 20000})
    assert (reply.status_code, reply.get_json()) == (413, {"error": "too_large"})
    assert _try(client, code).status_code == 200


def test_a_body_nested_deeper_than_any_route_reads_is_a_bad_request(world):
    """500 levels parse without a RecursionError, so only the depth rule refuses them."""
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    body = '{"code": "%s", "name": "x", "junk": %s}' % (code, "[" * 500 + "]" * 500)
    reply = client.post("/api/v1/agent/pair", data=body, content_type="application/json")
    assert (reply.status_code, reply.get_json()) == (400, {"error": "bad_request"})


@pytest.mark.parametrize("first, second", [("Claude Code", "CIaude Code"), ("Claude Code", "C1aude Code"), ("Claude Code", "C|aude C0de"),
                                           ("Claude Code", "CLAUDE  code"), ("Chip", "CHIP"), ("warn", "wam"), ("Modem", "Modern"), ("bot 1", "bot l")])
def test_a_name_that_reads_like_another_agents_is_marked(first, second):
    data = {"grants": {}}
    for n, name in enumerate((first, second)):
        data["grants"][str(n)] = {"id": str(n), "user": "u", "name": name, "status": "pending", "created_ts": float(n), "expires_ts": 9e9}
    assert grants.same_name_as(data, data["grants"]["1"], 10.0) == "0"


@pytest.mark.parametrize("first, second", [("Claude", "Clyde"), ("agent 1", "agent 2"), ("Ann", "Am")])
def test_names_that_read_differently_are_not_marked(first, second):
    data = {"grants": {}}
    for n, name in enumerate((first, second)):
        data["grants"][str(n)] = {"id": str(n), "user": "u", "name": name, "status": "pending", "created_ts": float(n), "expires_ts": 9e9}
    assert grants.same_name_as(data, data["grants"]["1"], 10.0) is None
