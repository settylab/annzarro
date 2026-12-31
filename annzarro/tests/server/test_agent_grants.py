"""Grants, tokens, pairing codes, the page routes, state, activity and audit (design 0.10.0 M2, step 3; amendments 1 and 3).

Every test is written to fail when the rule it names is removed; the mutations that show it are in the lane report.
"""
import hashlib
import json
import os
import re
import stat
import sys
from datetime import datetime, timezone

import pytest

from annzarro.server.admin import audit, state_dir as admin_dir
from annzarro.server.agent import activity, grants, limits, owner, pairing, reach, store, views
from annzarro.tests.server.agent_keys import Agent
from annzarro.tests.server.agent_helpers import OTHER_SITE, PAGE_ID, Page, keep_view, kept, make_token, make_world, upload, view_of

CODE = re.compile(r"^(?:[A-HJ-NP-Z2-9]{4}-){3}[A-HJ-NP-Z2-9]{4}$")
STATE_KEYS = {"open_name", "requests", "policy", "login", "owner_warning", "grants", "pairing", "renders", "drawn", "guides", "activity_tail", "paused", "quiet", "view_held", "proposals", "dataset_names", "version"}
GRANT_KEYS = {"every", "images", "id", "marks", "agent_calls", "name", "status", "created", "last_used", "last_address", "datasets", "level", "level_page", "max_level", "see_view", "scopes", "paused", "expires", "version"}
PENDING_KEYS = {"via", "code_made", "same_name_as"}
STATE_ONLY = {"is_open"}           # an answer to a decision does not say it: only the state is asked with the open dataset
REACH_KEYS = {"server_port", "prefix", "https", "listen_loopback", "proxy", "machine", "elsewhere", "program", "desktop", "local_connect", "host_known", "hosted"}


@pytest.fixture(autouse=True)
def _fresh_limits():
    """A worker keeps some counts in memory: a test starts with an empty one."""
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
    assert body["grants"] == [] and body["requests"] == [] and body["pairing"] is None and body["renders"] == [] and body["proposals"] == [] and body["drawn"] == [] and body["paused"] is False
    assert body["login"] is bool(app.config["auth_enabled"]) and body["owner_warning"] is (not app.config["auth_enabled"])
    policy = body["policy"]
    assert set(policy) == {"images", "values", "every_dataset", "public_url", "reach_note", "reach"}
    assert (policy["images"], policy["values"], policy["public_url"], policy["reach_note"]) == ("on", not app.config["auth_enabled"], None, None)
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
    for world, user, named in ((wide, None, True), (off, None, False), (login, "root", False)):
        assert bool(Page(world, user).get("state").get_json()["policy"]["reach"]["elsewhere"]) is named, "the name for another computer, where it listens there"
    hosted = make_world(tmp_path / "hosted", auth=True, host="0.0.0.0")
    assert [bool(Page(hosted, name).get("state").get_json()["policy"]["reach"]["elsewhere"]) for name in ("alice", "root")] == [False, True]


def test_the_path_of_the_program_is_told_to_the_owner_and_to_an_administrator(tmp_path, monkeypatch):
    """The prompt names it; a visitor: test_agent_visitors.py."""
    name = "annzarro.exe" if os.name == "nt" else "annzarro"
    (tmp_path / "bin").mkdir()
    monkeypatch.setattr(reach.sysconfig, "get_path", lambda which: {"scripts": str(tmp_path / "bin")}[which])
    login, off = make_world(tmp_path / "a", auth=True), make_world(tmp_path / "b", auth=False, host="0.0.0.0")
    told = lambda app, user=None: Page(app, user).get("state").get_json()["policy"]["reach"]["program"]
    assert told(off) is None, "no such command beside this server"
    (tmp_path / "bin" / name).write_text("", encoding="utf-8")
    (tmp_path / "bin" / name).chmod(0o755)
    its = {"path": str(tmp_path / "bin" / name), "platform": sys.platform}
    assert (told(off), told(login, "root"), told(login, "alice"), told(login, "bob")) == (its, its, None, None)
    monkeypatch.setattr(reach, "desktop", lambda: True)
    assert told(off) is None, "the app knows its own"


def test_state_reach_says_what_the_server_knows(tmp_path):
    app = make_world(tmp_path, auth=False, port=9123, proxy_count=1, url_prefix="/az")
    reach = Page(app).get("state", base_url="http://localhost/az", headers={"X-Forwarded-For": "127.0.0.1"}).get_json()["policy"]["reach"]
    assert reach["server_port"] == 9123 and reach["proxy"] == "declared" and reach["prefix"] == "/az"
    assert reach["https"] is False and reach["hosted"] is False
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


def test_a_pause_before_the_allow_holds_after_it(world):
    app, page = world
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/pause").status_code == 200
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200
    [row] = [g for g in page.get("state").get_json()["grants"] if g["id"] == gid]
    assert row["status"] == "allowed" and row["paused"] is True, "the user's last word on it was Pause"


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

def _try(client, code, address="198.51.100.7"):
    return client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base={"REMOTE_ADDR": address}, base_url="https://localhost")


