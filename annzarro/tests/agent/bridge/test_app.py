"""``agent connect --app`` and ``mcp --connect --app`` (M3-CONTRACT 10.4): the endpoint file says which state directory, and then
everything is ``--local``'s. Anything wrong with the file is one sentence and nothing is sent."""
import io
import json
import os
import subprocess
import sys

import pytest

from annzarro.agent.bridge import app, local, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import INSTANCE, OTHER_INSTANCE, StubAnnZarro, write_run

SENTENCE = "The AnnZarro app is not running, or it was started by another user."


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir(mode=0o700)
    (path / ".annzarro").mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("ANNZARRO_AGENT_HOME", raising=False)
    return path


@pytest.fixture
def state(tmp_path):
    d = tmp_path / "state"
    d.mkdir(mode=0o700)
    return d


def _endpoint(home, state, mode=0o600, **over):
    record = {"instance": INSTANCE, "state_dir": str(state), "pid": os.getpid(), "started": "2030-01-01T00:00:00+00:00", **over}
    path = home / ".annzarro" / "agent-endpoint.json"
    path.write_text(json.dumps(record))
    os.chmod(path, mode)
    return path


def test_connect_app_pairs_through_the_run_file_of_the_apps_state_directory(stub, state, home, capsys):
    write_run(state, stub)
    _endpoint(home, state)
    assert main(["agent", "connect", "--app", "--name", "Claude"]) == 0
    assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/connect"]
    record = tokens.load(INSTANCE)
    assert record["token"] == stub.token and record["url"] == f"http://127.0.0.1:{stub.port}"
    assert stub.token not in capsys.readouterr().out


def test_the_app_is_found_when_the_directory_of_its_endpoint_file_can_be_read_by_others(stub, state, home):
    """``~/.annzarro`` is 0755 on most installs: the endpoint file holds no secret and is 0600 itself."""
    (home / ".annzarro").mkdir(mode=0o755, exist_ok=True)
    os.chmod(home / ".annzarro", 0o755)
    write_run(state, stub)
    _endpoint(home, state)
    assert main(["agent", "connect", "--app", "--name", "Claude"]) == 0


def _dead_pid():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


@pytest.mark.parametrize("why", ["no file", "mode 0644", "open directory", "dead pid", "no run file", "not json", "other instance"])
def test_anything_wrong_with_the_endpoint_file_says_one_sentence_and_sends_nothing(stub, state, home, capsys, why):
    if why != "no run file":
        write_run(state, stub)
    argv = ["agent", "connect", "--app"]
    if why == "mode 0644":
        _endpoint(home, state, mode=0o644)
    elif why == "dead pid":
        _endpoint(home, state, pid=_dead_pid())
    elif why == "not json":
        _endpoint(home, state).write_text("{")
    elif why != "no file":
        _endpoint(home, state)
    if why == "open directory":
        os.chmod(home / ".annzarro", 0o775)
    if why == "other instance":
        argv += ["--instance", OTHER_INSTANCE]
    assert main(argv) == 1
    assert SENTENCE in capsys.readouterr().err
    assert stub.requests == []


def test_a_file_of_another_user_is_not_read(stub, state, home, monkeypatch):
    write_run(state, stub)
    _endpoint(home, state)
    real = os.getuid()
    monkeypatch.setattr(app.os, "getuid", lambda: real + 1)
    with pytest.raises(local.LocalError, match="not running, or it was started by another user"):
        app.read_endpoint()
    assert stub.requests == []


def test_a_run_file_that_names_a_host_beyond_loopback_gets_nothing_through_app(stub, state, home, capsys):
    path = write_run(state, stub)
    run = state / "run" / f"agent-{INSTANCE}.json"
    data = json.loads(run.read_text())
    run.write_text(json.dumps({**data, "url": f"http://192.0.2.1:{stub.port}"}))
    _endpoint(home, state)
    assert main(["agent", "connect", "--app"]) == 1
    assert "does not trust" in capsys.readouterr().err
    assert stub.requests == []


def test_the_instance_may_be_given_as_a_prefix(stub, state, home):
    write_run(state, stub)
    _endpoint(home, state)
    assert main(["agent", "connect", "--app", "--instance", INSTANCE[:8]]) == 0


@pytest.mark.parametrize("extra", [["--local"], ["--code-stdin"], ["--code-file"], ["http://127.0.0.1:1"]])
def test_app_takes_no_address_no_code_and_not_local(home, capsys, extra):
    assert main(["agent", "connect", "--app", *extra]) == 2
    assert "--app" in capsys.readouterr().err


def _rpc(monkeypatch, *argv):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"jsonrpc":"2.0","id":1,"method":"ping"}\n'))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    code = main(list(argv))
    return code, [json.loads(line) for line in out.getvalue().splitlines()]


def test_mcp_connect_app_uses_the_saved_connection_over_the_run_files_address(stub, state, home, monkeypatch):
    write_run(state, stub)
    _endpoint(home, state)
    tokens.save({"url": "http://127.0.0.1:1", "instance": INSTANCE, "pin": None, "ca": None, "token": stub.token, "grant": "g1",
                 "name": "Claude"})       # the address of an earlier start: the run file's is dialled
    code, replies = _rpc(monkeypatch, "mcp", "--connect", "--app")
    assert code == 0 and replies and "error" not in replies[0], replies
    assert stub.paths() == ["/api/v1/agent/local/hello", "/mcp"]


def test_mcp_connect_app_without_a_saved_connection_asks_to_be_allowed_first(stub, state, home, monkeypatch):
    write_run(state, stub)
    _endpoint(home, state)
    code, _ = _rpc(monkeypatch, "mcp", "--connect", "--app")
    assert code == 0 and tokens.load(INSTANCE)["token"] == stub.token
    assert "/api/v1/agent/local/connect" in stub.paths()


def test_mcp_connect_app_with_no_app_says_the_sentence(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["mcp", "--connect", "--app"]) == 1
    assert SENTENCE in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["mcp", "--connect"], ["mcp", "--connect", "http://127.0.0.1:1", "--app"]])
def test_mcp_connect_takes_an_address_or_app_and_one_of_them(home, argv):
    assert main(argv) == 2
