"""AnnZarro's key changes (contract 0.10.0: 5.4, 5.5, 5.6, T8): announced 8 days ahead, or at once. Under gunicorn:
``test_agent_key_change_workers.py``."""
import json
import os
import shutil
import ssl
import time

import pytest

from annzarro.agent import fingerprint, keys, next_key, signed, wire
from annzarro.agent.bridge import command, local
from annzarro.server import atomic_store
from annzarro.server.agent import grants, identity, instance, key_change, key_grants, levels, nonces, owner, store
from annzarro.tests.server.agent_helpers import Page
from annzarro.tests.server.agent_keys import Agent, Clock, Tab, connected, world
from annzarro.tests.server.signed_helpers import CALL, Signer, joined
from annzarro.tests.server.test_agent_entrance import HELLO, allowed_agent, serve      # noqa: F401  (a fixture)

DAY = 86400


def _name(config):
    return instance.instance_id(config)


def _announce(app):
    return key_change.announce(app.config, _name(app.config))


def _now(app):
    return key_change.now(app.config, _name(app.config))


def _folder(app):
    return identity.directory(app.config)


def _files(app):
    return {p.name for p in _folder(app).iterdir() if p.suffix in (".key", ".crt")}


def _run(app):
    return json.loads(owner.run_file(app.config, _name(app.config)).read_text(encoding="utf-8"))


@pytest.fixture
def here(tmp_path, monkeypatch):
    """``(app, clock)`` without a listener."""
    return world(tmp_path, monkeypatch)


@pytest.fixture
def real(serve, monkeypatch):      # noqa: F811
    """``(served, clock)``: a real entrance. The clock starts at the real time, since OpenSSL reads its own."""
    clock = Clock()
    clock.now = time.time()
    monkeypatch.setattr(grants, "clock", clock)
    return serve(), clock


def _shown(served):
    with served.connect() as sock:
        return fingerprint.of(keys.spki_of(sock.getpeercert(binary_form=True)), wire.SERVER_KEY_PREFIX)


# ---- the announcement ----------------------------------------------------------------------------------------------------------------

def test_announcing_twice_is_one_next_key_and_the_current_one_stays(here):
    app, clock = here
    before = identity.read(app.config)
    first = _announce(app)
    clock.on(3 * DAY)
    assert _announce(app) == first and identity.read(app.config) == before
    assert first[1] == pytest.approx(clock.now + 5 * DAY, abs=1) and len(_files(app)) == 4


def test_the_day_is_never_written_later_than_it_is(here):
    """A time between two microseconds would be rounded up, and the key be refused as too far ahead."""
    app, clock = here
    clock.now += 0.9999999
    _announce(app)
    assert next_key.read(Agent(app).hello()["next_key"], clock.now)


def test_both_forms_say_the_same_key_and_day(here):
    app, clock = here
    key, begins = _announce(app)
    told = Agent(app).hello()["next_key"]
    found = next_key.read(told, clock.now)
    assert (found.fingerprint, found.begins) == (key, begins) and next_key.read(found.text(), clock.now) == found


@pytest.mark.parametrize("change", [lambda s: None, lambda s: "", lambda s: "x", lambda s: {"key": s["key"]}, lambda s: {**s, "key": "AAAA"},
                                    lambda s: {**s, "from": "2027-01-20T00:00:00"}, lambda s: {**s, "from": 5}, lambda s: [s]])
def test_what_is_no_announcement_is_none(here, change):
    app, clock = here
    _announce(app)
    assert next_key.read(change(Agent(app).hello()["next_key"]), clock.now) is None


def test_a_day_more_than_eight_days_ahead_is_not_taken(here):
    app, clock = here
    _announce(app)
    said = Agent(app).hello()["next_key"]
    assert next_key.read(said, clock.now) and next_key.read(said, clock.now - 2) is None