def _wrong(code, n):
    """A well-formed code that is not ``code``: one character changed."""
    at = n % pairing.LENGTH
    plain = pairing.normal(code)
    other = pairing.ALPHABET[(pairing.ALPHABET.index(plain[at]) + 1 + n // 8 % 31) % 32]
    return plain[:at] + other + plain[at + 1:]


def _second(n):
    """The ``n`` of :func:`_wrong` that changes the second half, so that the first still finds the code."""
    return pairing.FINDER + n % pairing.FINDER


@pytest.mark.usefixtures("one_minute")
def test_no_number_of_wrong_tries_voids_the_code(world, monkeypatch):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    client = app.test_client()
    answers = {_try(client, _wrong(code, _second(n)), "203.0.113.9").status_code for n in range(100)}
    assert answers == {403, 429}, "that code's tries were stopped"
    assert page.get("state").get_json()["pairing"]["live"] is True
    real = limits.clock()
    monkeypatch.setattr(limits, "clock", lambda: real + 60)
    assert _try(client, code, "198.51.100.1").status_code == 200, "and the user's agent still pairs"


@pytest.mark.usefixtures("one_minute")
def test_tries_of_one_code_are_limited_from_wherever_they_come(world, monkeypatch):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    hashed, real = [], pairing.digest
    monkeypatch.setattr(pairing, "digest", lambda *a, **k: hashed.append(a) or real(*a, **k))
    for n in range(limits.CODE_TRIES):
        assert _try(client, _wrong(code, _second(n)), f"203.0.113.{n}").status_code == 403
    assert len(hashed) == limits.CODE_TRIES
    limited = _try(client, code, "198.51.100.1")
    assert limited.status_code == 429 and limited.get_json() == {"error": "rate_limited"}
    assert 0 < int(limited.headers["Retry-After"]) <= 60
    assert len(hashed) == limits.CODE_TRIES, "a limited try costs no hash"
    real_clock = limits.clock
    monkeypatch.setattr(limits, "clock", lambda: real_clock() + 61)
    assert _try(client, code, "203.0.113.9").status_code == 200, "a minute later it may"


@pytest.mark.usefixtures("one_minute")
def test_the_loopback_addresses_have_no_count_of_their_own(world):
    """3j: no count by address. 59 codes that find nothing, then the right one from another loopback address."""
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    for _ in range(59):
        assert _try(client, pairing.shown(pairing.new_code())).status_code == 403
    assert _try(client, code, "198.51.100.9").status_code == 200


@pytest.mark.usefixtures("one_minute")
def test_after_600_wrong_tries_in_a_minute_the_right_code_pairs_at_once(world):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    assert {_try(client, pairing.shown(pairing.new_code())).status_code for _ in range(600)} == {403}
    assert _try(client, code).status_code == 200


def _written(monkeypatch):
    """Every write of the grant store from here on."""
    from annzarro.server import atomic_store
    writes, real = [], atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: writes.append(os.path.basename(path)) or real(path, *a, **k))
    return writes


def test_a_refused_pair_request_writes_nothing(world, monkeypatch):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    writes = _written(monkeypatch)
    for n in range(200):
        _try(client, _wrong(code, n) if n % 2 else "not a code", f"198.51.100.{n % 250 + 1}")
    assert store.FILE not in writes


def test_a_code_refused_for_too_many_agents_is_not_spent(world, monkeypatch):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    monkeypatch.setattr(grants, "create", lambda *a, **k: (_ for _ in ()).throw(grants.GrantError("too_many_agents")))
    refused = _try(client, code)
    assert refused.get_json() == {"error": "too_many_agents"}
    monkeypatch.undo()
    assert _try(client, code).status_code == 200


# ---- how a code is kept (3h item 1) -----------------------------------------------------------------------------------------

def _state_files(app):
    found = []
    for root, _, names in os.walk(app.config["state_dir"]):
        found.extend(os.path.join(root, n) for n in names)
    return found


def test_no_file_of_the_state_directory_holds_a_code_or_a_token(world):
    app, page = world
    client = app.test_client()
    spent = page.post("pairing").get_json()["code"]
    token = _try(client, spent).get_json()["token"]
    live = page.post("pairing").get_json()["code"]
    secrets = [spent, live, pairing.normal(spent), pairing.normal(live), token, page.headers.get("X-AnnZarro-Owner", token)]
    for path in _state_files(app):
        with open(path, "rb") as handle:
            held = handle.read()
        for secret in secrets:
            assert secret.encode() not in held, path


def test_the_store_keeps_a_slow_salted_hash_and_says_which(world):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    data = store.read(app.config)
    entry = next(iter(data["codes"].values()))
    assert set(entry) == {"finder", "digest", "kdf", "made_ts", "expires_ts"} and entry["finder"] != entry["digest"]
    if hasattr(hashlib, "scrypt"):
        assert entry["kdf"] == {"name": "scrypt", "n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
    else:
        assert entry["kdf"]["name"] == "pbkdf2_hmac" and entry["kdf"]["rounds"] >= 200000
    plain = pairing.normal(code).encode()
    assert len(bytes.fromhex(data["salt"])) >= 16 and entry["digest"] != hashlib.sha256(plain).hexdigest()
    assert entry["digest"] != hashlib.sha256(bytes.fromhex(data["salt"]) + plain).hexdigest()


def test_a_code_one_character_off_does_not_pair(world):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    for n in range(pairing.LENGTH):
        assert _try(client, _wrong(code, n)).status_code == 403
    assert _try(client, code).status_code == 200


@pytest.mark.parametrize("code", [None, "", 5, [], {}, "X" * 5000, "AAAA-AAAA-AAAA", "0000-0000", "IIII-OOOO", "../../etc"])
def test_a_malformed_code_is_refused(world, code):
    app, page = world
    page.post("pairing")
    reply = app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "x"})
    assert reply.status_code == 403 and reply.get_json() == {"error": "invalid_code"}


def test_pair_needs_a_name_and_cleans_it(world):
    app, page = world
    client = app.test_client()
    code = page.post("pairing").get_json()["code"]
    for bad in (None, "", "   ", 5, ["x"]):
        assert client.post("/api/v1/agent/pair", json={"code": code, "name": bad}).status_code == 400, bad
    reply = client.post("/api/v1/agent/pair", json={"code": code, "name": "Claude\x1b[2J\u202e\nCode " + "x" * 200})
    assert reply.status_code == 200
    name = page.get("state").get_json()["grants"][0]["name"]
    assert len(name) <= grants.NAME_CHARS and all(" " <= c <= "~" for c in name) and name.startswith("Claude?[2J??Code")


@pytest.mark.parametrize("given, kept", [
    ("Claude Code", "Claude Code"),
    ("Cl\u0430ude Code", "Cl?ude Code"),                 # a Cyrillic letter that looks like a Latin one
    ("Claude\u3164Code", "Claude?Code"),                 # an invisible filler
    ('Claude" (allowed) <b>`x\\', "Claude? (allowed) ?b??x?"),
    ("Claude\u00a0 Code", "Claude? Code"),
    ("\x00\x07", "??"),
])
def test_a_name_is_printable_ascii_without_quote_break_outs(given, kept):
    assert grants.clean_name(given) == kept
    assert len(grants.clean_name("n" * 100)) == 40 == grants.NAME_CHARS


