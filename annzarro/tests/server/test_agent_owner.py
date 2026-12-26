"""Owner proof (design 0.10.0 M2, step 2; amendment 4 "Tests"): the run file, the two-way handshake, unlock keys, owner tokens.

Every test is written to fail when the rule it names is removed; the mutations that show it are in the lane report. The wire encoding is
M2-CONTRACT section 4a: the tests compute the proofs with ``hmac`` themselves, so a server that drifts from it fails here.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from annzarro.server.agent import guard, instance, owner, store
from annzarro.tests.server import agent_helpers
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.agent_helpers import keep_view, view_of, make_agent_app, state_dir_of
from annzarro.tests.server.test_agent_desktop_start import REPO, Server
from annzarro.tests.server.test_listeners import _has_v6_loopback
from annzarro.tests.server.route_reach import agent_rules, concrete, guard_kind

LOCAL = "/api/v1/agent/local"
PAGE_OK = {"Origin": "http://localhost"}


@pytest.fixture(autouse=True)
def _fresh_limits():
    """A worker keeps some counts in memory: a test starts with an empty one."""
    from annzarro.server.agent import limits
    limits.reset()
    yield
    limits.reset()


def run_of(app):
    instance = app.extensions["annzarro_agent"].instance
    return json.loads((state_dir_of(app_dir(app)) / "run" / f"agent-{instance}.json").read_text(encoding="utf-8"))


def app_dir(app):
    from pathlib import Path
    return Path(app.config["state_dir"]).parent


def proof(secret, *fields):
    return hmac.new(bytes.fromhex(secret), "\0".join(fields).encode(), hashlib.sha256).hexdigest()


def handshake(client, app, purpose="unlock", secret=None):
    """The client side of the handshake, as 4a writes it. Returns the body for step 3."""
    instance = app.extensions["annzarro_agent"].instance
    secret = secret or run_of(app)["secret"]
    cn = os.urandom(16).hex()
    reply = client.post(f"{LOCAL}/hello", json={"nonce": cn})
    assert reply.status_code == 200, reply.get_data()
    body = reply.get_json()
    assert body["instance"] == instance and body["proof"] == proof(secret, "server", instance, cn)
    return {"nonce": body["nonce"], "proof": proof(secret, "client", instance, body["nonce"], purpose)}


def unlock_key(client, app):
    reply = client.post(f"{LOCAL}/unlock", json=handshake(client, app))
    assert reply.status_code == 200, reply.get_data()
    return reply.get_json()["key"]


# ---- the run file ----------------------------------------------------------------------------------------------------------

def test_the_run_file_is_0600_in_a_0700_directory_and_holds_the_documented_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(owner, "under_gunicorn", lambda: False)      # a plain start: the owner is this process, not a gunicorn master's pid
    app = make_agent_app(tmp_path, auth=False, host="127.0.0.1", port=8765)
    run_dir = tmp_path / "state" / "run"
    assert stat.S_IMODE(run_dir.stat().st_mode) == 0o700
    path = run_dir / f"agent-{app.extensions['annzarro_agent'].instance}.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    record = json.loads(path.read_text(encoding="utf-8"))
    assert set(record) == {"instance", "url", "port", "pid", "started", "secret", "host"}
    assert len(record["secret"]) == 64 and record["secret"] == record["secret"].lower() and int(record["secret"], 16) >= 0
    assert record["url"] == "http://127.0.0.1:8765" and record["port"] == 8765 and record["pid"] == os.getpid()


def test_login_on_has_a_run_directory_for_kept_views_but_no_run_file_no_handshake_and_no_owner_routes(tmp_path):
    app = make_agent_app(tmp_path, auth=True)
    assert sorted(p.name for p in (tmp_path / "state" / "run").iterdir()) == ["collect.key", "known-keys.json", "views.pid", "views.pid.lock"]
    assert stat.S_IMODE(os.stat(tmp_path / "state" / "run").st_mode) == 0o700
    from annzarro.tests.server.test_route_reach import DOCUMENTED
    assert {r.rule for r in agent_rules(app)} == DOCUMENTED


@pytest.mark.parametrize("which", ["state", "run"])
def test_a_lax_directory_leaves_agents_off_logs_why_and_is_not_repaired(tmp_path, which):
    state = state_dir_of(tmp_path)
    if which == "run":
        (state / "run").mkdir(mode=0o700)
    target = state if which == "state" else state / "run"
    mode = 0o770
    os.chmod(target, mode)
    if which == "run":
        target.rmdir()
        (tmp_path / "elsewhere").mkdir()
        os.chmod(tmp_path / "elsewhere", mode)
        target.symlink_to(tmp_path / "elsewhere")       # a run/ of your own is tightened; through a link it is not
    seen = []

    class Catch(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())
    logger = logging.getLogger("annzarro.server.agent")
    handler = Catch(level=logging.WARNING)
    logger.addHandler(handler)
    try:
        app = make_agent_app(tmp_path, auth=False)
    finally:
        logger.removeHandler(handler)
    assert agent_rules(app) == [] and "agent" not in app.blueprints and "annzarro_agent" not in app.extensions
    fix = "chmod go-w" if which == "state" else f"rm {target}"
    assert any("Agent features are off" in m and "0770" in m and fix in m for m in seen)
    assert stat.S_IMODE(target.stat().st_mode) == mode, "never changed"
    assert not (state / "instance-id").exists()
    assert app.test_client().get("/api/v1/agent/hello").status_code == 404


def test_a_group_readable_run_file_directory_owned_by_someone_else_is_refused(tmp_path, monkeypatch):
    state_dir_of(tmp_path)
    monkeypatch.setattr(os, "getuid", lambda: os.stat(tmp_path / "state").st_uid + 1)
    app = make_agent_app(tmp_path, auth=False)
    assert agent_rules(app) == []


def test_the_run_file_goes_at_a_clean_stop_and_a_crash_leaves_a_dead_secret(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    instance = app.extensions["annzarro_agent"].instance
    path = tmp_path / "state" / "run" / f"agent-{instance}.json"
    token = owner.issue_token(app.config)
    assert path.exists()
    owner.stop_run(app.config, instance)
    assert not path.exists() and not owner.token_valid(app.config, token)
    # a restart writes a new one
    again = make_agent_app(tmp_path, auth=False)
    assert path.exists() and again.extensions["annzarro_agent"].instance == instance


def test_a_second_start_invalidates_the_first_secret_and_every_token_and_key(tmp_path, monkeypatch):
    monkeypatch.setattr(owner, "under_gunicorn", lambda: False)      # a plain start, whatever else this process has imported or been called as
    first = make_agent_app(tmp_path, auth=False)
    secret = run_of(first)["secret"]
    token = owner.issue_token(first.config)
    key, _ = owner.make_unlock_key(first.config)
    second = make_agent_app(tmp_path, auth=False)
    assert run_of(second)["secret"] != secret
    assert not owner.token_valid(second.config, token)
    assert owner.exchange_key(second.config, key)[0] == "invalid"
    # the first server's proof no longer verifies against the file the second wrote
    client = second.test_client()
    body = handshake(client, second)
    assert client.post(f"{LOCAL}/unlock", json=body).status_code == 200
    stale = handshake(client, second, secret=run_of(second)["secret"])
    stale["proof"] = proof(secret, "client", second.extensions["annzarro_agent"].instance, stale["nonce"], "unlock")
    assert client.post(f"{LOCAL}/unlock", json=stale).status_code == 403


def test_workers_of_one_gunicorn_start_share_the_secret_and_a_recycled_worker_does_not_replace_it(tmp_path, monkeypatch):
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)
    monkeypatch.setattr(owner, "owner_pid", lambda: 4242)
    monkeypatch.setattr(owner.process, "alive", lambda pid, since: pid == owner.owner_pid())
    first = make_agent_app(tmp_path, auth=False)
    secret = run_of(first)["secret"]
    token = owner.issue_token(first.config)
    worker2 = make_agent_app(tmp_path, auth=False)
    assert run_of(worker2)["secret"] == secret and owner.token_valid(worker2.config, token)
    monkeypatch.setattr(owner, "owner_pid", lambda: 4343)         # a new master: a new start
    third = make_agent_app(tmp_path, auth=False)
    assert run_of(third)["secret"] != secret and not owner.token_valid(third.config, token)


@pytest.mark.parametrize("auth", [True, False])
def test_a_start_beside_a_running_one_leaves_its_files_alone_at_the_start_and_at_the_stop(tmp_path, monkeypatch, auth):
    from annzarro.server.agent import nonces
    first = make_agent_app(tmp_path, auth=auth)
    nonce, view = nonces.make(first.config), keep_view(first.config, "owner")
    kept = {p.name: p.read_bytes() for p in owner.run_dir(first.config).iterdir()}
    monkeypatch.setattr(owner, "owner_pid", lambda: os.getppid())          # another process of this computer, which starts and stops
    second = make_agent_app(tmp_path, auth=auth)
    assert "annzarro_agent" not in second.extensions and "is running with this state directory" in str(second.extensions["annzarro_agent_problem"])
    owner.stop_views(second.config)
    owner.stop_run(second.config, first.extensions["annzarro_agent"].instance, pid=os.getppid())
    assert {p.name: p.read_bytes() for p in owner.run_dir(first.config).iterdir()} == kept and nonces.fresh(first.config, nonce) and view


def test_the_workers_of_one_start_empty_the_run_directory_once(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from annzarro.server.agent import nonces, views
    config = {"state_dir": str(state_dir_of(tmp_path))}
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)
    monkeypatch.setattr(owner, "owner_pid", lambda: os.getpid())
    made, real = [], nonces.start
    monkeypatch.setattr(views, "drop_all", lambda config: time.sleep(0.2))         # the other one arrives meanwhile
    monkeypatch.setattr(nonces, "start", lambda config: made.append(real(config)))
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(owner.start_views, [config, config])) == [None, None]
    assert len(made) == 1


def test_of_two_starts_at_the_same_moment_the_second_one_leaves_agents_off(tmp_path, monkeypatch):
    from annzarro.server.agent import nonces
    config = {"state_dir": str(state_dir_of(tmp_path))}
    assert owner.another_start(config) is None, "both asked before either had written"
    assert owner.start_views(config) is None
    nonce = nonces.make(config)
    monkeypatch.setattr(owner, "owner_pid", lambda: os.getppid())
    assert "is running with this state directory" in str(owner.start_views(config)) and nonces.fresh(config, nonce)


def test_a_run_file_of_an_earlier_start_with_the_same_pid_is_not_kept(tmp_path, monkeypatch):
    """As in a container, where gunicorn gets the same pid again after a crash."""
    app = make_agent_app(tmp_path, auth=False)
    instance, first = app.extensions["annzarro_agent"].instance, run_of(app)
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)
    monkeypatch.setattr(owner, "owner_pid", lambda: os.getpid())
    assert owner.start_run(app.config, instance) is None and run_of(app) == first, "a worker of the same start keeps it"
    owner.run_file(app.config, instance).write_text(json.dumps({**first, "started": "2001-01-01T00:00:00+00:00"}), encoding="utf-8")
    assert owner.start_run(app.config, instance) is None and run_of(app)["secret"] != first["secret"]


def test_a_start_in_a_state_folder_another_computer_used_last_says_so(tmp_path, monkeypatch):
    app = make_agent_app(tmp_path, auth=False)
    said, path = [], owner.run_file(app.config, app.extensions["annzarro_agent"].instance)
    monkeypatch.setattr(owner.logger, "warning", lambda text, *args: said.append(text % args))
    make_agent_app(tmp_path, auth=False)
    assert said == [], "this computer's own"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "host": "node7"}), encoding="utf-8")
    make_agent_app(tmp_path, auth=False)
    assert len(said) == 1 and "was last used by an AnnZarro started on node7. If that one still runs" in said[0]


# ---- the handshake ---------------------------------------------------------------------------------------------------------

def test_the_server_proves_it_holds_the_secret_with_the_documented_hmac(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    cn = "0123456789abcdef" * 2
    body = app.test_client().post(f"{LOCAL}/hello", json={"nonce": cn}).get_json()
    instance, secret = app.extensions["annzarro_agent"].instance, run_of(app)["secret"]
    assert set(body) == {"instance", "nonce", "proof"} and len(body["nonce"]) == 32
    assert body["proof"] == hmac.new(bytes.fromhex(secret), b"server\0" + instance.encode() + b"\0" + cn.encode(), hashlib.sha256).hexdigest()
    assert body["proof"] != proof("00" * 32, "server", instance, cn), "a program without the secret cannot make it"


@pytest.mark.parametrize("nonce", [None, "", "short", "G" * 32, "A" * 32, "a" * 31, "a" * 33, 12345, ["a" * 32]])
def test_hello_refuses_a_malformed_nonce(tmp_path, nonce):
    reply = make_agent_app(tmp_path, auth=False).test_client().post(f"{LOCAL}/hello", json={"nonce": nonce})
    assert reply.status_code == 400 and reply.get_json() == {"error": "bad_nonce"}


def test_hello_keeps_nothing_and_takes_the_same_client_nonce_again(tmp_path):
    """3h item 7: whoever has proved nothing makes the server write nothing, so it cannot fill anyone's room. And ``local/hello`` has no
    rate limit (operator, 2026-12-13, item 4): 30 a minute would let any local user lock the owner out."""
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    run = owner.run_dir(app.config)
    before = {p.name: p.read_bytes() for p in run.iterdir() if p.is_file()}
    replies = [client.post(f"{LOCAL}/hello", json={"nonce": "ab" * 16}) for _ in range(100)]
    assert {r.status_code for r in replies} == {200}
    nonces = {r.get_json()["nonce"] for r in replies}
    assert len(nonces) == 100 and all(re.fullmatch(r"[0-9a-f]{32}", n) for n in nonces)
    assert {p.name: p.read_bytes() for p in run.iterdir() if p.is_file()} == before


def test_ten_thousand_hellos_take_nothing_from_the_next_unlock(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    names = sorted(p.name for p in owner.run_dir(app.config).iterdir())
    for n in range(10000):
        assert owner.hello(app.config, app.extensions["annzarro_agent"].instance, f"{n:032x}")["nonce"]
    assert sorted(p.name for p in owner.run_dir(app.config).iterdir()) == names
    assert client.post(f"{LOCAL}/unlock", json=handshake(client, app)).status_code == 200


def test_unlock_with_the_right_proof_gives_a_key_and_a_replayed_proof_is_refused(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    body = handshake(client, app)
    first = client.post(f"{LOCAL}/unlock", json=body)
    assert first.status_code == 200 and set(first.get_json()) == {"key", "expires"} and len(first.get_json()["key"]) == 32
    replay = client.post(f"{LOCAL}/unlock", json=body)
    assert replay.status_code == 403 and replay.get_json() == {"error": "bad_proof"}


def test_a_wrong_proof_spends_nothing_and_writes_nothing(tmp_path):
    """Nobody but the holder of the secret can spend a nonce: a wrong proof for one leaves it good."""
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    body = handshake(client, app)
    held = owner.run_dir(app.config) / owner.HANDSHAKE_FILE
    before = held.read_bytes() if held.exists() else None
    for n in range(100):
        assert client.post(f"{LOCAL}/unlock", json={**body, "proof": f"{n:064x}"}).status_code == 403
    assert (held.read_bytes() if held.exists() else None) == before
    assert client.post(f"{LOCAL}/unlock", json=body).status_code == 200


def test_a_nonce_this_server_did_not_make_is_refused(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    secret, instance = run_of(app)["secret"], app.extensions["annzarro_agent"].instance
    real = handshake(client, app)["nonce"]
    for nonce in ("0" * 32, real[:-1] + ("0" if real[-1] != "0" else "1"), ("0" if real[0] != "0" else "1") + real[1:]):
        body = {"nonce": nonce, "proof": proof(secret, "client", instance, nonce, "unlock")}
        assert client.post(f"{LOCAL}/unlock", json=body).status_code == 403, nonce


@pytest.mark.parametrize("fields", [{}, {"nonce": "a" * 32}, {"proof": "b" * 64}, {"nonce": None, "proof": None}, {"nonce": "a" * 32, "proof": 5}])
def test_unlock_refuses_missing_and_malformed_proofs(tmp_path, fields):
    assert make_agent_app(tmp_path, auth=False).test_client().post(f"{LOCAL}/unlock", json=fields).status_code == 403


def test_a_proof_is_bound_to_its_purpose(tmp_path):
    """The proof for 'connect' cannot be used to make an unlock key, nor the reverse (a purpose-less proof neither)."""
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    for purpose in ("connect", "", "unlock ", "UNLOCK"):
        assert client.post(f"{LOCAL}/unlock", json=handshake(client, app, purpose=purpose)).status_code == 403, purpose


def test_a_proof_is_bound_to_the_instance_and_the_server_nonce(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    secret, instance = run_of(app)["secret"], app.extensions["annzarro_agent"].instance
    body = handshake(client, app)
    other_nonce = client.post(f"{LOCAL}/hello", json={"nonce": "cd" * 16}).get_json()["nonce"]
    assert client.post(f"{LOCAL}/unlock", json={"nonce": other_nonce, "proof": body["proof"]}).status_code == 403
    nonce = client.post(f"{LOCAL}/hello", json={"nonce": "ef" * 16}).get_json()["nonce"]
    wrong = proof(secret, "client", "0" * 32, nonce, "unlock")
    assert client.post(f"{LOCAL}/unlock", json={"nonce": nonce, "proof": wrong}).status_code == 403


def test_nonces_live_thirty_seconds(tmp_path, monkeypatch):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    body = handshake(client, app)
    real = owner._now
    monkeypatch.setattr(owner, "_now", lambda: real() + owner.NONCE_TTL_S + 1)
    assert client.post(f"{LOCAL}/unlock", json=body).status_code == 403
    monkeypatch.setattr(owner, "_now", real)
    fresh = handshake(client, app)
    monkeypatch.setattr(owner, "_now", lambda: real() + owner.NONCE_TTL_S - 5)
    assert client.post(f"{LOCAL}/unlock", json=fresh).status_code == 200


def test_without_a_run_file_the_handshake_answers_nothing(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    body = handshake(client, app)
    owner.stop_run(app.config, app.extensions["annzarro_agent"].instance)
    reply = client.post(f"{LOCAL}/hello", json={"nonce": "12" * 16})
    assert reply.status_code == 404 and reply.get_json() == {"error": "no_run_file"}
    assert client.post(f"{LOCAL}/unlock", json=body).status_code == 403


def test_the_handshake_refuses_a_bearer_token_and_a_page_from_another_site(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    for path in ("hello", "unlock"):
        assert client.post(f"{LOCAL}/{path}", json={}, headers={"Authorization": "Bearer azagt_" + "A" * 43}).get_json() == {"error": "bearer_not_accepted"}
        assert client.post(f"{LOCAL}/{path}", json={}, headers={"Origin": agent_helpers.OTHER_SITE}).get_json() == {"error": "browser_request"}


def test_the_secret_is_never_in_an_answer(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    secret = run_of(app)["secret"]
    body = handshake(client, app)
    seen = [client.post(f"{LOCAL}/hello", json={"nonce": "34" * 16}), client.post(f"{LOCAL}/unlock", json=body),
            client.post(f"{LOCAL}/unlock", json={}), client.get("/api/v1/agent/hello")]
    for reply in seen:
        assert secret not in reply.get_data(as_text=True) and secret not in str(dict(reply.headers))


# ---- the unlock key and the owner token ------------------------------------------------------------------------------------

def test_a_key_gives_an_owner_token_once(tmp_path):
    app = make_agent_app(tmp_path, auth=False, probes=True)
    client = app.test_client()
    key = unlock_key(client, app)
    reply = client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK)
    assert reply.status_code == 200 and set(reply.get_json()) == {"token", "instance", "expires", "idle_s"}     # M3 contract section 11
    assert reply.get_json()["instance"] == app.extensions["annzarro_agent"].instance
    token = reply.get_json()["token"]
    assert client.get("/api/v1/agent/_probe_page", headers={owner.HEADER: token}).status_code == 200
    again = client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK)
    assert again.status_code == 403 and again.get_json() == {"error": "invalid_key"}


def test_the_exchange_sets_no_cookie_and_stores_no_key(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    key = unlock_key(client, app)
    reply = client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK)
    assert "Set-Cookie" not in reply.headers and "Set-Cookie" not in client.post(f"{LOCAL}/hello", json={"nonce": "56" * 16}).headers
    for path, _, names in os.walk(tmp_path / "state"):
        for name in names:
            assert key not in open(os.path.join(path, name), errors="ignore", encoding="utf-8").read(), f"{name} holds the key"


def test_a_key_lives_five_minutes(tmp_path, monkeypatch):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    key = unlock_key(client, app)
    real = owner._now
    monkeypatch.setattr(owner, "_now", lambda: real() + owner.KEY_TTL_S + 1)
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code == 403
    monkeypatch.setattr(owner, "_now", real)
    key = unlock_key(client, app)
    monkeypatch.setattr(owner, "_now", lambda: real() + owner.KEY_TTL_S - 5)
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code == 200


def test_the_unlock_key_is_128_bits_and_the_expiry_is_five_minutes_out(tmp_path):
    from datetime import datetime, timezone
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    reply = client.post(f"{LOCAL}/unlock", json=handshake(client, app)).get_json()
    assert len(bytes.fromhex(reply["key"])) == 16
    left = (datetime.fromisoformat(reply["expires"]) - datetime.now(timezone.utc)).total_seconds()
    assert 290 < left <= 300


@pytest.mark.parametrize("key, status", [(None, 403), ("", 403), ("x", 403), (5, 403), (["a"], 403), ({"a": 1}, 403), ("\u00e9" * 32, 403),
                                         ("a" * 100000, 413)])
def test_a_malformed_key_is_refused(tmp_path, key, status):
    reply = make_agent_app(tmp_path, auth=False).test_client().post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK)
    assert reply.status_code == status


def test_a_hundred_wrong_keys_cost_the_right_one_nothing_and_write_nothing(tmp_path, monkeypatch):
    """3h item 7: a 128-bit key is not found by trying, so wrong tries are not counted against anybody."""
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    key = unlock_key(client, app)
    held = owner.run_dir(app.config) / owner.HANDSHAKE_FILE
    before = held.read_bytes()
    from annzarro.server import atomic_store
    writes, real = [], atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: writes.append(str(path)) or real(path, *a, **k))
    from annzarro.server import snapshots
    for n in range(100):
        if n == 50:
            snapshots.of(app).write()       # the health snapshot's timer firing mid-loop
            atomic_store.write_json(tmp_path.parent / f"{tmp_path.name}-another.json", {})          # and that of a server an earlier test left in this process
        assert client.post("/api/v1/agent/owner", json={"key": f"{n:032x}"}, headers=PAGE_OK).status_code == 403
    assert any("health" in w for w in writes), "negative control: the snapshot's tick was counted by the process-wide hook"
    tick = Path(snapshots.of(app).path).resolve()
    mine = [w for w in writes if Path(w).resolve() != tick and Path(w).resolve().is_relative_to(tmp_path.resolve())]   # this server's, but for the snapshot
    assert held.read_bytes() == before and not mine, "not even a rewrite of the same content"
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code == 200


def test_the_owner_route_refuses_a_name_the_server_does_not_answer_to(tmp_path):
    app = make_agent_app(tmp_path, auth=False, hosted=True)          # hosted: a name can pass the server's own Host rule or not
    client = app.test_client()
    reply = client.post("/api/v1/agent/owner", json={"nonce": "ab" * 16}, headers={**PAGE_OK, "Host": "attacker.example"})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "unknown_host"})


@pytest.mark.parametrize("path", [f"{LOCAL}/hello", f"{LOCAL}/unlock"])
@pytest.mark.parametrize("header", [{"Origin": "http://localhost"}, {"Sec-Fetch-Site": "same-origin"}])
def test_the_local_routes_refuse_every_browser_request_even_of_the_own_origin(tmp_path, path, header):
    client = make_agent_app(tmp_path, auth=False).test_client()
    reply = client.post(path, json={"nonce": "ab" * 16}, headers=header)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "browser_request"})


@pytest.mark.parametrize("path", [f"{LOCAL}/hello", f"{LOCAL}/unlock", "/api/v1/agent/owner"])
def test_a_proof_route_reads_at_most_4_kib(tmp_path, path):
    client = make_agent_app(tmp_path, auth=False).test_client()
    reply = client.post(path, json={"nonce": "ab" * 16, "pad": "x" * 5000}, headers=PAGE_OK if path.endswith("owner") else {})
    assert (reply.status_code, reply.get_json()) == (413, {"error": "too_large"})


def test_the_exchange_refuses_a_page_from_another_site_and_a_bearer_token(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    client = app.test_client()
    key = unlock_key(client, app)
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers={"Origin": agent_helpers.OTHER_SITE}).status_code == 403
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers={"Authorization": "Bearer azagt_" + "A" * 43}).status_code == 403
    assert client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code == 200, "and the refused tries spent nothing"


def test_lock_ends_the_token_at_once_and_for_a_copy(tmp_path):
    app = make_agent_app(tmp_path, auth=False, probes=True)
    client = app.test_client()
    token = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    other = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    headers = {owner.HEADER: token}
    assert client.delete("/api/v1/agent/owner", headers=headers).status_code == 200
    assert client.get("/api/v1/agent/_probe_page", headers=headers).status_code == 403
    assert client.get("/api/v1/agent/_probe_page", headers={owner.HEADER: other}).status_code == 403, "Lock ends every page's token"
    assert client.delete("/api/v1/agent/owner").status_code == 403


def test_the_page_routes_are_refused_without_proof_with_a_wrong_one_and_with_a_cookie_in_its_place(tmp_path):
    """The URL-map walk of A4's first test: every agent page route, from loopback, login off."""
    app = make_agent_app(tmp_path, auth=False, probes=True)
    good = agent_helpers.owner_headers(app)[owner.HEADER]
    pages = [r for r in agent_rules(app) if guard_kind(app, r) == "page"]
    assert len(pages) >= 2
    for r in pages:
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            for how in ("none", "wrong", "cookie"):
                client = app.test_client()
                headers = {owner.HEADER: "azown_" + "x" * 43} if how == "wrong" else {}
                if how == "cookie":
                    for name in ("annzarro_owner", "owner", "X-AnnZarro-Owner", "session"):
                        client.set_cookie(name, good)
                reply = getattr(client, method.lower())(concrete(r), headers=headers)
                assert (reply.status_code, reply.get_json()) == (403, {"error": "locked"}), (r.rule, method, how)


