"""The list of data folders and the settings of the site are saved into one file: each is saved whatever the other is waiting for.
Whatever a change of the list needs to know of the folders is asked before the file is held."""
import ast
import builtins
import contextlib
import json
import os
import pathlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from annzarro.server import atomic_store
from annzarro.server.admin import data_roots, overlay
from annzarro.tests.server.admin_helpers import ADMIN, login, make_app, unsafe_headers

ROOTS, POLICY = "/api/v1/admin/data-roots", "/api/v1/admin/policy"
#: a setting of the site, and what an administrator makes of it
KEY, VALUE = "feature.remote_stores", {"mode": "off", "allowlist": []}
LOOKS = [(os, name) for name in ("stat", "lstat", "listdir", "scandir", "readlink")] + [(builtins, "open")]
SOON_S = 4          # a third of what a change waits for the file


def by_hand(path, change):
    """The file changed by somebody else."""
    with atomic_store.locked(path):
        data = atomic_store.read_json(path, {"version": 1})
        change(data)
        atomic_store.write_json(path, data)


class World:
    """``one``, ``two`` and ``three`` below a folder an administrator may add from."""

    def __init__(self, app, places):
        self.app, self.config, self.places = app, app.config, places
        self.data = os.path.realpath(app.config["data_dir"])
        for name in ("one", "two", "three"):
            (places / name).mkdir(parents=True)
        self.config["admin_data_roots"], self.config["allowed_dirs"] = [str(places)], []
        self.client = login(app, ADMIN)

    def at(self, name):
        return str(self.places / name)

    def lists(self, *names):
        """The list as it is, written by hand."""
        self.file = overlay.path(self.config)
        by_hand(self.file, lambda data: data.update(data_roots=[{"path": self.at(name)} for name in names]))

    def listed(self):
        return [os.path.basename(root["path"]) for root in self.stored().get("data_roots", [])]

    def stored(self):
        with open(overlay.path(self.config), encoding="utf-8") as handle:
            return json.load(handle)

    def send(self, method, url, body):
        return self.client.open(url, method=method, json=body, headers=unsafe_headers(self.client))


@pytest.fixture
def world(tmp_path):
    return World(make_app(tmp_path), tmp_path / "places")


def on_each_look(monkeypatch, below, do):
    """``do(path)`` before each look at a path below ``below``."""
    for module, name in LOOKS:
        def looked(path=".", *args, _look=getattr(module, name), **kwargs):
            if isinstance(path, (str, os.PathLike)) and (os.fspath(path) + os.sep).startswith(str(below) + os.sep):
                do(os.fspath(path))
            return _look(path, *args, **kwargs)
        monkeypatch.setattr(module, name, looked)


CHANGES = {"taken off": ("DELETE", ["one", "two"], "two"), "added": ("POST", ["one"], "two")}


@pytest.mark.parametrize("waits", [True, False], ids=["while it is changed", "after it was changed"])
@pytest.mark.parametrize("change", CHANGES)
def test_a_setting_is_saved_while_the_list_of_data_folders_is_changed(world, monkeypatch, change, waits):
    (method, before, name), key, value = CHANGES[change], KEY, VALUE
    world.lists(*before)
    reached, go_on = threading.Event(), threading.Event()

    def look(path):
        reached.set()
        go_on.wait(60)
    if waits:
        on_each_look(monkeypatch, world.places / "one", look)
    with ThreadPoolExecutor(2) as threads:
        try:
            changing = threads.submit(world.send, method, ROOTS, {"path": world.at(name)})
            assert reached.wait(20) if waits else changing.result(20)
            began = time.monotonic()
            saved = world.send("PUT", POLICY, {key: value})
            assert world.stored().get("policy", {}).get(key) == value, (saved.status_code, saved.get_data())
            assert saved.status_code == 200 and time.monotonic() - began < SOON_S
            assert changing.done() is not waits
        finally:
            go_on.set()
        assert changing.result(30).status_code == (200 if method == "DELETE" else 201)
    assert world.listed() == (["one"] if method == "DELETE" else ["one", "two"])
    assert world.stored()["policy"].get(key) == value