def test_a_pending_grant_says_how_it_came_and_whom_it_is_named_like(world):
    app, page = world
    _, first = page.pair(name="Claude Code")
    before = datetime.now(timezone.utc)
    _, second = page.pair(name="claude  code")
    _, other = page.pair(name="Claude ?ode")
    rows = {g["id"]: g for g in page.get("state").get_json()["grants"]}
    assert rows[first]["via"] == "code" and rows[first]["same_name_as"] is None, "the older one is not marked"
    assert rows[second]["same_name_as"] == first and rows[other]["same_name_as"] is None
    assert -60 < (datetime.fromisoformat(rows[second]["code_made"]) - before).total_seconds() <= 1
    page.post(f"grants/{first}/allow", {"datasets": ["a.zarr"]})
    rows = {g["id"]: g for g in page.get("state").get_json()["grants"]}
    assert set(rows[first]) == GRANT_KEYS | STATE_ONLY, "an allowed grant carries none of the three"
    assert rows[second]["same_name_as"] == first
    page.post(f"grants/{first}/revoke")
    rows = {g["id"]: g for g in page.get("state").get_json()["grants"] if g["status"] == "pending"}
    assert rows[second]["same_name_as"] is None


def test_pair_answers_with_a_token_and_a_pending_grant(world):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    body = app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "Claude Code"}).get_json()
    assert set(body) == {"token", "grant", "instance", "status"} and body["status"] == "pending"
    assert re.fullmatch(r"azagt_[A-Za-z0-9_-]{43}", body["token"]) and body["instance"] == app.extensions["annzarro_agent"].instance
    grant = page.get("state").get_json()["grants"][0]
    assert set(grant) == GRANT_KEYS | PENDING_KEYS | STATE_ONLY and grant["id"] == body["grant"] and grant["status"] == "pending"
    assert grant["datasets"] == [] and grant["level"] == "ask" and grant["level_page"] is None and grant["max_level"] == ("ask" if app.config["auth_enabled"] else "change") and grant["see_view"] is False and grant["scopes"] == {} and grant["paused"] is False


def test_pair_refuses_a_browser_plain_remote_http_and_a_bearer_has_no_use_there(world):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    client = app.test_client()
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, headers={"Origin": OTHER_SITE}).get_json() == {"error": "browser_request"}
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base={"REMOTE_ADDR": "203.0.113.7"},
                       base_url="https://localhost").status_code == 200, "and none of those refusals spent the code"
    code = page.post("pairing").get_json()["code"]
    assert client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base={"REMOTE_ADDR": "203.0.113.7"}).get_json() == {"error": "insecure_transport"}


def test_a_code_made_by_one_user_makes_a_grant_of_that_user_only(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    token, gid = alice.pair()
    assert bob.get("state").get_json()["grants"] == []
    assert alice.get("state").get_json()["grants"][0]["id"] == gid


def test_at_most_five_agents_per_user_and_a_refused_pairing_keeps_its_code(world):
    app, page = world
    ids = [page.pair(name=f"agent {n}")[1] for n in range(grants.MAX_AGENTS)]
    code = page.post("pairing").get_json()["code"]
    reply = app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "one too many"})
    assert reply.status_code == 403 and reply.get_json() == {"error": "too_many_agents"}
    page.post(f"grants/{ids[0]}/revoke")
    assert app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "now fits"}).status_code == 200


# ---- tokens ----------------------------------------------------------------------------------------------------------------

def test_only_the_hash_of_a_token_is_stored_in_a_private_file(world):
    app, page = world
    token, gid = page.pair()
    path = store.path(app.config)
    text = open(path, encoding="utf-8").read()
    assert token not in text and token[6:] not in text and grants.token_hash(token) in text
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    activity_text = open(activity.path(app.config), encoding="utf-8").read() + open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8").read()
    assert token not in activity_text


def test_a_token_works_until_thirty_days_or_seven_unused(world, monkeypatch):
    from annzarro.server.agent import tokens
    app, page = world
    token, gid = page.pair()
    start = grants.clock()
    day = 86400
    check = lambda at: (monkeypatch.setattr(grants, "clock", lambda: start + at), tokens.authenticate(app.config, token, "127.0.0.1"))[1]
    assert check(0) and check(6 * day) and check(12 * day) and check(18 * day) and check(24 * day) and check(29 * day), "use keeps it alive"
    assert check(30 * day + 1) is None, "thirty days is the end however it is used"
    token2, _ = page.pair(name="idle")
    base = grants.clock()
    monkeypatch.setattr(grants, "clock", lambda: base + 7 * day + 5)
    assert tokens.authenticate(app.config, token2, "127.0.0.1") is None, "unused for seven days"


def test_a_token_records_its_last_use_and_address_and_does_not_write_on_every_request(world):
    from annzarro.server.agent import tokens
    app, page = world
    token, gid = page.pair()
    assert tokens.authenticate(app.config, token, "192.0.2.4")["last_address"] == "192.0.2.4"
    grant = page.get("state").get_json()["grants"][0]
    assert grant["last_address"] == "192.0.2.4" and grant["last_used"]
    before = store.stamp(app.config)
    tokens.authenticate(app.config, token, "192.0.2.4")
    assert store.stamp(app.config) == before, "a second use within the throttle writes nothing"


@pytest.mark.parametrize("end", ["revoke", "deny"])
def test_a_denied_or_revoked_token_is_dead_at_once(world, end):
    from annzarro.server.agent import tokens
    app, page = world
    token, gid = page.pair()
    if end == "revoke":
        page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]})
    assert tokens.authenticate(app.config, token, "127.0.0.1")
    assert page.post(f"grants/{gid}/{end}").status_code == 200
    assert tokens.authenticate(app.config, token, "127.0.0.1") is None
    assert page.post(f"grants/{gid}/{end}").status_code == 409, "ended is ended"


# ---- the user's decisions --------------------------------------------------------------------------------------------------

def test_allow_makes_a_pending_grant_allowed_with_the_ticked_datasets(world):
    app, page = world
    token, gid = page.pair()
    reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr", "b.zarr", "a.zarr"], "see_view": True})
    grant = reply.get_json()
    assert reply.status_code == 200 and set(grant) == GRANT_KEYS | {"dataset_names"}
    assert (grant["status"], grant["datasets"], grant["see_view"]) == ("allowed", [kept(app, "a.zarr"), kept(app, "b.zarr")], True)
    assert grant["scopes"] == {kept(app, name): {"images": "ask", "values": False} for name in ("a.zarr", "b.zarr")}, "C6: ask is the default"
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).get_json() == {"error": "not_pending"}


@pytest.mark.parametrize("datasets", [None, [], "a.zarr", [5], ["a.zarr", None], ["nope.zarr"], ["../outside.zarr"], ["/nonexistent-dir"], ["s3://bucket/x.zarr"],
                                      ["https://example.org/x.zarr"], ["a.zarr\x00"], [""], ["x" * 2000], ])
