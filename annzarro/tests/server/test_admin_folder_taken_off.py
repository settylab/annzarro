"""A data folder an administrator added is taken off as it is listed, whatever its disk does."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from annzarro.server import atomic_store
from annzarro.server.admin import data_roots, overlay
from annzarro.tests.server.test_admin_overlay_writers import KEY, POLICY, ROOTS, VALUE, on_each_look
from annzarro.tests.server.test_admin_overlay_writers import world  # noqa: F401

SOON_S = 8          # chosen: the looks a removal waits for, 1 s each, and a slow machine


class Disk:
    """Looks below ``one`` wait until ``back``."""

    def __init__(self, world, monkeypatch):
        self.back, self.silent, self.world, self.threads = threading.Event(), False, world, ThreadPoolExecutor(4)
        on_each_look(monkeypatch, world.places / "one", lambda path: self.silent and self.back.wait(60))

    def soon(self, ask, *args):
        return self.threads.submit(ask, *args).result(timeout=SOON_S)

    def off(self, name):
        return self.soon(self.world.send, "DELETE", ROOTS, {"path": self.world.at(name)})


@pytest.fixture
def disk(world, monkeypatch):       # noqa: F811
    disk = Disk(world, monkeypatch)
    yield disk
    disk.back.set()
    disk.threads.shutdown(wait=True)


def test_a_folder_is_taken_off_as_it_is_listed(world, disk):        # noqa: F811
    world.lists("one", "two")
    disk.silent = True
    reply = disk.off("one")
    assert (reply.status_code, world.listed()) == (200, ["two"])
    said = reply.get_json()
    assert said["not_known"] == [world.at("two"), world.config["data_dir"]] and said["panel_sets_affected"] is None


def test_a_sound_folder_is_taken_off_beside_it(world, disk):        # noqa: F811
    world.lists("one", "two")
    disk.silent = True
    reply = disk.off("two")
    assert (reply.status_code, world.listed(), reply.get_json()["not_known"]) == (200, ["one"], [world.at("one")])


def test_other_changes_go_through_meanwhile(world, disk):           # noqa: F811
    world.lists("one", "two", "three")
    disk.silent = True
    first = disk.threads.submit(world.send, "DELETE", ROOTS, {"path": world.at("one")})
    assert disk.soon(world.send, "PUT", POLICY, {KEY: VALUE}).status_code == 200
    assert disk.off("two").status_code == 200 and first.result(timeout=SOON_S).status_code == 200
    assert world.listed() == ["three"] and world.stored()["policy"][KEY] == VALUE


def test_by_another_spelling_nothing_is_changed_and_it_is_said(world, disk):        # noqa: F811
    world.lists("one", "two")
    disk.silent = True
    def off(name):
        return disk.soon(world.send, "DELETE", ROOTS, {"path": f"{world.places}/{name}"})
    for name in ("./one", "two/../two", "one/"):
        reply = off(name)
        assert (reply.status_code, reply.get_json()["reason"]) == (503, "not_known") and world.listed() == ["one", "two"]
    disk.back.set()
    until = time.monotonic() + SOON_S
    while (last := off("./one").status_code) == 503 and time.monotonic() < until:        # the look that waited is still on its way back
        time.sleep(0.05)
    assert last == 200 and world.listed() == ["two"]


def test_a_look_that_ends_later_takes_nothing_off(world, disk):     # noqa: F811
    """What was said to stay on the list stays on it."""
    world.lists("one", "two")
    (world.places / "other name").symlink_to(world.places / "one")
    world.lists("one", "other name")
    disk.silent = True
    assert disk.off("one").get_json()["not_known"] == [world.at("other name"), world.config["data_dir"]]
    disk.back.set()
    time.sleep(1)
    assert world.listed() == ["other name"]
    assert disk.off("other name").status_code == 200 and world.listed() == []


@pytest.mark.parametrize("pause", [0, 0.7])
def test_its_other_name_goes_with_it_where_the_disk_answers(world, monkeypatch, pause):     # noqa: F811
    (world.places / "other name").symlink_to(world.places / "two")
    world.lists("one", "two", "other name")
    if pause:
        monkeypatch.setattr(data_roots, "COUNT_S", 60)
        on_each_look(monkeypatch, world.places / "two", lambda path: time.sleep(pause))
    reply = world.send("DELETE", ROOTS, {"path": world.at("two")})
    assert (reply.status_code, world.listed()) == (200, ["one"]) and "not_known" not in reply.get_json()


@pytest.mark.parametrize("added", [False, True], ids=["configured alone", "added too"])
def test_a_folder_of_the_configuration_is_known_by_its_text(world, disk, added):    # noqa: F811
    world.config["allowed_dirs"] = [world.at("one")]
    world.lists(*["one"] * added)
    disk.silent = True
    reply = disk.off("one")
    said = reply.get_json()
    assert (reply.status_code, said.get("reason"), said.get("message")) == ((200, None, data_roots.STILL_READ) if added else (409, "from_config", None))
    assert world.listed() == []


@pytest.mark.parametrize("silent", [False, True])
def test_a_folder_the_configuration_names_by_another_name_is_said_to_be_read_still(world, disk, silent):        # noqa: F811
    """An administrator removes the only folder on the list; the configuration has a link to it."""
    os.symlink(world.at("one"), world.at("link"))
    world.config["allowed_dirs"] = [world.at("link")]
    world.lists("one")
    disk.silent = silent
    reply = disk.off("one")
    said = reply.get_json()
    assert (reply.status_code, world.listed()) == (200, [])
    if silent:
        assert world.at("link") in said["not_known"] and "still_read" not in said
    else:
        assert said["message"] == data_roots.STILL_READ and "not_known" not in said


def test_what_is_gone_is_told_and_recorded_where_its_other_name_stays(world, monkeypatch):       # noqa: F811
    """Two names of one folder; somebody else holds the file when the second is to go."""
    os.symlink(world.at("one"), world.at("link"))
    world.lists("one", "link")
    recorded, take, record = [], data_roots._take_off, data_roots.audit.record

    def once(config, paths):
        if paths == {world.at("link")}:
            raise atomic_store.LockTimeout("held")
        return take(config, paths)
    monkeypatch.setattr(data_roots, "_take_off", once)
    monkeypatch.setattr(data_roots.audit, "record", lambda *args, **kw: (recorded.append(args), record(*args, **kw))[1])
    reply = world.send("DELETE", ROOTS, {"path": world.at("one")})
    assert (reply.status_code, world.listed(), reply.get_json()["not_known"]) == (200, ["link"], [world.at("link")])
    assert [args[:2] for args in recorded] == [("data_roots.remove", world.at("one"))]


def test_a_second_folder_is_taken_off_while_the_first_look_is_out(world, disk):     # noqa: F811
    """An administrator removes one folder after the other; the disk of the first does not answer."""
    world.lists("one", "two", "three")
    disk.silent = True
    assert disk.off("one").status_code == 200
    reply = disk.off("two")
    assert (reply.status_code, world.listed()) == (200, ["three"]) and world.at("three") in reply.get_json()["not_known"]


def test_a_list_that_cannot_be_read_is_said(world):         # noqa: F811
    world.lists("one")
    with open(overlay.path(world.config), "w", encoding="utf-8") as handle:
        handle.write("{")
    reply = world.send("DELETE", ROOTS, {"path": world.at("one")})
    assert (reply.status_code, reply.get_json()["reason"]) == (503, "overlay_unreadable")


def test_the_list_opens_as_it_is_stored(world, disk):       # noqa: F811
    world.lists("one", "two")
    whole = world.send("GET", ROOTS, None).get_json()
    disk.silent = True
    for _ in range(3):
        reply = disk.soon(world.send, "GET", ROOTS, None)
        said = reply.get_json()
        assert reply.status_code == 200 and [root["path"] for root in said["roots"]] == [root["path"] for root in whole["roots"]]
        assert {(root["real"], root["active"], root["inactive_reason"], root.get("stores")) for root in said["roots"]} == {(None, None, "folder_silent", None)}
        assert said["parents"] == [{"path": str(world.places), "ok": None}] and said["overlay"] == whole["overlay"]
    assert len([one for one in threading.enumerate() if one.name == "annzarro-folders"]) == 1, "one question at a time"
    disk.back.set()
    until = time.monotonic() + 20
    while world.send("GET", ROOTS, None).get_json() != whole and time.monotonic() < until:
        time.sleep(0.2)
    assert world.send("GET", ROOTS, None).get_json() == whole


def test_the_list_opens_without_the_numbers_where_only_a_dataset_does_not_answer(world, disk, monkeypatch):    # noqa: F811
    monkeypatch.setattr(data_roots, "STORES_S", 1)
    (world.places / "two" / "one").mkdir()
    world.lists("two")
    on_each_look(monkeypatch, world.places / "two" / "one", lambda path: disk.back.wait(60))
    roots = disk.soon(world.send, "GET", ROOTS, None).get_json()["roots"]
    assert roots[-1]["path"] == world.at("two") and roots[-1]["active"] is True and "stores" not in roots[-1]


def test_a_slow_disk_is_told_as_a_sound_one(world, monkeypatch):    # noqa: F811
    world.lists("one")
    whole = world.send("GET", ROOTS, None).get_json()
    data_roots._counts.clear()
    slept = []
    on_each_look(monkeypatch, world.places / "one", lambda path: len(slept) < 3 and not slept.append(path) and time.sleep(0.7))
    assert world.send("GET", ROOTS, None).get_json() == whole and slept


def test_a_folder_is_taken_off_beside_an_entry_that_can_be_no_path(world):        # noqa: F811
    """The file was changed by hand."""
    world.lists("one", "a\0b")
    reply = world.send("DELETE", ROOTS, {"path": world.at("one")})
    assert (reply.status_code, world.listed()) == (200, ["a\0b"]) and not reply.get_json().get("not_known")


@pytest.mark.parametrize("above", ["on the list", "in the configuration", "by another name", "no longer read"])
def test_a_folder_in_one_that_is_read_still_says_so(world, above):      # noqa: F811
    """An administrator added a folder and, later, the one it lies in; then takes the first off the list."""
    (world.places / "one" / "deep").mkdir()
    named = world.at("one")
    if above == "by another name":
        os.symlink(named, world.at("link"))
        named = world.at("link")
    if above == "in the configuration":
        world.config["allowed_dirs"] = [named]
    world.lists("one/deep", *[os.path.basename(named)] * (above != "in the configuration"))
    if above == "no longer read":
        world.config["admin_data_roots"] = [world.at("one/deep")]
    reply = world.send("DELETE", ROOTS, {"path": world.at("one/deep")})
    said = reply.get_json()
    assert reply.status_code == 200 and world.at("one/deep") not in world.listed()
    if above == "no longer read":
        assert "still_read" not in said
    else:
        assert said["still_read"] is True and said["message"] == data_roots.READ_BY_ABOVE.format(named)


@pytest.mark.parametrize("silent", ["the folder it may lie in", "the folder itself"])
def test_where_a_disk_does_not_tell_it_the_reply_says_that_it_is_not_known(world, disk, silent):      # noqa: F811
    """An administrator takes one folder off the list while the disk of a data folder does not answer."""
    (world.places / "one" / "deep").mkdir()
    off = "two" if silent == "the folder it may lie in" else "one/deep"
    world.lists("one", "two", "one/deep")
    disk.silent = True
    said = disk.off(off).get_json()
    assert world.at(off) not in world.listed()
    assert said["message"] == data_roots.READ_NOT_KNOWN and "still_read" not in said
