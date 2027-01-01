"""Whether a path lies in one of the server's data folders: the answer is the one that all of them together give, case by case, also where a look
at one fails. A folder that does not answer holds up what lies in no other, and only that."""
import errno
import json
import os
import shutil
import threading

import pytest

import annzarro
from annzarro.server import access, confinement
from annzarro.server.admin import overlay
from annzarro.tests.server.admin_helpers import ADMIN, USER, login, make_app

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")
SOON_S = 10
WORDS = "'{}' is outside the data directory this server shares, so it cannot be opened here. Open a dataset from the dataset list, or ask an administrator to add its " \
        "directory to server.allowed_dirs."


@pytest.fixture(scope="module", autouse=True)
def the_program():
    print("annzarro:", annzarro.__file__)


class Disk:
    """``os.stat``, ``os.lstat``, ``os.readlink`` and ``os.listdir`` at ``place`` and below it: counted; they fail, or wait until :meth:`answer`."""

    def __init__(self, monkeypatch):
        self.place, self.how, self.n, self._answers = None, None, 0, threading.Event()
        for name in ("stat", "lstat", "readlink", "listdir"):
            monkeypatch.setattr(os, name, self._asked(getattr(os, name)))

    def _asked(self, real):
        def ask(path=".", *args, **kwargs):
            if self.place is not None and isinstance(path, (str, os.PathLike)) and (os.fspath(path) + os.sep).startswith(self.place + os.sep):
                self.n += 1
                if self.how == "breaks":
                    raise RuntimeError("made to break")
                if self.how == "fails":
                    raise OSError(errno.EIO, "made to fail", os.fspath(path))
                self._answers.wait(60)
            return real(path, *args, **kwargs)
        return ask

    def set(self, place, how):
        self._answers.clear()
        self.place, self.how, self.n = str(place), how, 0

    def answer(self):
        self.place = None
        self._answers.set()


@pytest.fixture
def disk(monkeypatch):
    made = Disk(monkeypatch)
    yield made
    made.answer()


@pytest.fixture
def tree(tmp_path):
    """Folders of every kind; the datasets are empty folders, for only whether they may be read is asked."""
    for one in ("data/in.zarr", "data/nested/n.zarr", "data/Upper/u.zarr", "data2/beside.zarr", "quiet/q.zarr", "far/twin/t.zarr", "foreign/f.zarr",
                "atlases/lab/l.zarr", "atlases/lab/deep/d.zarr", "atlases/lab2/b.zarr", "second/s/s.zarr", "home/h.zarr", "plain/p.zarr"):
        (tmp_path / one).mkdir(parents=True)
    (tmp_path / "atlases" / "file").write_text("x")
    for link, to in {"twin": "far/twin", "data/to-foreign.zarr": "foreign/f.zarr", "data/to-quiet.zarr": "quiet/q.zarr", "data/to-lab.zarr": "atlases/lab/l.zarr",
                     "data/to-link.zarr": "data/to-lab.zarr", "data/to-nothing.zarr": "not/there.zarr", "data/round.zarr": "data/round.zarr",
                     "foreign/to-data.zarr": "data/in.zarr", "above": "atlases", "atlases/again": "atlases/lab", "atlases/escape": "foreign",
                     "atlases/lab/to-foreign": "foreign"}.items():
        (tmp_path / link).symlink_to(tmp_path / to)
    return tmp_path


ADDED = ("atlases/lab", "atlases/lab/deep", "atlases/again", "atlases/escape", "atlases/file", "atlases/gone", "second/s", "plain", "above/lab2")


def add(app, tree, paths=ADDED, **more):
    overlay.update(app.config, lambda now: now.update(data_roots=[{"path": str(tree / one)} for one in paths] + more.get("raw", [])))


def served(tree, monkeypatch, **more):
    monkeypatch.setenv("HOME", str(tree / "home"))
    made = make_app(tree, **more, refresh_min_interval_s=0, allowed_dirs=[str(tree / "quiet"), str(tree / "twin"), str(tree / "data" / "nested"), "~"],
                    admin_data_roots=[str(tree / "above"), str(tree / "second")])
    add(made, tree)
    for look in [t for t in threading.enumerate() if t.name == "escaping-links"]:       # the start's own look at every folder: over before a row makes one silent
        look.join(30)
    return made