def test_allow_refuses_a_dataset_list_that_is_not_the_users_to_give(world, datasets):
    app, page = world
    token, gid = page.pair()
    reply = page.post(f"grants/{gid}/allow", {"datasets": datasets})
    assert reply.status_code == 400 and reply.get_json() == {"error": "bad_datasets"}
    assert page.get("state").get_json()["grants"][0]["status"] == "pending"


def test_allow_refuses_more_than_fifty_datasets(world):
    app, page = world
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": [f"d{n}" for n in range(51)]}).status_code == 400


def test_allow_needs_a_boolean_for_see_view(world):
    app, page = world
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": "yes"}).status_code == 400


def test_an_agent_never_gets_more_than_the_user_a_restricted_user_keeps_their_grants(tmp_path):
    from annzarro.server import access
    app = make_world(tmp_path, auth=True)
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "store", str(tmp_path / "data" / "a.zarr"), actor="root")
    bob = Page(app, "bob")
    token, gid = bob.pair()
    assert bob.post(f"grants/{gid}/allow", {"datasets": ["b.zarr"]}).status_code == 400, "b.zarr is not in bob's grants"
    assert bob.post(f"grants/{gid}/allow", {"datasets": ["a.zarr", "b.zarr"]}).status_code == 400
    assert bob.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}).status_code == 200


@pytest.mark.parametrize("auth", [True, False])
def test_agents_get_nothing_outside_the_data_directories_even_where_the_server_itself_is_not_confined(tmp_path, auth):
    from annzarro.tests.server.rich_store import make_rich_store
    make_rich_store(tmp_path / "outside" / "z.zarr", zarr2=True)
    app = make_world(tmp_path, auth=auth)
    admin = Page(app, "root")
    token, gid = admin.pair()
    assert admin.post(f"grants/{gid}/allow", {"datasets": [str(tmp_path / "outside" / "z.zarr")]}).status_code == 400, "not even for an admin"
    assert admin.post(f"grants/{gid}/allow", {"datasets": ["../outside/z.zarr"]}).status_code == 400


def test_deny_pause_resume_and_their_reach(world):
    app, page = world
    token, gid = allowed(page)
    assert page.post(f"grants/{gid}/pause").get_json()["paused"] is True
    assert page.get("state").get_json()["grants"][0]["paused"] is True
    assert page.post(f"grants/{gid}/resume").get_json()["paused"] is False
    assert page.post(f"grants/{gid}/revoke").get_json()["status"] == "revoked"
    assert page.post(f"grants/{gid}/deny").status_code == 409, "an agent that has ended is not denied"
    assert page.post(f"grants/{gid}/pause").status_code == 409


def test_pause_all_marks_every_grant_and_resume_clears_it(world):
    app, page = world
    allowed(page, name="one"), allowed(page, name="two")
    assert page.post("pause-all").get_json()["paused"] is True
    state = page.get("state").get_json()
    assert state["paused"] is True and all(g["paused"] for g in state["grants"])
    assert page.post("pause-all", {"paused": False}).get_json()["paused"] is False
    state = page.get("state").get_json()
    assert state["paused"] is False and not any(g["paused"] for g in state["grants"])
    assert page.post("pause-all", {"paused": "yes"}).status_code == 400


def test_revoke_all_ends_every_live_grant_and_their_tokens(world):
    from annzarro.server.agent import tokens
    app, page = world
    t1, _ = allowed(page, name="one")
    t2, _ = page.pair(name="two")
    assert page.post("revoke-all").get_json() == {"revoked": 2}
    assert tokens.authenticate(app.config, t1, "x") is None and tokens.authenticate(app.config, t2, "x") is None
    assert {g["status"] for g in page.get("state").get_json()["grants"]} == {"revoked"}


def test_scope_sets_images_and_values_per_dataset_within_the_admins_limits(tmp_path):
    app = make_world(tmp_path, auth=False, agent={"connections": True, "values": True})
    page = Page(app)
    token, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "on", "values": True})
    assert reply.status_code == 200 and reply.get_json()["scopes"] == {kept(app, "a.zarr"): {"images": "on", "values": True, "apart": True}}
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "ask"}).get_json()["scopes"][kept(app, "a.zarr")] == {"images": "ask", "values": True, "apart": True}
    for body, code in (({"dataset": "b.zarr", "images": "on"}, 404), ({"dataset": "a.zarr", "images": "always"}, 400),
                       ({"dataset": "a.zarr", "values": "yes"}, 400), ({"dataset": "a.zarr"}, 400), ({"images": "on"}, 400),
                       ({"dataset": 5, "images": "on"}, 400)):
        assert page.post(f"grants/{gid}/scope", body).status_code == code, body


@pytest.mark.parametrize("cap,images,ok", [("on", "on", True), ("ask", "on", False), ("ask", "ask", True), ("off", "ask", False),
                                           ("off", "on", False), ("off", "off", True)])
def test_the_admins_image_setting_limits_what_the_user_may_give(tmp_path, cap, images, ok):
    app = make_world(tmp_path, auth=False, agent={"connections": True, "images": cap})
    page = Page(app)
    token, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": images})
    assert reply.status_code == (200 if ok else 403)


@pytest.mark.parametrize("auth", [True, False])
def test_values_cannot_be_given_unless_the_admin_offers_them(tmp_path, auth):
    page = Page(make_world(tmp_path, auth=auth, agent={"connections": True, "values": False}), "alice")
    token, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": True})
    assert reply.status_code == 403 and reply.get_json() == {"error": "values_not_offered"}
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": False}).status_code == 200


def test_scope_needs_an_allowed_grant(world):
    app, page = world
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "ask"}).status_code == 409


def test_set_scope_is_callable_by_the_drawing_lane(world):
    """Drawing consent with 'always' sets Images to on for a dataset (M2-CONTRACT 3a): the lane calls ``grants.set_scope``."""
    app, page = world
    token, gid = allowed(page)

    whole = kept(app, "a.zarr")

    def run(data):
        grants.set_scope(data, grants.user_key(page.user if app.config["auth_enabled"] else None), gid, whole, images="on",
                         seen=grants.version(data, data["grants"][gid]))
        return dict(data["grants"][gid])
    assert store.update(app.config, run)["scopes"][whole]["images"] == "on"