def test_the_unlock_file_for_start_holds_a_working_key_and_only_where_there_is_a_run_file(tmp_path):
    import re
    app = make_agent_app(tmp_path, auth=False)
    path = owner.unlock_file(app.config, "http://127.0.0.1:8765/")
    keys = re.findall(r"#owner=([0-9a-f]{32})", path.read_text(encoding="utf-8"))
    assert len(keys) == 2 and keys[0] == keys[1], "the refresh and the link"
    assert owner.exchange_key(app.config, keys[0])[0] == "ok"
    login = make_agent_app(tmp_path / "login", auth=True)
    assert owner.unlock_file(login.config, "http://127.0.0.1:8765/") is None


def test_agents_flag_turns_the_switch_on(tmp_path):
    import argparse
    from annzarro.utils.config_manager import ConfigManager
    from annzarro.server.policy import agents
    manager = ConfigManager()
    manager.load_config(env="production", cli_args=argparse.Namespace(agents=True))
    assert agents.enabled(manager.to_flask_config()) is True
    manager = ConfigManager()
    manager.load_config(env="production", cli_args=argparse.Namespace())
    assert agents.enabled(manager.to_flask_config()) is False


SECOND_USER = os.environ.get("ANNZARRO_TEST_SECOND_USER")
#: each runs in a process of the second account with its system-independent standard library only (``-I``)
READ = "import sys\ntry:\n    open(sys.argv[1], 'rb').read()\nexcept PermissionError:\n    sys.exit(13)"
ASK = """import sys, urllib.error, urllib.request
request = urllib.request.Request(sys.argv[2], method=sys.argv[1], data=None if sys.argv[1] == "GET" else b"{}",
                                 headers={"Content-Type": "application/json"})
try:
    reply = urllib.request.urlopen(request, timeout=20)
except urllib.error.HTTPError as refused:
    reply = refused
print(reply.status, reply.read().decode())"""
BIND = """import errno, socket, sys
family = socket.AF_INET6 if ":" in sys.argv[1] else socket.AF_INET
s = socket.socket(family, socket.SOCK_STREAM)
for name in ("SO_REUSEADDR", "SO_REUSEPORT"):
    if hasattr(socket, name):
        s.setsockopt(socket.SOL_SOCKET, getattr(socket, name), 1)
try:
    s.bind((sys.argv[1], int(sys.argv[2])))
    s.listen()
except OSError as e:
    print(errno.errorcode[e.errno])
else:
    print("bound")"""

