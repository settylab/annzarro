"""AnnZarro and the helper on Windows, as far as another system can show it: without the calls Python lacks there, and with access lists for modes."""
import builtins
import io
import json
import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from annzarro.agent.bridge import app, key_mcp, local, records
from annzarro.server.agent import identity, owner
from annzarro.tests.agent.bridge import prompt_world as world
from annzarro.tests.agent.bridge import winlike
from annzarro.server import atomic_store
from annzarro.utils import file_lock, private_files, server_record, windows_access

OPEN = winlike.descriptor(winlike.ME, (0, winlike.FULL, winlike.ME), (0, winlike.READ, winlike.USERS))


def test_an_agent_connects_and_calls_a_tool(tmp_path):
    started = world.Started(tmp_path, python=winlike.python(tmp_path))            # which runs `agent unlock`, over the run file
    try:
        text = started.prompt()
        asked = started.connect(text)
        started.paste(world.CODE.search(asked.stdout).group())
        assert started.connect(text).returncode == 0
        find = {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_datasets", "arguments": {"query": "\u00c1\u4e2d"}}}
        out = started.helper("mcp", "--connect", started.address, "--name", "Agent A",
                             stdin="".join(json.dumps(m, ensure_ascii=False) + "\n" for m in (world.INITIALIZE, world.INITIALIZED, world.WHOAMI, find)))
        assert out.returncode == 0, out.stderr[-3000:]
        assert ["result" in json.loads(line) for line in out.stdout.splitlines()] == [True] * 3
    finally:
        started.stop()


#: 200 changes of one file; at its end, however it ends, the program says how long one change waited for its turn and how long one took after that
COUNT = """
import sys, time
from annzarro.server import atomic_store
began, done, waited, took = time.monotonic(), 0, 0, 0
def add(d):
    global turn
    turn = time.monotonic()
    d["n"] += 1
try:
    for done in range(1, 201):
        asked, turn = time.monotonic(), None
        try:
            atomic_store.update_json(sys.argv[1], add, {"n": 0})
        finally:
            now = time.monotonic()
            waited, took = max(waited, (turn or now) - asked), max(took, now - (turn or now))
finally:
    print(f"ended at change {done} of 200 after {time.monotonic() - began:.2f} s, longest wait {waited:.2f} s, longest change {took:.2f} s")
"""


def test_two_programs_that_change_one_file_lose_nothing(tmp_path):
    python, path = winlike.python(tmp_path), tmp_path / "n.json"
    both = [subprocess.Popen([python, "-c", COUNT, str(path)], env={**os.environ, "PYTHONPATH": world.REPO}, stdout=subprocess.PIPE, encoding="utf-8")
            for _ in range(2)]
    said = [one.communicate(timeout=60)[0].strip() for one in both]
    warnings.warn("two programs, one file: " + "; ".join(said), stacklevel=1)          # the summary of warnings is in the log of a green run too
    assert [one.returncode for one in both] == [0, 0] and json.loads(path.read_text(encoding="utf-8")) == {"n": 400}


def refuses(monkeypatch, where, name, times):
    """``where.name`` fails ``times`` times as on Windows while another program has the file; returns the calls made."""
    real, calls = getattr(where, name), []

    def call(*args, **more):
        calls.append(args)
        if len(calls) <= times:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(*args, **more)
    monkeypatch.setattr(where, name, call)
    return calls


def test_a_file_another_program_has_open_is_written_and_read_a_moment_later(monkeypatch, tmp_path):
    monkeypatch.setattr(file_lock, "fcntl", None)
    files, path = records.Files("a" * 32, "Agent A", str(tmp_path)), str(tmp_path / "x.json")
    files.folder.mkdir(mode=0o700)
    with monkeypatch.context() as now:
        refuses(now, os, "replace", 2)
        atomic_store.write_json(path, {"a": 1})
    with monkeypatch.context() as now:
        refuses(now, os, "replace", 2)
        files._write("json", b"{}")
    with monkeypatch.context() as now:
        refuses(now, os, "replace", 2)
        assert server_record.write(tmp_path, "127.0.0.1", 1, str(tmp_path))
    with monkeypatch.context() as now:
        refuses(now, builtins, "open", 2)
        assert atomic_store.read_json(path) == {"a": 1}
    with monkeypatch.context() as now:
        refuses(now, Path, "read_bytes", 2)
        assert files._read("json") == b"{}"
    with monkeypatch.context() as now:
        refuses(now, Path, "unlink", 2)
        records._remove(files.path("json"))
    assert files._read("json") is None


def test_a_file_that_stayed_refused_is_asked_for_again_at_the_next_look(monkeypatch, tmp_path):
    path = str(tmp_path / "x.json")
    atomic_store.write_json(path, {"a": 1})
    monkeypatch.setattr(file_lock, "fcntl", None)
    monkeypatch.setattr(file_lock, "BUSY_S", 0, raising=False)
    watched = atomic_store.Watched(path, {})
    refuses(monkeypatch, builtins, "open", 1)
    assert [watched.get(), watched.get()] == [{}, {"a": 1}] and watched.error is None


def test_a_file_that_stays_refused_is_waited_for_once_a_minute(monkeypatch, tmp_path):
    path = str(tmp_path / "x.json")
    atomic_store.write_json(path, {"a": 1})
    monkeypatch.setattr(file_lock, "fcntl", None)
    monkeypatch.setattr(file_lock, "BUSY_S", 0.1)

    def attempts():
        with monkeypatch.context() as now:
            calls = refuses(now, builtins, "open", 1000)
            with pytest.raises(PermissionError):
                atomic_store.read_json(path)
            return len(calls)

    assert attempts() > 1 and [attempts(), attempts()] == [1, 1]
    monkeypatch.setattr(atomic_store, "REFUSED_S", 0, raising=False)
    atomic_store._refused[path] = 0
    assert attempts() > 1, "a minute later"
    monkeypatch.setattr(atomic_store, "REFUSED_S", 60)
    assert attempts() > 1 and atomic_store.read_json(path) == {"a": 1} and attempts() > 1, "it could be read in between"


@pytest.mark.skipif(os.name == "nt", reason="about systems other than Windows")
def test_elsewhere_a_refusal_is_final(monkeypatch, tmp_path):
    calls = refuses(monkeypatch, os, "replace", 1)
    with pytest.raises(PermissionError):
        atomic_store.write_json(str(tmp_path / "x.json"), {})
    assert len(calls) == 1


def test_a_byte_that_is_no_utf_8_is_treated_as_the_system_says(monkeypatch):
    line = json.dumps({"id": 1, "x": "?"}).encode().replace(b"?", b"\xff") + b"\n"
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(line), encoding="ascii", errors="surrogateescape"))
    asked = []
    assert key_mcp.pump(type("Keep", (), {"forward": lambda self, message: asked.append(message)})(), None, io.StringIO()) == 0
    assert [m["id"] for m in asked] == [1]


