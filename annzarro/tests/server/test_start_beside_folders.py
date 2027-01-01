"""A server starts while a folder it is configured with, or an entry directly in its data directory, is slow to answer beyond any bound: what only
writes to the log has a thread of its own, and the start waits a short time at most for the rest. This moment comes about by itself when a
server is restarted while a mounted folder is gone."""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest
from flask import has_app_context
from flask.globals import app_ctx

import annzarro
from annzarro.server import confinement, server, text_index
from annzarro.server.admin import overlay
from annzarro.server.core import create_app
from annzarro.server.wsgi import create_wsgi_app

ENOUGH = 15         # seconds the disk is silent where nobody lets it go: longer than a start takes
WAITS, REFUSED = "still waits for", "will be refused while the server is shared"
INSIDE = "lies inside the data root"


@pytest.fixture
def disk(tmp_path, monkeypatch):
    """data/gone.zarr leads outside, and whatever asks for its target waits until ``answers`` is set. ``asked``: somebody does; ``late``: nobody let it go in time."""
    target = tmp_path / "elsewhere" / "gone.zarr"
    target.mkdir(parents=True)
    data = tmp_path / "data"
    data.mkdir()
    (data / "gone.zarr").symlink_to(target)

    class Disk:
        answers, asked, late, folder, target = threading.Event(), threading.Event(), [], str(data), ""
    Disk.target = str(target)

    def held(real):
        def ask(path, *args, **kwargs):
            if isinstance(path, str) and path.startswith(Disk.target):
                Disk.asked.set()
                if not Disk.answers.wait(ENOUGH):
                    Disk.late.append(path)
                    Disk.answers.set()          # once is enough to know
            return real(path, *args, **kwargs)
        return ask
    for name in ("lstat", "stat", "listdir", "scandir", "mkdir"):
        monkeypatch.setattr(os, name, held(getattr(os, name)))
    yield Disk
    Disk.answers.set()
    for thread in threading.enumerate():
        if thread.name in ("escaping-links", "beside-the-start"):
            thread.join(10)


def _start(disk, root, way="annzarro start", sign_in=False):
    """The app of a shared server on that data directory."""
    log, users = str(root / "l.log"), str(root / "users.json")
    if way == "gunicorn":
        (root / "hosted.json").write_text(json.dumps({"server": {"data_dir": disk.folder, "log_file": log, "secret_key": "s" * 32, "host": "0.0.0.0"},
                                                      "auth": {"enabled": sign_in, "user_file": users}}))
        return create_wsgi_app(config_path=str(root / "hosted.json"))
    return create_app({"TESTING": True, "data_dir": disk.folder, "log_file": log, "user_file": users, "secret_key": "s" * 32, "host": "0.0.0.0",
                       "auth_enabled": sign_in})


def _log(root):
    return (root / "l.log").read_text().splitlines()


def _said(root, words):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        found = [line for line in _log(root) if words in line]
        if found:
            return found
        time.sleep(0.02)
    raise AssertionError(f"the log never said {words!r}")


@pytest.mark.parametrize("sign_in", [True, False], ids=["with sign-in", "without"])
@pytest.mark.parametrize("way", ["annzarro start", "gunicorn"])
def test_the_server_is_up_while_an_entry_does_not_answer_and_the_warning_comes_later(disk, tmp_path, monkeypatch, way, sign_in):
    monkeypatch.setattr(confinement, "LOOK_SAID_S", 0.2, raising=False)
    app = _start(disk, tmp_path, way, sign_in)
    assert not disk.late, "the start waited for the disk"
    assert app.test_client().get("/api/v1/health").status_code == 200, "the server answers"
    assert disk.asked.wait(10) and not disk.answers.is_set(), "the case: the look waits for the disk"
    waits = _said(tmp_path, WAITS)
    assert len(waits) == 1 and os.path.join(disk.folder, "gone.zarr") in waits[0]
    assert not [line for line in _log(tmp_path) if REFUSED in line], "nothing is said of links before the disk has answered"
    disk.answers.set()
    refused = _said(tmp_path, REFUSED)
    assert len(refused) == 1 and refused[0].endswith(
        "These links in the data directory point outside it and will be refused while the server is shared; add their targets' directories to "
        f"server.allowed_dirs to serve them: gone.zarr -> {disk.target}"), refused


def test_a_look_that_ends_says_nothing_of_waiting(disk, tmp_path, monkeypatch):
    monkeypatch.setattr(confinement, "LOOK_SAID_S", 1, raising=False)
    disk.answers.set()
    _start(disk, tmp_path)
    _said(tmp_path, REFUSED)
    time.sleep(1.5)          # longer than its clock: no event tells that a line does not come
    assert not [line for line in _log(tmp_path) if WAITS in line]


FOLDERS = ["the data directory", "an allowed directory", "a directory data folders may come from", "a data folder added in Admin"]


