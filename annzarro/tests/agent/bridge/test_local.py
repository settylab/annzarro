"""``agent connect --local`` and ``agent unlock``: the client half of amendment 4's two-way proof."""
import json
import os
import stat

import pytest

from annzarro.agent.bridge import connect, local, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import INSTANCE, OTHER_INSTANCE, SECRET, StubAnnZarro


def write_run(state, stub, secret=SECRET, instance=INSTANCE, pid=None, mode=0o600, dir_mode=0o700, url=None):
    run = state / "run"
    run.mkdir(parents=True, exist_ok=True)
    os.chmod(run, dir_mode)
    path = run / f"agent-{instance}.json"
    path.write_text(json.dumps({"instance": instance, "url": url or f"http://127.0.0.1:{stub.port}", "port": stub.port,
                                "pid": os.getpid() if pid is None else pid, "started": "2030-01-01T00:00:00Z",
                                "secret": secret.hex()}))
    os.chmod(path, mode)
    return path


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


def test_a_run_file_naming_a_remote_url_is_talked_to_on_loopback_only(stub, state):
    write_run(state, stub, url="https://lab.example.org/annzarro")
    run = local.read_run_file(str(state))
    assert run.url == f"http://127.0.0.1:{stub.port}"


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
