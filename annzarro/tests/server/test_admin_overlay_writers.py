"""The list of data folders and the settings of the site are saved into one file: each is saved whatever the other is waiting for.
Whatever a change of the list needs to know of the folders is asked before the file is held."""
import ast
import builtins
import contextlib
import json
import os
import pathlib
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from annzarro import cli
from annzarro.server import atomic_store, share_links, share_policy, share_routes
from annzarro.server.admin import data_roots, overlay
from annzarro.server.policy import agents
from annzarro.tests.server import agent_keys
from annzarro.tests.server.admin_helpers import unsafe_headers
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_rights import Site, by_hand
from annzarro.tests.server.test_share_routes import API, made
from annzarro.tests.server.test_share_switch import listed, read

ROOTS, POLICY = "/api/v1/admin/data-roots", "/api/v1/admin/policy"
LOOKS = [(os, name) for name in ("stat", "lstat", "listdir", "scandir", "readlink")] + [(builtins, "open")]
SOON_S = 4          # a third of what a change waits for the file


class World(Site):
    """A site with a share link, and ``one``, ``two`` and ``three`` below a folder an administrator may add from."""

    def __init__(self, app, places):
        super().__init__(app)
        self.places = places
        for name in ("one", "two", "three"):
            (places / name).mkdir(parents=True)
        self.config["admin_data_roots"], self.config["allowed_dirs"] = [str(places)], []
        self.link, self.jane, _ = self.links()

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
        client = self.root.client
        return client.open(url, method=method, json=body, headers=unsafe_headers(client))