#: the ``annzarro`` command with every connection it tries written to stderr: how "nothing was sent" is seen
WATCHED_CLI = """import runpy, socket, sys
for name in ("connect", "connect_ex"):
    def tried(sock, address, real=getattr(socket.socket, name)):
        sys.stderr.write("TRIED %r\\n" % (address,))
        return real(sock, address)
    setattr(socket.socket, name, tried)
sys.argv[0] = "annzarro"
runpy.run_module("annzarro.cli", run_name="__main__")"""


def as_second(*argv):
    """``argv`` run as the second account (``sudo`` must not ask for a password), from a folder every account can stand in."""
    return subprocess.run(["sudo", "-n", "-H", "-u", SECOND_USER, "--", *argv], cwd="/", capture_output=True, text=True, encoding="utf-8", timeout=240)


def python_as_second(script, *args):
    return as_second(sys.executable, "-I", "-c", script, *args)


def needs_second_user():
    """Skip without a second account (fail with ``ANNZARRO_REQUIRE_SECOND_USER=1``); the one named must be another, reachable one."""
    if not SECOND_USER:
        stop = pytest.fail if os.environ.get("ANNZARRO_REQUIRE_SECOND_USER") == "1" else pytest.skip
        stop("ANNZARRO_TEST_SECOND_USER names no second operating-system account (LAPTOP-QUEUE LQ11)")
    who = as_second("id", "-u")
    assert who.returncode == 0 and int(who.stdout) != os.getuid(), ("the named account must be another one, reachable by sudo -n", who.stderr)


