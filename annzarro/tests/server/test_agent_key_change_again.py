"""Around a change of AnnZarro's key (contract 0.10.0: 5.4, 5.5): what was before it comes back, and changes one after the other."""
import base64

import pytest

from annzarro.agent import next_key, signed, wire
from annzarro.agent.bridge import local
from annzarro.server.agent import identity, key_change, owner, store
from annzarro.tests.server.agent_keys import Agent, Tab, world
from annzarro.tests.server.signed_helpers import joined
from annzarro.tests.server.test_agent_entrance import allowed_agent, serve      # noqa: F401  (a fixture)
from annzarro.tests.server.test_agent_key_change import _announce, _files, _folder, _name, _now, _run, _shown, here, real      # noqa: F401  (fixtures)

DAY = 86400
ANOTHER = "another key than the one this AnnZarro serves"


def _copy(app):
    return {p.name: p.read_bytes() for p in _folder(app).iterdir() if p.is_file()}


def _put_back(app, kept):
    """What a backup or a sync program does: the folder is as it was."""
    for path in list(_folder(app).iterdir()):
        path.unlink()
    for name, data in kept.items():
        (_folder(app) / name).write_bytes(data)
        (_folder(app) / name).chmod(0o600)


def _settle(app):
    key_change.settle(app.config, _name(app.config))


def _open_rows(app):
    return [(g["name"], g["status"]) for g in store.read(app.config)["grants"].values() if g["status"] in ("awaited", "pending", "allowed")]


# ---- the folder of before is put back -------------------------------------------------------------------------------------------------

def test_the_key_before_an_announced_change_is_not_served_when_it_is_put_back(here):      # noqa: F811
    app, clock = here
    kept = _copy(app)
    new, clock.now = _announce(app)
    _settle(app)
    assert identity.read(app.config).fingerprint == new
    _put_back(app, kept)
    with pytest.raises(identity.IdentityError, match=ANOTHER):
        identity.read(app.config)


def test_a_copy_made_during_the_announcement_serves_the_new_key(here):      # noqa: F811
    app, clock = here
    new, begins = _announce(app)
    kept = _copy(app)
    clock.now = begins
    _settle(app)
    _put_back(app, kept)
    assert identity.read(app.config).fingerprint == new
    _settle(app)
    assert identity.read(app.config).fingerprint == new and _files(app) == {f"{new}.key", f"{new}.crt"} | {p for p in kept if p.endswith(".crt")}


@pytest.mark.parametrize("announcing", [False, True])
def test_a_folder_put_back_after_new_key_stays_refused_whatever_is_asked_of_it(here, announcing):      # noqa: F811
    """Announcing a key, and writing down a day that has come, are no way to make it AnnZarro's key again."""
    app, clock = here
    if announcing:
        _announce(app)
    kept = _copy(app)
    _now(app)
    run = _run(app)
    _put_back(app, kept)
    clock.on(9 * DAY)
    with pytest.raises(identity.IdentityError, match=ANOTHER):
        _announce(app)
    key_change.follow(app.config, _name(app.config))
    with pytest.raises(identity.IdentityError, match=ANOTHER):
        identity.read(app.config)
    assert _copy(app) == kept and _run(app) == run, "nothing was written by what was refused"
    assert _now(app).fingerprint == identity.read(app.config).fingerprint, "New key mends it"


@pytest.mark.parametrize("at", ["forget", "write_record"])
def test_stopped_between_the_list_and_the_record_it_is_done_again(here, monkeypatch, at):      # noqa: F811
    app, clock = here
    kept = _copy(app)
    new, clock.now = _announce(app)

    def stopped(*args):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr(identity, at, stopped)
        with pytest.raises(KeyboardInterrupt):
            _settle(app)
    assert identity.read(app.config).fingerprint == new, "readers go by the clock"
    _settle(app)
    _put_back(app, kept)
    with pytest.raises(identity.IdentityError, match=ANOTHER):
        identity.read(app.config)


@pytest.mark.parametrize("how", ["announced", "half written", "at once"])
def test_a_reader_that_looked_just_before_the_change_looks_again(here, monkeypatch, how):      # noqa: F811
    """It took the standing from the record, and the change came before it looked at the list of the keys that are served."""
    app, clock = here
    begins = _announce(app)[1] if how != "at once" else None
    real_standing, changed = identity.standing, []

    def then_it_changes(record, now):
        found = real_standing(record, now)
        monkeypatch.setattr(identity, "standing", real_standing)
        if how == "announced":
            clock.now = begins
            _settle(app)
        elif how == "half written":
            clock.now = begins
            identity.forget(app.config, found.current)          # the record follows
        else:
            _now(app)
        changed.append(found.current)
        return found
    monkeypatch.setattr(identity, "standing", then_it_changes)
    read = identity.read(app.config).fingerprint
    assert changed and read != changed[0] and read == identity.look(app.config).current


# ---- what was given before New key ------------------------------------------------------------------------------------------------------