@pytest.fixture
def watched(world, monkeypatch):
    """Every look at a data folder that is made while the file is held."""
    held, found, locked = threading.local(), [], atomic_store.locked

    @contextlib.contextmanager
    def noted(path, *args, **kwargs):
        ours = os.path.basename(str(path)) == overlay.FILE_NAME
        with locked(path, *args, **kwargs):
            held.depth = getattr(held, "depth", 0) + ours
            try:
                yield
            finally:
                held.depth -= ours
    monkeypatch.setattr(atomic_store, "locked", noted)

    def look(path):
        if getattr(held, "depth", 0):
            found.append(path)
    for folder in (world.places, world.data):
        on_each_look(monkeypatch, folder, look)
    return found


WRITERS = {
    "a setting is changed": lambda w: w.send("PUT", POLICY, {KEY: VALUE}),
    "a folder is added": lambda w: w.send("POST", ROOTS, {"path": w.at("two")}),
    "a folder that is on the list is added": lambda w: w.send("POST", ROOTS, {"path": w.at("one")}),
    "a folder is taken off": lambda w: w.send("DELETE", ROOTS, {"path": w.at("one")}),
    "a folder that is not on the list is taken off": lambda w: w.send("DELETE", ROOTS, {"path": w.at("two")}),
}


@pytest.mark.parametrize("writer", WRITERS)
def test_no_data_folder_is_looked_at_while_the_file_is_held(world, watched, writer):
    world.lists("one")
    WRITERS[writer](world)
    assert watched == []


def test_the_writers_of_the_file_are_those_that_are_tried_here():
    """Whoever writes it anew gets a line in WRITERS; who only asks where it lies is named here too, for the path is what a writer needs."""
    server, uses = pathlib.Path(overlay.__file__).parents[1], {"update": set(), "path": set()}
    for file in server.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "overlay" and node.attr in uses:
                uses[node.attr].add(file.relative_to(server).as_posix())
            assert not (isinstance(node, ast.ImportFrom) and (node.module or "").endswith("overlay")), file
    assert uses == {"update": {"admin/data_roots.py", "admin/settings.py"},
                    "path": {"access.py", "admin/settings.py"}}


def meanwhile(world, monkeypatch, *names):
    """Somebody else adds the next of ``names`` each time a folder was looked at and the file is not held yet."""
    update, left = overlay.update, list(names)

    def later(config, mutate):
        if left:
            name = left.pop(0)
            by_hand(world.file, lambda data: data["data_roots"].append({"path": world.at(name)}))
        return update(config, mutate)
    monkeypatch.setattr(overlay, "update", later)


def test_a_folder_somebody_else_added_meanwhile_is_there_already(world, monkeypatch):
    world.lists("one")
    (world.places / "other name").symlink_to(world.places / "two")
    meanwhile(world, monkeypatch, "other name")
    reply = world.send("POST", ROOTS, {"path": world.at("two")})
    assert (reply.status_code, reply.get_json()["reason"]) == (409, "already_allowed")
    assert world.listed() == ["one", "other name"]


def test_the_limit_of_folders_counts_those_that_were_added_meanwhile(world, monkeypatch):
    world.lists("one")
    monkeypatch.setattr(data_roots, "MAX_ADMIN_ROOTS", 2)
    meanwhile(world, monkeypatch, "three")
    reply = world.send("POST", ROOTS, {"path": world.at("two")})
    assert (reply.status_code, reply.get_json()["reason"]) == (409, "too_many")
    assert world.listed() == ["one", "three"]


def test_a_folder_added_meanwhile_by_another_name_is_taken_off_with_it(world, monkeypatch):
    world.lists("one", "two")
    (world.places / "other name").symlink_to(world.places / "two")
    meanwhile(world, monkeypatch, "other name")
    assert world.send("DELETE", ROOTS, {"path": world.at("two")}).status_code == 200
    assert world.listed() == ["one"]


def test_a_list_that_changes_each_time_is_left_as_it_is_and_said_so(world, monkeypatch):
    others = [f"other {n}" for n in range(overlay.TRIES)]
    world.lists("one")
    meanwhile(world, monkeypatch, *others)
    assert world.send("POST", ROOTS, {"path": world.at("two")}).status_code == 503
    assert world.listed() == ["one", *others]
