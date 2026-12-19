"""``agent connect --app`` and ``mcp --connect`` against the desktop app's guarded server (Q73): the server refuses every request
without its per-run ``X-AnnZarro-Token``, so the app writes the token into its owner-only run file and the agent client sends it from
there. The token is never printed, logged or put in a sentence an agent reads."""
import io
import json
import logging
import os
import socket
import stat
import sys

import pytest

from annzarro.agent.bridge import app, connect, local, mcp_stdio, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import INSTANCE, StubAnnZarro, write_run
from annzarro.utils import process
from annzarro.tests.agent.bridge.test_app import _endpoint, home, state  # noqa: F401  (fixtures)

TOKEN = "RUN-TOKEN-" + "q" * 40
HEADER = "X-AnnZarro-Token"


@pytest.fixture
def stub():
    s = StubAnnZarro()
    s.require_token = TOKEN
    yield s
    s.stop()


def test_a_local_agent_connects_to_the_guarded_app_through_the_run_file(stub, state, home, capsys, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    write_run(state, stub, request_token=TOKEN)
    _endpoint(home, state)
    assert main(["agent", "connect", "--app", "--name", "Claude"]) == 0
    assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/connect"]
    assert {r["headers"].get(HEADER) for r in stub.requests} == {TOKEN}
    assert tokens.load(INSTANCE)["token"] == stub.token
    seen = capsys.readouterr()
    assert TOKEN not in seen.out + seen.err + caplog.text
    assert TOKEN not in (home / ".annzarro" / "agents" / f"{INSTANCE}.json").read_text(), "the saved connection must not carry the request token"


def test_without_the_token_in_the_run_file_the_guarded_app_still_refuses(stub, state):  # noqa: F811
    write_run(state, stub)                     # an older app's run file: no request_token
    with pytest.raises(local.LocalError) as refused:
        connect.unlock(str(state))
    assert TOKEN not in str(refused.value)
    assert all(r["headers"].get(HEADER) is None for r in stub.requests)
    assert stub.paths() == ["/api/v1/agent/local/hello"], "nothing past the refused hello is sent"


def test_a_wrong_token_in_the_run_file_is_refused_and_not_echoed(stub, state):  # noqa: F811
    write_run(state, stub, request_token="WRONG-" + "z" * 30)
    with pytest.raises(local.LocalError) as refused:
        connect.unlock(str(state))
    assert "WRONG-" not in str(refused.value) and TOKEN not in str(refused.value)
    assert stub.paths() == ["/api/v1/agent/local/hello"]


def test_a_server_without_the_guard_gets_no_header_when_the_run_file_has_no_token(state):  # noqa: F811
    plain = StubAnnZarro()
    try:
        write_run(state, plain)
        connect.unlock(str(state))
        assert all(HEADER not in r["headers"] for r in plain.requests)
    finally:
        plain.stop()


@pytest.mark.parametrize("bad", ["", "has space", "line\nbreak", "tab\tbed", "é" * 4, "x" * 513, 5, ["a"]])
def test_a_token_that_cannot_be_a_header_value_is_as_if_there_were_none(stub, state, bad):  # noqa: F811
    path = write_run(state, stub, request_token="placeholder")
    record = json.loads(path.read_text())
    record["request_token"] = bad
    path.write_text(json.dumps(record))
    assert local.read_run_file(str(state)).request_token is None


def test_the_run_file_object_never_shows_the_token(stub, state):  # noqa: F811
    write_run(state, stub, request_token=TOKEN)
    run = local.read_run_file(str(state))
    assert run.request_token == TOKEN
    assert TOKEN not in repr(run) and TOKEN not in str(run)


def test_the_token_rides_every_request_of_the_session_not_only_the_first(stub, state):  # noqa: F811
    write_run(state, stub, request_token=TOKEN)
    with local.LocalSession(local.read_run_file(str(state))) as session:
        session.verify_server()
        session.unlock_key()
        session.verify_server()
        assert len(stub.requests) == 3
    assert {r["headers"].get(HEADER) for r in stub.requests} == {TOKEN}


# --- a record from another machine of a shared home (review of Q73) ---------------------------------------------------------------

def test_a_run_file_from_another_machine_is_skipped_and_no_token_is_sent(state):  # noqa: F811
    squatter = StubAnnZarro()                  # any program on the port: it answers, and keeps what it was sent
    try:
        assert process.alive(1, "2030-01-01T00:00:00Z"), "pid 1 stands for an unrelated, older process on this machine"
        write_run(state, squatter, pid=1, request_token=TOKEN, secret=bytes(32), machine="BOOT-ID-OF-NODE-A", host="node01")
        with pytest.raises(local.LocalError) as refused:
            connect.unlock(str(state))
        assert "node01" in str(refused.value) and "run the agent there" in str(refused.value)
        assert TOKEN not in str(refused.value)
        assert squatter.requests == [], "nothing at all is sent to the address of another machine's record"
    finally:
        squatter.stop()


def test_a_run_file_without_a_machine_never_has_its_token_sent(stub, state):  # noqa: F811
    write_run(state, stub, request_token=TOKEN, machine=None)
    assert local.read_run_file(str(state)).request_token is None
    with pytest.raises(local.LocalError):
        connect.unlock(str(state))
    assert all(r["headers"].get(HEADER) is None for r in stub.requests)


def test_an_old_run_file_without_a_machine_is_still_usable_without_a_token(state):  # noqa: F811
    plain = StubAnnZarro()
    try:
        write_run(state, plain, machine=None)
        assert connect.unlock(str(state))
        assert all(HEADER not in r["headers"] for r in plain.requests)
    finally:
        plain.stop()


def test_the_run_file_and_the_endpoint_are_written_with_this_machine(tmp_path):
    from annzarro.server.agent import desktop
    assert process.machine_id() and process.machine_id() == process.machine_id()
    path = tmp_path / "agent-endpoint.json"
    import unittest.mock as mock
    with mock.patch.object(desktop, "endpoint_path", return_value=path):
        assert desktop.write_endpoint(INSTANCE, str(tmp_path)) is None
    written = json.loads(path.read_text())
    assert written["machine"] == process.machine_id() and written["host"] == socket.gethostname()


def test_an_endpoint_from_another_machine_is_skipped_with_its_host_named(stub, state, home):  # noqa: F811
    write_run(state, stub, request_token=TOKEN)
    _endpoint(home, state, machine="BOOT-ID-OF-NODE-A", host="node01")
    with pytest.raises(local.LocalError) as refused:
        app.read_endpoint()
    assert "node01" in str(refused.value) and "run the agent there" in str(refused.value)
    assert stub.requests == []


def test_a_403_on_the_hello_without_a_token_says_to_update_the_app(stub, state):  # noqa: F811
    write_run(state, stub)                     # no token in the file, the app guards
    with pytest.raises(local.LocalError) as refused:
        connect.unlock(str(state))
    assert "update" in str(refused.value).lower() and local.NOT_THE_SERVER not in str(refused.value)


def test_mcp_connect_carries_the_token_on_mcp_itself(stub, state, home):  # noqa: F811
    write_run(state, stub, request_token=TOKEN)
    _endpoint(home, state)
    assert main(["agent", "connect", "--app", "--name", "Claude"]) == 0
    stub.requests.clear()
    out = io.StringIO()
    rpc = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    mcp_stdio.serve(tokens.load(INSTANCE), io.StringIO(rpc + "\n"), out, env={}, state_dir=str(state))
    assert json.loads(out.getvalue()) == {"jsonrpc": "2.0", "id": 1, "result": {"echo": "tools/list"}}
    mcp = [r for r in stub.requests if r["path"] == "/mcp"]
    assert len(mcp) == 1 and mcp[0]["headers"].get(HEADER) == TOKEN


def test_a_host_name_that_changes_does_not_change_the_machine(stub, state, monkeypatch):  # noqa: F811
    """Where Linux has no boot id (macOS), the machine must not follow the host name: a laptop's name changes with the network."""
    def no_boot_id(*a, **k):
        raise OSError("no /proc")
    monkeypatch.setattr(process, "open", no_boot_id, raising=False)
    monkeypatch.setattr(process.sys, "platform", "darwin")
    monkeypatch.setattr(process, "_sysctl", lambda name: "BOOT-SESSION-1", raising=False)
    monkeypatch.setattr(process.socket, "gethostname", lambda: "mac-a.corp.example")
    write_run(state, stub, request_token=TOKEN)
    monkeypatch.setattr(process.socket, "gethostname", lambda: "Mac-A.local")
    assert connect.unlock(str(state))
    assert [r["headers"].get(HEADER) for r in stub.requests if r["headers"].get(HEADER)]  # the token went to the machine's own record


def test_another_boot_session_is_another_machine_and_gets_no_token(state, monkeypatch):  # noqa: F811
    plain = StubAnnZarro()
    try:
        def no_boot_id(*a, **k):
            raise OSError("no /proc")
        monkeypatch.setattr(process, "open", no_boot_id, raising=False)
        monkeypatch.setattr(process.sys, "platform", "darwin")
        monkeypatch.setattr(process, "_sysctl", lambda name: "BOOT-SESSION-1", raising=False)
        write_run(state, plain, request_token=TOKEN)
        monkeypatch.setattr(process, "_sysctl", lambda name: "BOOT-SESSION-2", raising=False)
        with pytest.raises(local.LocalError):
            connect.unlock(str(state))
        assert plain.requests == []
    finally:
        plain.stop()


def test_the_machine_includes_the_network_namespace(monkeypatch):
    if not os.path.exists("/proc/self/ns/net"):
        pytest.skip("no network namespace here")
    first = process.machine_id()
    assert first.endswith(":" + str(os.stat("/proc/self/ns/net").st_ino))
    real = os.stat

    def other_namespace(path, *a, **k):
        if str(path) == "/proc/self/ns/net":
            class S:
                st_ino = 1
            return S()
        return real(path, *a, **k)
    monkeypatch.setattr(process.os, "stat", other_namespace)
    assert process.machine_id().endswith(":1") and process.machine_id() != first


def test_a_foreign_record_does_not_answer_for_another_instance_asked_for(state):  # noqa: F811
    plain = StubAnnZarro()
    try:
        write_run(state, plain, pid=1, machine="BOOT-ID-OF-NODE-A", host="node01")
        with pytest.raises(local.LocalError) as refused:
            local.read_run_file(str(state), "abcdef01")
        assert "abcdef01" in str(refused.value) and "node01" not in str(refused.value)
    finally:
        plain.stop()


def test_a_record_of_this_host_with_another_machine_id_says_the_app_is_not_running_here(stub, state, home):  # noqa: F811
    """After a reboot the record left behind names this very computer: sending the person to "that" computer would be nonsense."""
    write_run(state, stub, request_token=TOKEN, machine="BOOT-ID-BEFORE-THE-REBOOT", host=socket.gethostname())
    _endpoint(home, state, machine="BOOT-ID-BEFORE-THE-REBOOT", host=socket.gethostname())
    for read in (lambda: local.read_run_file(str(state)), app.read_endpoint):
        with pytest.raises(local.LocalError) as refused:
            read()
        assert "not running on this computer" in str(refused.value) and "start it again" in str(refused.value).lower()
        assert "run the agent there" not in str(refused.value)
    assert stub.requests == []


def test_a_mac_python_without_ctypes_falls_back_to_the_host_name(monkeypatch):
    def no_boot_id(*a, **k):
        raise OSError("no /proc")
    monkeypatch.setattr(process, "open", no_boot_id, raising=False)
    monkeypatch.setattr(process.sys, "platform", "darwin")
    monkeypatch.setattr(process.socket, "gethostname", lambda: "mac-a.local")
    monkeypatch.setitem(sys.modules, "ctypes", None)     # as in a Python built without _ctypes: the import raises ImportError
    assert process.machine_id() == "mac-a.local"