#: a page load in a browser of its own: ``<url> <storage key> [owner token]``. Prints what the Agents button and a click on it show
PAGE = """import json, sys
from playwright.sync_api import sync_playwright
url, key, token = sys.argv[1], sys.argv[2], (sys.argv[3:] or [""])[0]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    if token:
        page.add_init_script("localStorage.setItem(%s, %s)" % (json.dumps(key), json.dumps(token)))
    page.goto(url)
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
    page.wait_for_function("(want) => want ? document.querySelector('#btn-agents').dataset.state === 'idle'"
                           " : document.querySelector('#btn-agents').dataset.state === 'locked'", arg=bool(token), timeout=60000)
    page.click("#btn-agents")
    page.wait_for_selector("#agents-panel:not([hidden])" if token else ".agents-dialog.show", timeout=60000)
    dialog = page.query_selector(".agents-dialog")
    print(json.dumps({"state": page.get_attribute("#btn-agents", "data-state"),
                      "panel": page.query_selector("#agents-panel:not([hidden])") is not None,
                      "dialog": dialog.inner_text() if dialog else ""}))
    browser.close()"""


def test_the_second_users_page_shows_only_the_lock():
    """Amendment 4, LAPTOP-QUEUE LQ11 item 3: the other account's browser, on this account's port, gets a lock and the unlock dialog, no
    agent panel. Control: the same page load with this account's owner token gets the panel. The other account needs Playwright and a
    Chromium it can run (``PLAYWRIGHT_BROWSERS_PATH`` is passed on when set); without Playwright it skips unless
    ``ANNZARRO_REQUIRE_BROWSER=1``."""
    needs_second_user()
    if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
        pytest.importorskip("playwright.sync_api")
    base = Path(tempfile.mkdtemp(prefix="az-two-page-", dir="/tmp"))
    server = None
    try:
        server = Server(base, {}, "agent:\n  connections: true\n")
        with urllib.request.urlopen(server.url + "/api/v1/agent/hello", timeout=20) as reply:
            key = "annzarro-agent-owner:" + json.load(reply)["instance"]
        url = server.url + "/"
        token = owner.issue_token({"state_dir": str(base / "state")})
        mine = subprocess.run([sys.executable, "-c", PAGE, url, key, token], capture_output=True, text=True, encoding="utf-8", timeout=240)
        assert mine.returncode == 0, ("the control", mine.stderr[-3000:])
        assert json.loads(mine.stdout)["panel"] is True, ("the control", mine.stdout)

        browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        theirs = as_second("env", *([f"PLAYWRIGHT_BROWSERS_PATH={browsers}"] if browsers else []),
                           sys.executable, "-I", "-c", PAGE, url, key)
        assert theirs.returncode == 0, theirs.stderr[-3000:]
        shown = json.loads(theirs.stdout)
        assert shown["state"] == "locked" and shown["panel"] is False, shown
        assert "Agents are locked on this page." in shown["dialog"], shown
    finally:
        if server is not None:
            server.stop()
        shutil.rmtree(base, ignore_errors=True)