def test_every_answer_to_an_allowed_agent_announces_it_and_no_other_does(real, tmp_path):
    served, clock = real
    cert, gid = allowed_agent(served, tmp_path)
    assert next_key.HEADER not in served.ask("GET", HELLO, cert=cert).headers
    key, _ = _announce(served.app)

    def told(*asked, **kw):
        return next_key.read(served.ask(*asked, **kw).headers.get(next_key.HEADER), clock.now)
    assert told("GET", HELLO) is None, "a stranger"
    asked = [("GET", HELLO), ("POST", "/mcp"), ("GET", "/no-such-route"), ("POST", HELLO)]
    assert [told(*a, body=b"{}" if a[0] == "POST" else None, cert=cert).fingerprint for a in asked] == [key] * 4
    store.update(served.app.config, lambda data: grants.set_paused(data, grants.OWNER, gid, True) and None)
    assert told("POST", "/mcp", body=json.dumps(CALL).encode(), cert=cert).fingerprint == key, "a paused agent too"


# ---- the day comes -------------------------------------------------------------------------------------------------------------------

def test_the_entrance_changes_its_key_with_no_restart_and_the_agents_go_on(real, tmp_path):
    served, clock = real
    old, (cert, _) = served.entrance.fingerprint, allowed_agent(served, tmp_path)
    key, begins = _announce(served.app)
    clock.on(4 * DAY)
    assert served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400 and _shown(served) == old
    clock.now = begins - 1
    assert _shown(served) == old and _run(served.app)["server_key"] == old
    clock.now = begins
    assert _shown(served) == key == served.entrance.fingerprint == _run(served.app)["server_key"]
    assert served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400, "its certificate is of the key before, and it is the agent still"
    assert _files(served.app) == {f"{key}.key", f"{key}.crt", f"{old}.crt"}, "nothing signs with the old key any more"
    record = json.loads((_folder(served.app) / "identity.json").read_text(encoding="utf-8"))
    assert (record["current"], record["next"], [row["key"] for row in record["issuers"]]) == (key, None, [old])


def test_the_old_keys_certificates_end_with_it(real, tmp_path):
    """After 30 days none it signed can be valid, and it is an issuer no more."""
    served, clock = real
    old = served.entrance.fingerprint
    cert, _ = allowed_agent(served, tmp_path)
    _, begins = _announce(served.app)
    clock.now = begins + identity.ISSUER_S - 1
    served.connect(cert).close()
    assert f"{old}.crt" in _files(served.app)
    clock.now = begins + identity.ISSUER_S
    with pytest.raises((ssl.SSLError, OSError)):
        with served.connect(cert) as sock:
            sock.sendall(b"GET /api/v1/agent/hello HTTP/1.1\r\nHost: x\r\n\r\n")
            assert not sock.recv(10)
            raise OSError("closed")
    assert f"{old}.crt" not in _files(served.app) and len(_files(served.app)) == 2


def test_a_clock_set_back_after_the_change_keeps_the_new_key(real, tmp_path):
    served, clock = real
    key, begins = _announce(served.app)
    clock.now = begins
    assert _shown(served) == key
    cert, _ = allowed_agent(served, tmp_path)
    clock.on(-DAY)
    assert _shown(served) == key and served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400


def test_way_a_works_at_the_first_try_after_the_day(real):
    """The program read the run file before, and the key changes before it dials: it reads the file once more."""
    served, clock = real
    state = str(owner.run_dir(served.app.config).parent)
    before = local.read_run_file(state)
    key, begins = _announce(served.app)
    clock.now = begins
    with local.LocalSession(before) as session:
        session.verify_server()
        assert session.run.server_key == key and session.unlock_key()["key"]
    assert local.unlock(state)["key"]


def test_the_key_may_change_between_the_two_connections_of_way_a(real):
    served, clock = real
    _, begins = _announce(served.app)
    with local.LocalSession(local.read_run_file(str(owner.run_dir(served.app.config).parent))) as session:
        session.verify_server()
        clock.now = begins
        assert session.unlock_key()["key"]