@pytest.fixture
def world(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    return World(app, tmp_path / "places")


def on_each_look(monkeypatch, below, do):
    """``do(path)`` before each look at a path below ``below``."""
    for module, name in LOOKS:
        def looked(path=".", *args, _look=getattr(module, name), **kwargs):
            if isinstance(path, (str, os.PathLike)) and (os.fspath(path) + os.sep).startswith(str(below) + os.sep):
                do(os.fspath(path))
            return _look(path, *args, **kwargs)
        monkeypatch.setattr(module, name, looked)


CHANGES = {"taken off": ("DELETE", ["one", "two"], "two"), "added": ("POST", ["one"], "two")}
SETTINGS = {"agents": (agents.KEY, False), "share links": (share_policy.LINKS, "off")}


@pytest.mark.parametrize("waits", [True, False], ids=["while it is changed", "after it was changed"])
@pytest.mark.parametrize("setting", SETTINGS)
@pytest.mark.parametrize("change", CHANGES)
def test_a_setting_is_saved_while_the_list_of_data_folders_is_changed(world, monkeypatch, change, setting, waits):
    (method, before, name), (key, value) = CHANGES[change], SETTINGS[setting]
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
            assert world.stored()["policy"].get(key) == value, (saved.status_code, saved.get_data())
            assert saved.status_code == 200 and time.monotonic() - began < SOON_S
            assert setting != "agents" or agents.turned_off(world.config)
            assert changing.done() is not waits
        finally:
            go_on.set()
        assert changing.result(30).status_code == (200 if method == "DELETE" else 201)
    assert world.listed() == (["one"] if method == "DELETE" else ["one", "two"])
    assert world.stored()["policy"].get(key) == value


@pytest.mark.parametrize("waits", [True, False], ids=["looks at it wait", "looks at it are answered"])
@pytest.mark.parametrize("setting", SETTINGS)
def test_a_setting_is_saved_while_nobody_changes_the_list(world, monkeypatch, setting, waits):
    """With a share link into a folder of the list, opened by a guest."""
    key, value = SETTINGS[setting]
    shutil.copytree(world.own, world.places / "one" / "b.zarr")
    own = os.path.realpath(world.places / "one" / "b.zarr")
    world.lists("one")
    link, guest = made(world.alice, own), Browser(world.app)
    assert guest.post(f"{API}/open", {"token": link["token"]}).status_code == 200 and read(guest, own) == (200, None)
    go_on = threading.Event()
    if waits:
        on_each_look(monkeypatch, world.places / "one", lambda path: go_on.wait(60))
    with ThreadPoolExecutor(1) as threads:
        try:
            saving = threads.submit(world.send, "PUT", POLICY, {key: value})
            until = time.monotonic() + SOON_S
            while not saving.done() and time.monotonic() < until:
                time.sleep(0.05)
            assert world.stored()["policy"].get(key) == value
            assert saving.done() and saving.result().status_code == 200
            assert setting != "agents" or agents.turned_off(world.config)
        finally:
            go_on.set()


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


def _a_folder_is_added_again(world):
    """With a link into it, which the list lost by hand."""
    shutil.copytree(world.own, world.places / "two" / "b.zarr")
    assert world.send("POST", ROOTS, {"path": world.at("two")}).status_code == 201
    made(world.alice, os.path.realpath(world.places / "two" / "b.zarr"))
    by_hand(overlay.path(world.config), lambda data: data.update(data_roots=[]))
    assert world.send("POST", ROOTS, {"path": world.at("two")}).status_code == 201


def _command(world, *argv):
    settings = world.places.parent / "site.yaml"
    settings.write_text(json.dumps({
        "auth": {"enabled": True, "user_file": world.app.auth_manager.user_file},
        "server": {"data_dir": world.data, "state_dir": str(world.config["state_dir"]), "log_file": str(world.places.parent / "cli.log")}}))
    assert cli.main(["--config", str(settings), *argv]) == 0


WRITERS = {
    "a folder is added": lambda w: w.send("POST", ROOTS, {"path": w.at("two")}),
    "a folder is added again": _a_folder_is_added_again,
    "a folder that is on the list is added": lambda w: w.send("POST", ROOTS, {"path": w.at("one")}),
    "a folder is taken off": lambda w: w.send("DELETE", ROOTS, {"path": w.at("one")}),
    "a folder that is not on the list is taken off": lambda w: w.send("DELETE", ROOTS, {"path": w.at("two")}),
    "agents are switched": lambda w: [w.send("PUT", POLICY, {agents.KEY: on}) for on in (False, True)],
    "share links are switched": lambda w: [w.send("PUT", POLICY, {share_policy.LINKS: how}) for how in ("off", "users")],
    "the command changes a user": lambda w: _command(w, "user", "access", "alice", "--restrict"),
    "the site starts": lambda w: share_routes.at_start(w.app),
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
                    "path": {"access.py", "admin/settings.py", "agent/outside.py", "share_rights.py"}}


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


@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_a_list_that_changes_each_time_is_left_as_it_is_and_said_so(world, monkeypatch, method):
    others = [f"other {n}" for n in range(overlay.TRIES)]
    world.lists("one")
    meanwhile(world, monkeypatch, *others)
    reply = world.send(method, ROOTS, {"path": world.at("two" if method == "POST" else "one")})
    assert reply.status_code == 503
    assert world.listed() == ["one", *others]


@pytest.mark.parametrize("full", [True, False])
def test_a_folder_that_is_given_back_opens_no_link_into_it(world, monkeypatch, full):
    """A list changed by hand and a request at once: the link was not looked at in between."""
    shutil.copytree(world.own, world.places / "two" / "b.zarr")
    own = os.path.realpath(world.places / "two" / "b.zarr")
    world.lists("one", "two")
    link, jane = made(world.alice, own), Browser(world.app)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200 and read(jane, own) == (200, None)
    world.lists("one")
    if full:
        with monkeypatch.context() as disk:
            def no_room(*_):
                raise OSError(28, "No space left on device")
            disk.setattr(share_links, "_update", no_room)
            reply = world.send("POST", ROOTS, {"path": world.at("two")})
        assert (reply.status_code, reply.get_json()["reason"]) == (503, "hold_owed")
        assert world.listed() == ["one"]
    assert world.send("POST", ROOTS, {"path": world.at("two")}).status_code == 201
    assert read(jane, own) == (401, "share_waits") and listed(world.root, link["id"])["why"] == "right_lost"
