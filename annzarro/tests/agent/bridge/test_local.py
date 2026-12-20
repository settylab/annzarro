"""``agent connect --local`` and ``agent unlock``: the client half of amendment 4's two-way proof."""
import json
import os
import stat

import pytest

from annzarro.agent.bridge import connect, local, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import INSTANCE, OTHER_INSTANCE, SECRET, StubAnnZarro, write_run


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


@pytest.fixture
def state(tmp_path):
    d = tmp_path / "state"
    d.mkdir(mode=0o700)
    return d


def test_unlock_prints_a_key_after_the_server_proved_itself(stub, state):
    write_run(state, stub)
    data = connect.unlock(str(state))
    assert data["key"] == "K" * 32
    assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/unlock"]


def test_connect_local_saves_a_pending_token(stub, state, tmp_path):
    write_run(state, stub)
    home = tmp_path / "home"
    out = connect.connect_local(str(state), "Claude", home=str(home))
    assert out["status"] == "pending"
    rec = tokens.load(INSTANCE, str(home))
    assert rec["token"] == stub.token and rec["url"] == f"http://127.0.0.1:{stub.port}"
    assert json.loads(stub.requests[-1]["body"])["name"] == "Claude"


def test_a_server_that_copies_the_instance_id_but_lacks_the_secret_gets_nothing_more(stub, state):
    """The guard: the client verifies the server's proof before it sends its own."""
    stub.secret = None  # answers local/hello with a proof made from a wrong key
    write_run(state, stub)
    with pytest.raises(local.LocalError, match="This is not the AnnZarro that wrote the file"):
        connect.unlock(str(state))
    assert stub.paths() == ["/api/v1/agent/local/hello"]  # no client proof was ever sent
    with pytest.raises(local.LocalError, match="not the AnnZarro that wrote the file"):
        connect.connect_local(str(state), "Claude", home=str(state))
    assert "/api/v1/agent/local/connect" not in stub.paths()
    assert not (state / "agents").exists()


@pytest.mark.parametrize("answer", ["none", "refusal", "another instance"])
def test_each_failure_of_the_first_question_has_its_own_sentence(stub, state, answer):
    """Only a good answer of another AnnZarro is "not the AnnZarro that wrote the file"."""
    write_run(state, stub)
    address = f"http://127.0.0.1:{stub.port}"
    said = {"none": f"AnnZarro did not answer at `{address}`. It may be starting or stopping. Try again. Your proof was not sent.",
            "refusal": f"AnnZarro at `{address}` refused the first question (status 404). Its log says why. Your proof was not sent.",
            "another instance": "This is not the AnnZarro that wrote the file. Your proof was not sent."}[answer]
    if answer == "none":
        stub.stop()
    elif answer == "refusal":
        stub.mode = "off"
    else:
        stub.instance = OTHER_INSTANCE
    with pytest.raises(local.LocalError) as failed:
        connect.unlock(str(state))
    assert str(failed.value) == said


def test_a_proof_made_over_another_instance_is_rejected(stub, state):
    stub.proof_instance = OTHER_INSTANCE
    write_run(state, stub)
    with pytest.raises(local.LocalError, match="not the AnnZarro"):
        connect.unlock(str(state))
    assert stub.paths() == ["/api/v1/agent/local/hello"]


def test_an_answer_naming_another_instance_is_rejected(stub, state):
    stub.instance = OTHER_INSTANCE  # same secret, but not the instance the file names
    write_run(state, stub, instance=INSTANCE)
    with pytest.raises(local.LocalError, match="not the AnnZarro"):
        connect.unlock(str(state))
    assert stub.paths() == ["/api/v1/agent/local/hello"]


def test_no_client_proof_without_a_verified_server(stub, state):
    write_run(state, stub)
    session = local.LocalSession(local.read_run_file(str(state)))
    with pytest.raises(local.LocalError):
        session.unlock_key()  # verify_server() was never called
    assert stub.requests == []
    session.close()


def test_the_client_proof_is_single_use_by_the_client_too(stub, state):
    write_run(state, stub)
    session = local.LocalSession(local.read_run_file(str(state)))
    session.verify_server()
    session.unlock_key()
    before = len(stub.requests)
    with pytest.raises(local.LocalError):
        session.connect("x")  # the server nonce was spent
    assert len(stub.requests) == before  # and nothing was sent with it again
    session.close()