def test_way_a_believes_no_other_key_when_the_run_file_names_none(real, tmp_path):
    served, _ = real
    path, (key, _) = owner.run_file(served.app.config, _name(served.app.config)), _announce(served.app)
    _shown(served)                  # the entrance has looked at the run file: it does so where its key or the announcement changed
    path.write_text(json.dumps({**_run(served.app), "server_key": key}), encoding="utf-8")          # not the one that answers
    with pytest.raises(local.LocalError, match="Nothing was sent"):
        local.unlock(str(owner.run_dir(served.app.config).parent))


# ---- the signed way ------------------------------------------------------------------------------------------------------------------

def _joined(app, clock):
    """An agent on the signed way, whose nonces age by the clock of the test."""
    agent = joined(app, Tab(app, "a"))
    agent.side._clock, agent.side._nonces = clock, []
    return agent


def _believe(agent, answer, clock):
    """What the helper does with an announcement in an answer."""
    found = next_key.read(answer.next_key, clock.now)
    agent.side.accept(found.spki)
    return found.fingerprint


def test_a_helper_that_never_asked_hello_again_goes_on_after_the_day(here):
    app, clock = here
    agent = _joined(app, clock)
    old = agent.side.door
    key, begins = _announce(app)
    assert _believe(agent, agent.call(), clock) == key and agent.side.doors == (old, key)
    clock.on(5 * DAY)
    assert agent.call().status == 200 and agent.side.door == old
    clock.now = begins
    assert agent.call().status == 200 and agent.side.doors == (key,) and agent.call().next_key == ""


def test_a_paused_agent_learns_it_too(here):
    app, clock = here
    agent = _joined(app, clock)
    store.update(app.config, lambda data: grants.set_paused(data, grants.OWNER, agent.side.grant, True) and None)
    key, _ = _announce(app)
    assert _believe(agent, agent.call(), clock) == key


def test_an_old_key_offered_again_after_the_change_is_refused(here):
    app, clock = here
    agent = _joined(app, clock)
    kept = {p.name: p.read_bytes() for p in _folder(app).iterdir() if p.is_file()}
    key, begins = _announce(app)
    _believe(agent, agent.call(), clock)
    clock.on(5 * DAY)
    agent.call()
    clock.now = begins
    agent.call()
    for path in _folder(app).iterdir():
        path.unlink()
    for name, data in kept.items():                 # a copy of the old folder answers
        (_folder(app) / name).write_bytes(data)
        (_folder(app) / name).chmod(0o600)
    (owner.run_dir(app.config) / identity.KNOWN_FILE).unlink()
    with pytest.raises(signed.WrongKey):
        agent.side.hello()


def test_a_helper_that_was_away_meets_a_stranger_and_sends_nothing(here):
    app, clock = here
    agent = _joined(app, clock)
    _, begins = _announce(app)
    clock.now = begins + nonces.LIFE_S
    agent.side._nonces = []
    sent = len(agent.way.seen)
    with pytest.raises(signed.WrongKey):
        agent.call()
    assert [request[1].split("?")[0] for request, _ in agent.way.seen[sent:]] == [wire.HELLO_PATH]


@pytest.mark.parametrize("late,status", [(1, 200), (nonces.LIFE_S, 401)])
def test_a_request_signed_for_the_key_before_is_taken_while_its_nonce_lives(here, late, status):
    app, clock = here
    agent = _joined(app, clock)
    _, begins = _announce(app)
    clock.on(5 * DAY)
    agent.call()
    clock.now = begins - 1
    agent.side.hello()
    request, _, _ = agent.made()
    clock.on(late)
    assert agent.way.carry(*request).status == status


