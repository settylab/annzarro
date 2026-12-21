"""``agent connect --local`` and ``agent unlock``: the client half of amendment 4's two-way proof."""
import os
import socket
import subprocess
import sys

import pytest

from annzarro.agent.bridge import key_local, local
from annzarro.agent.bridge.sentences import CannotConnect
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import INSTANCE, OTHER_INSTANCE, PAGE_PORT, StubAnnZarro, write_run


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
    data = local.unlock(str(state))
    assert data["key"] == "K" * 32
    assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/unlock"]


def test_a_server_that_copies_the_instance_id_but_lacks_the_secret_gets_nothing_more(stub, state):
    """The guard: the client verifies the server's proof before it sends its own."""
    stub.secret = None  # answers local/hello with a proof made from a wrong key
    write_run(state, stub, host=None)
    with pytest.raises(local.LocalError, match="This is not the AnnZarro that wrote the file"):
        local.unlock(str(state))
    assert stub.paths() == ["/api/v1/agent/local/hello"]  # no client proof was ever sent
    with pytest.raises(CannotConnect, match="not the AnnZarro that wrote the file"):
        key_local.connect(local.read_run_file(str(state)), "Claude", home=str(state))
    assert set(stub.paths()) == {"/api/v1/agent/local/hello"} and not (state / "agents").exists()


@pytest.mark.parametrize("answer", ["none", "refusal", "another instance"])
def test_each_failure_of_the_first_question_has_its_own_sentence(stub, state, answer):
    """Only a good answer of another AnnZarro is "not the AnnZarro that wrote the file"."""
    write_run(state, stub)
    address = stub.address
    said = {"none": f"AnnZarro did not answer at `{address}`. It may be starting or stopping. Try again. Your proof was not sent.",
            "refusal": f"AnnZarro at `{address}` refused the first question (status 404). Its log says why. Your proof was not sent.",
            "another instance": "This is not the AnnZarro that wrote the file. Your proof was not sent."}[answer]
    if answer == "none":
        stub.stop()
    elif answer == "refusal":
        stub.off = True
    else:
        stub.instance = OTHER_INSTANCE
    with pytest.raises(local.LocalError) as failed:
        local.unlock(str(state))
    assert str(failed.value) == said


def test_a_proof_made_over_another_instance_is_rejected(stub, state):
    stub.proof_instance = OTHER_INSTANCE
    write_run(state, stub)
    with pytest.raises(local.LocalError, match="not the AnnZarro"):
        local.unlock(str(state))
    assert stub.paths() == ["/api/v1/agent/local/hello"]


def test_an_answer_naming_another_instance_is_rejected(stub, state):
    stub.instance = OTHER_INSTANCE  # same secret, but not the instance the file names
    write_run(state, stub, instance=INSTANCE)
    with pytest.raises(local.LocalError, match="not the AnnZarro"):
        local.unlock(str(state))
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
        session.connect_key("x", "key")  # the server nonce was spent
    assert len(stub.requests) == before  # and nothing was sent with it again
    session.close()