def test_a_replayed_client_proof_is_refused_by_the_server(stub, state):
    write_run(state, stub)
    session = local.LocalSession(local.read_run_file(str(state)))
    session.verify_server()
    sn = session.server_nonce
    session.unlock_key()
    # replay the same proof by hand, as an eavesdropper would
    body = {"nonce": sn, "proof": __import__("annzarro.tests.agent.bridge.stub", fromlist=["x"]).client_proof(SECRET, INSTANCE, sn, "unlock")}
    ans = session.conn.request("POST", "/api/v1/agent/local/unlock", json.dumps(body).encode())
    assert ans.status == 403
    session.close()


def test_the_purposes_are_not_interchangeable(stub, state):
    write_run(state, stub)
    session = local.LocalSession(local.read_run_file(str(state)))
    session.verify_server()
    from annzarro.tests.agent.bridge.stub import client_proof
    body = {"nonce": session.server_nonce, "proof": client_proof(SECRET, INSTANCE, session.server_nonce, "unlock"), "name": "x"}
    ans = session.conn.request("POST", "/api/v1/agent/local/connect", json.dumps(body).encode())
    assert ans.status == 403
    session.close()


def test_an_empty_state_directory_says_another_user_and_sends_nothing(stub, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir(mode=0o700)
    for fn in (lambda: connect.unlock(str(empty)), lambda: connect.connect_local(str(empty), "x", home=str(empty))):
        with pytest.raises(local.LocalError, match="started by another user, or its run file cannot be read"):
            fn()
    assert stub.requests == []


def test_a_run_file_open_to_group_or_others_is_refused(stub, state):
    path = write_run(state, stub, mode=0o640)
    with pytest.raises(local.LocalError, match="another user"):
        connect.unlock(str(state))
    os.chmod(path, 0o600)
    os.chmod(state / "run", 0o750)
    with pytest.raises(local.LocalError, match="another user"):
        connect.unlock(str(state))
    assert stub.requests == []


def test_a_run_folder_with_the_group_bit_of_a_shared_disk_is_private(stub, state):
    """New folders there take the setgid bit from the one above them. It lets nobody in."""
    write_run(state, stub)
    (state / "run").chmod(0o2700)
    assert (state / "run").stat().st_mode & 0o7777 == 0o2700
    assert connect.unlock(str(state))["key"] == "K" * 32
    (state / "run").chmod(0o2750)
    with pytest.raises(local.LocalError, match="cannot be read"):
        connect.unlock(str(state))


def test_a_run_file_owned_by_someone_else_is_refused(stub, state, monkeypatch):
    write_run(state, stub)
    monkeypatch.setattr(os, "getuid", lambda: os.stat(state).st_uid + 1)
    with pytest.raises(local.LocalError, match="another user"):
        connect.unlock(str(state))
    assert stub.requests == []


def test_a_file_left_by_a_crash_is_dead(stub, state):
    write_run(state, stub, pid=2 ** 22 + 12345)  # no such process
    with pytest.raises(local.LocalError, match="another user"):
        connect.unlock(str(state))
    assert stub.requests == []


def test_two_live_servers_need_a_name(stub, state):
    write_run(state, stub)
    write_run(state, stub, instance=OTHER_INSTANCE)
    with pytest.raises(local.LocalError, match="--instance"):
        connect.unlock(str(state))
    assert connect.unlock(str(state), instance=INSTANCE)["key"]


def test_a_malformed_run_file_is_refused(stub, state):
    p = write_run(state, stub)
    p.write_text("{not json")
    os.chmod(p, 0o600)
    with pytest.raises(local.LocalError, match="another user"):
        connect.unlock(str(state))


def test_a_run_file_naming_a_remote_url_is_refused_and_nothing_is_substituted(stub, state):
    # M2-CONTRACT 3h item 3c (red-team M1): was "talked to on loopback only" by dialling 127.0.0.1:<port> instead, which is a place for a relay
    write_run(state, stub, url="https://lab.example.org/annzarro")
    with pytest.raises(local.LocalError, match="does not trust"):
        local.read_run_file(str(state))
    assert stub.requests == []


def test_the_local_conversation_never_uses_a_proxy(stub, state, monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    write_run(state, stub)
    assert connect.unlock(str(state))["key"]


def test_cli_local_and_unlock(stub, state, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path / "home"))
    write_run(state, stub)
    assert main(["agent", "unlock", "--state-dir", str(state)]) == 0
    assert "K" * 32 in capsys.readouterr().out
    assert main(["agent", "connect", "--local", "--name", "Claude", "--state-dir", str(state)]) == 0
    out = capsys.readouterr().out
    assert "press Allow" in out and stub.token not in out
    assert stat.S_IMODE((tmp_path / "home" / "agents" / f"{INSTANCE}.json").stat().st_mode) == 0o600


def test_cli_without_a_run_file_fails_with_the_message_and_sends_nothing(stub, tmp_path, capsys):
    empty = tmp_path / "e"
    empty.mkdir(mode=0o700)
    assert main(["agent", "unlock", "--state-dir", str(empty)]) == 1
    assert "started by another user, or its run file cannot be read" in capsys.readouterr().err
    assert stub.requests == []


# ------------------------------------------------------------------------------ --instance by prefix (3c item 5, D4)

SECOND = "b2" + "0" * 30


def two_servers(state):
    a = StubAnnZarro()
    b = StubAnnZarro(instance=SECOND)
    write_run(state, a)
    write_run(state, b, instance=SECOND)
    return a, b


def test_the_full_id_and_an_eight_character_prefix_pick_the_second_of_two_live_servers(state):
    a, b = two_servers(state)
    try:
        assert connect.unlock(str(state), instance=SECOND)["key"]
        assert connect.unlock(str(state), instance=SECOND[:8])["key"]
        assert a.requests == []
        assert connect.connect_local(str(state), "Claude", instance=SECOND[:8], home=str(state))["instance"] == SECOND
        assert all(p.startswith("/api/v1/agent/local/") for p in a.paths()) and a.requests == []
    finally:
        a.stop()
        b.stop()


@pytest.mark.parametrize("given", ["3f9c21ab6d0e4c57a1b2c3d4e5f60718"[:2] + "9" * 6, "cc" * 4, "b2" + "1" * 6])
def test_an_id_of_neither_server_stops_with_the_sentence_and_sends_nothing(state, given):
    a, b = two_servers(state)
    try:
        for fn in (lambda: connect.unlock(str(state), instance=given),
                   lambda: connect.connect_local(str(state), "x", instance=given, home=str(state))):
            with pytest.raises(local.LocalError) as e:
                fn()
            assert str(e.value) == f"No AnnZarro of yours with the instance {given} is running here."
        assert a.requests == [] and b.requests == []
    finally:
        a.stop()
        b.stop()


def test_a_prefix_of_both_servers_is_ambiguous_and_sends_nothing(state):
    a = StubAnnZarro()
    b = StubAnnZarro(instance=INSTANCE[:10] + "f" * 22)
    write_run(state, a)
    write_run(state, b, instance=INSTANCE[:10] + "f" * 22)
    try:
        with pytest.raises(local.LocalError, match="No AnnZarro of yours with the instance 3f9c21ab is running here"):
            connect.unlock(str(state), instance=INSTANCE[:8])
        assert a.requests == [] and b.requests == []
    finally:
        a.stop()
        b.stop()


@pytest.mark.parametrize("bad", ["3f9c21", "xyz12345", "3f" * 17])
def test_an_instance_of_the_wrong_shape_is_refused_before_anything_is_sent(stub, state, bad):
    write_run(state, stub)
    with pytest.raises(ValueError):
        connect.unlock(str(state), instance=bad)
    assert stub.requests == []


def test_cli_unlock_and_connect_local_take_the_prefix(stub, state, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path / "home"))
    write_run(state, stub)
    assert main(["agent", "unlock", "--state-dir", str(state), "--instance", INSTANCE[:8]]) == 0
    assert main(["agent", "connect", "--local", "--state-dir", str(state), "--instance", INSTANCE[:8]]) == 0
    assert main(["agent", "connect", "--local", "--state-dir", str(state), "--instance", "cc" * 4]) == 1
    assert "No AnnZarro of yours with the instance cccccccc is running here." in capsys.readouterr().err


# ------------------------------------------------------------------------- every new connection proves itself again

def test_a_connection_the_server_closed_is_proved_again_before_the_client_proof_goes_out(stub, state):
    write_run(state, stub)
    session = local.LocalSession(local.read_run_file(str(state)))
    session.verify_server()
    session.conn.close()  # as a server that closes after each answer does
    assert session.unlock_key()["key"]
    assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/hello", "/api/v1/agent/local/unlock"]
    session.close()


def test_a_squatter_on_the_port_after_a_close_gets_no_client_proof(stub, state):
    write_run(state, stub)
    session = local.LocalSession(local.read_run_file(str(state)))
    session.verify_server()
    session.conn.close()
    stub.secret = None  # the program now answering holds no secret
    with pytest.raises(local.LocalError, match="not the AnnZarro that wrote the file"):
        session.unlock_key()
    assert "/api/v1/agent/local/unlock" not in stub.paths()
    session.close()