@pytest.fixture
def app(tree, monkeypatch):
    return served(tree, monkeypatch)


def spelled(tree):
    """Every dataset and link of the tree, by its own path and in other spellings."""
    t = str(tree)
    plain = ["data", "data/in.zarr", "data/nested", "data/nested/n.zarr", "data/Upper/u.zarr", "data/upper/u.zarr", "DATA/in.zarr", "data/no.zarr", "data2",
             "data2/beside.zarr", "quiet/q.zarr", "quiet2/q.zarr", "twin/t.zarr", "far/twin/t.zarr", "foreign/f.zarr", "foreign/to-data.zarr",
             "data/to-foreign.zarr", "data/to-quiet.zarr", "data/to-lab.zarr", "data/to-link.zarr", "data/to-nothing.zarr", "data/round.zarr",
             "atlases", "above", "atlases/lab", "atlases/lab/l.zarr", "above/lab/l.zarr", "atlases/lab/deep/d.zarr", "atlases/lab/to-foreign/f.zarr",
             "atlases/again/l.zarr", "atlases/escape/f.zarr", "atlases/file", "atlases/file/x.zarr", "atlases/gone/x.zarr", "atlases/lab2/b.zarr",
             "above/lab2/b.zarr", "second/s/s.zarr", "second", "plain/p.zarr", "home/h.zarr", ""]
    return [f"{t}/{one}" for one in plain] + [
        f"{t}/data/", f"{t}//data//in.zarr", f"{t}/data/./in.zarr", f"{t}/data/../foreign/f.zarr", f"{t}/foreign/../data/in.zarr", f"{t}/data/nested/../in.zarr",
        f"{t}/twin/../quiet/q.zarr", f"{t}/data/../data2/beside.zarr", f"/{t}/data/in.zarr", "~/h.zarr", "~/../foreign/f.zarr", "/", "file:///etc/x.zarr"]


def asks(client, path):
    """``(refused as outside, the reply's words)``."""
    reply = client.get("/api/v1/data/info", query_string={"dataset_path": path})
    said = reply.get_json(silent=True) or {}
    return said.get("reason") == "outside_data_dir", said.get("error"), reply.status_code


def compared(app, client, tree):
    """Every path, asked by the page and of all folders at once; returns how many were in and out."""
    count = {True: 0, False: 0}
    for path in spelled(tree):
        with app.app_context():
            whole = confinement.is_inside(path, confinement.allowed_roots(app.config))
        refused, words, status = asks(client, path)
        assert refused is not whole, (path, words, status)
        assert not refused or (status, words) == (403, WORDS.format(path)), (path, status, words)
        with app.app_context():
            assert confinement.listable(app.config, path) is whole, path
        count[whole] += 1
    return count[True], count[False]


@pytest.fixture
def user(app):
    return login(app, USER)


def test_every_path_has_the_answer_of_all_folders_together(app, user, tree):
    inside, outside = compared(app, user, tree)
    assert inside > 25 and outside > 15


@pytest.mark.parametrize("place", ["data", "quiet", "twin", "far", "data/nested", "home", "above", "atlases", "atlases/lab", "atlases/lab/deep", "atlases/again",
                                   "atlases/escape", "second", "second/s", "foreign"])
def test_also_while_the_looks_at_one_of_them_fail(app, user, tree, disk, place):
    disk.set(tree / place, "fails")
    inside, outside = compared(app, user, tree)
    assert disk.n and inside and outside


@pytest.mark.parametrize("change", ["the list cannot be read", "an entry that can be no path", "an entry that is no path", "no parent any more",
                                    "a parent that can be no path", "nobody added any"])
