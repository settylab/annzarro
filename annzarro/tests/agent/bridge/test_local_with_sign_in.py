"""``--local`` against a server with sign-in, which writes no run file: the sentence says so, and keeps "another user's" for that case."""
import json
import os
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

import psutil
import pytest

from annzarro.cli import main
from annzarro.utils import server_record

REPO = Path(__file__).resolve().parents[4]


@pytest.fixture
def state(tmp_path):
    d = tmp_path / "state"
    d.mkdir(mode=0o700)
    (d / "run").mkdir(mode=0o700)
    return d


def _record(state, sign_in):
    """This process's server record (alive and ours), saying whether that server has sign-in."""
    path = server_record.write(state, "127.0.0.1", 1, str(state))
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "sign_in": sign_in}), encoding="utf-8")


def _run(capsys, state, *words):
    rc = main(["agent", *words, "--state-dir", str(state)])
    return rc, capsys.readouterr().err


@pytest.mark.parametrize("extra", [[], ["--instance", "0123456789abcdef"]], ids=["any", "named"])
def test_connect_local_on_a_server_with_sign_in_says_local_does_not_apply(state, capsys, extra):
    _record(state, True)
    rc, err = _run(capsys, state, "connect", "--local", *extra)
    assert rc == 1
    assert "has sign-in, so `--local` does not apply. Use the prompt from its Agents panel." in err
    assert "another user" not in err


def test_unlock_on_a_server_with_sign_in_says_there_is_nothing_to_unlock(state, capsys):
    _record(state, True)
    rc, err = _run(capsys, state, "unlock")
    assert rc == 1 and "has sign-in, so there is nothing to unlock" in err and "another user" not in err


@pytest.mark.parametrize("record", ["none", "sign_in_off", "dead"])
def test_without_a_live_record_of_a_sign_in_server_the_sentence_is_the_other_users(state, capsys, record):
    if record != "none":
        _record(state, record == "dead")
    if record == "dead":
        path = server_record.record_path(state)
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait(30)
        path.write_text(path.read_text(encoding="utf-8").replace(f'"pid": {os.getpid()}', f'"pid": {gone.pid}'), encoding="utf-8")
    rc, err = _run(capsys, state, "connect", "--local")
    assert rc == 1 and "started by another user" in err and "sign-in" not in err


@pytest.mark.parametrize("how", ["start", "serve"])
def test_a_running_server_with_sign_in_is_what_the_bridge_reads(tmp_path, capsys, how):
    """End to end, for ``annzarro start`` and for ``annzarro serve`` (gunicorn, the hosted shape): the bridge says why ``--local``
    does not apply, and a stopped server leaves nothing that still says so."""
    if how == "serve":
        pytest.importorskip("gunicorn")
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    (tmp_path / "data").mkdir()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_AGENT_CONNECTIONS="1", ANNZARRO_AUTH_ENABLED="true",
               ANNZARRO_SERVER_HOST="127.0.0.1", ANNZARRO_SERVER_PORT=str(port), ANNZARRO_SERVER_DATA_DIR=str(tmp_path / "data"),
               ANNZARRO_EXIT_WITH_PARENT=str(os.getpid()), ANNZARRO_HEADLESS="1", PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
    env.pop("ANNZARRO_AUTH_DISABLED", None)
    env.pop("ANNZARRO_CONFIG", None)
    words = ["serve"] if how == "serve" else ["start", "--no-browser"]
    log = tmp_path / "server.log"
    with open(log, "wb") as out:
        proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", *words], env=env, cwd=REPO, stdout=out,
                                stderr=subprocess.STDOUT)
    try:
        for _ in range(240):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/config", timeout=1)
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                try:
                    proc.wait(timeout=0.5)
                    pytest.fail("server exited at start: " + log.read_text(encoding="utf-8")[-2000:])
                except subprocess.TimeoutExpired:
                    pass
        else:
            pytest.fail("server did not start")
        record = server_record.read(home, server_record.SERVE_FILE if how == "serve" else server_record.FILE)
        server = psutil.Process(record["pid"])         # in a virtual environment on Windows ``proc`` only starts it, and ends first
        rc, err = _run(capsys, home, "connect", "--local")
        assert rc == 1 and "has sign-in, so `--local` does not apply" in err, err + log.read_text(encoding="utf-8")[-2000:]
        rc, err = _run(capsys, home, "unlock")
        assert rc == 1 and "there is nothing to unlock" in err, err
    finally:
        proc.terminate()
        proc.wait(30)
    assert not psutil.wait_procs([server], timeout=30)[1], "the server goes on"
    rc, err = _run(capsys, home, "connect", "--local")
    assert rc == 1 and "sign-in" not in err, "a stopped server's record is gone or is not believed: " + err
