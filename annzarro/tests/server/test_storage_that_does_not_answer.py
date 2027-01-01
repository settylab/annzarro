"""A dataset on storage that does not answer: said in seconds, everything else goes on, and it opens again by itself."""
import contextlib
import errno
import faulthandler
import functools
import io
import json
import os
import pathlib
import re
import shutil
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor, TimeoutError

import pytest

import annzarro
from annzarro.server import access, confinement, disk_looks, panel_sets, session_store, storage_look, text_index
from annzarro.utils import paths
from annzarro.tests.server.admin_helpers import ADMIN, USER, csrf_of, login, make_app, unsafe_headers
from annzarro.tests.server.test_inside_a_data_folder import FIXTURE, Disk
from annzarro.tests.server.test_store_symlink_confine import _reset_confinement  # noqa: F401  (fixture)

#: the look's three seconds and some for a busy machine
SOON_S = 8
WORDS = "The storage of this dataset does not answer. Try again in a moment."


@pytest.fixture(scope="module", autouse=True)
def the_program():
    print("annzarro:", annzarro.__file__)


class AnsweringDisk(Disk):
    def answer(self):
        """And the looks that waited have come back: to who asks before that, one of them is still a disk that does not answer."""
        super().answer()
        until = time.monotonic() + 20
        while disk_looks._all and time.monotonic() < until:
            time.sleep(0.01)


@pytest.fixture
def disk(monkeypatch, tree):
    made, links = AnsweringDisk(monkeypatch), {str(tree / "data" / "link.zarr"): "far/dead.zarr", str(tree / "data" / "away"): "far"}
    through = os.stat

    def stat(path=".", *args, **kwargs):
        """The system follows a link by itself, and waits where it leads."""
        for link, leads in links.items():
            if isinstance(path, (str, os.PathLike)) and (os.fspath(path) + os.sep).startswith(link + os.sep) and os.path.islink(link):
                return through(str(tree / leads) + os.fspath(path)[len(link):], *args, **kwargs)
        return through(path, *args, **kwargs)
    monkeypatch.setattr(os, "stat", stat)
    yield made
    made.answer()


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "far").mkdir()
    for one in ("data/sound.zarr", "far/dead.zarr", "far/theirs.zarr"):
        shutil.copytree(FIXTURE, tmp_path / one)
    (tmp_path / "data" / "link.zarr").symlink_to(tmp_path / "far" / "dead.zarr")
    return tmp_path


@pytest.fixture
def app(tree):
    return make_app(tree, refresh_min_interval_s=0, allowed_dirs=[str(tree / "far")])


def info(client, path):
    began = time.monotonic()
    reply = client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    return reply.status_code, reply.get_json(silent=True) or {}, time.monotonic() - began, reply.headers.get("Retry-After")


def in_time(act, seconds=SOON_S):
    """What ``act()`` gives; a row whose answer never comes falls here and does not hang."""
    pool = ThreadPoolExecutor(1)
    try:
        return pool.submit(act).result(timeout=seconds)
    except TimeoutError:
        faulthandler.dump_traceback(all_threads=True)       # where it hangs
        raise TimeoutError(f"no answer within {seconds} s") from None
    finally:
        pool.shutdown(wait=False)


@pytest.mark.parametrize("path", ["far/dead.zarr", "data/link.zarr"])
@pytest.mark.parametrize("who", [USER, ADMIN])
def test_it_is_said_in_seconds_and_a_sound_one_is_read_all_the_while(app, tree, disk, who, path):
    client, other = login(app, who), login(app, USER)
    disk.set(tree / "far", "waits")
    status, body, took, after = in_time(lambda: info(client, tree / path))
    assert (status, body.get("reason"), body.get("error"), after) == (503, "storage_silent", WORDS, "3")
    assert took < SOON_S
    longest = max(in_time(lambda: info(other, tree / "data" / "sound.zarr"))[2] for _ in range(20))
    print(f"SOUND BESIDE A SILENT ONE: longest answer {longest * 1000:.0f} ms")
    assert info(other, tree / "data" / "sound.zarr")[0] == 200 and longest < 2


LISTS = {"the list": lambda client, tree: client.get("/api/v1/datasets").get_json(),
         "a folder": lambda client, tree: client.get("/api/v1/datasets/folder").get_json()["entries"],
         "a folder, counts as known": lambda client, tree: client.get("/api/v1/datasets/folder?counts=cached&sort=modified").get_json()["entries"],
         "those opened last": lambda client, tree: [one.get("entry", one) for one in client.post(
             "/api/v1/datasets/lookup", json={"paths": [str(tree / "data" / name) for name in ("link.zarr", "sound.zarr")]}, headers=unsafe_headers(client)).get_json()["results"]]}


@pytest.mark.parametrize("which", LISTS)
def test_a_list_names_the_others_and_says_which_does_not_answer(app, tree, disk, which):
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    for turn in range(3):
        began = time.monotonic()
        found = {os.path.basename(one["path"]): one for one in in_time(lambda: LISTS[which](client, tree))}
        print(which, turn, f"{time.monotonic() - began:.1f} s", found)
        assert found["sound.zarr"].get("status", "ok") == "ok" and set(found) == {"sound.zarr", "link.zarr"}
        assert found["link.zarr"].get("error") == WORDS or found["link.zarr"].get("status") == "unchecked"
    disk.answer()
    until = time.monotonic() + 5
    sound = lambda one: "error" not in one and one.get("status", "ok") == "ok"      # noqa: E731
    while not sound(one := {os.path.basename(one["path"]): one for one in LISTS[which](client, tree)}["link.zarr"]) and time.monotonic() < until:
        time.sleep(0.1)
    assert sound(one)


@pytest.mark.parametrize("address", ["datasets", "datasets/folder", "datasets/search?q=sound"])
def test_a_disk_mounted_in_the_data_directory_holds_no_list(app, tree, disk, address):
    """There every look at the folder's own name waits, also the one that asks whether it is a link."""
    shutil.copytree(FIXTURE, tree / "data" / "mounted" / "m.zarr")
    client = login(app, USER)
    disk.set(tree / "data" / "mounted", "waits")
    reply = in_time(lambda: client.get(f"/api/v1/{address}"))
    print("MOUNTED", address, reply.get_json())
    assert reply.status_code == 200 and "sound.zarr" in reply.get_data(as_text=True) and "m.zarr" not in reply.get_data(as_text=True)


def test_a_search_names_what_it_did_not_look_into(app, tree, disk):
    """A dataset on the silent disk is named with its reason, a folder there is not entered, and the reply says that it is not the whole."""
    (tree / "data" / "deep").mkdir()
    (tree / "data" / "deep" / "sound too.zarr").symlink_to(tree / "data" / "sound.zarr")
    (tree / "data" / "away").symlink_to(tree / "far")
    client = login(app, USER)

    def search():
        body, same = (in_time(lambda: client.get("/api/v1/datasets/search", query_string=query)).get_json() for query in ({"q": "zarr"}, {"q": "z.rr", "mode": "regex"}))
        assert {**same, "visited": 0} == {**body, "visited": 0}
        return {one["name"]: one.get("error") for one in body["results"]}, body.get("silent")
    found, silent = search()
    assert silent is None and {"sound.zarr", "sound too.zarr", "link.zarr"} <= set(found) and not any(found.values())
    disk.set(tree / "far", "waits")
    found, silent = search()
    print("SEARCH", found, silent)
    assert silent is True and found == {"sound.zarr": None, "sound too.zarr": None, "link.zarr": WORDS}


def index_of(app):
    """The index of the descriptions, made now."""
    with app.test_request_context("/"):
        os.makedirs(text_index.index_dir(app.config), exist_ok=True)
        text_index.crawl(app.config)


def described(client, within=SOON_S, **query):
    """What the search in descriptions gives, all its pages: the status, the names, the rest of the last reply, the seconds."""
    began, names, asked = time.monotonic(), set(), 0
    while True:
        reply = in_time(lambda: client.get("/api/v1/datasets/text-search", query_string={"q": "zarr", "limit": 200, "offset": asked, **query}), within)
        body = reply.get_json()
        names |= {one["name"] for one in body.pop("results", ())}
        asked += 200
        if not body.get("more"):
            return reply.status_code, names, body, time.monotonic() - began


