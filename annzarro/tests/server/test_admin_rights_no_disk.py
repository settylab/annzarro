"""A right is taken at once though a data folder does not answer: by an administrator's page and by the command."""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from annzarro.server import access, disk_looks
from annzarro.server.admin import settings
from annzarro.server.auth import AuthManager
from annzarro.tests.server.admin_helpers import ADMIN, PASSWORD, login, make_app, unsafe_headers

API = "/api/v1/admin/users"
#: an answer in this time waited for no disk but the view's own few seconds
SOON_S, LONG_S = 5.0, 20.0
#: the command as a process: its start alone can take 18 s beside other tests; one that waited for the folder would end after both
COMMAND_S, HELD_S = 60.0, 200.0


class World:
    """``bob`` has a grant on the sound folder; another data folder does not answer from ``dead = True`` on."""

    def __init__(self, app, tmp_path, monkeypatch):
        self.app, self.config = app, app.config
        self.data = os.path.realpath(app.config["data_dir"])
        self.own = os.path.join(self.data, "a.zarr")
        os.mkdir(self.own)
        with open(os.path.join(self.own, ".zgroup"), "w", encoding="utf-8") as handle:
            json.dump({"zarr_format": 2}, handle)
        app.auth_manager.create_user("bob", PASSWORD)
        self.root = login(app, ADMIN)
        self.gone, self.dead, self.back = tmp_path / "gone", False, threading.Event()
        self.gone.mkdir()
        with app.app_context():
            access.add_grant(self.config, "bob", "store", self.own)
        self.config["allowed_dirs"] = [str(self.gone)]
        self.threads = ThreadPoolExecutor(4)
        for name in ("stat", "lstat"):
            monkeypatch.setattr(os, name, self._held(getattr(os, name)))

    def _held(self, real):
        def ask(path, *args, **kw):
            if self.dead and not isinstance(path, int) and str(self.gone) in os.fsdecode(path):
                self.back.wait(LONG_S)
            return real(path, *args, **kw)
        return ask

    def send(self, method, url, body=None):
        press = lambda: self.root.open(url if url.startswith("/api/") else f"{API}{url}", method=method, json=body, headers=unsafe_headers(self.root))        # noqa: E731
        return self.threads.submit(press).result(timeout=SOON_S)

    def soon(self, method, url, body=None):
        reply = self.send(method, url, body)
        assert reply.status_code == 200, reply.get_data(as_text=True)
        return reply.get_json()

    def account(self, user):
        return AuthManager(user_file=self.app.auth_manager.user_file).get_user(user)

    def stored(self, user):
        with open(settings.access_path(self.config), encoding="utf-8") as handle:
            return json.load(handle)["principals"].get(f"user:{user}", {})

    def end(self):
        """The disk answers again, and whoever still asked it has had the answer."""
        self.dead = False
        self.back.set()
        for out in access._out.values():
            assert out.lock.acquire(timeout=SOON_S)
            out.lock.release()


@pytest.fixture
def world(tmp_path, monkeypatch):
    it = World(make_app(tmp_path), tmp_path, monkeypatch)
    yield it
    it.end()


#: what an administrator takes from bob -> the press, whether it stands
TAKES = {
    "every dataset": (("PUT", "/bob/access", {"restricted": True}), lambda w: w.stored("bob")["restricted"]),
    "a grant": (("DELETE", "/bob/grants", None), lambda w: not w.stored("bob").get("grants")),
    "the account": (("DELETE", "/bob", {}), lambda w: w.account("bob") is None),
}


@pytest.mark.parametrize("what", TAKES)
def test_what_an_administrator_takes_is_taken_at_once(world, what):
    (method, url, body), stands = TAKES[what]
    world.dead = True
    world.soon(method, url, {"path": world.own} if body is None else body)
    assert stands(world)