def test_a_threads_late_answer_of_the_old_key_does_not_bring_it_back():
    old, new = keys.new_key(), keys.new_key()
    names = [next_key.NextKey(keys.spki(k.public_key()), 0).fingerprint for k in (old, new)]
    side = signed.SignedWay(None, *names)
    side._public = {name: k.public_key() for name, k in zip(names, (old, new))}
    side._met(names[0])
    side._met(names[1])
    side._met(names[0])
    assert side.door == names[1] and side.doors == (names[1],) and list(side._public) == [names[1]]


def test_collect_takes_the_current_and_the_next_key_and_no_third(here):
    app, clock = here
    tab = Tab(app, "a")
    current, (coming, _) = identity.read(app.config).fingerprint, _announce(app)
    other = next_key.NextKey(keys.spki(keys.new_key().public_key()), 0).fingerprint
    for door, status in ((other, "waiting"), (coming, "allowed"), (current, "allowed")):
        agent, invite = Agent(app), tab.prompt()
        assert tab.paste(agent.code(invite)).status_code == 200
        assert agent.collect(invite, door=door, signed_door=door)["status"] == status


def test_two_changes_in_a_row(here):
    app, clock = here
    agent = _joined(app, clock)
    seen = [identity.read(app.config).fingerprint]
    for _ in range(2):
        key, begins = _announce(app)
        for _ in range(2):
            _believe(agent, agent.call(), clock)
            clock.on(4 * DAY)
        assert clock.now >= begins and agent.call().status == 200 and agent.side.door == key
        seen.append(key)
    record = json.loads((_folder(app) / "identity.json").read_text(encoding="utf-8"))
    assert record["current"] == seen[2] and [row["key"] for row in record["issuers"]] == seen[:2]


# ---- New key at once -----------------------------------------------------------------------------------------------------------------

def _state_after(app):
    """What New key promises, as facts of the files."""
    data = store.read(app.config)
    return {"live": [g["id"] for g in data["grants"].values() if grants.live(g, grants.clock())], "invitations": data.get("invitations", {}),
            "issuers": json.loads((_folder(app) / "identity.json").read_text(encoding="utf-8"))["issuers"], "files": len(_files(app))}


NOTHING_LEFT = {"live": [], "invitations": {}, "issuers": [], "files": 2}


def test_new_key_ends_everything_given_under_the_old_one(here):
    app, clock = here
    tab = Tab(app, "a")
    agent, _, _ = connected(app, tab)
    waiting = Agent(app, "B")
    tab.paste(waiting.code(tab.prompt()))
    _announce(app)
    old, secret = identity.read(app.config).fingerprint, _run(app)["secret"]
    reply = tab._send("post", "new-key")
    body = reply.get_json()
    assert reply.status_code == 200 and body == {"server_key": identity.read(app.config).fingerprint, "ended": 2, "locked": True}
    assert body["server_key"] != old and _run(app)["secret"] != secret and _state_after(app) == NOTHING_LEFT
    assert tab.state().status_code == 403, "this page is locked"
    assert agent.tool("whoami") == (401, "ended")
    fresh = Tab(app, "c")
    texts = [row["text"] for row in fresh.get("activity").get_json()["records"]]
    assert sum("AnnZarro has a new key." in text for text in texts) == 1


def test_a_copy_of_the_state_folder_opens_nothing_afterwards(here, tmp_path):
    """The copied run file proves the old secret, and an unlock key made before is gone with the tokens."""
    app, clock = here
    tab, config = Tab(app, "a"), app.config
    shutil.copytree(owner.run_dir(config).parent, tmp_path / "copied")
    stolen = json.loads(next((tmp_path / "copied" / "run").glob("agent-*.json")).read_text(encoding="utf-8"))
    made_before, _ = owner.make_unlock_key(config)
    client = app.test_client()

    def unlock():
        nonce = client.post(wire.LOCAL_HELLO_PATH, json={"nonce": "1" * 32}).get_json()["nonce"]
        proof = local.proof(bytes.fromhex(stolen["secret"]), wire.LABEL_CLIENT, stolen["instance"], nonce, wire.PURPOSE_UNLOCK)
        return client.post(wire.LOCAL_UNLOCK_PATH, json={"nonce": nonce, "proof": proof})
    assert unlock().status_code == 200, "the copy opened it before"
    _now(app)
    assert unlock().status_code == 403
    assert client.post("/api/v1/agent/owner", json={"key": made_before}).status_code == 403
    assert tab.state().status_code == 403