def test_two_real_identities(tmp_path):
    """Amendment 4, LAPTOP-QUEUE LQ11: AnnZarro runs as this account, login off. The other account reads no file the server or the
    bridge wrote; ``connect --local`` fails there and nothing of it reaches the server; it gets ``locked`` on every page route and
    can make and redeem no pairing code; it cannot take the server's loopback ports. Controls: this account connects and walks the
    same routes as the owner; the other one reads a file left open to it and binds the port once the server is gone.
    Needs ``sudo -n -u <name>`` without a password, and that account able to run this interpreter and import this checkout.
    Without a second account it skips; with ``ANNZARRO_REQUIRE_SECOND_USER=1`` (the CI job that exists for it) it fails."""
    needs_second_user()
    base = Path(tempfile.mkdtemp(prefix="az-two-", dir="/tmp"))     # pytest's own folders are closed to every other account
    base.chmod(0o755)
    server = None
    try:
        server = Server(base, {}, "agent:\n  connections: true\n")
        state, home = base / "state", base / "home"
        owner_header = {owner.HEADER: owner.issue_token({"state_dir": str(state)})}
        run_file = next((state / "run").glob("agent-*.json"))
        port = json.loads(run_file.read_text(encoding="utf-8"))["port"]
        connect = [sys.executable, "-c", WATCHED_CLI, "agent", "connect", "--local", "--state-dir", str(state)]
        connected = subprocess.run(connect, env=server.env, capture_output=True, text=True, encoding="utf-8", timeout=90)
        assert connected.returncode == 0 and "TRIED" in connected.stderr, ("the control", connected.stderr[-2000:])
        grants_before = _page_state(server.url, owner_header)["grants"]
        assert len(grants_before) == 1, "the control: this account is let in"

        # the helper closed both folders: what keeps the other account out must be the modes of what AnnZarro wrote
        for folder in (state, home):
            folder.chmod(0o755)
        (state / "control").write_text("x", encoding="utf-8")
        (state / "control").chmod(0o644)
        assert python_as_second(READ, str(state / "control")).returncode == 0, "the other account reaches the state folder"
        written = sorted(f for folder in (state, home) for f in folder.rglob("*") if f.is_file() and f.name != "control")
        names = {f.name for f in written}
        assert {run_file.name, owner.TOKENS_FILE, store.FILE, instance.FILE_NAME} <= names, names
        assert len(written) > 4, "the bridge's own token file is among them"
        assert [str(f) for f in written if python_as_second(READ, str(f)).returncode != 13] == [], "readable by the other account"

        refused = as_second("env", f"PYTHONPATH={REPO}", *connect)
        assert refused.returncode == 1 and "Traceback" not in refused.stderr, (refused.returncode, refused.stderr[-2000:])
        assert "TRIED" not in refused.stderr, "nothing of it was sent"

        app = make_agent_app(tmp_path, auth=False)          # only for the list of the page routes
        pages = [(method, concrete(r)) for r in agent_rules(app) if guard_kind(app, r) == "page"
                 for method in sorted(r.methods - {"HEAD", "OPTIONS"})]
        assert len(pages) > 10 and ("POST", "/api/v1/agent/pairing") in pages
        for method, path in pages:
            got = python_as_second(ASK, method, server.url + path)
            status, _, body = got.stdout.partition(" ")
            assert (status, json.loads(body or "null")) == ("403", {"error": "locked"}), (method, path, got.stderr[-500:])
        guess = python_as_second(ASK, "POST", server.url + "/api/v1/agent/pair")
        assert guess.stdout.split(" ")[0] in ("400", "401", "403"), guess.stdout

        hosts = ["127.0.0.1"] + (["::1"] if _has_v6_loopback() else [])
        for host in hosts:
            assert python_as_second(BIND, host, str(port)).stdout.strip() == "EADDRINUSE", host

        assert _page_state(server.url, owner_header)["grants"] == grants_before, "nothing of the other account's arrived"

        # the control of the walk: as the owner, the same requests pass the guard (last: they revoke, pause and lock)
        for method, path in pages:
            headers = {"Content-Type": "application/json", owner.HEADER: owner.issue_token({"state_dir": str(state)})}
            request = urllib.request.Request(server.url + path, method=method, headers=headers, data=None if method == "GET" else b"{}")
            try:
                with urllib.request.urlopen(request, timeout=20) as reply:
                    status, body = reply.status, reply.read()
            except urllib.error.HTTPError as other:
                status, body = other.code, other.read()
            assert status not in (401, 403) and status < 500, (method, path, status, body[:200])

        server.stop()
        for host in hosts:
            assert python_as_second(BIND, host, str(port)).stdout.strip() == "bound", "the control: free once the server is gone"
    finally:
        if server is not None:
            server.stop()
        shutil.rmtree(base, ignore_errors=True)