def test_another_users_grant_is_not_found_for_every_decision(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    token, gid = allowed(alice)
    for action, body in (("allow", {"datasets": ["a.zarr"]}), ("deny", {}), ("revoke", {}), ("pause", {}), ("resume", {}),
                         ("scope", {"dataset": "a.zarr", "images": "on"})):
        reply = bob.post(f"grants/{gid}/{action}", body)
        assert (reply.status_code, reply.get_json()) == (404, {"error": "not_found"}), action
    assert alice.get("state").get_json()["grants"][0]["status"] == "allowed"
    assert bob.post("grants/nope/revoke").status_code == 404 and bob.post("grants/%00/revoke").status_code == 404
    bob.post("revoke-all"), bob.post("pause-all")
    state = alice.get("state").get_json()
    assert state["grants"][0]["status"] == "allowed" and state["paused"] is False


def test_login_on_the_decisions_need_the_forgery_check(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice = Page(app, "alice")
    token, gid = alice.pair()
    for headers in ({"X-AnnZarro-CSRF": ""}, {"X-AnnZarro-CSRF": "wrong"}, {"Origin": OTHER_SITE}):
        assert alice.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]}, headers=headers).status_code == 403, headers
    assert alice.get("state").get_json()["grants"][0]["status"] == "pending"


def test_a_pending_grant_stays_pending_without_the_users_decision_whatever_the_agent_does(world):
    from annzarro.server.agent import tokens
    app, page = world
    token, gid = page.pair()
    client = app.test_client()
    bearer = {"Authorization": f"Bearer {token}"}
    for method, path in (("get", "state"), ("post", f"grants/{gid}/allow"), ("post", f"grants/{gid}/scope"), ("post", "pairing"),
                         ("delete", "pairing"), ("post", f"grants/{gid}/revoke"), ("post", "pause-all"), ("post", "revoke-all"),
                         ("put", "view"), ("get", "activity")):
        reply = getattr(client, method)(f"/api/v1/agent/{path}", headers=bearer, json={"datasets": ["a.zarr"]} if method != "get" else None)
        assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"}), path
    assert page.get("state").get_json()["grants"][0]["status"] == "pending"


# ---- the view --------------------------------------------------------------------------------------------------------------

def _seer(page, datasets=("a.zarr",), name="seer"):
    token, gid = page.pair(name=name)
    assert page.post(f"grants/{gid}/allow", {"datasets": list(datasets), "see_view": True}).status_code == 200
    return token, gid


def test_the_view_is_kept_only_while_a_grant_with_the_tick_is_active(world):
    app, page = world
    user = grants.user_key(None if not app.config["auth_enabled"] else "alice")
    views.drop(app.config, user)
    records = {"cell-plot-a": {"state": "ready", "message": "", "coverage": None, "notices": []}}
    body = upload(view={"v": 1, "constants": {"focusedGene": "G1"}}, panels=records)
    assert page.put("view", body).status_code == 409
    token, gid = page.pair()
    page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False})
    assert page.put("view", body).status_code == 409, "allowed without the tick"
    page.post(f"grants/{gid}/revoke")
    token, gid = _seer(page)
    assert page.put("view", body).status_code == 200
    held = view_of(app.config, user)
    assert (held["dataset"], held["view"], held["panels"], held["dormant"]) == (kept(app, "a.zarr"), body["view"], records, 0)
    marker = "SECRET-VIEW-MARKER"
    page.put("view", upload(view={"v": 1, "constants": {"focusedGene": marker}}))
    for dirpath, _, names in os.walk(app.config["state_dir"]):
        for name in names:
            if name.startswith("view-"):
                continue                     # the one place a view is held (C5); every other file must not hold it
            assert marker not in open(os.path.join(dirpath, name), errors="ignore", encoding="utf-8").read(), f"{name} holds the view"
    page.post(f"grants/{gid}/pause")
    assert page.put("view", body).status_code == 409, "paused"
    page.post(f"grants/{gid}/resume")
    page.post(f"grants/{gid}/revoke")
    assert view_of(app.config, user) is None, "revoking drops it"


@pytest.mark.parametrize("body", [
    None, {}, upload(view=[]), upload(view="x"), upload(panels=[]), upload(panels="x"), upload(page="x"), upload(page="0" * 17),
    upload(page=None), upload(dataset=""), upload(dataset=7), upload(dataset=["a.zarr"]), {"view": {}, "panels": None},
    {**upload(), "intent": {"where": []}}])
def test_the_view_body_is_exactly_the_documented_one(world, body):
    app, page = world
    _seer(page)
    assert page.put("view", body).status_code == 400


def test_a_view_over_a_mebibyte_is_refused(world, monkeypatch):
    app, page = world
    _seer(page)
    monkeypatch.setattr(views, "MAX_BYTES", 200)
    records = {f"cell-plot-{n}": {"state": "ready"} for n in range(20)}
    assert page.put("view", upload(panels=records)).status_code == 413


# ---- activity and audit ----------------------------------------------------------------------------------------------------

def test_every_decision_is_an_activity_record_and_an_audit_record(world):
    app, page = world
    token, gid = page.pair(name="Claude Code")
    page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True})
    page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "ask"})
    page.post(f"grants/{gid}/pause"), page.post(f"grants/{gid}/resume"), page.post(f"grants/{gid}/revoke")
    page.post("pairing"), page.delete("pairing"), page.post("pause-all"), page.post("revoke-all")
    rows = page.get("activity").get_json()["records"]
    texts = [r["text"] for r in rows]
    if not app.config["auth_enabled"]:          # without sign-in every decision names the page it was made on (3h item 3 (e))
        name = owner.page_name(page.headers[owner.HEADER])
        assert re.fullmatch(r"[0-9a-f]{4}", name)
        assert all(t.startswith(f"You (page {name}) ") for t in texts if t.startswith("You ")), texts
    texts = [re.sub(r"^You \(page [0-9a-f]{4}\) ", "You ", t) for t in texts]
    for needle in ('"Claude Code" asked to connect', 'You allowed "Claude Code"', "changed what", "You paused", "You resumed", "You revoked",
                   "made a pairing code", "voided the pairing code", "paused all agents", "revoked all agents"):
        assert any(needle in t for t in texts), needle
    assert [r["id"] for r in rows] == sorted([r["id"] for r in rows], key=int, reverse=True), "newest first"
    assert all(set(r) == {"id", "at", "agent", "grant", "text"} for r in rows)
    directory = admin_dir(app.config)
    assert audit.verify(directory)["ok"] is True
    lines = [json.loads(l) for l in open(os.path.join(directory, "audit.jsonl"), encoding="utf-8")]
    actions = {l["action"]: l for l in lines}
    assert {"agent.pair", "agent.allow", "agent.scope", "agent.pause", "agent.resume", "agent.revoke", "agent.pairing_made",
            "agent.pairing_voided", "agent.pause_all", "agent.revoke_all"} <= set(actions)
    assert actions["agent.pair"]["via"] == f"agent:{gid}" and actions["agent.pair"]["target"] == gid
    assert actions["agent.allow"]["via"] == "web" and actions["agent.allow"]["target"] == gid
    assert actions["agent.allow"]["actor"] == ("alice" if app.config["auth_enabled"] else "owner")
    for line in lines:
        assert token not in json.dumps(line)