def test_also_where_the_added_folders_do_not_count(app, user, tree, change):
    lab = str(tree / "atlases" / "lab" / "l.zarr")
    assert not asks(user, lab)[0], "the case: it counts before"
    if change == "the list cannot be read":
        with open(overlay.path(app.config), "w") as out:
            out.write("{")
    elif change == "an entry that can be no path":
        add(app, tree, raw=[{"path": str(tree / "atlases") + "/\0"}])
    elif change == "an entry that is no path":
        add(app, tree, paths=(), raw=[{"path": 7}, "x", {"path": "atlases/lab"}, {}])
    elif change == "no parent any more":
        app.config["admin_data_roots"] = [str(tree / "second")]
    elif change == "a parent that can be no path":
        app.config["admin_data_roots"] = [str(tree / "above"), str(tree) + "/\0"]
    else:
        add(app, tree, paths=())
    compared(app, user, tree)
    assert asks(user, lab)[0] and not asks(user, str(tree / "data" / "in.zarr"))[0]


def test_the_configured_folders_alone_count_where_an_added_one_cannot_be_judged(app, user, tree, disk):
    """Whatever is raised there. (An added folder that holds the path is asked first, and hears nothing of another one.)"""
    disk.set(tree / "atlases" / "lab", "breaks")
    for path in ("foreign/f.zarr", "data2/beside.zarr", "atlases/lab2/b.zarr"):
        assert asks(user, str(tree / path)) == (True, WORDS.format(tree / path), 403), path
    for path in ("data/in.zarr", "quiet/q.zarr", "twin/t.zarr"):
        assert not asks(user, str(tree / path))[0], path


def test_an_address_that_can_be_no_path_says_nothing_of_the_added_folders(app, user, tree, caplog):
    app.testing, app.config["PROPAGATE_EXCEPTIONS"] = False, False
    reply = user.get("/api/v1/data/info", query_string={"dataset_path": str(tree / "data") + "/\0.zarr"})
    assert reply.status_code >= 400 and "admin-added" not in caplog.text


def test_a_folder_that_was_taken_off_holds_nothing_at_the_next_request(app, user, tree):
    lab, other = str(tree / "atlases" / "lab" / "l.zarr"), str(tree / "second" / "s" / "s.zarr")
    assert not asks(user, lab)[0] and not asks(user, other)[0]
    add(app, tree, paths=("second/s",))
    assert asks(user, lab)[0] and not asks(user, other)[0]
    app.config["admin_data_roots"] = [str(tree / "above")]
    assert asks(user, other)[0]
    compared(app, user, tree)


def test_a_folder_that_leads_elsewhere_now_holds_what_lies_there(app, user, tree):
    t = str(tree / "far" / "twin" / "t.zarr")
    assert not asks(user, t)[0] and asks(user, str(tree / "foreign" / "f.zarr"))[0]
    (tree / "twin").unlink()
    (tree / "twin").symlink_to(tree / "foreign")
    assert asks(user, t)[0] and not asks(user, str(tree / "foreign" / "f.zarr"))[0]
    compared(app, user, tree)


def test_a_shared_server_without_sign_in_has_the_same_answers(tree, monkeypatch, disk):
    """As it is under gunicorn."""
    app = served(tree, monkeypatch, auth=False, hosted=True)
    visitor = app.test_client()
    inside, outside = compared(app, visitor, tree)
    assert inside > 25 and outside > 15
    disk.set(tree / "quiet", "fails")
    compared(app, visitor, tree)


def test_a_restricted_user_hears_the_same_of_what_lies_outside_and_of_what_is_not_theirs(app, user, tree):
    own = str(tree / "data" / "in.zarr")
    access.set_restricted(app.config, USER, True)
    access.update_entry(app.config, USER, lambda entry: entry.update(grants=[{"kind": "store", "path": own}]))

    def hears(path):
        reply = user.get("/api/v1/data/info", query_string={"dataset_path": path})
        return reply.status_code, reply.get_data(as_text=True).replace(json.dumps(path)[1:-1], "PATH")
    refused = hears(str(tree / "quiet" / "q.zarr"))
    assert refused[0] == 404 and hears(own)[0] != 404
    outside = 0
    for path in spelled(tree):
        with app.app_context():
            if confinement.is_inside(path, confinement.allowed_roots(app.config)):
                continue
        if path.startswith("/") and path != "/":       # one that is a full path by its text has words without it
            assert hears(path) == refused, path
        else:
            assert hears(path)[0] == 404, path
        outside += 1
    assert outside > 15