def test_an_unlock_that_was_proven_just_before_gives_no_key(here, monkeypatch):
    app, _ = here
    client, run, real_make = app.test_client(), _run(app), owner.make_unlock_key
    nonce = client.post(wire.LOCAL_HELLO_PATH, json={"nonce": "1" * 32}).get_json()["nonce"]

    def late(config):
        _now(app)
        return real_make(config)
    monkeypatch.setattr(owner, "make_unlock_key", late)
    proof = local.proof(bytes.fromhex(run["secret"]), wire.LABEL_CLIENT, run["instance"], nonce, wire.PURPOSE_UNLOCK)
    assert client.post(wire.LOCAL_UNLOCK_PATH, json={"nonce": nonce, "proof": proof}).status_code == 403
    assert atomic_store.read_json(str(owner.run_dir(app.config) / owner.HANDSHAKE_FILE))["keys"] == {}


class Stopped(BaseException):
    """The process ends here."""


STEPS = [(levels, "new_key"), (key_change, "_replace"), (identity, "_new_key"), (identity, "_frame"), (identity, "_make_current"), (key_change, "_sweep")]


@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("module,step", STEPS, ids=[name for _, name in STEPS])
def test_stopped_at_any_step_and_pressed_again_it_is_the_same_end(here, monkeypatch, module, step, after):
    app, _ = here
    agent = joined(app, Tab(app, "a"))
    secret, real_step = _run(app)["secret"], getattr(module, step)

    def stop(*args, **kw):
        if after:
            real_step(*args, **kw)
        raise Stopped()
    with monkeypatch.context() as patched:
        patched.setattr(module, step, stop)
        with pytest.raises(Stopped):
            _now(app)
    assert _run(app)["secret"] != secret, "the first part holds"
    identity.read(app.config)
    old = identity.read(app.config).fingerprint
    changed = _now(app)
    assert identity.read(app.config).fingerprint == changed.fingerprint != old and _state_after(app) == NOTHING_LEFT
    with pytest.raises(signed.SignedWayError):
        agent.call()


def test_two_new_keys_in_a_row_leave_one(here):
    app, _ = here
    assert _now(app).fingerprint != _now(app).fingerprint and _state_after(app) == NOTHING_LEFT


def _link(folder, tmp_path):
    os.rename(folder, tmp_path / "elsewhere")
    folder.symlink_to(tmp_path / "elsewhere")


SPOILT = {"open to others": lambda f, t: f.chmod(0o755), "a link": _link, "a damaged record": lambda f, t: (f / "identity.json").write_text("{", encoding="utf-8"),
          "no record and two keys": lambda f, t: (identity._new_key(f), (f / "identity.json").unlink()), "gone": lambda f, t: shutil.rmtree(f),
          "a key open to others": lambda f, t: next(f.glob("*.key")).chmod(0o644)}


@pytest.mark.parametrize("how", SPOILT)
def test_new_key_mends_a_folder_that_a_start_refuses(here, tmp_path, how):
    app, _ = here
    joined(app, Tab(app, "a"))
    old = identity.read(app.config).fingerprint
    SPOILT[how](_folder(app), tmp_path)
    with pytest.raises(identity.IdentityError):
        identity.read(app.config)
    changed = _now(app)
    assert identity.read(app.config).fingerprint == changed.fingerprint != old and _state_after(app) == NOTHING_LEFT
    assert not _folder(app).is_symlink() and not list(_folder(app).parent.glob("agent-identity.old-*"))
    if how == "a link":
        assert list((tmp_path / "elsewhere").glob("*.key")), "what it pointed to is not touched"