@pytest.mark.parametrize("sign_in", [True, False], ids=["with sign-in", "without"])
@pytest.mark.parametrize("folder", FOLDERS)
def test_the_server_is_up_while_a_folder_it_is_configured_with_does_not_answer(disk, tmp_path, monkeypatch, folder, sign_in):
    monkeypatch.setattr(confinement, "LOOK_SAID_S", 0.2, raising=False)
    monkeypatch.setattr(confinement, "START_WAIT_S", 0.2, raising=False)
    config = {"TESTING": True, "data_dir": disk.folder, "log_file": str(tmp_path / "l.log"), "user_file": str(tmp_path / "users.json"),
              "secret_key": "s" * 32, "host": "0.0.0.0", "auth_enabled": sign_in}
    if folder == "the data directory":
        config["data_dir"] = disk.target
    elif folder == "an allowed directory":
        config["allowed_dirs"] = [disk.target]
    elif folder == "a directory data folders may come from":
        config["admin_data_roots"] = [disk.target]
    else:
        config["admin_data_roots"] = [os.path.dirname(disk.target)]
        disk.answers.set()          # it is added while its disk still answers
        before = create_app(dict(config))
        overlay.update(before.config, lambda data: data.__setitem__(
            "data_roots", [{"path": disk.target, "added_by": "a", "added_at": "2026-01-01T00:00:00Z"}]))
        for thread in threading.enumerate():
            if thread.name in ("escaping-links", "beside-the-start"):
                thread.join(10)
        disk.answers.clear()
        disk.asked.clear()
    monkeypatch.setattr(server, "_serve_with_waitress", lambda *args, **kwargs: None)          # everything of `annzarro start` but the serving
    server.run_server(config=config)
    assert not disk.late, "the start waited for the folder"
    assert server.get_app_instance().test_client().get("/api/v1/health").status_code == 200, "the server answers"
    assert disk.asked.wait(10) and not disk.answers.is_set(), "the case: something waits for the folder"
    if has_app_context():
        app_ctx.pop()          # run_server pushed it and keeps it


def test_what_the_start_waits_for_still_fails_it(tmp_path):
    def no():
        raise PermissionError("no")
    with pytest.raises(PermissionError):
        confinement.beside_the_start(no, "x")


# -- the real process: `annzarro start` through cli.py, and gunicorn through wsgi.py ---------------------------------------------------------

#: runs a program with every question about the folders named in HELD waiting while the file SWITCH exists
HOLDING = """
import os, runpy, sys, time
import annzarro
print("PROGRAM", annzarro.__file__, flush=True)
held, switch = os.environ["HELD"].split(os.pathsep), os.environ["SWITCH"]
asked = os.stat


def waiting(ask):
    def held_ask(path, *args, **kwargs):
        if isinstance(path, (str, os.PathLike)) and any(os.fspath(path) == h or os.fspath(path).startswith(h + os.sep) for h in held):
            while True:
                try:
                    asked(switch)
                except OSError:
                    break
                time.sleep(0.05)
        return ask(path, *args, **kwargs)
    return held_ask


for name in ("stat", "lstat", "listdir", "scandir", "mkdir"):
    setattr(os, name, waiting(getattr(os, name)))
sys.argv = sys.argv[1:]
runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
"""
#: records a data folder added in Admin, as the server keeps it
ADD = """
import sys
from annzarro.server.admin import overlay
from annzarro.server.wsgi import create_wsgi_app
app = create_wsgi_app(config_path=sys.argv[1])
overlay.update(app.config, lambda data: data.__setitem__("data_roots", [{"path": sys.argv[2], "added_by": "a", "added_at": "2026-01-01T00:00:00Z"}]))
"""
UP_WITHIN = 90          # seconds: far above a start on a loaded machine, and the held folders never answer by themselves
REAL = FOLDERS + ["the data directory and an added folder", "a cache directory set apart", "a panel sets directory set apart"]


@pytest.mark.parametrize("folder", REAL)
@pytest.mark.parametrize("way", ["annzarro start", "gunicorn"])
def test_a_started_server_answers_while_a_configured_folder_does_not(tmp_path, way, folder):
    _started(tmp_path, way, folder)


@pytest.mark.parametrize("way", ["annzarro start", "gunicorn"])
def test_a_start_that_waits_for_the_state_directory_names_it(tmp_path, way):
    _started(tmp_path, way, "the state directory")