def _page_state(url, headers):
    with urllib.request.urlopen(urllib.request.Request(url + "/api/v1/agent/state", headers=headers), timeout=20) as reply:
        return json.loads(reply.read())


def test_concurrent_exchanges_of_one_key_give_one_token(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    key = unlock_key(app.test_client(), app)
    results = []

    def go():
        results.append(app.test_client().post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).status_code)
    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [200, 403, 403, 403, 403, 403]


def test_a_process_that_merely_imported_gunicorn_is_not_a_gunicorn_server(tmp_path, monkeypatch):
    """The gate's first run of step 2 failed on this: another test in the same worker had imported ``gunicorn.arbiter``, so a second start
    in the same process was taken for another worker of one start and reused the first's secret."""
    import sys
    import types
    monkeypatch.setitem(sys.modules, "gunicorn.arbiter", types.ModuleType("gunicorn.arbiter"))
    assert owner.under_gunicorn() is False
    first = make_agent_app(tmp_path, auth=False)
    secret = run_of(first)["secret"]
    second = make_agent_app(tmp_path, auth=False)
    assert run_of(second)["secret"] != secret
    monkeypatch.setattr(sys, "argv", ["/venv/bin/gunicorn", "app:app"])
    assert owner.under_gunicorn() is False, "the module and the program name are not enough: no Arbiter has been made"
    monkeypatch.delenv("SERVER_SOFTWARE", raising=False)
    monkeypatch.setenv("SERVER_SOFTWARE", "gunicorn/23.0.0")           # what Arbiter.__init__ sets in the master, inherited by its workers
    assert owner.under_gunicorn() is True


def test_a_plain_server_started_from_a_path_with_gunicorn_in_it_is_not_a_gunicorn_server(monkeypatch):
    """An install under ``/opt/gunicorn-env/`` with the module imported and some other server's software name must not pass."""
    import sys
    import types
    monkeypatch.setitem(sys.modules, "gunicorn.arbiter", types.ModuleType("gunicorn.arbiter"))
    monkeypatch.setattr(sys, "argv", ["/opt/gunicorn-env/bin/annzarro", "start"])
    for software in ("", "Werkzeug/3.0", "waitress"):
        monkeypatch.setenv("SERVER_SOFTWARE", software)
        assert owner.under_gunicorn() is False, software
    monkeypatch.setenv("SERVER_SOFTWARE", "gunicorn/23.0.0")
    assert owner.under_gunicorn() is True, "only the marker an Arbiter sets, in a program that is gunicorn, in a process that has the module"


# ---- M2-CONTRACT 3b: Lock and the owner's records ------------------------------------------------------------------------------

def _tokens_on_disk(app):
    return (tmp_run(app) / "owner-tokens.json").read_text(encoding="utf-8")


def tmp_run(app):
    return owner.run_dir(app.config)