@pytest.mark.parametrize("who", ["reads everything", "reads what was given", "has none of the silent ones", "administrator"])
@pytest.mark.parametrize("lies", ["far", "data/mounted"])
def test_a_search_in_descriptions_finds_the_others_in_seconds(app, tree, disk, monkeypatch, who, lies):
    """Many hits on the silent disk, before the others in the list, cost the wait of one; they are found again as it answers."""
    monkeypatch.setattr(text_index, "search", functools.partial(text_index.search, seconds=60))       # its own second is not the question: a busy machine needs more
    silent, sound = [f"{lies}/deep{number % 6}/a{number:02}.zarr" for number in range(80)], ["data/sound.zarr", "data/mounted too/z.zarr", *(f"data/z{number}.zarr" for number in range(70))]
    for one in silent + sound[1:]:
        shutil.copytree(FIXTURE, tree / one, copy_function=os.link)
    (tree / "data" / "away").symlink_to(tree / "far")
    for number in range(100 if lies == "far" else 0):
        (tree / "data" / f"a link {number}.zarr").symlink_to(tree / silent[number % 80])
    if who.startswith("reads what") or who.startswith("has none"):
        restrict(app, tree, *(silent if who.startswith("reads") else ()), *sound)
    client = login(app, ADMIN if who == "administrator" else USER)
    index_of(app)
    before = described(client, 60)        # how long the search may take is asked below, in one place; this only ends one that never comes
    silents = {one for one in before[1] if one.startswith("a") or lies == "far" and one in ("dead.zarr", "link.zarr", "theirs.zarr")}       # each once, by a link's name or its own
    sounds = before[1] - silents
    assert before[0] == 200 and {os.path.basename(one) for one in sound} <= sounds and (len(silents) >= 80) != who.startswith("has none"), f"the case: they are found while the disk answers; the reply says {before[2]}, {before[3]:.1f} s"
    silent_for_a_while(disk, tree / lies)
    status, found, rest, seconds = described(client, 60)
    print("DESCRIPTIONS", who, lies, status, len(found), rest, f"{seconds:.1f} s")
    assert status == 200 and found == sounds, rest
    assert rest["partial"] is False and rest["more"] == 0 and seconds < 10 + before[3]          # who has eighty of them given waits for the first ten, once
    assert not who.startswith("has none") or (status, found, rest) == before[:3], "nothing else is said"
    disk.answer()
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    assert described(client, 60)[:3] == before[:3]


