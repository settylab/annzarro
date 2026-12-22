"""AnnZarro and the helper on Windows, as far as another system can show it: without the calls Python lacks there, and with access lists for modes."""
import json
import os
import subprocess

import pytest

from annzarro.agent.bridge import app, local, records
from annzarro.server.agent import identity, owner
from annzarro.tests.agent.bridge import prompt_world as world
from annzarro.tests.agent.bridge import winlike
from annzarro.utils import private_files, windows_access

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


def test_two_programs_that_change_one_file_lose_nothing(tmp_path):
    count = ("import sys; from annzarro.server import atomic_store\n"
             "for _ in range(200): atomic_store.update_json(sys.argv[1], lambda d: d.update(n=d['n'] + 1), {'n': 0})")
    python, path = winlike.python(tmp_path), tmp_path / "n.json"
    both = [subprocess.Popen([python, "-c", count, str(path)], env={**os.environ, "PYTHONPATH": world.REPO}) for _ in range(2)]
    assert [one.wait(60) for one in both] == [0, 0] and json.loads(path.read_text()) == {"n": 400}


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
        with pytest.raises(records.RecordError, match="is open to other accounts of this computer .* Run `icacls "):
            files.connection()
    lists.clear()
    lists["agents"] = OPEN
    with pytest.raises(records.RecordError, match="Run `icacls "), files.hold():
        pass
    lists["run"] = OPEN
    (tmp_path / "run").mkdir()
    with pytest.raises(local.NotClosed, match="Run `icacls "):
        local.read_run_file(str(tmp_path))
