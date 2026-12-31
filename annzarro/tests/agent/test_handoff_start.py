"""``panel-sets open --start``: the one-dataset server it starts, against the real server and its real confinement."""
import json
import os
import stat
import urllib.error
import urllib.request

import pytest

from annzarro.agent import handoff
from annzarro.cli import main
from annzarro.headless.recipe import view_from_link
from annzarro.tests.agent.test_handoff import config_for, free_port, set_file
from annzarro.tests.core.panel_sets_store import KINDS, ZARR3, make_store


def get(port, route, **query):
    from urllib.parse import urlencode
    url = f"http://127.0.0.1:{port}{route}" + ("?" + urlencode(query) if query else "")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=20) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"null")
        except ValueError:
            return exc.code, None


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("ANNZARRO_EXIT_WITH_PARENT", str(os.getpid()))      # a killed pytest leaves no server behind
    monkeypatch.setenv("ANNZARRO_HEADLESS", "1")
    yield


@pytest.fixture
def started(request, tmp_path, monkeypatch):
    """``(dataset, sibling, result)``: ``open --start`` run against a dataset that has a sibling store in its folder."""
    dataset = make_store(request.param, tmp_path, name="mine")
    sibling = make_store(request.param, tmp_path, name="neighbour")
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    cfg = config_for(tmp_path)
    import subprocess
    real_run, commands = subprocess.run, []
    monkeypatch.setattr(subprocess, "run", lambda command, *a, **k: commands.append(command) or real_run(command, *a, **k))
    result = handoff.open(dataset, set_file(tmp_path), start=True, config_path=cfg)
    monkeypatch.setattr(subprocess, "run", real_run)
    assert len(commands) == 1 and commands[0][commands[0].index("--idle-stop") + 1] == "120"      # a start is one command, with its stop
    assert commands[0][commands[0].index("--host") + 1] == "127.0.0.1" and "--detach" in commands[0]
    folder = handoff._folder(handoff._real(dataset))
    try:
        yield dataset, sibling, result, opened, folder, cfg
    finally:
        main(["stop", "--state-dir", folder])


@pytest.mark.parametrize("started", KINDS, indirect=True)
def test_start_serves_that_one_dataset_and_says_what_it_is(started, tmp_path):
    dataset, sibling, result, opened, folder, _ = started
    assert result["server"] == "started" and result["browser_opened"] is True and len(opened) == 1 and opened[0].startswith("file://")  # the file (L21)
    port = int(result["url"].split(":")[2].split("/")[0])
    assert result["note"] == (f"Started AnnZarro on 127.0.0.1:{port} for this one dataset. It has no sign-in: other users of this "
                              "machine can open it and see the dataset. It stops after 2 hours without use, or now with: "
                              f"annzarro stop --state-dir {folder}")
    name = os.path.basename(dataset)
    assert view_from_link(result["url"])[0] == name                         # the link names the one link, no path of this machine
    assert str(tmp_path) not in result["url"]
    # the data directory: a private folder with one link to the dataset
    data = os.path.join(folder, "data")
    assert os.listdir(data) == [name] and os.path.islink(os.path.join(data, name))
    assert os.path.realpath(os.path.join(data, name)) == os.path.realpath(dataset)
    for path in (folder, data):
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o700
    # the listing the server gives has exactly one entry, and the one it serves opens
    code, listing = get(port, "/api/v1/datasets")
    assert code == 200
    assert [e["rel_path"] for e in listing] == [name]
    stores = get(port, "/api/v1/directories/list", path=data)[1]
    assert stores["directories"] == [] and [z["name"] for z in stores["zarr_stores"]] in ([name], [])
    code, _ = get(port, "/api/v1/data/dataset_structure", dataset_path=name)
    assert code == 200
    # a sibling store in the parent folder is refused, by its path, by a way round it, and as a folder to browse
    for path in (sibling, os.path.join(data, "..", "..", "..", "..", os.path.relpath(sibling, "/")), os.path.dirname(sibling)):
        code, body = get(port, "/api/v1/data/dataset_structure", dataset_path=path)
        assert code == 403 and body["reason"] == "outside_data_dir", path
    assert get(port, "/api/v1/directories/list", path=os.path.dirname(sibling))[0] == 403
    assert get(port, "/api/v1/core/datasets", dir=os.path.dirname(sibling))[0] == 403


@pytest.mark.parametrize("started", ["v2"], indirect=True)
def test_a_second_start_for_the_same_dataset_reuses_the_server(started, tmp_path, monkeypatch):
    dataset, _, first, _, folder, cfg = started
    from annzarro.utils import server_record
    pid = server_record.read(folder)["pid"]
    again = handoff.open(dataset, set_file(tmp_path), start=True, config_path=cfg)
    assert again["server"] == "running" and again["url"].split("/")[2] == first["url"].split("/")[2]
    assert server_record.read(folder)["pid"] == pid
    assert "stops after 2 hours" in again["note"] and "no sign-in" in again["note"]
    # not started, but asked: the same server is found, nothing new starts
    assert handoff.open(dataset, set_file(tmp_path), config_path=cfg)["server"] == "running"