def test_what_a_search_waits_for_a_silent_disk_is_not_its_own_time(monkeypatch):
    """The wait is three seconds, the search has one: what lies behind the silent dataset is found all the same, by a clock made for this."""
    now = [0.0]
    monkeypatch.setattr(text_index, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    entries = [{"name": f"a{number:03}.zarr", "rel_path": f"a{number:03}.zarr", "path": f"/d/a{number:03}.zarr", "real": f"/d/a{number:03}.zarr"} for number in range(2 * text_index.CLOCK_EVERY)]
    loaded = types.SimpleNamespace(entries=entries, folded=[{}] * len(entries), lowered=[{}] * len(entries))

    def answers(entry):
        now[0] += 3.0 if entry is entries[0] else 0.0
        return entry is not entries[0]
    hits, more, partial = text_index.search(loaded, ["zarr"], lambda entry: True, limit=len(entries), answers=answers)
    assert [hit["entry"]["name"] for hit in hits] == [one["name"] for one in entries[1:]] and (more, partial) == (0, False)
    now[0] = 0.0
    hits, more, partial = text_index.search(loaded, ["zarr"], lambda entry: now.__setitem__(0, now[0] + 0.02) or True, limit=len(entries))
    assert partial and len(hits) < len(entries), "its own time does count"


def test_a_search_waits_for_many_silent_disks_only_so_long(app, tree, monkeypatch):
    """Sixty places that have no silent folder in common; after its time the search asks for no more of them."""
    from annzarro.server.routes import text_search
    asked, places = [], [str(tree / "data" / f"place{number}.zarr") for number in range(60)]

    def stands(path):
        if path not in places:
            return True
        asked.append(path)
        time.sleep(disk_looks.FURTHER_S)
        return False
    monkeypatch.setattr(disk_looks, "stands", stands)
    answers, began = text_search._answering(), time.monotonic()
    assert answers({"real": str(tree), "path": str(tree)})
    assert not any(answers({"real": one, "path": one}) for one in places)
    print("MANY", len(asked), f"{time.monotonic() - began:.1f} s")
    assert len(asked) <= confinement.WAITS_S / disk_looks.FURTHER_S + 1 < len(places) and time.monotonic() - began < 8


@pytest.mark.parametrize("address", ["datasets/folder?", "datasets/search?q=zarr&", "datasets/text-search?q=zarr&"])
@pytest.mark.parametrize("when", ["just now", "for a while"])
def test_a_folder_that_was_given_is_said_not_to_answer(app, tree, disk, address, when):
    """It is theirs, so they hear what everybody hears of a silent folder; the reply does not wait for the disk."""
    restrict(app, tree, "far", "data/sound.zarr")
    client = login(app, USER)
    index_of(app)

    def opened(folder):
        reply = in_time(lambda: client.get(f"/api/v1/{address}folder={tree / folder}"))
        return reply.status_code, reply.get_json()
    before = opened("far")
    assert before[0] == 200 and "dead.zarr" in str(before[1])
    (silent_for_a_while if when == "for a while" else type(disk).set)(disk, tree / "far", "waits")
    status, body = opened("far")
    print("GIVEN", address, when, status, body)
    assert (status, body["reason"]) == (503, "storage_silent")
    assert opened("nowhere")[0] == 404
    disk.answer()
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    assert opened("far")[0] == 200


NEW = {"version": "2.0", "panels": []}


@pytest.fixture
def sets(app, tree):
    """A restricted user with a saved panel set of the dataset ``far/dead.zarr``; ``pressed(who, what, sent)`` gives the status, the reply, the seconds."""
    restrict(app, tree, "far/dead.zarr", "data/sound.zarr")
    clients = {who: login(app, who) for who in (USER, ADMIN)}

    def pressed(who, what, sent):
        if what in ("save", "import"):          # as the page writes them
            store = {"abs": sent["dataset"], **sent.get("view", {}).get("store", {"path": sent["dataset"]})}
            sent = {**sent, "datasetAbs": sent["dataset"], "view": {**sent.get("view", {}), "store": store}}
        client, began = clients[who], time.monotonic()
        reply = in_time(lambda: client.delete("/api/v1/sessions/delete?name=" + sent, headers=unsafe_headers(client)) if what == "delete"
                        else client.post("/api/v1/sessions/import", data={"file": (io.BytesIO(json.dumps(sent).encode()), "one.json")}, headers={"X-AnnZarro-CSRF": csrf_of(client)}) if what == "import"
                        else client.post(f"/api/v1/sessions/{what}", json=sent, headers=unsafe_headers(client)))
        print("PRESSED", who, what, reply.status_code, reply.get_data(as_text=True)[:200].replace(str(tree), "<T>"), f"{time.monotonic() - began:.1f} s")
        return reply.status_code, reply.get_json(), time.monotonic() - began
    pressed.clients = clients
    with app.test_request_context("/"):
        pressed.folder = panel_sets.directory(app.config)
    assert pressed(USER, "save", {"name": "old", "dataset": str(tree / "far/dead.zarr"), **NEW})[0] == 200
    return pressed


SETS = [("save", {"name": "new", **NEW}), ("rename", {"old_name": "old", "new_name": "new"}), ("duplicate", {"source_name": "old", "new_name": "new"})]


@pytest.mark.parametrize("press, body", SETS)
def test_a_panel_set_of_a_silent_dataset_is_told_so(app, tree, disk, sets, press, body):
    """The press ends with its reason, and the same press is taken once the disk answers."""
    if press == "save":
        body = {**body, "dataset": str(tree / "far/dead.zarr")}
    silent_for_a_while(disk, tree / "far")
    status, said, _ = sets(USER, press, body)
    assert (status, said["reason"]) == (503, "storage_silent")
    if press == "save":
        names = ("theirs.zarr", "nothing.zarr")
        others = [sets(USER, press, {**body, "dataset": str(tree / "far" / one)}) for one in names]
        assert [status for status, _, _ in others] == [404, 404] and len({str(said).replace(one, "ONE") for one, (_, said, _) in zip(names, others)}) == 1
    disk.answer()
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    assert sets(USER, press, body)[0] == 200


@pytest.mark.parametrize("press, body", [*SETS, ("save", {"name": "admin", **NEW}), ("delete", "old"), ("delete", "admin")])
def test_a_panel_set_of_a_silent_dataset_holds_up_no_other_users_save(app, tree, disk, sets, press, body):
    """Over a set of the administrator's of that dataset too, which the user may be shown."""
    sets(ADMIN, "save", {"name": "admin", "dataset": str(tree / "far/dead.zarr"), **NEW})
    if press == "save":
        body = {**body, "dataset": str(tree / ("data/sound.zarr" if body["name"] == "admin" else "far/dead.zarr"))}
    silent_for_a_while(disk, tree / "far")
    with ThreadPoolExecutor(1) as pool:
        waiting, others, number = pool.submit(sets, USER, press, body), [], 0
        while not waiting.done():
            others.append(sets(ADMIN, "save", {"name": f"theirs{number}", "dataset": str(tree / "data/sound.zarr"), **NEW}))
            number += 1
            time.sleep(0.1)
        waiting.result()
    print("OTHERS", press, len(others), max(seconds for _, _, seconds in others))
    assert all(status == 200 and seconds < 1 for status, _, seconds in others)


@pytest.fixture
def lock(monkeypatch, tree):
    """The lock of the saved sets: ``lock.asked``: every question to the folder of a dataset while it is held; ``lock.before``: called as it is taken."""
    class Lock:
        held, asked, before = False, [], staticmethod(lambda: None)
    through = session_store.locked

    @contextlib.contextmanager
    def locked(sessions_dir):
        Lock.before()
        with through(sessions_dir):
            Lock.held = True
            try:
                yield
            finally:
                Lock.held = False
    monkeypatch.setattr(session_store, "locked", locked)

    def heard(name, real):
        def ask(path=".", *args, **kwargs):
            if Lock.held and isinstance(path, (str, os.PathLike)) and re.match(re.escape(str(tree)) + "/(far|data/[^/]*zarr)(/|$)", os.fspath(path)):
                Lock.asked.append((name, os.fspath(path)))
            return real(path, *args, **kwargs)
        return ask
    for name in ("stat", "lstat", "readlink", "listdir", "scandir", "open"):
        monkeypatch.setattr(os, name, heard(name, getattr(os, name)))
    monkeypatch.setattr("builtins.open", heard("open", open))
    Lock.asked = []
    return Lock


@pytest.mark.parametrize("whose", ["one's own", "another's, seen", "another's, not seen"])
@pytest.mark.parametrize("press", ["save", "save over", "rename", "duplicate", "delete", "import", "rename to a name in use", "duplicate to a name in use"])
def test_no_dataset_is_asked_for_while_the_lock_is_held(app, tree, sets, lock, press, whose):
    """Each press does what it did, or refuses with its reason, and whoever saves meanwhile waits for no disk."""
    sets(ADMIN, "save", {"name": "seen", "dataset": str(tree / "data/sound.zarr"), **NEW})
    sets(ADMIN, "save", {"name": "not seen", "dataset": str(tree / "far/theirs.zarr"), **NEW})
    name = {"one's own": "old", "another's, seen": "seen", "another's, not seen": "not seen"}[whose]
    lock.asked.clear()
    if press.startswith("save"):
        status, said, _ = sets(USER, "save", {"name": name, "dataset": str(tree / "data/sound.zarr"), "overwrite": press == "save over", **NEW})
        due = {"old": 200 if press == "save over" else 409, "seen": 403, "not seen": 409}[name]
    elif press == "import":
        status, said, _ = sets(USER, "import", {"name": name, "dataset": str(tree / "data/sound.zarr"), **NEW})
        due = 409
    elif press == "delete":
        status, said, _ = sets(USER, "delete", name)
        due = {"old": 200, "seen": 403, "not seen": 404}[name]
    else:
        verb, use = press.split()[0], press.endswith("in use")
        status, said, _ = sets(USER, verb, {"old_name" if verb == "rename" else "source_name": "old" if use else name, "new_name": name if use else "new"})
        due = (200 if name == "old" and verb == "rename" else 409) if use else {"old": 200, "seen": 403 if verb == "rename" else 200, "not seen": 404}[name]
    assert status == due, said
    assert not lock.asked


@pytest.mark.parametrize("press, body", SETS[1:])
@pytest.mark.parametrize("times", [1, 9])
def test_a_set_that_is_saved_anew_during_the_look_is_looked_at_anew(app, tree, sets, lock, press, body, times):
    """It names a dataset by then that is not theirs: refused; and where it is saved anew at every look, the press is "busy". Both names stay as they are."""
    folder, count = pathlib.Path(sets.folder), []

    def saved_anew():
        if len(count) < times:
            count.append(1)
            stored = json.loads((folder / "old.json").read_text())
            (folder / "old.json").write_text(json.dumps({**stored, "dataset": str(tree / "far/theirs.zarr"), "times": len(count)}))
    lock.before = saved_anew
    status, said, _ = sets(USER, press, body)
    lock.before = lambda: None
    assert status == 404 if times == 1 else said["reason"] == "busy" and len(count) == 3
    assert sorted(one.name for one in folder.glob("*.json")) == ["old.json"] and json.loads((folder / "old.json").read_text())["times"] == len(count)


@pytest.mark.parametrize("press, body", SETS[1:])
@pytest.mark.parametrize("written", ["{", "[]", ""])
def test_a_set_that_cannot_be_read_is_left_as_it_is(app, sets, press, body, written):
    """Neither renamed nor copied: its file stays, for whoever may mend it."""
    file = pathlib.Path(sets.folder) / "old.json"
    file.write_text(written)
    for who in (USER, ADMIN):
        assert sets(who, press, body)[0] >= 400
        assert [one.name for one in file.parent.glob("*.json")] == ["old.json"] and file.read_text() == written


@pytest.mark.parametrize("press, body", SETS[1:])
@pytest.mark.parametrize("whose", ["theirs", "another's"])
@pytest.mark.parametrize("readings", [1, 2, 3])
def test_a_set_whose_file_fails_to_be_read_is_neither_renamed_nor_copied(tree, sets, monkeypatch, press, body, whose, readings):
    """The folder of the sets stumbles for some readings: the press ends, and nothing is written."""
    folder = pathlib.Path(sets.folder)
    if whose == "another's":
        sets(ADMIN, "save", {"name": "seen", "dataset": str(tree / "far/theirs.zarr"), **NEW})
        body = {name: "seen" if text == "old" else text for name, text in body.items()}
    before, failed, through = {one.name: one.read_text() for one in folder.glob("*.json")}, [], open

    def stumbles(file, *args, **kwargs):
        if str(file) == str(folder / ("old.json" if whose == "theirs" else "seen.json")) and len(failed) < readings:
            failed.append(1)
            raise OSError(errno.EIO, "Input/output error", str(file))
        return through(file, *args, **kwargs)
    monkeypatch.setattr("builtins.open", stumbles)
    status = sets(USER, press, body)[0]
    monkeypatch.setattr("builtins.open", through)
    assert failed and status >= 400 and {one.name: one.read_text() for one in folder.glob("*.json")} == before


@pytest.mark.parametrize("named, due", [(("far/dead.zarr", "data/sound.zarr"), 503), (("data/sound.zarr", "far/dead.zarr"), 503), (("far/dead.zarr", "far/theirs.zarr"), 404),
                                        (("far/theirs.zarr", "far/dead.zarr"), 404), (("data/other.zarr", "far/dead.zarr"), 404), (("far/dead.zarr", "data/other.zarr"), 404)])
def test_a_set_of_two_datasets_is_said_not_to_answer_only_where_both_are_theirs(app, tree, disk, sets, named, due):
    shutil.copytree(FIXTURE, tree / "data/other.zarr")
    first, second = (str(tree / one) for one in named)
    assert sets(ADMIN, "save", {"name": "two", "dataset": first, "view": {"store": {"path": second}}, **NEW})[0] == 200
    assert sets(USER, "duplicate", {"source_name": "two", "new_name": "sound"})[0] == (200 if due == 503 else 404)
    silent_for_a_while(disk, tree / "far")
    status, said, _ = sets(USER, "duplicate", {"source_name": "two", "new_name": "new"})
    assert status == due and (due == 404 or said["reason"] == "storage_silent")
    assert due == 503 or said == sets(USER, "duplicate", {"source_name": "no set", "new_name": "new"})[1] or "two" in str(said)


@pytest.mark.parametrize("many", [40, 200])
def test_the_list_of_sets_comes_beside_a_silent_disk(app, tree, disk, sets, many):
    """One's own stay, and nothing is said of their dataset; those of others whose datasets are not told are left out."""
    for number in range(many):
        (tree / f"far/n{number}.zarr").mkdir()
        assert sets(ADMIN, "save", {"name": f"far{number}", "dataset": str(tree / f"far/n{number}.zarr"), **NEW})[0] == 200
    sets(ADMIN, "save", {"name": "seen", "dataset": str(tree / "data/sound.zarr"), **NEW})
    sets(USER, "save", {"name": "sound", "dataset": str(tree / "data/sound.zarr"), **NEW})
    restrict(app, tree, "far", "data/sound.zarr")

    def listed():
        began = time.monotonic()
        said = {one["name"]: one.get("dataset_available", "not said") for one in in_time(lambda: sets.clients[USER].get("/api/v1/sessions/list")).get_json()}
        print("SETS", len(said), f"{time.monotonic() - began:.1f} s")
        assert time.monotonic() - began < 8
        return said
    before = listed()
    assert len(before) == many + 3 and set(before.values()) == {True}
    silent_for_a_while(disk, tree / "far")
    assert listed() == {"old": "not said", "seen": True, "sound": True}
    disk.answer()
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    assert listed() == before


def test_a_set_of_ones_own_is_deleted_whatever_its_disk_does(app, tree, disk, sets):
    """At once; the reply, which hides the folders above what was given to them, waits for these as every reply to them does."""
    disk.set(tree / "far", "waits")
    with ThreadPoolExecutor(1) as pool:
        press = pool.submit(sets, USER, "delete", "old")
        time.sleep(1)
        assert not (pathlib.Path(sets.folder) / "old.json").exists()
        assert press.result()[0] == 200


@pytest.mark.parametrize("press, body", SETS)
def test_a_slow_disk_is_waited_for(app, tree, disk, sets, press, body):
    if press == "save":
        body = {**body, "dataset": str(tree / "far/dead.zarr")}
    silent_for_a_while(disk, tree / "far")
    threading.Timer(2, disk.answer).start()
    assert sets(USER, press, body)[0] == 200


def test_a_right_follows_the_link_once_it_can_be_followed(app, tree, disk):
    """A link in a folder of theirs that leads to what was not given: not theirs before, during and after the silence."""
    restrict(app, tree, "data")
    client = login(app, USER)
    assert info(client, tree / "data/link.zarr")[0] == 404
    silent_for_a_while(disk, tree / "far")
    with app.test_request_context("/"):
        assert access.may_read_or_not_known(USER, str(tree / "data/link.zarr")) is None and access.may_read(USER, str(tree / "data/link.zarr")) is False
        assert access.may_read(USER, str(tree / "data/sound.zarr")) is True
    assert info(client, tree / "data/link.zarr")[0] in (404, 503)
    disk.answer()
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    assert info(client, tree / "data/link.zarr")[0] == 404 and info(client, tree / "data/sound.zarr")[0] == 200


def test_a_search_in_a_silent_folder_says_so_to_whom_it_was_given(app, tree, disk):
    """Of every other folder there the reply is one, after the same time: that of a folder that is not there."""
    (tree / "far" / "deep").mkdir()
    index_of(app)
    disk.set(tree / "far", "waits")
    status, _, body, _ = described(login(app, USER), folder=str(tree / "far" / "deep"))
    assert (status, body["reason"]) == (503, "storage_silent")
    disk.answer()
    restrict(app, tree, "data/sound.zarr")
    client, folders = login(app, USER), ("deep", "none")

    def said():
        found = {one: described(client, folder=str(tree / "far" / one)) for one in folders}
        print("FOLDERS", found)
        assert abs(found["deep"][3] - found["none"][3]) < 1
        return {one: (reply[0], str(reply[2]).replace(one, "ONE")) for one, reply in found.items()}
    sound = said()
    silent_for_a_while(disk, tree / "far")
    assert said() == sound and sound["deep"] == sound["none"] and sound["deep"][0] == 404


def test_a_hit_reached_over_a_silent_folder_is_left_out(app, tree, disk):
    """It lies on a disk that answers; the way it is listed by leads over one that does not."""
    (tree / "data" / "mounted").mkdir()
    (tree / "data" / "mounted" / "by a link.zarr").symlink_to(tree / "far" / "dead.zarr")
    os.remove(tree / "data" / "link.zarr")
    client = login(app, USER)
    index_of(app)
    assert {"by a link.zarr", "sound.zarr"} <= described(client)[1]
    disk.set(tree / "data" / "mounted", "waits")
    status, found, _, seconds = described(client)
    assert (status, found) == (200, {"sound.zarr"}) and seconds < 6


def test_the_index_of_the_descriptions_goes_on_and_keeps_what_it_had(app, tree, disk):
    from annzarro.server import text_index

    def enumerate_all():
        with app.test_request_context("/"):         # as the crawl does
            return text_index._enumerate(app.config, time.monotonic() + 60, 100)
    everything = in_time(enumerate_all)
    disk.set(tree / "far", "waits")
    stores, whole = in_time(enumerate_all)
    assert {one["name"] for one in everything[0]} >= {"sound.zarr", "link.zarr"} and everything[1] is False
    assert [one["name"] for one in stores] == ["sound.zarr"] and whole == "silent"


@pytest.mark.parametrize("follows", [True, False])
def test_a_sound_dataset_is_read_beside_a_silent_data_folder_whatever_links_are_followed(tree, disk, follows):
    app = make_app(tree, refresh_min_interval_s=0, allowed_dirs=[str(tree / "far")], follow_symlinks_outside=follows)
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    for path in ("data/info", "data/dataset_structure"):
        reply = in_time(lambda: client.get(f"/api/v1/{path}", query_string={"dataset_path": str(tree / "data" / "sound.zarr")}))
        assert reply.status_code == 200, (path, reply.get_json())


@pytest.mark.parametrize("address", ["/api/v1/datasets", "/api/v1/datasets/folder", "/api/v1/datasets/folder?folder=data"])
def test_a_silent_data_folder_is_no_empty_list(app, tree, disk, address):
    client = login(app, USER)
    address = address.replace("=data", f"={tree / 'data'}")
    disk.set(tree / "data", "waits")
    reply = in_time(lambda: client.get(address))
    assert (reply.status_code, reply.get_json()["reason"]) == (503, "storage_silent")
    disk.answer()
    until = time.monotonic() + 5
    while (status := in_time(lambda: client.get(address)).status_code) != 200 and time.monotonic() < until:
        time.sleep(0.1)
    assert status == 200


def test_no_second_thread_waits_for_the_same_dataset(app, tree, disk):
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    in_time(lambda: info(client, tree / "far" / "dead.zarr"))
    before = threading.active_count()
    for _ in range(20):
        status, _, took, _ = in_time(lambda: info(client, tree / "far" / "dead.zarr"))
        assert status == 503 and took < 1
    assert threading.active_count() <= before + 1


def test_a_disk_that_answers_again_is_read_without_a_restart(app, tree, disk):
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    assert in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0] == 503
    disk.answer()
    until = time.monotonic() + 5
    while (status := in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0]) != 200 and time.monotonic() < until:
        time.sleep(0.1)
    assert status == 200