def test_what_is_taken_while_another_change_waits_for_the_folder_is_taken_at_once(world):
    """An administrator removes a grant that is not in the list as it is named, which looks at each folder; then restricts, and removes the account."""
    there = os.path.join(str(world.gone), "theirs.zarr")
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry["grants"].insert(0, {**entry["grants"][0], "path": there}))
    world.dead = True
    first = world.threads.submit(lambda: login(world.app, ADMIN).get("/api/v1/admin/access").status_code)
    second = world.threads.submit(world.root.delete, f"{API}/bob/grants", json={"path": world.data + "/elsewhere.zarr"}, headers=unsafe_headers(world.root))
    world.soon("PUT", "/bob/access", {"restricted": True})
    assert world.stored("bob")["restricted"]
    world.soon("DELETE", "/bob", {})
    assert world.account("bob") is None and not world.stored("bob")
    assert first.result(timeout=SOON_S) == 200 and second.result(timeout=SOON_S).status_code in (404, 503)


def test_the_view_shows_what_is_stored_and_says_that_it_does_not_know_the_rest(world):
    world.dead = True
    world.soon("PUT", "/bob/access", {"restricted": True})
    view = world.soon("GET", "/bob/access")
    assert view["folder_silent"] and view["restricted"] and not view["all"] and view["stores"]["items"] == []
    assert [(g["path"], g["active"], g["inactive_reason"]) for g in view["grants"]] == [(world.own, False, "folder_silent")]
    table = world.threads.submit(world.root.get, "/api/v1/admin/access").result(timeout=SOON_S).get_json()
    assert table["users"]["bob"]["grants"] == 1 and table["users"]["bob"]["active"] is None and table["roots"] == {}
    world.end()
    view = world.soon("GET", "/bob/access")
    assert "folder_silent" not in view and view["grants"][0]["active"], "it is asked anew each time"


def test_views_beside_a_silent_folder_leave_one_thread_for_each_question(world):
    """However often somebody opens them: the disk keeps each thread that asks it."""
    world.dead = True
    held = lambda: [one for one in disk_looks._out.values()]     # noqa: E731
    table = lambda: world.threads.submit(world.root.get, "/api/v1/admin/access").result(timeout=SOON_S).get_json()      # noqa: E731
    took = []
    for _ in range(10):
        begun = time.monotonic()
        assert world.soon("GET", "/bob/access")["folder_silent"] and table()["users"]["bob"]["active"] is None
        took.append(time.monotonic() - begun)
    assert len(held()) == 1, "the two views ask one thing of the disk"
    assert max(took[1:]) < access.ANSWER_S / 2, f"the later ones do not wait: {took}"
    world.end()
    assert "folder_silent" not in world.soon("GET", "/bob/access") and table()["users"]["bob"]["active"] == 1


def test_a_long_walk_through_a_sound_folder_is_not_taken_for_a_silent_one(world, monkeypatch):
    from annzarro.server.admin import access as views
    monkeypatch.setattr(access, "ANSWER_S", 1)
    walk = views._stores_below
    monkeypatch.setattr(views, "_stores_below", lambda *args: (threading.Event().wait(2), walk(*args))[1])
    world.soon("PUT", "/bob/access", {"restricted": True})
    view = world.soon("GET", "/bob/access")
    assert "folder_silent" not in view and view["stores"]["total"] == 1


def test_another_spelling_of_a_grant_goes_as_well(world):
    spelled = os.path.join(world.data, "same.zarr")
    os.symlink(world.own, spelled)

    def by_name(entry):
        entry["grants"].append({**entry["grants"][0], "path": spelled})
    with world.app.app_context():
        access.update_entry(world.config, "bob", by_name)
        assert len(access.remove_grant(world.config, "bob", world.own)) == 2