@pytest.mark.parametrize("started", ["v2"], indirect=True)
def test_stop_ends_it_and_removes_its_record(started):
    _, _, result, _, folder, _ = started
    from annzarro.utils import server_record
    port = int(result["url"].split(":")[2].split("/")[0])
    assert main(["stop", "--state-dir", folder]) == 0
    assert not handoff._healthy("127.0.0.1", port) and server_record.read(folder) is None


def test_the_started_server_takes_nothing_wider_from_your_configuration_or_environment(tmp_path, monkeypatch):
    """No sign-in means no inheritance: the limits are set in the environment the server starts with, which ranks above every file."""
    from annzarro.cli import load_config
    dataset = make_store("v2", tmp_path, name="mine")
    real = handoff._real(dataset)
    mine = tmp_path / "xdg" / "annzarro"
    mine.mkdir(parents=True)
    (mine / "config.yaml").write_text(
        f"server:\n  arbitrary_paths: admins\n  allowed_dirs: [{tmp_path}]\n  dataset_panel_sets:\n    write: all\n  idle_stop_min: 0\n"
        "agent:\n  connections: true\n")
    system = tmp_path / "system.yaml"          # a site file under /etc, which the started server does read
    system.write_text("agent:\n  connections: true\n")
    from annzarro.utils.config_manager import ConfigManager
    monkeypatch.setattr(ConfigManager, "SYSTEM_CONFIG_PATH", str(system))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("ANNZARRO_SERVER_ARBITRARY_PATHS", "admins")
    monkeypatch.setenv("ANNZARRO_SERVER_DATASET_PANEL_SETS_WRITE", "all")
    wide = load_config(env="production", exit_on_invalid=False)
    assert wide["agent"]["connections"] is True and wide["server"]["arbitrary_paths"] == "admins"      # the control: they do widen it
    assert wide["server"]["dataset_panel_sets"]["write"] == "all" and wide["server"]["allowed_dirs"] == [str(tmp_path)]
    env = handoff._child_environment(real)
    monkeypatch.setattr(os, "environ", dict(env))
    narrow = load_config(env="production", exit_on_invalid=False)
    server = narrow["server"]
    assert server["arbitrary_paths"] == "none" and server["allowed_dirs"] == [real] and server["idle_stop_min"] == 120
    assert narrow["agent"]["connections"] is False
    assert server["dataset_panel_sets"]["write"] != "all"
    assert env["ANNZARRO_SERVER_DATASET_PANEL_SETS_WRITE"] == "off"      # was: left out; the site file's `write: all` then reached it (L19)
    assert server["dataset_panel_sets"]["write"] == "off"


def test_the_folders_are_private_even_when_they_existed_wider(tmp_path):
    dataset = make_store("v2", tmp_path, name="mine")
    folder = handoff._folder(handoff._real(dataset))
    os.makedirs(os.path.join(folder, "data"), mode=0o777)
    os.chmod(folder, 0o777)
    os.chmod(os.path.join(folder, "data"), 0o755)
    for path in (os.path.dirname(folder), folder, os.path.join(folder, "data")):
        handoff._private_folder(path)
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o700


def test_a_folder_that_is_a_link_is_refused(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(handoff.HandoffError, match="not a folder of yours"):
        handoff._private_folder(str(tmp_path / "link"))


def test_a_dataset_path_with_a_comma_is_refused_before_anything_is_made(tmp_path):
    dataset = make_store("v2", tmp_path, name="a,b")
    with pytest.raises(handoff.HandoffError, match="comma"):
        handoff._start(dataset, free_port())
    assert not (tmp_path / "state" / "hand-off").exists()


def test_a_folder_of_someone_else_is_refused(tmp_path, monkeypatch):
    (tmp_path / "theirs").mkdir()
    monkeypatch.setattr(os, "getuid", lambda: os.stat(tmp_path / "theirs").st_uid + 1)
    with pytest.raises(handoff.HandoffError, match="not a folder of yours"):
        handoff._private_folder(str(tmp_path / "theirs"))


def test_a_hand_off_record_counts_only_while_its_link_still_points_at_this_dataset(tmp_path, monkeypatch):
    """Review M2-bridgefix L4: re-point the link inside the hand-off folder and the server is no longer 'running' for it."""
    kind = "v3" if ZARR3 else "v2"      # the record is about the link, not the format: format 3 where zarr reads it
    dataset = make_store(kind, tmp_path, name="mine")
    other = make_store(kind, tmp_path, name="other")
    real = handoff._real(dataset)
    folder = handoff._folder(real)
    data = handoff._data_folder(folder)
    os.makedirs(data, mode=0o700)
    link = os.path.join(data, handoff._link_name(real))
    os.symlink(real, link)
    record = {"port": 4321, "data_dir": data, "host": "127.0.0.1", "pid": os.getpid()}
    monkeypatch.setattr(handoff, "_yours", lambda state_dir: record if state_dir == folder else None)
    found = handoff._running(str(dataset), real)
    assert found and found["port"] == 4321 and found["own"] is False
    os.unlink(link)
    os.symlink(handoff._real(other), link)  # the link now holds another store
    assert handoff._running(str(dataset), real) is None