def test_with_sign_in_only_an_administrator_may(tmp_path, monkeypatch):
    app, _ = world(tmp_path, monkeypatch, auth=True)
    bob, old = Page(app, "bob"), identity.read(app.config).fingerprint
    agent, gid, _ = connected(app, Tab(app, "a", user="bob"))
    refused = bob._send("post", "new-key", json={})
    assert (refused.status_code, refused.get_json()["error"]) == (403, "admin_only")
    assert identity.read(app.config).fingerprint == old and agent.tool("whoami")[0] == 200


def test_an_administrator_changes_it_for_every_user(tmp_path, monkeypatch):
    from annzarro.tests.server.admin_helpers import unsafe_headers
    app, _ = world(tmp_path, monkeypatch, auth=True)
    tab, old = Tab(app, "a", user="bob"), identity.read(app.config).fingerprint
    agent, _, _ = connected(app, tab)
    for name, status in (("bob", 403), ("root", 200)):
        client = Page(app, name).client
        reply = client.post("/api/v1/admin/agents/new-key", headers=unsafe_headers(client), data="{}")
        assert reply.status_code == status, reply.get_data()
    assert reply.get_json() == {"server_key": identity.read(app.config).fingerprint, "ended": 1, "locked": False}
    assert reply.get_json()["server_key"] != old and agent.tool("whoami") == (401, "ended") and _state_after(app) == NOTHING_LEFT
    texts = [row["text"] for row in tab.get("activity").get_json()["records"]]
    assert sum("AnnZarro has a new key." in text for text in texts) == 1, "the user whose agent ended reads why"


# ---- whose key it is -----------------------------------------------------------------------------------------------------------------

def test_a_lost_key_is_not_made_again_while_agents_know_it(here):
    app, clock = here
    agent = joined(app, Tab(app, "a"))
    shutil.rmtree(_folder(app))
    with pytest.raises(identity.IdentityError, match=r"key is gone .*and 1 agent was allowed with it.*makes no new key by itself.*new-key --now"):
        identity.prepare(app.config, _name(app.config))
    assert not _files(app)
    store.update(app.config, lambda data: grants.revoke(data, grants.OWNER, agent.side.grant) and None)
    assert identity.prepare(app.config, _name(app.config)).fingerprint.startswith("AZS1-")


def test_another_key_put_into_the_folder_is_not_served_until_a_restart(here):
    app, _ = here
    way = Signer(app).way
    name = identity._new_key(_folder(app))
    identity._frame(_folder(app), name, _name(app.config))
    identity._make_current(_folder(app), name)
    with pytest.raises(identity.IdentityError, match="another key than the one this AnnZarro serves"):
        identity.read(app.config)
    with pytest.raises(signed.SignedWayError):
        signed.SignedWay(way, name).hello()
    assert identity.prepare(app.config, _name(app.config)).fingerprint == name, "a start takes what is there"


def test_a_worker_that_joins_makes_no_key_and_takes_no_other(here, monkeypatch):
    app, _ = here
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)
    start = identity.prepare(app.config, _name(app.config))           # the first of this start
    assert identity.prepare(app.config, _name(app.config)) == start
    shutil.rmtree(_folder(app))
    with pytest.raises(identity.IdentityError):
        identity.prepare(app.config, _name(app.config))
    assert not _folder(app).exists() or not _files(app)


@pytest.mark.parametrize("spoil", [{"next": {"key": "../../x", "from": "2027-01-01T00:00:00+00:00"}}, {"next": {"key": "K", "from": "soon"}}, {"next": 3},
                                   {"issuers": [{"key": "../x", "until": "2027-01-01T00:00:00+00:00"}]}, {"issuers": None}])