@pytest.mark.parametrize("last", [False, True], ids=["the silent one is asked first", "the silent one is asked last"])
def test_a_grant_named_in_another_spelling_beside_a_silent_folder_is_not_said_to_be_missing(world, caplog, last):
    """An administrator names a grant by a spelling that is not in the list. What is known to be the same folder by then goes."""
    spelled = os.path.join(world.data, "same.zarr")
    os.symlink(world.own, spelled)
    there = os.path.join(str(world.gone), "theirs.zarr")
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry["grants"].insert(len(entry["grants"]) * last, {**entry["grants"][0], "path": there}))
    world.dead = True
    send = lambda path: world.root.delete(f"{API}/bob/grants", json={"path": path}, headers=unsafe_headers(world.root))      # noqa: E731
    reply = world.threads.submit(send, spelled).result(timeout=SOON_S)
    if last:
        assert reply.status_code == 200 and reply.get_json()["not_known"] == [there]
    else:
        assert reply.status_code == 503 and reply.get_json()["reason"] == "folder_silent" and "not known now" in reply.get_json()["error"]
        assert world.threads.submit(send, world.own).result(timeout=SOON_S).status_code == 200
    assert [g["path"] for g in world.stored("bob")["grants"]] == [there] and "another spelling" in caplog.text


@pytest.mark.parametrize("silent", [True, False])
def test_the_answer_to_a_removed_grant_names_those_not_compared(world, silent):
    there = os.path.join(str(world.gone), "same.zarr")
    os.symlink(world.own, there)
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry["grants"].append({**entry["grants"][0], "path": there}))
    world.dead = silent
    said = world.soon("DELETE", "/bob/grants", {"path": world.own})
    if silent:
        assert [g["path"] for g in said["removed"]] == [world.own] and said["not_known"] == [there]
        assert [g["path"] for g in world.stored("bob")["grants"]] == [there]
        world.end()
        said = world.soon("DELETE", "/bob/grants", {"path": there})
    assert "not_known" not in said and not world.stored("bob").get("grants")


def test_only_a_grant_that_was_not_looked_at_is_named_beside_a_removed_one(world):
    """An administrator removes one of three grants; the folder of the last does not answer, the other's does."""
    sound, there = os.path.join(world.data, "other.zarr"), os.path.join(str(world.gone), "theirs.zarr")
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry["grants"].extend({**entry["grants"][0], "path": path} for path in (sound, there)))
    world.dead = True
    assert world.soon("DELETE", "/bob/grants", {"path": world.own})["not_known"] == [there]


def test_a_removed_grant_is_told_where_its_other_spelling_stays(world, monkeypatch):
    """Two spellings of one dataset; the second cannot be written."""
    spelled = os.path.join(world.data, "same.zarr")
    os.symlink(world.own, spelled)
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry["grants"].append({**entry["grants"][0], "path": spelled}))
    remove = access._remove_stored

    def once(config, user, wanted):
        if wanted == {spelled}:
            raise OSError("held")
        return remove(config, user, wanted)
    monkeypatch.setattr(access, "_remove_stored", once)
    said = world.soon("DELETE", "/bob/grants", {"path": world.own})
    assert [g["path"] for g in said["removed"]] == [world.own] and said["not_known"] == [spelled]


@pytest.fixture
def command(world, tmp_path):
    """The real command, as a process of its own; for it too the folder never answers while it is dead here."""
    early = tmp_path / "early"
    early.mkdir()
    (early / "sitecustomize.py").write_text(
        "import os, time\n"
        "def held(real):\n"
        "    def ask(path, *a, **k):\n"
        f"        if not isinstance(path, int) and {str(world.gone)!r} in os.fsdecode(path):\n"
        f"            time.sleep({HELD_S})\n"
        "        return real(path, *a, **k)\n"
        "    return ask\n"
        "os.stat, os.lstat = held(os.stat), held(os.lstat)\n", encoding="utf-8")
    site = tmp_path / "command.yaml"
    site.write_text(json.dumps({"auth": {"enabled": True, "user_file": world.app.auth_manager.user_file},
                                "server": {"data_dir": world.data, "allowed_dirs": [str(world.gone)], "state_dir": str(tmp_path / "state"),
                                           "log_file": str(tmp_path / "command.log")}}), encoding="utf-8")

    def run(*argv):
        env = {**os.environ, "ANNZARRO_HOME": str(tmp_path / "state"), "PYTHONPATH": os.pathsep.join([*([str(early)] if world.dead else []), os.getcwd()])}
        done = subprocess.run([sys.executable, "-m", "annzarro.cli", "--config", str(site), "user", *argv], env=env, capture_output=True, encoding="utf-8", timeout=COMMAND_S)
        assert done.returncode == 0, done.stderr[-800:]
        return done
    return run