def test_a_pairing_code_of_before_new_key_makes_no_request(here):      # noqa: F811
    app, _ = here
    tab = Tab(app, "a")

    def pair(code):
        return app.test_client().post(wire.PAIR_PATH, json={"code": code, "name": "By code"}, environ_overrides={"REMOTE_ADDR": "127.0.0.1"})
    old = tab.post("pairing").get_json()["code"]
    _now(app)
    data = store.read(app.config)
    assert data["codes"] == {} and "code_accounts" not in data
    reply = pair(old)
    assert (reply.status_code, reply.get_json()["error"], _open_rows(app)) == (403, "invalid_code", [])
    tab = Tab(app, "b")
    assert pair(tab.post("pairing").get_json()["code"]).status_code == 200, "a code made after it works"


@pytest.mark.parametrize("with_key", [True, False])
def test_a_local_request_proven_just_before_new_key_is_not_stored(here, monkeypatch, with_key):      # noqa: F811
    app, _ = here
    client, run, real_ok = app.test_client(), _run(app), owner.client_proof_ok

    def ask():
        now = _run(app)
        nonce = client.post(wire.LOCAL_HELLO_PATH, json={"nonce": "1" * 32}).get_json()["nonce"]
        proof = local.proof(bytes.fromhex(now["secret"]), wire.LABEL_CLIENT, now["instance"], nonce, wire.PURPOSE_CONNECT)
        key = {"key": base64.b64encode(Agent(app).spki).decode()} if with_key else {}
        return client.post(wire.LOCAL_CONNECT_PATH, json={"nonce": nonce, "proof": proof, "name": "Local", **key})

    def then_it_changes(*args):
        proven = real_ok(*args)
        monkeypatch.setattr(owner, "client_proof_ok", real_ok)
        _now(app)
        return proven
    monkeypatch.setattr(owner, "client_proof_ok", then_it_changes)
    reply = ask()
    assert _open_rows(app) == [] and (reply.status_code, reply.get_json()["error"]) == (403, "bad_proof")
    assert _run(app)["secret"] != run["secret"]
    assert ask().status_code == 200 and _open_rows(app) == [("Local", "pending")], "asked again it is stored"


# ---- one change after the other ---------------------------------------------------------------------------------------------------------

def _come(agent, clock):
    """The helper, started again from its record, makes one call and takes the next key it is told of. The answer's status."""
    agent.side = signed.SignedWay(agent.way, *agent.side.doors, key=agent.side.key, grant=agent.side.grant, clock=clock)
    answer = agent.call()
    coming = next_key.read(answer.next_key, clock.now)
    if coming:
        agent.side.accept(coming.spki)
    return answer.status


def test_an_agent_that_comes_every_6_9_days_is_answered_through_three_changes(here):      # noqa: F811
    app, clock = here
    agent = joined(app, Tab(app, "a"))
    names, begins, statuses, end = [identity.read(app.config).fingerprint], 0, [], clock.now + 27 * DAY
    while clock.now < end:
        visit = clock.now
        statuses.append(_come(agent, clock))
        while clock.now < visit + 6.9 * DAY:              # the server meets each day of change without the agent
            if clock.now >= begins:
                name, begins = _announce(app)
                names.append(name)
            clock.now = min(visit + 6.9 * DAY, begins)
    assert set(statuses) == {200} and len(statuses) == 4 and names.index(agent.side.door) >= 2


@pytest.mark.parametrize("before", [0, DAY])
def test_an_agent_away_for_the_whole_announcement_meets_a_stranger(here, before):      # noqa: F811
    app, clock = here
    agent = joined(app, Tab(app, "a"))
    agent.call()
    clock.on(before)
    clock.now = _announce(app)[1] + 1
    sent = len(agent.way.seen)
    with pytest.raises(signed.WrongKey):
        _come(agent, clock)
    assert len(agent.way.seen) == sent + 1, "the open hello, and nothing after it"
    assert store.read(app.config)["grants"][agent.side.grant]["ended_by"] == "unused"


def test_a_certificate_of_the_first_key_passes_under_the_fourth(real, tmp_path):      # noqa: F811
    served, clock = real
    cert, _ = allowed_agent(served, tmp_path)
    shown = [_shown(served)]
    for _ in range(3):
        begins = _announce(served.app)[1]
        while clock.now < begins:
            clock.now = min(begins, clock.now + 4 * DAY)
            assert served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400, "let in, and told that this is no request"
        shown.append(_shown(served))
    assert len(set(shown)) == 4


def test_new_key_in_the_middle_of_an_announcement_drops_the_announced_one(here):      # noqa: F811
    app, clock = here
    agent = joined(app, Tab(app, "a"))
    announced, begins = _announce(app)
    _come(agent, clock)
    clock.on(DAY)
    name = _now(app).fingerprint
    assert key_change.announced(app.config) is None
    clock.now = begins + 1
    assert identity.read(app.config).fingerprint == name != announced and _files(app) == {f"{name}.key", f"{name}.crt"}
    with pytest.raises(signed.WrongKey):
        _come(agent, clock)
    assert _announce(app)[0] not in (announced, name)