def test_a_record_names_keys_and_nothing_else(here, spoil):
    app, _ = here
    path = _folder(app) / "identity.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **spoil}), encoding="utf-8")
    for ask in (identity.read, identity.look):
        with pytest.raises(identity.IdentityError, match="does not know its form"):
            ask(app.config)


# ---- the command ---------------------------------------------------------------------------------------------------------------------

def _command(app, capsys, *more):
    import argparse
    parser = argparse.ArgumentParser()
    command.add_parsers(parser.add_subparsers())
    args = parser.parse_args(["agent", "new-key", "--state-dir", str(owner.run_dir(app.config).parent), *more])
    return args.func(args), capsys.readouterr()


def test_the_command_announces_and_with_now_changes(here, capsys, monkeypatch, tmp_path):
    app, _ = here
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ANNZARRO_SERVER_USER_FILE", str(tmp_path / "users.json"))
    joined(app, Tab(app, "a"))
    old = identity.read(app.config).fingerprint
    rc, said = _command(app, capsys)
    assert rc == 0 and _announce(app)[0] in said.out and identity.read(app.config).fingerprint == old
    rc, said = _command(app, capsys, "--now")
    assert rc == 0 and identity.read(app.config).fingerprint in said.out and "1 agent or request ended." in said.out
    assert _state_after(app) == NOTHING_LEFT


@pytest.mark.parametrize("named", [True, False], ids=["a users file is named", "none is named"])
def test_the_commands_record_stands_where_the_server_keeps_the_administrators_log(here, capsys, monkeypatch, tmp_path, named):
    import argparse
    from pathlib import Path
    import annzarro
    from annzarro.server.admin import audit, state_dir
    from annzarro.utils.config_manager import ConfigManager
    app, _ = here
    monkeypatch.setenv("HOME", str(tmp_path))
    users = tmp_path / "accounts" / "users.json"
    settings = tmp_path / "settings.yaml"
    settings.write_text(json.dumps({"auth": {"user_file": str(users)} if named else {}}), encoding="utf-8")
    server = ConfigManager()
    started = argparse.Namespace(state_dir=str(owner.run_dir(app.config).parent))
    server.load_config(env="production", config_path=str(settings), cli_args=started)
    kept = state_dir(server.to_flask_config())          # as a start with the same --state-dir hands it to the server, whose own button writes there
    assert Path(annzarro.__file__).parent.parent not in Path(kept).parents and (not named or Path(kept).parent == users.parent)
    written = []
    monkeypatch.setattr(audit, "append", lambda directory, **record: written.append((str(directory), record["action"])))
    rc, _said = _command(app, capsys, "--now", "--config", str(settings))
    assert rc == 0 and written == [(str(kept), "agent.new_key")]


def test_the_command_makes_nothing_where_annzarro_never_ran(capsys, tmp_path, monkeypatch):
    import types
    monkeypatch.setenv("HOME", str(tmp_path))
    app = types.SimpleNamespace(config={"state_dir": str(tmp_path / "none")})
    rc, said = _command(app, capsys, "--now")
    assert rc == 1 and "there is no key to change" in said.err and not (tmp_path / "none").exists()


def test_a_request_made_for_the_old_key_while_it_changed_does_not_stay(here, monkeypatch):
    app, _ = here
    tab, real_replace = Tab(app, "a"), key_change._replace
    agent, invite = Agent(app), tab.prompt()
    code = agent.code(invite)

    def slow(*args):
        def paste(data):
            data.setdefault("invitations", {})[grants.OWNER] = {"account": None, "live": [{"invite": invite, "ends_ts": grants.clock() + 60}]}
            key_grants.paste(data, grants.OWNER, None, code, "a" * 16, grants.given([], False, "on", {}),
                             key_grants.paste_version(data, grants.OWNER, code), None, grants.clock())
        store.update(app.config, paste)
        return real_replace(*args)
    monkeypatch.setattr(key_change, "_replace", slow)
    _now(app)
    assert _state_after(app) == NOTHING_LEFT