def test_the_audit_and_activity_never_hold_a_code_or_a_key(world):
    app, page = world
    code = page.post("pairing").get_json()["code"]
    app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "x"})
    blob = open(activity.path(app.config), encoding="utf-8").read() + open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8").read()
    assert code not in blob and code.replace("-", "") not in blob


def test_activity_pages_filters_and_is_the_users_own(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    ids = [alice.pair(name=f"agent {n}")[1] for n in range(3)]
    bob.pair(name="bobs")
    for _ in range(30):
        alice.post("pairing")
    everything = []
    cursor = None
    while True:
        reply = alice.get("activity" + (f"?before={cursor}" if cursor else "")).get_json()
        assert len(reply["records"]) <= activity.PAGE
        everything += reply["records"]
        cursor = reply["before"]
        if cursor is None:
            break
    assert len(everything) == 3 + 30 + 3 and len({r["id"] for r in everything}) == len(everything)
    assert all("bobs" not in r["text"] for r in everything), "never another user's records"
    mine = alice.get(f"activity?agent={ids[1]}").get_json()["records"]
    assert mine and all(r["grant"] == ids[1] for r in mine)
    assert alice.get("activity?before=notanumber").status_code == 400


def test_agent_chosen_text_in_a_record_is_cleaned_and_cut(world):
    app, page = world
    token, gid = page.pair(name="Evil\n\x1b[31m‮ agent " + "z" * 100)
    text = page.get("activity").get_json()["records"][0]["text"]
    assert "\n" not in text and "\x1b" not in text and "‮" not in text and len(text) <= activity.TEXT_CHARS


# ---- the connect --local half ----------------------------------------------------------------------------------------------

def test_local_connect_makes_a_pending_grant_of_the_owner_and_is_bound_to_its_purpose(tmp_path):
    from annzarro.tests.server.test_agent_owner import handshake, run_of, LOCAL
    app = make_world(tmp_path, auth=False)
    client = app.test_client()
    key = Agent(app).body(nonce="0" * 64)["key"]
    body = {**handshake(client, app, purpose="connect"), "key": key}
    reply = client.post(f"{LOCAL}/connect", json={**body, "name": "Local Claude"})
    assert reply.status_code == 200
    answer = reply.get_json()
    assert set(answer) == {"grant", "instance", "status"} and answer["status"] == "pending"
    page = Page(app)
    grant = page.get("state").get_json()["grants"][0]
    assert (grant["id"], grant["name"], grant["status"]) == (answer["grant"], "Local Claude", "pending"), "still needs Allow"
    assert client.post(f"{LOCAL}/connect", json={**body, "name": "again"}).status_code == 403, "a proof works once"
    # the proofs are not interchangeable
    assert client.post(f"{LOCAL}/connect", json={**handshake(client, app, purpose="unlock"), "name": "x", "key": key}).status_code == 403
    assert client.post(f"{LOCAL}/unlock", json=handshake(client, app, purpose="connect")).status_code == 403


def test_local_connect_needs_the_proof_and_a_key_and_a_name_is_optional(tmp_path):
    from annzarro.tests.server.test_agent_owner import handshake, LOCAL
    app = make_world(tmp_path, auth=False)
    client = app.test_client()
    assert client.post(f"{LOCAL}/connect", json={}).status_code == 403
    assert client.post(f"{LOCAL}/connect", json={"nonce": "a" * 32, "proof": "b" * 64}).status_code == 403
    reply = client.post(f"{LOCAL}/connect", json=handshake(client, app, purpose="connect"))
    assert (reply.status_code, reply.get_json()) == (400, {"error": "bad_key"}) and Page(app).get("state").get_json()["grants"] == []
    reply = client.post(f"{LOCAL}/connect", json={**handshake(client, app, purpose="connect"), "key": Agent(app).body(nonce="0" * 64)["key"]})
    assert reply.status_code == 200 and Page(app).get("state").get_json()["grants"][0]["name"] == "Local agent"


# ---- settings --------------------------------------------------------------------------------------------------------------

def test_the_settings_are_declared_with_their_defaults_and_read_validated(tmp_path):
    from annzarro.server.policy import REGISTRY, load_declarations
    from annzarro.server.policy import agents
    load_declarations()
    defaults = {"agent.images": "on", "agent.renders_per_hour": 20, "agent.render_plot_s": 120,
                "agent.render_max_mb": 8, "agent.render_keep_min": 30, "agent.public_url": "", "agent.reach_note": ""}
    for name, default in defaults.items():
        key = REGISTRY.get(name)
        assert key.default == default and key.scope == "config" and key.restart and key.client is False and key.description and key.label, name
        assert agents.setting({}, name) == default
    assert agents.setting({"agent": {"images": "ask"}}, "agent.images") == "ask"
    for auth in (True, False):    # agent.values differs with sign-in (Q33): its own tests are in test_agent_values_default.py
        assert agents.setting({"auth_enabled": auth}, "agent.values") is (not auth)
    defaults["agent.values"] = True
    for name, bad in (("agent.images", "always"), ("agent.values", "yes"), ("agent.renders_per_hour", 0), ("agent.render_plot_s", -1),
                      ("agent.render_max_mb", 1000), ("agent.public_url", "ftp://x"), ("agent.public_url", "https://u:p@x.org"),
                      ("agent.public_url", "https://x.org/?q=1"), ("agent.reach_note", "two\nlines")):
        assert agents.setting({"agent": {name.split(".")[1]: bad}}, name) == defaults[name], (name, bad)
    assert "Nothing sits behind it" not in REGISTRY.get("agent.connections").description


def test_the_view_upload_carries_a_count_of_dormant_filter_parts_and_nothing_else_of_the_page(world):
    """design-0100-filter-intent R1: the server learns how many filter parts the user keeps for other datasets, never what they are."""
    app, page = world
    _seer(page)
    assert page.put("view", upload(dormant=2)).status_code == 200
    user = grants.user_key("alice" if app.config["auth_enabled"] else None)
    assert view_of(app.config, user)["dormant"] == 2
    for extra in ({"intent": {"where": []}}, {"dormantParts": ["col"]}, {"dormant": "2"}, {"dormant": -1}, {"dormant": True}, {"dormant": 1.5},
                  {"dormant": 10001}, {"dormant": [1]}):
        assert page.put("view", upload(**extra)).status_code == 400, extra
    assert view_of(app.config, user)["dormant"] == 2, "a refused upload changes nothing"
    assert page.put("view", upload()).status_code == 200 and view_of(app.config, user)["dormant"] == 0


def _view_files(app):
    return sorted(p for p in (os.path.dirname(store.path(app.config)) and __import__("pathlib").Path(app.config["state_dir"], "run")).glob("view-*.json"))


def _with_view(world, **allow):
    app, page = world
    token, gid = _seer(page, name="Test agent")
    assert page.put("view", upload(dormant=1)).status_code == 200
    return app, page, gid, grants.user_key("alice" if app.config["auth_enabled"] else None)


def test_the_view_lives_in_the_run_directory_as_a_private_file_every_worker_reads(world):
    """C5: the server runs several worker processes; a view in one worker's memory is answered from whichever worker the agent reaches."""
    app, page, gid, user = _with_view(world)
    [path] = _view_files(app)
    assert re.fullmatch(r"view-[0-9a-f]{16}\.json", path.name) and path.parent.name == "run"
    assert path.name == f"view-{hashlib.sha256(user.encode()).hexdigest()[:16]}.json"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    assert json.load(open(path, encoding="utf-8"))["pages"][PAGE_ID]["view"] == {"v": 1}
    # a different process reads what this one wrote: nothing is held in this module's memory
    assert not [v for v in vars(views).values() if isinstance(v, dict) and v and "view" in str(v)[:200]]
    assert view_of(app.config, user)["dormant"] == 1


def test_the_view_is_dropped_after_thirty_minutes(world, monkeypatch):
    app, page, gid, user = _with_view(world)
    real = views.time.time
    monkeypatch.setattr(views.time, "time", lambda: real() + views.TTL_S - 5)
    assert view_of(app.config, user) is not None
    monkeypatch.setattr(views.time, "time", lambda: real() + views.TTL_S + 5)
    assert view_of(app.config, user) is None and not views.held(app.config, user)


def test_the_view_is_dropped_when_the_tick_is_cleared_at_revoke_at_pause_all_and_at_revoke_all(world):
    app, page, gid, user = _with_view(world)
    assert page.post(f"grants/{gid}/scope", {"see_view": False}).status_code == 200 and _view_files(app) == []
    assert page.put("view", upload()).status_code == 409, "the tick is off"
    assert page.post(f"grants/{gid}/scope", {"see_view": True}).status_code == 200
    page.put("view", upload())
    assert _view_files(app)
    page.post("pause-all")
    assert _view_files(app) == []
    page.post("pause-all", {"paused": False})
    page.put("view", upload())
    assert _view_files(app)
    page.post(f"grants/{gid}/revoke")
    assert _view_files(app) == []
    app2, page2, gid2, user2 = _with_view(world)
    page2.post("revoke-all")
    assert _view_files(app2) == []


def test_the_view_is_dropped_at_a_start_and_a_stop_and_a_restart_does_not_resurrect_it(tmp_path):
    from annzarro.server.agent import owner
    app = make_world(tmp_path, auth=False)
    page = Page(app)
    _seer(page)
    page.put("view", upload())
    assert _view_files(app)
    owner.stop_views(app.config)
    assert _view_files(app) == []
    page.put("view", upload())
    make_world(tmp_path, auth=False)          # a second start of a server on the same state directory
    assert _view_files(app) == []


def test_a_recycled_worker_of_one_gunicorn_start_does_not_empty_the_views(tmp_path, monkeypatch):
    from annzarro.server.agent import owner
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)
    app = make_world(tmp_path, auth=True)
    page = Page(app, "alice")
    _seer(page)
    page.put("view", upload())
    make_world(tmp_path, auth=True)           # a new worker of the same master
    assert _view_files(app), "the view survives"