def test_a_disk_that_needs_eight_seconds_is_read_soon_after_it_by_a_page_that_asks_on(app, tree, disk):
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    began, awake = time.monotonic(), []
    threading.Timer(8, lambda: (awake.append(time.monotonic()), disk.answer())).start()
    said = []
    while time.monotonic() - began < 30:
        status, _, _, after = in_time(lambda: info(client, tree / "far" / "dead.zarr"))
        said.append((status, round(time.monotonic() - began, 1)))
        if status != 503:
            break
        time.sleep(float(after))
    print("ASKED", said)
    assert status == 200 and awake and time.monotonic() - awake[0] < 2 * float(storage_look.RETRY_AFTER_S), said


def restrict(app, tree, *paths):
    access.set_restricted(app.config, USER, True)
    access.update_entry(app.config, USER, lambda entry: entry.update(grants=[{"kind": "store", "path": str(tree / one)} for one in paths]))


def test_who_may_not_read_it_hears_the_same_of_every_name(app, tree, disk):
    """A dataset that was not given, one that does not exist, both beside a silent one of theirs."""
    restrict(app, tree, "far/dead.zarr", "data/sound.zarr")
    client, said = login(app, USER), {}
    disk.set(tree / "far", "waits")
    for name in ("theirs.zarr", "nothing.zarr"):
        path = str(tree / "far" / name)
        status, body, _, _ = in_time(lambda path=path: info(client, path))
        said[name] = (status, str(body).replace(path, "PATH"))
    assert said["theirs.zarr"] == said["nothing.zarr"] and said["theirs.zarr"][0] == 404
    assert in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0] == 503
    assert in_time(lambda: info(client, tree / "data" / "sound.zarr"))[0] == 200


def silent_for_a_while(disk, folder, way="waits"):
    """The disk has been silent for longer than the server keeps where the grants lead (``access.RESOLVE_TTL_S``)."""
    disk.set(folder, way)
    access._resolved.clear()


def test_a_dataset_given_by_a_link_is_said_not_to_answer_by_its_shown_name(app, tree, disk):
    """The user is shown the name of the place the link leads to; it was followed while the disk answered."""
    restrict(app, tree, "data/link.zarr")
    client = login(app, USER)
    assert info(client, "dead.zarr")[0] == 200, "the case: that is its name"
    silent_for_a_while(disk, tree / "far")
    said = {one: in_time(lambda one=one: info(client, one))[:2] for one in ("dead.zarr", "theirs.zarr", "nothing.zarr", *(str(tree / "far" / n) for n in ("dead.zarr", "theirs.zarr", "nothing.zarr")))}
    print("SAID", {one.replace(str(tree), "<T>"): (status, body.get("reason")) for one, (status, body) in said.items()})
    own = said.pop("dead.zarr")
    assert (own[0], own[1].get("error")) == (503, WORDS)
    assert {status for status, _ in said.values()} == {404}, "every name that is not shown gets one answer"
    disk.answer()
    assert in_time(lambda: info(client, "dead.zarr"))[0] == 200


@pytest.mark.parametrize("lies", ["data/sound.zarr", "far/theirs.zarr"])
def test_a_name_that_opens_nothing_is_missing_beside_a_silent_disk_too(app, tree, disk, lies):
    """That another dataset of the same user does not answer changes nothing for it."""
    restrict(app, tree, "data/link.zarr", lies)
    client, root, name = login(app, USER), login(app, ADMIN), os.path.basename(lies)
    assert info(client, name)[0] == 200, "the case: that is its name"
    gone = root.delete(f"/api/v1/admin/users/{USER}/grants", json={"path": str(tree / lies)}, headers=unsafe_headers(root))
    assert gone.status_code == 200, gone.get_json()
    both = (name, lies)
    before = [info(client, one)[0] for one in both]
    silent_for_a_while(disk, tree / "far")
    said = [in_time(lambda one=one: info(client, one))[:2] for one in both]
    print("MISSING", lies, "| all answer:", before, "| beside a silent one:", [(status, body.get("reason")) for status, body in said])
    assert before == [404, 404]
    assert [status for status, _ in said] == [404, 404]