@pytest.fixture()
def lists(monkeypatch):
    """Windows's access lists by the name of the file or folder; every other one is closed."""
    given = {}
    monkeypatch.delattr(os, "getuid", raising=False)
    monkeypatch.setattr(private_files, "_POSIX", False)
    monkeypatch.setattr(windows_access, "_me", lambda: winlike.ME)
    monkeypatch.setattr(windows_access, "_descriptor", lambda path: given.get(os.path.basename(path), winlike.CLOSED))
    return given


@pytest.mark.parametrize("name", ["run", "agent-identity"])
def test_the_server_makes_no_key_where_others_can_open_the_folder(lists, tmp_path, name):
    config = {"state_dir": str(tmp_path)}
    assert owner.prepare_run_dir(config) is None
    identity.prepare(config, "a" * 32)
    lists[name] = OPEN
    problem = owner.permission_problem(config)
    if name != "run":
        assert problem is None
        with pytest.raises(identity.IdentityError) as error:
            identity.prepare(config, "a" * 32)
        problem = error.value.problem
        assert identity.NEW_KEY in problem
    assert problem.startswith(f"{tmp_path / name} is open to other accounts of this computer ({winlike.USERS})") and problem.fix.startswith("icacls ")
    assert problem.advice.startswith("The command `icacls` is for PowerShell or cmd")


OWN_STATE = "tart AnnZarro with a state directory of your own (ANNZARRO_SERVER_STATE_DIR)"
AS_BEFORE = "Start AnnZarro the way you did before (as administrator, or not). If that does not help, "


@pytest.mark.parametrize("name, advice", [("run", "ove it away: AnnZarro makes a new one at its next start"), ("agent-identity", f"estore it, or {identity.NEW_KEY}"),
                                          (None, OWN_STATE)], ids=["run", "key", "state"])
def test_what_no_command_repairs_has_the_advice_for_its_folder(lists, tmp_path, name, advice):
    config, name = {"state_dir": str(tmp_path)}, name or tmp_path.name
    assert owner.prepare_run_dir(config) is None
    identity.prepare(config, "a" * 32)

    def advised(data):
        lists[name] = data
        problem = owner.permission_problem(config)
        if name == "agent-identity":
            with pytest.raises(identity.IdentityError) as error:
                identity.prepare(config, "a" * 32)
            problem = error.value.problem
        assert problem.fix is None
        return problem.advice

    first = {"run": "M", "agent-identity": "R"}.get(name, "S")
    assert advised(winlike.descriptor("S-1-5-21-1-2-3-1002")) == first + advice
    assert advised(b"") == AS_BEFORE + first.lower() + advice


def test_the_state_folder_may_be_read_and_not_changed_by_others(lists, tmp_path):
    config, name = {"state_dir": str(tmp_path)}, tmp_path.name
    lists[name] = OPEN
    assert owner.permission_problem(config) is None
    app._not_writable_by_others(tmp_path)
    lists[name] = winlike.descriptor(winlike.ME, (0, winlike.FULL, winlike.USERS))
    assert "is open to other accounts" in owner.permission_problem(config)
    with pytest.raises(local.NotClosed, match="Run `icacls "):
        app._not_writable_by_others(tmp_path)


def test_the_helper_uses_no_key_and_no_run_file_that_others_can_open(lists, tmp_path):
    files = records.Files("a" * 32, "Agent A", str(tmp_path))
    with files.hold():
        files._write("json", b"{}")
    for name in ("agents", files.path("json").name):
        lists.clear()
        lists[name] = OPEN
        with pytest.raises(records.RecordError, match="is open to other accounts of this computer .* Run `icacls .*` in PowerShell or cmd, then try again"):
            files.connection()
    lists.clear()
    lists["agents"] = OPEN
    with pytest.raises(records.RecordError, match="Run `icacls "), files.hold():
        pass
    for data, said in ((b"", "Try again the way you did before .as administrator, or not"), (winlike.descriptor(winlike.EVERYONE), "Make it yours alone, then try again")):
        lists["agents"] = data
        with pytest.raises(records.RecordError, match=said):
            files.connection()
    lists["run"] = OPEN
    (tmp_path / "run").mkdir()
    with pytest.raises(local.NotClosed, match="Run `icacls "):
        local.read_run_file(str(tmp_path))