def test_an_empty_state_directory_says_another_user_and_sends_nothing(stub, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir(mode=0o700)
    with pytest.raises(local.LocalError, match="started by another user, or its run file cannot be read"):
        local.unlock(str(empty))
    assert stub.requests == []


def test_a_run_file_open_to_group_or_others_is_refused(stub, state):
    path = write_run(state, stub, mode=0o640)
    with pytest.raises(local.LocalError, match="another user"):
        local.unlock(str(state))
    os.chmod(path, 0o600)
    os.chmod(state / "run", 0o750)
    with pytest.raises(local.LocalError, match="another user"):
        local.unlock(str(state))
    assert stub.requests == []


def test_a_run_folder_with_the_group_bit_of_a_shared_disk_is_private(stub, state):
    """New folders there take the setgid bit from the one above them. It lets nobody in."""
    write_run(state, stub)
    (state / "run").chmod(0o2700)
    assert (state / "run").stat().st_mode & 0o7777 == 0o2700
    assert local.unlock(str(state))["key"] == "K" * 32
    (state / "run").chmod(0o2750)
    with pytest.raises(local.LocalError, match="cannot be read"):
        local.unlock(str(state))


def test_a_run_file_owned_by_someone_else_is_refused(stub, state, monkeypatch):
    write_run(state, stub)
    monkeypatch.setattr(os, "getuid", lambda: os.stat(state).st_uid + 1)
    with pytest.raises(local.LocalError, match="another user"):
        local.unlock(str(state))
    assert stub.requests == []


def test_a_file_left_by_a_crash_is_dead(stub, state):
    write_run(state, stub, pid=2 ** 22 + 12345, host=None)  # no such process
    with pytest.raises(local.LocalError, match="another user"):
        local.unlock(str(state))
    assert stub.requests == []


def test_two_live_servers_need_a_name(stub, state):
    write_run(state, stub)
    write_run(state, stub, instance=OTHER_INSTANCE)
    with pytest.raises(local.LocalError, match="--instance"):
        local.unlock(str(state))
    assert local.unlock(str(state), instance=INSTANCE)["key"]


def test_a_malformed_run_file_is_refused(stub, state):
    p = write_run(state, stub)
    p.write_text("{not json")
    os.chmod(p, 0o600)
    with pytest.raises(local.LocalError, match="another user"):
        local.unlock(str(state))


def test_the_local_conversation_never_uses_a_proxy(stub, state, monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    write_run(state, stub)
    assert local.unlock(str(state))["key"]


def test_cli_unlock_prints_the_key_the_port_it_belongs_to_and_the_tunnel_sentence(stub, state, capsys):
    write_run(state, stub)
    assert main(["agent", "unlock", "--state-dir", str(state), "--instance", INSTANCE[:8]]) == 0
    out = capsys.readouterr().out
    assert "K" * 32 in out and f"This AnnZarro listens on port {PAGE_PORT} of {socket.gethostname()}." in out
    assert "Paste the key only into a page that reaches that port." in out
    assert f"Through an SSH tunnel: the tunnel must end at 127.0.0.1:{PAGE_PORT}; after a restart of AnnZarro, make the tunnel again first." in out
    assert "lock icon" not in out  # no lock icon exists beyond loopback (L23)


@pytest.mark.parametrize("words", [["connect", "--local"], ["unlock"]])
def test_without_an_entrance_the_command_names_the_setting_and_sends_nothing(stub, state, capsys, words):
    write_run(state, stub, entrance=None, server_key=None, host=None)
    assert main(["agent", *words, "--state-dir", str(state)]) == 1
    said = capsys.readouterr().err
    assert "`agent.entrance`" in said and "Nothing was sent." in said and stub.requests == []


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
        assert local.unlock(str(state), instance=SECOND)["key"]
        assert local.unlock(str(state), instance=SECOND[:8])["key"]
        assert a.requests == []
    finally:
        a.stop()
        b.stop()


@pytest.mark.parametrize("given", ["3f9c21ab6d0e4c57a1b2c3d4e5f60718"[:2] + "9" * 6, "cc" * 4, "b2" + "1" * 6])
def test_an_id_of_neither_server_stops_with_the_sentence_and_sends_nothing(state, given):
    a, b = two_servers(state)
    try:
        with pytest.raises(local.LocalError) as e:
            local.unlock(str(state), instance=given)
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
            local.unlock(str(state), instance=INSTANCE[:8])
        assert a.requests == [] and b.requests == []
    finally:
        a.stop()
        b.stop()


@pytest.mark.parametrize("bad", ["3f9c21", "xyz12345", "3f" * 17])
def test_an_instance_of_the_wrong_shape_is_refused_before_anything_is_sent(stub, state, bad):
    write_run(state, stub)
    with pytest.raises(ValueError):
        local.unlock(str(state), instance=bad)
    assert stub.requests == []


# ------------------------------------------------------------------------------------- a home folder that computers share

def _ended():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(30)
    return child.pid


@pytest.mark.parametrize("host,asked,said", [("node01", None, "This AnnZarro was started on node01. Run the agent there, or use the prompt from its Agents panel."),
                                             ("node01", "abcdef01", "No AnnZarro of yours with the instance abcdef01 is running here."),
                                             (None, None, "This AnnZarro was started by another user, or its run file cannot be read.")],
                         ids=["another computer", "another instance is asked for", "this computer"])
def test_a_run_file_whose_process_is_not_here_names_the_computer_it_is_from(stub, state, host, asked, said):
    write_run(state, stub, pid=_ended(), host=host or socket.gethostname())
    with pytest.raises(local.LocalError) as refused:
        local.unlock(str(state), asked)
    assert str(refused.value) == said and stub.requests == []