@pytest.mark.parametrize("way", ["waits", "fails"])
def test_every_name_that_is_not_shown_gets_one_answer(app, tree, disk, way):
    """A shown name opens its dataset or says that it does not answer; the others are not there, whether the disks answer or not."""
    restrict(app, tree, "data/link.zarr", "data/sound.zarr")
    client = login(app, USER)
    others = ("far/dead.zarr", f"{tree.name}/far/dead.zarr", "data/sound.zarr")
    names = ("dead.zarr", "sound.zarr", *others, "other/dead.zarr", "other/sound.zarr")
    assert [info(client, one)[0] for one in names] == [200, 200, 404, 404, 404, 404, 404], "the case: these are their names, and no others"
    silent_for_a_while(disk, tree / "far", way)
    said = {one: in_time(lambda one=one: info(client, one)) for one in names}
    print("NAMES", way, {one.replace(tree.name, "<T>"): (status, body.get("reason"), f"{took:.2f} s") for one, (status, body, took, _) in said.items()})
    assert said["sound.zarr"][0] == 200 and said["dead.zarr"][0] == 503, "the names they are shown"
    told = {(status, str(body).replace(one, "NAME")) for one, (status, body, _, _) in said.items() if "/" in one}
    assert len(told) == 1 and told.pop()[0] == 404
    pasted = in_time(lambda: client.post("/api/v1/datasets/lookup", json={"paths": list(names[2:])}, headers=unsafe_headers(client)).get_json())["results"]
    assert [one["status"] for one in pasted] == ["unavailable"] * 5, pasted


def test_many_datasets_on_one_silent_disk_cost_one_wait(app, tree, disk):
    """Each grant is a look of its own; the request waits its seconds once."""
    restrict(app, tree, "data/sound.zarr", *(f"far/{n}.zarr" for n in range(12)))
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    status, _, took, _ = in_time(lambda: info(client, tree / "data" / "sound.zarr"))
    assert status == 200 and took < SOON_S


def test_a_disk_that_goes_silent_between_two_requests_holds_none_of_them(app, tree, disk):
    """It answered a moment ago: on a busy server it always did, and each request of that moment is a thread."""
    client = login(app, USER)
    assert info(client, tree / "far" / "dead.zarr")[0] == 200
    disk.set(tree / "far", "waits")
    assert in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0] == 503


def test_the_threads_of_the_looks_are_used_again_and_few_are_kept(tmp_path):
    before = threading.active_count()
    for n in range(200):
        assert disk_looks.ask("row", str(tmp_path / str(n)), lambda n=n: n) == n
    assert threading.active_count() <= before + 1
    with ThreadPoolExecutor(30) as pool:
        list(pool.map(lambda n: disk_looks.ask("row", str(tmp_path / str(n)), lambda: time.sleep(0.2)), range(30)))
    time.sleep(0.2)
    assert len(disk_looks._idle) <= disk_looks.KEPT and threading.active_count() <= before + disk_looks.KEPT


def test_nobody_who_is_not_signed_in_makes_the_server_look(app, tree, disk):
    disk.set(tree / "far", "waits")
    assert info(app.test_client(), tree / "far" / "dead.zarr")[0] == 401 and disk.n == 0


def test_beyond_the_bound_no_further_thread_is_begun(app, tree, disk, monkeypatch):
    monkeypatch.setattr(disk_looks, "MOST_OUT", 2)
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    for name in ("dead.zarr", "theirs.zarr"):
        assert in_time(lambda name=name: info(client, tree / "far" / name))[0] == 503
    looks = len(disk_looks._out)
    assert in_time(lambda: info(client, tree / "far" / "third.zarr"))[0] == 503       # its folder is asked, once for all
    for name in ("fourth.zarr", "made/up/fifth.zarr", "made/up2/sixth.zarr"):
        status, _, took, _ = in_time(lambda name=name: info(client, tree / "far" / name))
        assert (status, len(disk_looks._out)) == (503, looks + 1) and took < 1, name
    assert in_time(lambda: info(client, tree / "data" / "sound.zarr"))[0] == 200


def test_an_administrator_who_gives_a_silent_folder_hears_that_and_nothing_is_written(app, tree, disk):
    root = login(app, ADMIN)
    before = access.entry_of(USER, app.config)
    disk.set(tree / "far", "waits")
    reply = in_time(lambda: root.post(f"/api/v1/admin/users/{USER}/grants", json={"kind": "store", "path": str(tree / "far" / "dead.zarr")}, headers=unsafe_headers(root)))
    assert reply.status_code == 503 and reply.get_json()["reason"] == "not_known"
    assert access.entry_of(USER, app.config) == before


@pytest.mark.parametrize("kind,what", [("store", "data/sound.zarr"), ("dir", "data")])
def test_a_sound_folder_is_given_by_its_path_beside_a_silent_one(app, tree, disk, kind, what):
    """The list of folders cannot be made then, and its sentence says: type the path."""
    root = login(app, ADMIN)
    disk.set(tree / "far", "waits")
    listed = in_time(lambda: root.get("/api/v1/admin/data-roots").get_json()["roots"])
    assert listed and all(one["active"] is None for one in listed), "the case: which folders count is not known"
    reply = in_time(lambda: root.post(f"/api/v1/admin/users/{USER}/grants", json={"kind": kind, "path": str(tree / what)}, headers=unsafe_headers(root)))
    assert reply.status_code == 201, reply.get_json()
    assert [(g["kind"], g["path"]) for g in access.entry_of(USER, app.config)["grants"]] == [(kind, str(tree / what))]


def test_what_is_taken_is_taken_though_the_disk_is_silent(app, tree, disk):
    restrict(app, tree, "far/dead.zarr", "data/sound.zarr")
    root = login(app, ADMIN)
    disk.set(tree / "far", "waits")
    reply = in_time(lambda: root.delete(f"/api/v1/admin/users/{USER}/grants", json={"path": str(tree / "far" / "dead.zarr")}, headers=unsafe_headers(root)))
    assert reply.status_code == 200
    assert [one["path"] for one in access.entry_of(USER, app.config)["grants"]] == [str(tree / "data" / "sound.zarr")]


def test_a_sound_dataset_beside_a_silent_folder_opens_whatever_names_were_asked_for_in_that(app, tree, disk):
    """As many looks out as there may be, at names that somebody made up in a folder of the data directory itself."""
    (tree / "data" / "dead").mkdir()
    disk.set(tree / "data" / "dead", "waits")
    names = [""] + [f"{n}.zarr" if n % 2 else f"{n}/deep/x.zarr" for n in range(disk_looks.MOST_OUT + 5)]       # the folder itself is asked too
    clients = [login(app, USER) for _ in range(35)]
    for part in (names[:35], names[35:]):
        with ThreadPoolExecutor(35) as pool:
            said = list(pool.map(lambda pair: info(pair[0], tree / "data" / "dead" / pair[1])[0], zip(clients, part)))
        assert set(said) == {503}
    assert disk_looks.MOST_OUT <= len(disk_looks._out) <= disk_looks.MOST_OUT + 8, "the case"
    status, _, took, _ = in_time(lambda: info(clients[0], tree / "data" / "sound.zarr"))
    print("SOUND", status, round(took, 2), "out", len(disk_looks._out))
    assert status == 200 and took < 3


def test_a_storage_put_in_the_place_of_a_dead_one_is_read_without_a_restart(app, tree, disk, monkeypatch):
    """The dead one is taken off and another put there: who still asks the dead one never has an answer."""
    monkeypatch.setattr(disk_looks, "JOINED_S", 4.0, raising=False)       # a minute
    client = login(app, USER)
    disk.set(tree / "far", "waits")
    assert in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0] == 503
    disk.place = None       # from now on the place answers; the look before still waits
    until, status = time.monotonic() + 12, None
    while status != 200 and time.monotonic() < until:
        status = in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0]
        time.sleep(0.2)
    assert status == 200 and not disk._answers.is_set()


def test_a_look_that_comes_back_late_takes_away_itself_alone(monkeypatch):
    now, first, second = [100.0], threading.Event(), threading.Event()
    monkeypatch.setattr(disk_looks, "time", type("Clock", (), {"monotonic": staticmethod(lambda: now[0])}))
    begin = lambda until: disk_looks.begin("row", "/row", lambda: until.wait(30))       # noqa: E731
    old = begin(first)
    assert begin(second) is old
    now[0] += 61
    new = begin(second)
    first.set()
    assert old.done.wait(5) and new is not old and begin(first) is new
    second.set()
    assert new.done.wait(5) and ("row", "/row") not in disk_looks._out and not {old, new} & disk_looks._all


def test_a_disk_that_never_answers_holds_few_threads(monkeypatch):
    """Asked once a minute for a day."""
    now, never, seen = [100.0], threading.Event(), set()
    monkeypatch.setattr(disk_looks, "time", type("Clock", (), {"monotonic": staticmethod(lambda: now[0])}))
    for _ in range(24 * 60):
        seen.add(disk_looks.begin("row", "/never", lambda: never.wait(60)))
        now[0] += 60
    never.set()
    assert all(one.done.wait(5) for one in seen) and 40 < len(seen) <= 54, len(seen)


