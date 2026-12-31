"""Whether the process a run file or the endpoint file names still runs (review of the desktop lane, H1): asked without a signal, since on
Windows ``os.kill(pid, 0)`` terminates the process, and a PID that was reused since the record was written is not the writer's."""
import json
import os

import pytest

from annzarro.agent.bridge import local
from annzarro.server.agent import desktop, owner
from annzarro.utils import process

LONG_AGO = "2001-01-01T00:00:00+00:00"      # no process of this boot was there to write it
LATER = "2100-01-01T00:00:00+00:00"
INSTANCE, OTHER = "0" * 32, "1" * 32


@pytest.fixture(autouse=True)
def no_signals(monkeypatch):
    def refuse(pid, sig):
        raise AssertionError(f"os.kill({pid}, {sig}): on Windows that terminates the process")
    monkeypatch.setattr(os, "kill", refuse)


def _run_file(tmp_path, started):
    run = tmp_path / "run"
    run.mkdir(mode=0o700)
    path = run / f"agent-{INSTANCE}.json"
    path.write_text(json.dumps({"instance": INSTANCE, "url": "http://127.0.0.1:1", "port": 1, "pid": os.getppid(), "started": started,
                                "secret": "ab" * 32}), encoding="utf-8")
    path.chmod(0o600)
    return {"state_dir": str(tmp_path)}


@pytest.mark.parametrize("started,held", [(LATER, True), (LONG_AGO, False)])
def test_a_start_holds_the_run_directory_only_while_its_process_runs(tmp_path, started, held):
    (tmp_path / "run").mkdir(mode=0o700)
    (tmp_path / "run" / owner.VIEWS_MARK).write_text(json.dumps({"pid": os.getppid(), "started": started}), encoding="utf-8")
    assert bool(owner.another_start({"state_dir": str(tmp_path)})) is held


@pytest.mark.parametrize("started,held", [(LATER, True), (LONG_AGO, False)])
def test_the_endpoint_file_of_a_reused_pid_is_replaced(tmp_path, monkeypatch, started, held):
    path = tmp_path / ".annzarro" / "agent-endpoint.json"
    path.parent.mkdir(mode=0o700)
    path.write_text(json.dumps({"instance": OTHER, "state_dir": "x", "pid": os.getppid(), "started": started}), encoding="utf-8")
    monkeypatch.setattr(desktop, "endpoint_path", lambda: path)
    assert bool(desktop.write_endpoint(INSTANCE, str(tmp_path))) is held
    assert json.loads(path.read_text(encoding="utf-8"))["instance"] == (OTHER if held else INSTANCE)


def test_the_bridge_dials_no_run_file_of_a_reused_pid(tmp_path):
    _run_file(tmp_path, LONG_AGO)
    with pytest.raises(local.LocalError):
        local.read_run_file(str(tmp_path), INSTANCE)


def test_a_pid_that_runs_nothing_is_not_alive(tmp_path):
    assert process.alive(2 ** 22 + 12345) is False
    assert process.alive(None) is False and process.alive(-1) is False and process.alive(True) is False and process.alive(os.getpid()) is True