def test_after_lock_every_token_gets_locked_on_every_page_route(tmp_path):
    app = make_agent_app(tmp_path, auth=False, probes=True)
    client = app.test_client()
    token = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    other = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    disk = _tokens_on_disk(app)
    assert owner._digest(token) in disk and owner._digest(other) in disk
    assert token not in disk and other not in disk, "only hashes are stored"
    reply = client.delete("/api/v1/agent/owner", headers={owner.HEADER: token})
    assert (reply.status_code, reply.get_json()) == (200, {"locked": True})
    pages = [r for r in agent_rules(app) if guard_kind(app, r) == "page"]
    assert len(pages) >= 2
    for r in pages:
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            dead = getattr(client, method.lower())(concrete(r), headers={owner.HEADER: token})
            assert (dead.status_code, dead.get_json()) == (403, {"error": "locked"}), (r.rule, method)
    assert client.get("/api/v1/agent/_probe_page", headers={owner.HEADER: other}).status_code == 403, "a copy, or another page's"
    # a second worker reads the same file: no token's hash is left in it
    disk = _tokens_on_disk(app)
    assert owner._digest(token) not in disk and owner._digest(other) not in disk


def test_lock_without_a_token_with_a_wrong_one_a_cookie_a_bearer_and_over_plain_http_beyond_loopback(tmp_path):
    app = make_agent_app(tmp_path, auth=False, probes=True)
    client = app.test_client()
    good = agent_helpers.owner_headers(app)
    assert client.delete("/api/v1/agent/owner").status_code == 403
    assert client.delete("/api/v1/agent/owner", headers={owner.HEADER: "azown_" + "x" * 43}).get_json() == {"error": "locked"}
    cookie = app.test_client()
    cookie.set_cookie("X-AnnZarro-Owner", good[owner.HEADER])
    assert cookie.delete("/api/v1/agent/owner").get_json() == {"error": "locked"}
    assert client.delete("/api/v1/agent/owner", headers={**good, "Authorization": "Bearer azagt_" + "A" * 43}).get_json() == {"error": "bearer_not_accepted"}
    remote = client.delete("/api/v1/agent/owner", headers=good, environ_base={"REMOTE_ADDR": "203.0.113.7"})
    assert (remote.status_code, remote.get_json()) == (403, {"error": "insecure_transport"})
    assert client.get("/api/v1/agent/_probe_page", headers=good).status_code == 403, "the last one carried it over a network (L2)"


def test_lock_is_absent_with_login_on_and_with_agents_off(tmp_path):
    on = make_agent_app(tmp_path / "a", auth=True)
    assert not [r for r in on.url_map.iter_rules() if r.rule == "/api/v1/agent/owner"]
    off = make_agent_app(tmp_path / "b", auth=False, agent={"connections": False})
    assert not [r for r in off.url_map.iter_rules() if r.rule == "/api/v1/agent/owner"]


def test_unlock_and_lock_each_write_an_activity_and_an_audit_record_and_hold_no_key_or_token(tmp_path):
    import json
    from annzarro.server.admin import audit, state_dir
    from annzarro.server.agent import activity
    app = make_agent_app(tmp_path, auth=False, probes=True)
    client = app.test_client()
    key = unlock_key(client, app)
    token = client.post("/api/v1/agent/owner", json={"key": key}, headers=PAGE_OK).get_json()["token"]
    client.post("/api/v1/agent/owner", json={"key": "0" * 32}, headers=PAGE_OK)          # a refused key is counted, not logged
    client.delete("/api/v1/agent/owner", headers={owner.HEADER: token})
    rows, _ = activity.of(app.config, "owner")
    page = owner.page_name(token)
    assert [r["text"] for r in rows] == [f"You (page {page}) locked a page.", f"You (page {page}) unlocked a page."]
    lines = [json.loads(l) for l in open(os.path.join(state_dir(app.config), "audit.jsonl"), encoding="utf-8")]
    mine = [l for l in lines if l["action"].startswith("agent.owner_")]
    assert [l["action"] for l in mine] == ["agent.owner_unlock", "agent.owner_lock"] and all(l["addr"] for l in mine)
    assert audit.verify(state_dir(app.config))["ok"]
    blob = open(activity.path(app.config), encoding="utf-8").read() + open(os.path.join(state_dir(app.config), "audit.jsonl"), encoding="utf-8").read()
    assert key not in blob and token not in blob and owner._digest(token) not in blob


def test_lock_drops_the_owners_uploaded_view(tmp_path):
    from annzarro.server.agent import views
    app = make_agent_app(tmp_path, auth=False, probes=True)
    client = app.test_client()
    token = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    other = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}, headers=PAGE_OK).get_json()["token"]
    assert keep_view(app.config, "owner")
    client.delete("/api/v1/agent/owner", headers={owner.HEADER: token})
    assert view_of(app.config, "owner") is None, "another unlocked page sends its view again at its next poll"


# ---- review M1: the one-time key reaches the browser and no log ----------------------------------------------------------------

@pytest.fixture
def server_log():
    """Everything the server module logs, whatever the logging configuration of the test run."""
    import logging
    from annzarro.server import server as server_module
    records = []

    class Keep(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())
    handler, log = Keep(level=logging.DEBUG), server_module.logger
    before = (log.level, log.disabled)
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    log.disabled = False
    yield records
    log.removeHandler(handler)
    log.setLevel(before[0])
    log.disabled = before[1]


def _open(app, monkeypatch, result=False, raises=None):
    import webbrowser
    from annzarro.server import server as server_module
    opened = []

    def fake(url):
        opened.append(url)
        if raises:
            raise raises
        return result
    monkeypatch.setattr(webbrowser, "open", fake)
    server_module.open_in_browser(app, {}, "http", 8765, wait=0)
    return opened


def test_the_browser_is_given_a_file_and_never_the_key(tmp_path, server_log, monkeypatch, capsys):
    app = make_agent_app(tmp_path, auth=False)
    opened = _open(app, monkeypatch, result=True)
    assert len(opened) == 1 and opened[0].startswith("file://") and "#owner" not in opened[0] and "owner=" not in opened[0]
    path = tmp_path / "state" / "run"
    files = [p for p in path.iterdir() if p.name.startswith("open-")]
    assert len(files) == 1 and opened[0] == files[0].resolve().as_uri()
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    text = files[0].read_text(encoding="utf-8")
    import re
    keys = re.findall(r"#owner=([0-9a-f]{32})", text)
    assert len(keys) == 2 and keys[0] == keys[1] and 'name="referrer" content="no-referrer"' in text and "<script" not in text
    assert 'http-equiv="refresh"' in text and "http://127.0.0.1:8765/#owner=" in text
    log = "\n".join(server_log) + capsys.readouterr().err
    assert keys[0] not in log and "#owner=" not in log, "no log holds it"
    assert "Opening browser to http://127.0.0.1:8765/" in "\n".join(server_log)
    assert owner.exchange_key(app.config, keys[0])[0] == "ok", "the key in the file works"
    assert not files[0].exists(), "and the file is gone once the key is spent"