def test_no_two_questions_share_a_name():
    """Who asks for the same name shares the answer: "is it a folder" must not be answered by "is it there"."""
    asked = {}
    for file in pathlib.Path(annzarro.__file__).parent.joinpath("server").rglob("*.py"):
        for what, question in re.findall(r"""\b(?:ask|begin)\("(\w+)", \w+, (.+)\)""", file.read_text()):
            asked.setdefault(what, set()).add(question)
    assert len(asked) >= 7 and all(len(questions) == 1 for questions in asked.values()), asked


#: Lists in Admin and for scripts: address, what is found while all disks answer, what of it while one does not
ADDRESSES = {
    "directories/list?path={tree}/data": ("sound.zarr", "link.zarr"),
    "core/datasets": ("sound.zarr", "link.zarr"),
    "core/datasets?dir={tree}/data": ("sound.zarr", "link.zarr"),
    "admin/data-roots/browse?path={tree}": ("data", "far"),
    "admin/data-roots/browse?path={tree}/data": ("sound.zarr", "link.zarr"),
    "admin/data-roots/datasets?root={tree}/data": ("sound.zarr", None),
}


@pytest.fixture
def lists(tree, disk):
    """``asked(who, address)`` on a server where an administrator may add folders: the status and what the reply says."""
    (tree / "data" / "away").symlink_to(tree / "far")
    app = make_app(tree, refresh_min_interval_s=0, allowed_dirs=[str(tree / "far")], admin_data_roots=[str(tree)])

    def asked(who, address, client={}):
        client.setdefault((id(app), who), None)
        client[id(app), who] = client[id(app), who] or login(app, who)
        began = time.monotonic()
        reply = in_time(lambda: client[id(app), who].get("/api/v1/" + address.format(tree=tree)))
        print("LIST", who, address, reply.status_code, reply.get_data(as_text=True)[:600].replace(str(tree), "<T>"), f"{time.monotonic() - began:.1f} s")
        return reply.status_code, reply.get_json()
    asked.app = app
    return asked


@pytest.mark.parametrize("address", ADDRESSES)
@pytest.mark.parametrize("way", ["just now", "for a while"])
def test_a_list_names_the_others_beside_a_silent_storage(lists, tree, disk, address, way):
    sound, dead = ADDRESSES[address]
    status, body = lists(ADMIN, address)
    assert status == 200 and sound in str(body) and (dead is None or dead in str(body))
    (silent_for_a_while if way == "for a while" else type(disk).set)(disk, tree / "far", "waits")
    status, body = lists(ADMIN, address)
    body.pop("path", None)
    assert status == 200 and sound in str(body) and (dead is None or f"/{dead}'" not in str(body))
    disk.answer()
    status, body = lists(ADMIN, address)
    assert status == 200 and sound in str(body) and (dead is None or dead in str(body))


@pytest.mark.parametrize("address", ["directories/list?path={tree}/far", "admin/data-roots/browse?path={tree}/far", "admin/data-roots/datasets?root={tree}/far"])
def test_a_silent_folder_itself_is_said_not_to_answer(lists, tree, disk, address):
    assert lists(ADMIN, address)[0] == 200
    disk.set(tree / "far", "waits")
    status, body = lists(ADMIN, address)
    assert status == 503 and "does not answer" in body["error"]


def test_the_old_list_of_a_user_names_what_else_is_theirs(lists, tree, disk):
    restrict(lists.app, tree, "far", "data/sound.zarr")
    assert "dead.zarr" in str(lists(USER, "core/datasets"))
    disk.set(tree / "far", "waits")
    status, body = lists(USER, "core/datasets")
    assert status == 200 and [one["name"].lower() for one in body["datasets"]] == ["sound"]


OWN_LISTS = {"core/datasets": lambda body: body["datasets"], "datasets/folder": lambda body: body["entries"], "datasets": lambda body: body}


@pytest.mark.parametrize("address", OWN_LISTS)
@pytest.mark.parametrize("how", ["waits", "fails"])
def test_a_list_of_which_nothing_is_known_is_not_an_empty_one(lists, tree, disk, monkeypatch, address, how):
    """The storage of the one dataset of a user is silent: that is said, and the list is whole again at the next request."""
    monkeypatch.setattr(access, "RESOLVE_TTL_S", 0)
    restrict(lists.app, tree, "far/dead.zarr")
    before = lists(USER, address)
    assert before[0] == 200 and len(OWN_LISTS[address](before[1])) == 1
    disk.set(tree / "far", how)
    status, body = lists(USER, address)
    assert status == 503 and "cannot be checked just now" in body["error"] and str(tree) not in str(body)
    disk.answer()
    assert lists(USER, address) == before


@pytest.mark.parametrize("address", OWN_LISTS)
@pytest.mark.parametrize("given, listed", [([], []), (["far/not there.zarr"], []), (["far/dead.zarr", "data/sound.zarr"], ["sound.zarr"])], ids=["nothing", "not there", "two"])
def test_an_empty_list_stays_one_and_a_list_with_a_name_in_it_too(lists, tree, disk, monkeypatch, address, given, listed):
    monkeypatch.setattr(access, "RESOLVE_TTL_S", 0)
    restrict(lists.app, tree, *given)
    if "far/not there.zarr" not in given:        # that one is known not to be there
        disk.set(tree / "far", "waits")
    status, body = lists(USER, address)
    assert status == 200 and [os.path.basename(one["path"]) for one in OWN_LISTS[address](body)] == listed


@pytest.mark.parametrize("address", OWN_LISTS)
def test_the_list_of_who_was_given_a_web_address_alone_is_known_beside_a_silent_folder(lists, tree, disk, monkeypatch, address):
    monkeypatch.setattr(access, "RESOLVE_TTL_S", 0)
    restrict(lists.app, tree)
    access.update_entry(lists.app.config, USER, lambda entry: entry.update(grants=[{"kind": "remote", "path": "https://example.org/a.zarr"}]))
    disk.set(tree / "far", "waits")
    status, body = lists(USER, address)
    assert status == 200 and OWN_LISTS[address](body) == []


@pytest.mark.parametrize("who", [USER, ADMIN, "nobody signs in"])
@pytest.mark.parametrize("address", OWN_LISTS)
def test_an_empty_data_directory_is_an_empty_list_to_everybody_else(lists, tree, disk, who, address):
    name, nobody = ADMIN if who == ADMIN else USER, {}
    if who == "nobody signs in":
        app = make_app(tree, refresh_min_interval_s=0, allowed_dirs=[str(tree / "far")], auth=False)
        nobody["client"] = {(id(lists.app), name): app.test_client()}
    shutil.rmtree(tree / "data" / "sound.zarr")
    for link in ("link.zarr", "away"):
        (tree / "data" / link).unlink()
    disk.set(tree / "far", "waits")
    status, body = lists(name, address, **nobody)
    assert status == 200 and [one for one in OWN_LISTS[address](body) if one.get("name") != "sessions"] == []


def test_server_health_comes_beside_a_silent_storage(lists, tree, disk):
    before = lists(ADMIN, "admin/health")
    assert before[0] == 200 and "does not answer" not in str(before[1]["warnings"])
    disk.set(tree / "far", "waits")
    for _ in range(2):
        status, body = lists(ADMIN, "admin/health")
        assert status == 200 and body.keys() == before[1].keys() and "does not answer" in str(body["warnings"])
    assert lists(ADMIN, "status")[1]["data"]["zarr_file_count"] == 1


@pytest.mark.parametrize("press, sound, silent, said", [
    ("cache/reset?dataset_path={tree}/far/dead.zarr", 200, 503, "cannot be checked just now"),
    ("admin/data-roots", 201, 503, "not known now"),
    ("admin/access/check?user=alice&path={tree}/far/dead.zarr", 200, 200, "Until it does, this user does not read it"),
    ("admin/access/check?user=alice&path={tree}/far/dead.zarr", 200, 200, "This user is not restricted: if it lies")])
def test_a_press_in_admin_for_a_silent_folder_is_told_so(app, tree, disk, press, sound, silent, said):
    """Resetting the cache of a dataset, adding a folder, asking who reads a dataset: in seconds, and as ever once the disk answers."""
    if "data-roots" in press:
        app = make_app(tree, admin_data_roots=[str(tree)])
    elif "not restricted" not in said:
        restrict(app, tree, "far")
    client = login(app, ADMIN)

    def pressed():
        address = "/api/v1/" + press.format(tree=tree)
        reply = in_time(lambda: client.get(address) if "check" in press else client.post(address, json={"path": str(tree / "far")}, headers=unsafe_headers(client)))
        print("PRESS", address.replace(str(tree), "<T>"), reply.status_code, reply.get_data(as_text=True)[:300].replace(str(tree), "<T>"))
        return reply.status_code, str(reply.get_json())
    disk.set(tree / "far", "waits")
    status, reply = pressed()
    assert status == silent and said in reply
    disk.answer()
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    status, reply = pressed()
    assert status == sound and said not in reply