def test_a_view_file_of_another_user_or_a_damaged_one_is_not_served(world):
    app, page, gid, user = _with_view(world)
    [path] = _view_files(app)
    body = json.load(open(path, encoding="utf-8"))
    body["user"] = "user:someone-else"
    path.write_text(json.dumps(body), encoding="utf-8")
    assert view_of(app.config, user) is None
    path.write_text("{not json", encoding="utf-8")
    assert view_of(app.config, user) is None


def test_scope_with_see_view_alone_changes_only_the_tick(world):
    app, page = world
    token, gid = allowed(page)
    assert page.get("state").get_json()["grants"][0]["see_view"] is False
    reply = page.post(f"grants/{gid}/scope", {"see_view": True})
    assert reply.status_code == 200 and reply.get_json()["see_view"] is True and reply.get_json()["scopes"][kept(app, "a.zarr")]["images"] == "ask"
    for bad in ({"see_view": "yes"}, {"see_view": True, "images": "on"}, {"see_view": True, "extra": 1}):
        assert page.post(f"grants/{gid}/scope", bad).status_code == 400, bad
    pending, pending_id = page.pair(name="p")
    assert page.post(f"grants/{pending_id}/scope", {"see_view": True}).status_code == 409, "an allowed agent only"


@pytest.mark.parametrize("cap,default", [("on", "ask"), ("ask", "ask"), ("off", "off")])
def test_a_dataset_starts_at_ask_and_never_above_the_admins_cap(tmp_path, cap, default):
    app = make_world(tmp_path, auth=False, agent={"connections": True, "images": cap})
    token, gid = allowed(Page(app))
    assert Page(app).get("state").get_json()["grants"][0]["scopes"][kept(app, "a.zarr")]["images"] == default