@pytest.mark.parametrize("order", [1, -1])
def test_a_request_that_names_two_paths_is_refused_for_the_one_outside(app, user, tree, order):
    names = dict(zip(("dataset_path", "dataset_id")[::order], (str(tree / "data" / "in.zarr"), str(tree / "foreign" / "f.zarr"))))
    reply = user.get("/api/v1/data/info", query_string=names)
    assert (reply.status_code, reply.get_json()["error"]) == (403, WORDS.format(tree / "foreign" / "f.zarr"))


def test_an_administrator_opens_what_they_open_everywhere(app, tree):
    admin = login(app, ADMIN)
    for path in spelled(tree):
        assert not asks(admin, path)[0], path


# --- a folder that does not answer -----------------------------------------------------------------------------------------------------------------

def begun(act):
    """``act()`` in a thread of its own, and where its answer comes."""
    said = []
    thread = threading.Thread(target=lambda: said.append(act()), daemon=True)
    thread.start()
    return thread, said


SOUND = {"data": "data/in.zarr", "an allowed one": "quiet/q.zarr", "an added one": "second/s/s.zarr", "by a link into an added one": "data/to-lab.zarr"}


def silent_beside(silent):
    return [one for one in SOUND if not any((SOUND[one] + "/").startswith(at + "/") for at in silent)]


CASES = [(who, silent, sound) for who in (USER, ADMIN) for silent in ("data", "quiet", "atlases/lab2", "second/s", "second")
         for sound in silent_beside([silent]) if not (silent == "data" and sound.startswith("by a link"))]


@pytest.mark.parametrize("who,silent,sound", CASES)
def test_a_dataset_is_read_beside_a_folder_that_does_not_answer(app, tree, disk, who, silent, sound):
    at = tree / SOUND[sound]
    if not at.is_symlink():
        at.rmdir()
        shutil.copytree(FIXTURE, at)
    else:
        (tree / "atlases" / "lab" / "l.zarr").rmdir()
        shutil.copytree(FIXTURE, tree / "atlases" / "lab" / "l.zarr")
    client = login(app, who)
    disk.set(tree / silent, "waits")
    thread, said = begun(lambda: client.get("/api/v1/data/info", query_string={"dataset_path": str(at)}))
    thread.join(SOON_S)
    assert said, f"no answer in {SOON_S} s"
    assert said[0].status_code == 200 and said[0].get_json()["n_obs"] and disk.n == 0


def test_so_it_does_on_a_shared_server_without_sign_in(tree, monkeypatch, disk):
    app, at = served(tree, monkeypatch, auth=False, hosted=True), tree / "data" / "in.zarr"
    at.rmdir()
    shutil.copytree(FIXTURE, at)
    disk.set(tree / "second", "waits")
    thread, said = begun(lambda: app.test_client().get("/api/v1/data/info", query_string={"dataset_path": str(at)}))
    thread.join(SOON_S)
    assert said, f"no answer in {SOON_S} s"
    assert said[0].status_code == 200 and disk.n == 0


@pytest.mark.parametrize("path", ["foreign/f.zarr", "data/to-foreign.zarr", "atlases/escape/f.zarr", "data2/beside.zarr"])
def test_what_lies_in_none_is_refused_when_all_have_answered_and_not_before(app, user, tree, disk, path):
    disk.set(tree / "second" / "s", "waits")
    thread, said = begun(lambda: asks(user, str(tree / path)))
    thread.join(1)
    assert not said, "nobody can tell yet"
    disk.answer()
    thread.join(SOON_S)
    assert said == [(True, WORDS.format(tree / path), 403)]


@pytest.mark.parametrize("path", ["data/to-quiet.zarr", "quiet/q.zarr"])
def test_a_link_into_a_folder_that_does_not_answer_is_not_let_in_by_its_name(app, user, tree, disk, path):
    disk.set(tree / "quiet", "waits")
    thread, said = begun(lambda: asks(user, str(tree / path)))
    thread.join(1)
    assert not said, "where it leads is not known"
    disk.answer()
    thread.join(SOON_S)
    assert said and not said[0][0]