#: where the panel sets are kept, and whether that is known while the data directory says nothing
KEPT = {"named": ("sets", True), "new": ("state/panel-sets", True), "old": ("data/sessions", False), "none yet": ("state/panel-sets", False)}


@pytest.fixture
def kept(tree, disk, monkeypatch):
    """A server whose panel sets are kept in one of :data:`KEPT`, two of them there; and the names in each folder."""
    monkeypatch.setattr(os, "scandir", disk._asked(os.scandir))
    theirs = str(tree / "far" / "theirs.zarr")

    def make(where, **more):
        folder = tree / KEPT[where][0]
        if where != "none yet":
            folder.mkdir(parents=True)
            for name in ("one", "two"):
                (folder / f"{name}.json").write_text(json.dumps({"name": name, "dataset": theirs, "datasetAbs": theirs, "owner": USER, "panels": []}))
        if where == "named":
            more["panel_sets_dir"] = str(folder)
        return make_app(tree, refresh_min_interval_s=0, allowed_dirs=[str(tree / "far")], state_dir=str(tree / "state"), **more)
    make.set = lambda name: {"name": name, "dataset": theirs, "datasetAbs": theirs, "version": "2.0", "panels": []}
    make.files = lambda: {where: sorted(one.name for one in (tree / folder).glob("*.json")) for where, (folder, _) in KEPT.items() if where != "none yet"}
    make.listed = lambda client: sorted(one["name"] for one in client.get("/api/v1/sessions/list").get_json())
    return make


@pytest.mark.parametrize("who", ["restricted", "not restricted", "nobody signs in"])
@pytest.mark.parametrize("where", KEPT)
def test_the_panel_sets_beside_a_data_directory_that_does_not_answer(kept, tree, disk, where, who):
    """They are listed and changed where it is known in which folder they are kept; else each press says that it is not, and nothing is written."""
    app = kept(where, auth=who != "nobody signs in")
    if who == "restricted":
        restrict(app, tree, "far/theirs.zarr")
    client = login(app, USER) if who != "nobody signs in" else app.test_client()
    head, before = unsafe_headers(client) if who != "nobody signs in" else {}, kept.files()
    disk.set(tree / "data", "waits")
    said = {name: in_time(press) for name, press in {
        "list": lambda: client.get("/api/v1/sessions/list"), "load": lambda: client.get("/api/v1/sessions/load?name=one"),
        "export": lambda: client.get("/api/v1/sessions/export?name=one"), "exists": lambda: client.get("/api/v1/sessions/exists?name=one"),
        "save": lambda: client.post("/api/v1/sessions/save", json=kept.set("three"), headers=head),
        "rename": lambda: client.post("/api/v1/sessions/rename", json={"old_name": "two", "new_name": "four"}, headers=head),
        "copy": lambda: client.post("/api/v1/sessions/duplicate", json={"source_name": "one", "new_name": "five"}, headers=head),
        "import": lambda: client.post("/api/v1/sessions/import", data={"file": (io.BytesIO(json.dumps(kept.set("six")).encode()), "six.json")},
                                      headers={k: v for k, v in head.items() if k != "Content-Type"}, content_type="multipart/form-data"),
        "delete": lambda: client.delete("/api/v1/sessions/delete?name=one", headers=head)}.items()}
    codes = {name: reply.status_code for name, reply in said.items()}
    if KEPT[where][1]:
        assert set(codes.values()) == {200}, codes
        assert kept.files()[where] == ["five.json", "four.json", "six.json", "three.json"]
        return
    assert set(codes.values()) == {503}, codes
    assert {reply.get_json()["reason"] for reply in said.values()} == {"unsure"} and kept.files() == before
    disk.answer()
    assert kept.listed(client) == ([] if where == "none yet" else ["one", "two"])
    assert client.post("/api/v1/sessions/save", json=kept.set("three"), headers=head).status_code == 200
    assert kept.files()["old" if where == "old" else "new"] == sorted([*before["old" if where == "old" else "new"], "three.json"])


@pytest.mark.parametrize("fails", ["data/sessions", "state/panel-sets"])
def test_a_set_is_saved_where_the_others_are_listed_or_not_at_all(kept, tree, disk, fails):
    """One error of either folder while a set is saved: it does not say that the folder holds none."""
    app = kept("old" if fails == "data/sessions" else "new")
    if fails == "state/panel-sets":         # the sets were copied, and the old ones left
        shutil.copytree(tree / "state" / "panel-sets", tree / "data" / "sessions")
    client = login(app, USER)
    before, listed = kept.files(), kept.listed(client)
    disk.set(tree / fails, "fails")
    reply = in_time(lambda: client.post("/api/v1/sessions/save", json=kept.set("three"), headers=unsafe_headers(client)))
    disk.answer()
    after = kept.listed(client)
    print("SAVED WHILE ONE FOLDER GIVES AN ERROR", fails, reply.status_code, listed, after, kept.files())
    assert set(listed) <= set(after) and ("three" in after) is (reply.status_code == 200)
    assert reply.status_code == 503 and kept.files() == before


def test_a_folder_this_account_may_not_read_holds_no_sets_as_ever(kept, tree, monkeypatch):
    app, real = kept("old"), os.scandir

    def scandir(path="."):
        if os.fspath(path) == str(tree / "data" / "sessions"):
            raise PermissionError(errno.EACCES, "made to be closed", path)
        return real(path)
    monkeypatch.setattr(os, "scandir", scandir)
    client = login(app, USER)
    assert client.post("/api/v1/sessions/save", json=kept.set("three"), headers=unsafe_headers(client)).status_code == 200
    assert kept.files()["new"] == ["three.json"]


@pytest.mark.parametrize("where", KEPT)
def test_the_users_come_and_one_is_removed_beside_it(kept, tree, disk, where):
    """What takes something away is not held up, and what is not known is said so."""
    app = kept(where)
    root = login(app, ADMIN)
    disk.set(tree / "data", "waits")
    users = in_time(lambda: root.get("/api/v1/admin/users"))
    assert users.status_code == 200
    assert {one["username"]: one["panel_sets"] for one in users.get_json()}[USER] == (2 if KEPT[where][1] else None)
    press = lambda method, url, body: in_time(lambda: root.open(url, method=method, data=json.dumps(body), headers=unsafe_headers(root)))      # noqa: E731
    given = press("POST", f"/api/v1/admin/users/{USER}/admin", {"is_admin": True})
    taken = press("POST", f"/api/v1/admin/users/{USER}/admin", {"is_admin": False})
    gone = press("DELETE", f"/api/v1/admin/users/{USER}", {"reassign_to": ADMIN})
    assert [given.status_code, taken.status_code, gone.status_code] == [200, 200, 200]
    assert gone.get_json().get("reassign_failed", False) is not KEPT[where][1] and app.auth_manager.get_user(USER) is None


@pytest.mark.parametrize("where", KEPT)
def test_an_added_folder_is_taken_off_beside_it(kept, tree, disk, where):
    (tree / "added").mkdir()
    app = kept(where, admin_data_roots=[str(tree)])
    root = login(app, ADMIN)
    act = lambda method: root.open("/api/v1/admin/data-roots", method=method, data=json.dumps({"path": str(tree / "added")}), headers=unsafe_headers(root))      # noqa: E731
    assert act("POST").status_code == 201
    disk.set(tree / "data", "waits")
    assert in_time(lambda: act("DELETE")).status_code == 200


@pytest.mark.parametrize("where", ["named", "old"])
def test_the_start_says_that_it_does_not_know_where_the_sets_are(kept, tree, disk, monkeypatch, where):
    app, said = kept(where), []
    monkeypatch.setattr(panel_sets.logger, "warning", said.append)          # a server's start sets the handlers anew
    disk.set(tree / "data", "waits")
    in_time(lambda: panel_sets.log_startup(app.config))
    assert len(said) == 1 and "is not known now" in said[0] and str(tree / "data" / "sessions") in said[0]


def test_the_old_folder_is_left_out_of_the_lists_while_it_says_nothing(kept, tree, disk):
    app = kept("old")
    disk.set(tree / "data" / "sessions", "fails")
    assert panel_sets.top_level_skip(app.config) == ("sessions",)


@pytest.fixture
def searched(kept, tree):
    """The server of :func:`kept` with its index made; the folders that hold an index of the descriptions."""
    shutil.copytree(FIXTURE, tree / "far" / "one zarr.zarr", copy_function=os.link)
    app = kept("new", cache_dir=str(tree / "cache"))
    index_of(app)
    app.indexes = lambda: sorted(str(one) for one in (paths.cache_dir() / "text-index").iterdir())
    return app