def test_the_file_is_gone_after_its_five_minutes(tmp_path, monkeypatch):
    app = make_agent_app(tmp_path, auth=False)
    path = owner.unlock_file(app.config, "http://127.0.0.1:8765/")
    assert path.exists()
    owner.remove_open_files(app.config, older_than=owner.KEY_TTL_S)
    assert path.exists(), "not yet"
    real = owner._now
    monkeypatch.setattr(owner, "_now", lambda: real() + owner.KEY_TTL_S + 1)
    owner.exchange_key(app.config, "0" * 32)          # any use of the keys sweeps the old files
    assert not path.exists()


def test_files_of_an_earlier_run_go_at_the_next_start_and_at_stop(tmp_path):
    app = make_agent_app(tmp_path, auth=False)
    path = owner.unlock_file(app.config, "http://127.0.0.1:8765/")
    owner.stop_views(app.config)
    assert not path.exists()
    stale = owner.run_dir(app.config) / "open-0123456789abcdef.html"
    stale.write_text("x", encoding="utf-8")
    make_agent_app(tmp_path, auth=False)
    assert not stale.exists()


def test_a_run_directory_that_refuses_the_write_gives_the_plain_address_the_sentence_and_no_key(tmp_path, server_log, monkeypatch, capsys):
    app = make_agent_app(tmp_path, auth=False)
    real = os.open

    def refuse(path, flags, *a, **k):
        if os.path.basename(str(path)).startswith("open-"):
            raise PermissionError("read-only")
        return real(path, flags, *a, **k)
    monkeypatch.setattr(os, "open", refuse)
    opened = _open(app, monkeypatch, result=True)
    assert opened == ["http://127.0.0.1:8765/"]
    assert owner.LOCKED_SENTENCE in capsys.readouterr().out
    data = json.loads((owner.run_dir(app.config) / owner.HANDSHAKE_FILE).read_text(encoding="utf-8"))
    assert data["keys"] == {}, "no key exists"


def test_a_browser_that_does_not_open_the_file_leaves_no_file_and_no_key(tmp_path, server_log, monkeypatch, capsys):
    app = make_agent_app(tmp_path, auth=False)
    for kwargs in ({"result": False}, {"raises": RuntimeError("no display")}):
        _open(app, monkeypatch, **kwargs)
        assert not [p for p in owner.run_dir(app.config).iterdir() if p.name.startswith("open-")]
        assert json.loads((owner.run_dir(app.config) / owner.HANDSHAKE_FILE).read_text(encoding="utf-8"))["keys"] == {}
    assert owner.LOCKED_SENTENCE in capsys.readouterr().out
    assert not any("#owner=" in line or "azown" in line for line in server_log)


@pytest.mark.parametrize("entrance", [True, False])
def test_a_start_and_the_page_advise_the_unlock_command_only_where_it_works(tmp_path, monkeypatch, capsys, entrance):
    from annzarro.server import agent
    said = []
    monkeypatch.setattr(agent.logger, "warning", lambda text, *args: said.append(text))
    app = make_agent_app(tmp_path, auth=False, agent={"connections": True, "entrance": entrance})
    assert _open(app, monkeypatch, result=True)[0].startswith("file:"), "the tab of the start is unlocked either way"
    printed = capsys.readouterr().out
    assert [owner.UNLOCK_OFF in text for text in (said[-1], printed)] == [not entrance] * 2
    assert [("run `annzarro agent unlock`" in text.lower()) for text in (said[-1], printed)] == [entrance] * 2
    assert ("unlock" in app.test_client().get("/api/v1/agent/hello").get_json()) is not entrance


def test_login_on_opens_the_plain_address_and_makes_no_file(tmp_path, monkeypatch, capsys):
    app = make_agent_app(tmp_path, auth=True)
    assert _open(app, monkeypatch, result=True) == ["http://127.0.0.1:8765/"]
    assert owner.LOCKED_SENTENCE not in capsys.readouterr().out


# ---- re-review L-E and L-F: the gunicorn master's on_exit ---------------------------------------------------------------------------

def _load_gunicorn_config(config, monkeypatch):
    import importlib
    import sys
    import annzarro.server.wsgi as wsgi
    monkeypatch.setattr(wsgi, "load_hosted_config", lambda *a, **k: config)
    sys.modules.pop("annzarro.server.gunicorn_config", None)
    return importlib.import_module("annzarro.server.gunicorn_config")


def test_on_exit_with_login_off_removes_the_run_file_the_tokens_and_the_per_start_files(tmp_path, monkeypatch):
    import sys
    from annzarro.server.agent import limits, views
    app = make_agent_app(tmp_path, auth=False)
    config, instance = app.config, app.extensions["annzarro_agent"].instance
    master = os.getpid()
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)
    monkeypatch.setattr(owner.os, "getppid", lambda: master)          # a worker: its parent is the master
    owner.stop_run(config, instance)
    assert owner.start_views(config) is None and owner.start_run(config, instance) is None and owner.issue_token(config)
    limits.take(config, "g", "read")
    keep_view(config, "owner")
    run = owner.run_dir(config)
    assert (run / limits.FILE).exists() and list(run.glob("view-*.json")) and owner.run_file(config, instance).exists()
    monkeypatch.setattr(owner.os, "getppid", lambda: 1)                # the master itself: its parent is the shell
    module = _load_gunicorn_config(config, monkeypatch)
    try:
        module.on_exit(type("Arbiter", (), {"pid": master})())
    finally:
        sys.modules.pop("annzarro.server.gunicorn_config", None)
    assert not owner.run_file(config, instance).exists(), "a mutant that drops pid=server.pid leaves this behind"
    assert not (run / owner.TOKENS_FILE).exists() and not (run / limits.FILE).exists() and not list(run.glob("view-*.json"))


def test_on_exit_with_login_on_removes_the_kept_views_and_the_counts(tmp_path, monkeypatch):
    import sys
    from annzarro.server.agent import limits, views
    app = make_agent_app(tmp_path, auth=True)
    config = app.config
    limits.take(config, "g", "read")
    keep_view(config, "user:alice")
    run = owner.run_dir(config)
    assert (run / limits.FILE).exists() and list(run.glob("view-*.json"))
    module = _load_gunicorn_config(config, monkeypatch)
    try:
        module.on_exit(type("Arbiter", (), {"pid": os.getpid()})())
    finally:
        sys.modules.pop("annzarro.server.gunicorn_config", None)
    assert not (run / limits.FILE).exists() and not list(run.glob("view-*.json"))


def test_a_browser_that_does_not_open_the_file_forgets_only_the_key_that_file_carried(tmp_path, monkeypatch, capsys):
    """Nit: a key `annzarro agent unlock` made in the same 1.5 seconds stays."""
    import webbrowser
    from annzarro.server import server as server_module
    app = make_agent_app(tmp_path, auth=False)
    other_key, _ = owner.make_unlock_key(app.config)
    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    server_module.open_in_browser(app, {}, "http", 8765, wait=0)
    keys = json.loads((owner.run_dir(app.config) / owner.HANDSHAKE_FILE).read_text(encoding="utf-8"))["keys"]
    assert list(keys) == [owner._digest(other_key)]
    assert owner.exchange_key(app.config, other_key)[0] == "ok"