def test_the_command_takes_it_at_once_too(world, command):
    world.dead = True
    command("access", "bob", "--restrict")
    assert world.stored("bob")["restricted"]
    said = command("access", "bob", "--show").stdout
    assert "restricted to the grants below" in said and "not known now: a data folder does not answer" in said
    command("access", "bob", "--revoke", world.own)
    assert not world.stored("bob").get("grants")


@pytest.mark.parametrize("by", ["the page", "the command"])
def test_a_grant_that_is_the_only_one_names_no_other(world, command, by):
    alone = os.path.join(str(world.gone), "theirs.zarr")
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry.update(grants=[{**entry["grants"][0], "path": alone}]))
    world.dead = True
    if by == "the page":
        assert "not_known" not in world.soon("DELETE", "/bob/grants", {"path": alone})
    else:
        done = command("access", "bob", "--revoke", alone)
        assert access.MAY_BE_ANOTHER not in done.stdout + done.stderr
    assert not world.stored("bob").get("grants")


def test_an_address_is_compared_with_no_folder(world):
    address, there = "https://example.org/shared/", os.path.join(str(world.gone), "theirs.zarr")

    def two(entry):
        given = entry["grants"][0]
        entry["grants"] = [{**given, "kind": "remote", "path": address}, {**given, "path": there}]
    with world.app.app_context():
        access.update_entry(world.config, "bob", two)
    world.dead = True
    assert "not_known" not in world.soon("DELETE", "/bob/grants", {"path": address})
    assert [g["path"] for g in world.stored("bob")["grants"]] == [there]
    send = lambda: world.root.delete(f"{API}/bob/grants", json={"path": address}, headers=unsafe_headers(world.root))      # noqa: E731
    assert world.threads.submit(send).result(timeout=SOON_S).status_code == 404


@pytest.mark.parametrize("silent", [True, False])
def test_the_command_says_when_grants_were_not_compared(world, command, silent):
    there = os.path.join(str(world.gone), "same.zarr")
    os.symlink(world.own, there)
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry["grants"].append({**entry["grants"][0], "path": there}))
    world.dead = silent
    done = command("access", "bob", "--revoke", world.own)
    assert (done.stdout + done.stderr).count(access.MAY_BE_ANOTHER) == int(silent), done.stderr[-800:]
    assert bool(world.stored("bob").get("grants")) is silent


@pytest.mark.parametrize("named", ["another", "that one"])
def test_an_entry_that_can_be_no_path_is_no_other_name_of_a_grant(world, named):
    """The file was changed by hand."""
    odd = os.path.join(world.own, "a\0b")
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry.update(grants=[{**entry["grants"][0], "path": path} for path in (world.own, odd)]))
    gone, stays = (world.own, odd) if named == "another" else (odd, world.own)
    with world.app.app_context():
        removed = access.remove_grant(world.config, "bob", gone)
    assert [g["path"] for g in removed] == [gone] and not removed.not_known
    assert [g["path"] for g in world.stored("bob")["grants"]] == [stays]


def test_a_grant_is_removed_beside_an_entry_that_can_be_no_path(world):
    odd = os.path.join(world.own, "a\0b")
    with world.app.app_context():
        access.update_entry(world.config, "bob", lambda entry: entry.update(grants=[{**entry["grants"][0], "path": path} for path in (world.own, odd)]))
    assert "not_known" not in world.soon("DELETE", "/bob/grants", {"path": world.own})
    assert [g["path"] for g in world.stored("bob")["grants"]] == [odd]