@pytest.mark.parametrize("who", [USER, "restricted", ADMIN])
@pytest.mark.parametrize("way", ["waits", "fails"])
def test_a_search_in_descriptions_says_that_the_data_directory_does_not_answer(searched, tree, disk, who, way):
    """Which index is this server's follows from where that lies: none is begun under another name."""
    if who == "restricted":
        restrict(searched, tree, "far")
    if way == "fails":          # an error is met where the place is a link
        (tree / "data").rename(tree / "elsewhere")
        (tree / "data").symlink_to(tree / "elsewhere")
    index_of(searched)
    client = login(searched, ADMIN if who == ADMIN else USER)
    before, indexes = described(client)[:3], searched.indexes()
    assert before[0] == 200 and before[1]
    disk.set(tree / "data", way)
    for folder in ({}, {"folder": str(tree / "far")}):
        status, found, rest, _ = described(client, **folder)
        assert (status, found, rest["reason"]) == (503, set(), "busy")
    if who == ADMIN:
        assert text_index.keep_once(searched) is False
        assert in_time(lambda: client.post("/api/v1/admin/text-index/rebuild", data="{}", headers=unsafe_headers(client))).status_code == 503
    assert searched.indexes() == indexes
    disk.answer()
    assert described(client)[1] == before[1]


def test_the_cache_is_cleared_beside_it_and_the_index_is_marked_later(searched, tree, disk):
    root = login(searched, ADMIN)
    disk.set(tree / "data", "waits")
    assert in_time(lambda: root.post("/api/v1/admin/cache/clear", data="{}", headers=unsafe_headers(root))).status_code == 200
    assert text_index._owed and text_index.keep_once(searched) is False and text_index._owed
    disk.answer()
    until = time.monotonic() + SOON_S
    while text_index._owed and time.monotonic() < until:
        text_index.keep_once(searched)
        time.sleep(0.05)
    assert text_index._invalidated_at(searched.config) and not text_index._owed


def test_the_keeper_of_the_index_begins_once_the_data_directory_answers(searched, tree, disk):
    disk.set(tree / "data", "waits")
    assert text_index.start_keeper(searched, first=600, force=True) is None
    disk.answer()
    until = time.monotonic() + SOON_S
    keeper = None
    while not (keeper and keeper.is_alive()) and time.monotonic() < until:
        time.sleep(0.05)
        keeper = text_index._keepers.get(str(text_index.index_dir(searched.config)))
    assert keeper and keeper.is_alive()
    keeper.stop()


@pytest.mark.parametrize("where", KEPT)
def test_server_health_comes_beside_it_and_says_what_is_not_known(kept, tree, disk, where):
    root = login(kept(where), ADMIN)
    disk.set(tree / "data", "waits")
    reply = in_time(lambda: root.get("/api/v1/admin/health"))
    assert reply.status_code == 200 and "the description search is not known now" in str(reply.get_json()["warnings"])
    note = reply.get_json()["panel_sets"]["note"]
    assert note is None if where == "new" else "is not known now" in note


@pytest.mark.parametrize("who", [USER, "restricted", ADMIN, "nobody signs in"])
@pytest.mark.parametrize("address", ["datasets/folder?folder={tree}/far", "datasets/search?q=dead&folder={tree}/far", "admin/data-roots/datasets?root={tree}/far"])
def test_a_sound_folder_is_listed_beside_it(lists, tree, disk, who, address):
    if who == "restricted":
        restrict(lists.app, tree, "far")
    name, nobody = ADMIN if who == ADMIN else USER, {}
    if who == "nobody signs in":
        app = make_app(tree, refresh_min_interval_s=0, allowed_dirs=[str(tree / "far")], auth=False)
        nobody["client"] = {(id(lists.app), name): app.test_client()}
    status, before = lists(name, address, **nobody)
    if address.startswith("admin") and who != ADMIN:
        assert status in (403, 404)
        return
    assert status == 200 and "dead.zarr" in str(before)
    disk.set(tree / "data", "waits")
    status, body = lists(name, address, **nobody)
    assert status == 200 and "dead.zarr" in str(body) and not body.get("truncated")


@pytest.mark.parametrize("who", [USER, "restricted", ADMIN])
@pytest.mark.parametrize("address", ["datasets/folder", "datasets/search?q=dead"])
def test_the_list_without_a_folder_says_that_the_data_directory_does_not_answer(lists, tree, disk, who, address):
    if who == "restricted":
        restrict(lists.app, tree, "far")
    name = ADMIN if who == ADMIN else USER
    assert lists(name, address)[0] == 200
    disk.set(tree / "data", "waits")
    assert lists(name, address)[0] == 503


def test_the_data_directory_is_itself_where_its_place_is_not_told(lists, tree, monkeypatch):
    """A disk that is slow for a moment: what is listed of it is the top of the browser still, with the folders of the administrators."""
    (tree / "data" / "sessions").mkdir()
    (tree / "data" / "sessions" / "one.json").write_text("{}")
    before = lists(USER, "datasets/folder")[1]
    assert before["parent"] is None and "sessions" not in [one["name"] for one in before["entries"]]
    monkeypatch.setattr(confinement, "place_of_data_dir", lambda _data_dir: None)
    assert lists(USER, "datasets/folder")[1] == before


@pytest.mark.parametrize("who", [USER, ADMIN])
def test_the_old_list_says_that_the_data_directory_does_not_answer(lists, tree, disk, who):
    assert lists(who, "core/datasets")[0] == 200
    disk.set(tree / "data", "waits")
    status, body = lists(who, "core/datasets")
    assert status == 503 and "does not answer" in body["error"]


@contextlib.contextmanager
def _under_way(app, link):
    """A look at the place of the grant ``link`` that has read where it leads and tells it once the event it gives is set."""
    told = threading.Event()

    def question():
        place = access.canonical_spelling(link)
        read.set()
        told.wait(30)
        return place
    read = threading.Event()
    with app.app_context():
        look = disk_looks.begin("grant", link, question)
    assert read.wait(20)
    try:
        yield look, told
    finally:
        told.set()


def _given_link(app, tree):
    """The client of a user who was given a link to ``far/dead.zarr``; the link; and what points it to ``far/theirs.zarr``."""
    link = tree / "data" / "moves.zarr"
    link.symlink_to(tree / "far" / "dead.zarr")
    restrict(app, tree, "data/moves.zarr")

    def turn():
        link.unlink()
        link.symlink_to(tree / "far" / "theirs.zarr")
    return login(app, USER), str(link), turn


def test_an_answer_is_kept_from_when_the_disk_was_looked_at(app, tree):
    """Not from when somebody took it: two seconds after the look the next request asks the disk anew."""
    client, link, turn = _given_link(app, tree)
    with _under_way(app, link) as (look, told):
        turn()
        time.sleep(1.4)
        threading.Timer(0.05, told.set).start()
        taken = in_time(lambda: info(client, tree / "far" / "dead.zarr"))[0]
    time.sleep(max(0, look.began + access.RESOLVE_TTL_S + 0.2 - time.monotonic()))
    after = [in_time(lambda: info(client, tree / "far" / one))[0] for one in ("dead.zarr", "theirs.zarr")]
    print("KEPT", "taken", taken, "after", after, f"{time.monotonic() - look.began:.1f} s after the look")
    assert taken == 200 and after == [404, 200]


def test_a_link_that_was_given_and_leads_elsewhere_now_gives_the_old_place_no_longer_on_a_slow_disk(app, tree, monkeypatch):
    """Two seconds after it was pointed elsewhere, however many datasets were given beside it."""
    given = [f"data/given{number}.zarr" for number in range(20)]
    for one in given:
        shutil.copytree(FIXTURE, tree / one, copy_function=os.link)
    link = tree / "data" / "moves.zarr"
    link.symlink_to(tree / "far" / "dead.zarr")
    restrict(app, tree, *given, "data/moves.zarr")
    client, real = login(app, USER), access.canonical_spelling

    def slowly(path):
        if "/data/" in str(path):
            time.sleep(0.1)
        return real(path)
    monkeypatch.setattr(access, "canonical_spelling", slowly)
    old, new = tree / "far" / "dead.zarr", tree / "far" / "theirs.zarr"
    assert (info(client, old)[0], info(client, new)[0]) == (200, 404)
    link.unlink()
    link.symlink_to(new)
    time.sleep(access.RESOLVE_TTL_S + 0.1)
    assert (info(client, old)[0], info(client, new)[0]) == (404, 200)


def test_what_a_request_looked_up_itself_is_kept_for_the_next(app, tree, monkeypatch):
    """Else every request asks the disk about each dataset of its user again."""
    client, link, _ = _given_link(app, tree)
    real, asked = access.canonical_spelling, []

    def counted(path):
        asked.append(str(path))
        return real(path)
    monkeypatch.setattr(access, "canonical_spelling", counted)
    seen = []
    for _ in range(5):                      # a busy machine may let the two seconds pass between two of them
        asked.clear()
        began = time.monotonic()
        assert [info(client, tree / "far" / "dead.zarr")[0] for _ in range(3)] == [200] * 3
        seen.append((asked.count(link), round(time.monotonic() - began, 2)))
        if seen[-1][1] < access.RESOLVE_TTL_S:
            break
        time.sleep(access.RESOLVE_TTL_S)
    print("LOOKED UP", seen)
    assert seen[-1][0] <= 1 and seen[-1][1] < access.RESOLVE_TTL_S