@pytest.mark.parametrize("on", [True, False])
def test_agent_connections_is_a_row_of_the_settings_payload_that_cannot_go_beyond_the_file(tmp_path, on):
    """D3: an administrator must be able to see whether agents are on without reading a file, and can turn off what the file has on."""
    app = make_world(tmp_path, auth=True, agent={"connections": on})
    admin = Page(app, "root")
    keys = {k["name"]: k for k in admin.client.get("/api/v1/admin/policy").get_json()["keys"]}
    row = keys["agent.connections"]
    assert (row["value"], row["scope"], row["restart"], row["config_file_setting"]) == (on, "server", False, True)
    assert row["config_value"] is on and row["label"] == "Agent connections"
    assert {"agent.images", "agent.values", "agent.public_url", "agent.reach_note"} <= set(keys)
    from annzarro.tests.server.admin_helpers import unsafe_headers
    reply = admin.client.put("/api/v1/admin/policy", data=json.dumps({"agent.connections": not on}), headers=unsafe_headers(admin.client))
    assert (reply.status_code, reply.get_json().get("reason")) == ((200, None) if on else (409, "config_ceiling"))
    assert app.config["agent"]["connections"] is on


def test_activity_is_kept_per_user_not_as_one_budget_for_everyone(tmp_path, monkeypatch):
    """3b: a busy user cannot push another user's records out."""
    monkeypatch.setattr(activity, "KEEP", 20)
    app = make_world(tmp_path, auth=True)
    for n in range(3):
        activity.record(app.config, user="user:bob", text=f"bob {n}", action="agent.test")
    for n in range(35):
        activity.record(app.config, user="user:alice", text=f"alice {n}", action="agent.test")
    alice, _ = activity.of(app.config, "user:alice", limit=100)
    bob, _ = activity.of(app.config, "user:bob", limit=100)
    assert len(alice) == 20 and alice[0]["text"] == "alice 34" and alice[-1]["text"] == "alice 15", "the newest twenty"
    assert [r["text"] for r in bob] == ["bob 2", "bob 1", "bob 0"], "bob keeps all his own"


def test_activity_pages_of_fifty_and_the_cursor_is_null_at_the_end(world):
    app, page = world
    user = grants.user_key("alice" if app.config["auth_enabled"] else None)
    for n in range(120):
        activity.record(app.config, user=user, text=f"event {n}", action="agent.test")
    sizes, cursor, seen = [], None, []
    while True:
        reply = page.get("activity" + (f"?before={cursor}" if cursor else "")).get_json()
        sizes.append(len(reply["records"]))
        seen += [r["text"] for r in reply["records"]]
        cursor = reply["before"]
        if cursor is None:
            break
    assert sizes == [50, 50, 20] and seen == [f"event {n}" for n in range(119, -1, -1)]


def test_pause_all_and_a_grants_own_pause_are_independent(world):
    app, page = world
    t1, g1 = allowed(page, name="one")
    t2, g2 = allowed(page, name="two")
    page.post(f"grants/{g1}/pause")
    page.post("pause-all")
    rows = {g["id"]: g for g in page.get("state").get_json()["grants"]}
    assert rows[g1]["paused"] and rows[g2]["paused"]
    page.post("pause-all", {"paused": False})
    rows = {g["id"]: g for g in page.get("state").get_json()["grants"]}
    assert rows[g1]["paused"] is True, "Resume all does not undo a pause the user gave one agent"
    assert rows[g2]["paused"] is False
    page.post(f"grants/{g2}/pause")
    page.post(f"grants/{g2}/resume")
    assert page.get("state").get_json()["paused"] is False
    page.post("pause-all")
    page.post(f"grants/{g2}/resume")
    assert {g["id"]: g["paused"] for g in page.get("state").get_json()["grants"]}[g2] is True, "a grant's Resume does not lift Pause all"


# ---- 3e, 3: state says whether the server holds the user's view -----------------------------------------------------------------

def _held(page):
    reply = page.get("state")
    return reply.get_json()["view_held"], reply.headers["ETag"]


def test_view_held_follows_the_upload_the_30_minutes_the_tick_pause_all_and_lock_and_changes_the_etag_each_time(world, monkeypatch):
    app, page = world
    token, gid = page.pair()
    page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True})
    seen = [_held(page)]
    assert seen[0][0] is False
    assert page.put("view", upload()).status_code == 200
    seen.append(_held(page))
    assert seen[1][0] is True and seen[1][1] != seen[0][1]
    import time as time_module
    import types
    real = time_module.time
    with monkeypatch.context() as later:
        later.setattr(views, "time", types.SimpleNamespace(time=lambda: real() + views.TTL_S + 5))      # this module's clock only
        seen.append(_held(page))
    assert seen[2][0] is False and seen[2][1] != seen[1][1], "the 30 minutes end a run of 304"
    page.put("view", upload())
    held, tag = _held(page)
    assert held is True
    page.post("pause-all")
    after_pause = _held(page)
    assert after_pause[0] is False and after_pause[1] != tag
    page.post("pause-all", {"paused": False})
    page.put("view", upload())
    assert _held(page)[0] is True
    page.post(f"grants/{gid}/scope", {"see_view": False})
    assert _held(page)[0] is False, "the tick cleared"


def test_view_held_is_false_after_lock_and_never_about_another_user(tmp_path):
    from annzarro.tests.server.agent_helpers import make_world as world_of
    app = world_of(tmp_path, auth=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    _, ga = alice.pair()
    alice.post(f"grants/{ga}/allow", {"datasets": ["a.zarr"], "see_view": True})
    alice.put("view", upload())
    assert alice.get("state").get_json()["view_held"] is True and bob.get("state").get_json()["view_held"] is False


def test_with_two_workers_the_second_sees_the_first_workers_upload(world):
    from annzarro.server.agent import limits
    app, page = world
    token, gid = page.pair()
    page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True})
    page.put("view", upload())
    limits.reset()                  # another worker: nothing in memory, the file is the only thing it has
    assert page.get("state").get_json()["view_held"] is True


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
    assert _try(client, _wrong(code, pairing.FINDER)).status_code == 403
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


def test_two_first_codes_made_at_once_share_the_salt_that_was_written_first(world):
    app, page = world
    data = {"codes": {}}
    first, second = pairing.prepare(data), pairing.prepare(data)     # both read a store without a salt
    one, two = pairing.make(data, "user:a", 0.0, first), pairing.make(data, "user:b", 0.0, second)
    for user, made in (("user:a", one), ("user:b", two)):
        assert pairing.look(app.config, data, made["code"], 1.0)[0] == user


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