def _started(tmp_path, way, folder):
    """One real start while ``folder`` waits: it is up all the same, but for the state directory, which it names and waits for."""
    if way == "gunicorn":
        pytest.importorskip("gunicorn")
    data, other, added, sound, switch = (tmp_path / n for n in ("data", "other", "roots/added", "sound", "switch"))
    for made in (data, other, added, sound / "state"):
        made.mkdir(parents=True)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    # the state directory is the one written below, not one the test run's own environment names
    own = {k: v for k, v in os.environ.items() if k not in ("ANNZARRO_HOME", "ANNZARRO_SERVER_STATE_DIR", "STATE_DIRECTORY", "CACHE_DIRECTORY")}
    served = {"data_dir": str(data), "state_dir": str(sound / "state"), "log_file": str(tmp_path / "l.log"), "secret_key": "s" * 32,
              "host": "127.0.0.1", "port": port,
              "allowed_dirs": [str(sound)]}          # holds the state: a warning that needs every configured folder
    config = tmp_path / "c.json"

    def write():
        config.write_text(json.dumps({"server": served, "auth": {"enabled": False, "user_file": str(sound / "state" / "users.json")}}))
    held = []
    if folder == "an allowed directory":
        served["allowed_dirs"].append(str(other))
        held.append(other)
    elif folder == "a directory data folders may come from":
        served["admin_data_roots"] = [str(other)]
        held.append(other)
    elif "added" in folder:
        served["admin_data_roots"] = [str(added.parent)]
        write()
        subprocess.run([sys.executable, "-c", ADD, str(config), str(added)], env=own, check=True, capture_output=True, timeout=120, cwd=tmp_path)
        held.append(added)
    if "the data directory" in folder:
        held.append(data)
    apart = {"a cache directory set apart": "cache_dir", "a panel sets directory set apart": "panel_sets_dir"}
    if folder in apart:
        served[apart[folder]] = str(other)
        held.append(other)
    elif folder == "the state directory":
        held.append(sound / "state")
    write()
    switch.write_text("")
    run = (["annzarro.cli", "--config", str(config), "start", "--no-browser"] if way == "annzarro start" else
           ["gunicorn", "-c", "python:annzarro.server.gunicorn_config", "--bind", f"127.0.0.1:{port}", "annzarro.server.wsgi:create_wsgi_app()"])
    env = {**own, "HELD": os.pathsep.join(map(str, held)), "SWITCH": str(switch), "ANNZARRO_CONFIG": str(config)}
    out = (tmp_path / "out").open("w")
    process = subprocess.Popen([sys.executable, "-c", HOLDING, *run], env=env, cwd=tmp_path, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)

    def said():
        return (tmp_path / "out").read_text(errors="replace") + ((tmp_path / "l.log").read_text(errors="replace") if (tmp_path / "l.log").exists() else "")
    try:
        end = time.monotonic() + UP_WITHIN
        if folder == "the state directory":
            line = (f"The start still waits for one of the server's own files: the state directory {sound / 'state'}, or a user file or log file "
                    "kept elsewhere. The server does not start without them.")
            while line not in said():
                assert process.poll() is None and time.monotonic() < end, "the line did not come:\n" + said()[-3000:]
                time.sleep(0.1)
            with pytest.raises(OSError):
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=2)
            switch.unlink()
            end = time.monotonic() + UP_WITHIN
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=5) as reply:
                    assert reply.status == 200
                break
            except OSError:
                assert process.poll() is None and time.monotonic() < end, "the server is not up:\n" + said()[-3000:]
                time.sleep(0.1)
        assert f"PROGRAM {annzarro.__file__}" in said()
        if folder == "the state directory":
            return
        # the check of where the state is kept asks no folder set apart for caches or sets, and none added in Admin
        if folder not in apart and folder != "a data folder added in Admin":
            assert INSIDE not in said(), "the case: the check still waits"
        switch.unlink()
        end = time.monotonic() + 30
        while INSIDE not in said():
            assert time.monotonic() < end, "the warning never came:\n" + said()[-3000:]
            time.sleep(0.1)
    finally:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        out.close()


def test_the_description_search_keeps_one_index_once_the_folders_answer(tmp_path, monkeypatch):
    answers = threading.Event()
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(confinement, "START_WAIT_S", 0.2)
    app = create_app({"TESTING": True, "data_dir": str(data), "log_file": str(tmp_path / "l.log"), "user_file": str(tmp_path / "users.json"),
                      "secret_key": "s" * 32, "cache_dir": str(tmp_path / "cache")})
    sound = text_index.crawl_roots

    def held(config):
        answers.wait(ENOUGH)
        return sound(config)
    monkeypatch.setattr(text_index, "crawl_roots", held)
    before = dict(text_index._keepers)
    assert text_index.start_keeper(app, first=600, force=True) is None, "it waited for the folders"
    answers.set()
    for thread in threading.enumerate():
        if thread.name == "beside-the-start":
            thread.join(10)
    keeper = text_index._keepers[str(text_index.index_dir(app.config))]
    try:
        assert set(text_index._keepers) - set(before) == {str(text_index.index_dir(app.config))}
        assert text_index.start_keeper(app, force=True) is keeper
    finally:
        keeper.stop()
