"""``agent connect --app`` and ``mcp --connect --app`` (M3-CONTRACT 10.4): the endpoint file says which state directory, and then
everything is ``--local``'s. Anything wrong with the file is one sentence and nothing is sent."""
import io
import json
import os
import socket
import subprocess
import sys

import pytest

from annzarro.agent.bridge import app, local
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
    path.write_text(json.dumps(record), encoding="utf-8")
    os.chmod(path, mode)
    return path


def test_the_app_is_found_when_the_directory_of_its_endpoint_file_can_be_read_by_others(stub, state, home):
    """``~/.annzarro`` is 0755 on most installs: the endpoint file holds no secret and is 0600 itself."""
    (home / ".annzarro").mkdir(mode=0o755, exist_ok=True)
    os.chmod(home / ".annzarro", 0o755)
    write_run(state, stub)
    _endpoint(home, state)
    run = app.read_endpoint()
    assert (run.instance, run.entrance, app.state_dir_of(run)) == (INSTANCE, stub.address, str(state))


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
        _endpoint(home, state).write_text("{", encoding="utf-8")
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
    write_run(state, stub, entrance="https://192.0.2.1:9")
    _endpoint(home, state)
    assert main(["agent", "connect", "--app"]) == 1
    assert "does not trust" in capsys.readouterr().err
    assert stub.requests == []


def test_the_instance_may_be_given_as_a_prefix(stub, state, home):
    write_run(state, stub)
    _endpoint(home, state)
    assert app.read_endpoint(INSTANCE[:8]).instance == INSTANCE


@pytest.mark.parametrize("extra", [["--local"], ["http://127.0.0.1:1"]])
def test_app_takes_no_address_and_not_local(home, capsys, extra):
    assert main(["agent", "connect", "--app", *extra]) == 2
    assert "--app" in capsys.readouterr().err


def test_mcp_connect_app_with_no_app_says_the_sentence(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["mcp", "--connect", "--app"]) == 1
    assert SENTENCE in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["mcp", "--connect"], ["mcp", "--connect", "http://127.0.0.1:1", "--app"]])
def test_mcp_connect_takes_an_address_or_app_and_one_of_them(home, argv):
    assert main(argv) == 2


@pytest.mark.parametrize("host,said", [("node01", "This AnnZarro was started on node01. Run the agent there"), (None, SENTENCE)])
def test_an_endpoint_whose_process_is_not_here_names_the_computer_it_is_from(stub, state, home, host, said):
    """A home folder may be shared by computers. After a restart of this one the file it left names this very computer."""
    write_run(state, stub)
    _endpoint(home, state, pid=_dead_pid(), host=host or socket.gethostname())
    with pytest.raises(local.LocalError) as refused:
        app.read_endpoint()
    assert str(refused.value).startswith(said) and stub.requests == []
