"""Who may read a path is told by the place it leads to. Where one look at that place fails, who was given only some datasets is not served by it;
who may read everything is served as ever, and hears no difference."""
import errno
import os
import shutil

import pytest

from annzarro.server import access, confinement
from annzarro.tests.server.admin_helpers import ADMIN, login
from annzarro.tests.server.test_admin_user_access import BOB, admin, app, grant, layout, put_access  # noqa: F401  (fixtures)

MOST = 40


class Looks:
    """``os.stat``, ``os.lstat`` and ``os.readlink`` of one place: counted, and the one numbered ``fails`` (or "all") raises ``error``."""

    def __init__(self, monkeypatch):
        self.place, self.fails, self.n, self.error = None, None, 0, errno.EIO
        for name in ("stat", "lstat", "readlink"):
            monkeypatch.setattr(os, name, self._asked(getattr(os, name)))

    def _asked(self, real):
        def ask(path, *args, **kwargs):
            if self.place is not None and isinstance(path, (str, os.PathLike)) and os.fspath(path) == self.place:
                self.n += 1
                if self.fails == "all" or self.fails == self.n:
                    raise OSError(self.error, "made to fail", self.place)
            return real(path, *args, **kwargs)
        return ask

    def during(self, place, fails, act):
        access._resolved.clear()
        self.place, self.fails, self.n = str(place), fails, 0
        try:
            return act()
        finally:
            self.place = None

    def each(self, place, act):
        """``{which look failed: the answer}``: none, each alone, then all."""
        said = {None: self.during(place, None, act)}
        assert 0 < self.n <= MOST, "the place was looked at"
        for k in range(1, self.n + 1):
            said[k] = self.during(place, k, act)
        return {**said, "all": self.during(place, "all", act)}


@pytest.fixture
def looks(monkeypatch):
    return Looks(monkeypatch)


def info(client, path):
    reply = client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    return reply.status_code, reply.get_data(as_text=True)


def test_a_link_out_of_the_granted_folder_is_not_read_whichever_look_fails(app, admin, looks):  # noqa: F811
    """``pub/link.zarr`` leads out of the folder that bob was given."""
    data = app.layout / "data"
    put_access(admin, True)
    grant(admin, "dir", data / "pub")
    bob, link = login(app, BOB), data / "pub" / "link.zarr"
    assert info(bob, data / "pub" / "p1.zarr")[0] == 200 and info(bob, data / "out.zarr")[0] == 404
    said = looks.each(link, lambda: info(bob, link))
    assert {which: answer[0] for which, answer in said.items() if answer[0] not in (404, 503)} == {}
    assert said[None][0] == 404 and said["all"][0] == 503


def test_the_words_are_the_same_wherever_the_link_leads(app, admin, looks, caplog):  # noqa: F811
    data = app.layout / "data"
    put_access(admin, True)
    grant(admin, "dir", data / "pub")
    theirs = data / "pub" / "theirs.zarr"
    os.symlink(data / "pub" / "p1.zarr", theirs)
    bob = login(app, BOB)
    assert info(bob, theirs)[0] == 200
    answers = [looks.during(link, "all", lambda link=link: info(bob, link)) for link in (theirs, data / "pub" / "link.zarr")]
    assert answers[0] == answers[1] and answers[0][0] == 503 and "tell your administrator" in answers[0][1] and "out.zarr" not in answers[0][1]
    assert str(theirs) in caplog.text and "made to fail" in caplog.text, "the log names the path and why"
    elsewhere = data / "away.zarr"
    os.symlink(data / "out.zarr", elsewhere)
    assert looks.during(elsewhere, "all", lambda: info(bob, elsewhere))[0] == 404, "not below a grant of theirs: as today"


@pytest.mark.parametrize("who", ["an administrator", "not restricted"])
@pytest.mark.parametrize("error", [errno.EIO, errno.EACCES], ids=["EIO", "EACCES"])
def test_who_may_read_everything_is_asked_no_disk_for_it(app, admin, looks, who, error):  # noqa: F811
    link = app.layout / "data" / "pub" / "p1.zarr"
    looks.error = error
    with app.test_request_context():
        user = ADMIN if who == "an administrator" else BOB
        assert looks.during(link, "all", lambda: access.may_read_or_not_known(user, str(link))) is True and looks.n == 0
        put_access(admin, True)
    if who == "an administrator":
        with app.test_request_context():
            assert looks.during(link, "all", lambda: access.may_read(ADMIN, str(link))) is True and looks.n == 0


@pytest.mark.parametrize("error", [errno.EIO, errno.EACCES], ids=["EIO", "EACCES"])
def test_without_sign_in_a_dataset_opens_beside_a_disk_that_never_answers_that_look(layout, looks, error):  # noqa: F811
    """A laptop: the dataset is a link in the data folder, and its place is never told. The files open; where Python's own ``realpath`` raises
    the error (3.11, 3.12), an error is told instead, and nothing of the dataset."""
    from annzarro.server.core import create_app
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(layout / "data"),
                         "log_file": str(layout / "off.log")}).test_client()
    link = layout / "data" / "pub" / "link.zarr"
    sound = info(client, link)
    assert sound[0] == 200
    real, looks.error = os.readlink, error

    def never(path, *args, **kwargs):
        if os.fspath(path) == str(link):
            looks.n += 1
            raise OSError(error, "made to fail", str(link))
        return real(path, *args, **kwargs)
    looks.n, os.readlink = 0, never
    try:
        try:
            told = bool(os.path.realpath(link))
        except OSError:
            told = False
        looks.n = 0
        said = info(client, link)
        assert looks.n, "asked"
        if told:
            assert said == sound, "and served all the same"
        else:
            assert said[0] >= 400 and str(layout / "data") not in str(said[1:]).replace(str(link), "")
    finally:
        os.readlink = real


def test_a_grant_that_is_a_link_gives_less_while_its_place_is_not_told_and_the_next_request_is_whole(app, admin, looks):  # noqa: F811
    data = app.layout / "data"
    put_access(admin, True)
    link = data / "pub" / "in-link.zarr"
    os.symlink(data / "in.zarr", link)
    grant(admin, "store", link)
    bob = login(app, BOB)
    said = looks.each(link, lambda: info(bob, data / "in.zarr")[0])
    assert set(said.values()) <= {200, 404} and said[None] == 200 and said["all"] == 404
    looks.during(link, "all", lambda: info(bob, data / "in.zarr"))
    looks.place = None
    assert info(bob, data / "in.zarr")[0] == 200, "what was not told is not kept"

    def tells():
        with app.test_request_context():
            return access.may_read_or_not_known(BOB, str(data / "in.zarr")), access.may_read(BOB, str(data / "in.zarr"))
    assert looks.during(link, "all", tells) == (None, False), "not known is no 'no'"


def test_a_sound_dataset_is_read_and_listed_beside_one_whose_place_is_not_told(app, admin, looks):  # noqa: F811
    data = app.layout / "data"
    put_access(admin, True)
    grant(admin, "dir", data / "pub")
    shutil.copytree(data / "pub" / "p1.zarr", data / "pub" / "sound.zarr")
    bob, broken = login(app, BOB), data / "pub" / "p1.zarr"
    for ask in (lambda: info(bob, data / "pub" / "sound.zarr"),
                lambda: (lambda r: (r.status_code, r.get_data(as_text=True)))(bob.get("/api/v1/datasets/folder", query_string={"folder": str(data / "pub")}))):
        status, text = looks.during(broken, "all", ask)
        assert status == 200, text
    assert "sound.zarr" in text


def test_the_administrator_hears_that_it_is_not_known(app, admin, looks):  # noqa: F811
    data = app.layout / "data"
    put_access(admin, True)
    grant(admin, "dir", data / "pub")
    path = data / "pub" / "p1.zarr"
    ask = lambda: admin.get("/api/v1/admin/access/check", query_string={"user": BOB, "path": str(path)}).get_json()      # noqa: E731
    assert ask()["allowed"] is True
    said = looks.during(path, "all", ask)
    assert said["allowed"] is False and said["reason"].startswith("Not known now")
    looks.error = errno.EACCES
    said = looks.during(path, "all", ask)
    assert said["allowed"] is False and said["reason"].startswith("The server cannot follow that path"), "a lasting one is not waited for"


@pytest.mark.parametrize("error, reason", [(errno.EIO, "folder_silent"), (errno.EACCES, "not_followed")], ids=["EIO", "EACCES"])
def test_the_list_of_grants_says_why_one_that_is_not_followed_does_not_count(app, admin, looks, error, reason):  # noqa: F811
    path = app.layout / "data" / "in.zarr"
    grant(admin, "store", path)
    looks.error = error
    said = looks.during(path, "all", lambda: admin.get(f"/api/v1/admin/users/{BOB}/access").get_json())
    assert [(g["active"], g["inactive_reason"]) for g in said["grants"]] == [(False, reason)]


def test_a_name_whose_dataset_is_not_told_is_to_be_tried_again(app, admin, monkeypatch):  # noqa: F811
    """``names_not_known`` holds the places such names lead to; none of them needs to lie below a grant that counts."""
    path = app.layout / "data" / "out.zarr"
    put_access(admin, True)
    named = access._named

    def with_name(endpoint):
        access.g.names_not_known = {str(path)}
        return named(endpoint)
    client = login(app, BOB)
    before = info(client, path)[0]
    monkeypatch.setattr(access, "_named", with_name)
    assert (before, info(client, path)[0]) == (404, 503)


def test_so_is_such_a_name_while_the_data_folder_is_not_told(app, admin, monkeypatch):  # noqa: F811
    path = app.layout / "elsewhere" / "x.zarr"
    put_access(admin, True)
    client = login(app, BOB)
    before = info(client, path)[0]
    in_a_root = confinement.in_a_root

    def with_name(config, asked):
        access.g.names_not_known = {str(path)}
        return in_a_root(config, asked)
    monkeypatch.setattr(confinement, "in_a_root", with_name)
    assert (before, info(client, path)[0]) == (404, 503)


def test_a_new_grant_whose_place_is_not_told_is_to_be_tried_again(app, admin, looks):  # noqa: F811
    path = app.layout / "data" / "in.zarr"
    real = access.canonical_spelling

    def untold(asked):
        raise OSError(errno.EIO, "made to fail", asked)
    access.canonical_spelling = untold
    try:
        said = grant(admin, "store", path)
    finally:
        access.canonical_spelling = real
    assert said.status_code == 503 and said.get_json()["reason"] == "not_known" and grant(admin, "store", path).status_code == 201


def test_a_panel_set_whose_dataset_is_not_told_is_not_shown_to_another_user(app, admin, looks):  # noqa: F811
    data = app.layout / "data"
    put_access(admin, True)
    grant(admin, "dir", data / "pub")
    held = {"owner": "someone", "name": "s", "panels": [], "datasetAbs": str(data / "pub" / "link.zarr")}
    with app.test_request_context():
        said = looks.each(data / "pub" / "link.zarr", lambda: access.unreadable_dataset(BOB, held))
    assert None not in said.values(), said


@pytest.mark.parametrize("which", ["the data folder", "a folder an administrator added"])
def test_rights_worked_out_while_a_data_folder_is_not_told_are_not_kept(app, admin, looks, monkeypatch, which):  # noqa: F811
    """The data folder is named by a link, as a mount often is."""
    data, by_link = app.layout / "data", app.layout / "by-link"
    os.symlink(data, by_link)
    put_access(admin, True)
    grant(admin, "dir", data / "pub")
    if which == "the data folder":
        monkeypatch.setitem(app.config, "data_dir", str(by_link))
    else:
        from annzarro.server.admin import overlay
        monkeypatch.setitem(app.config, "data_dir", str(app.layout / "outside"))
        monkeypatch.setitem(app.config, "admin_data_roots", [str(app.layout)])
        overlay.update(app.config, lambda held: held.update(data_roots=[{"path": str(by_link)}]))
    path = str(data / "pub" / "p1.zarr")

    def tells():
        with app.test_request_context():
            return access.grants_of(BOB).settled, access.may_read_or_not_known(BOB, path)
    said = looks.each(by_link, tells)
    assert said.pop(None) == (True, True)
    assert all(answer in ((True, True), (False, True), (False, None)) for answer in said.values()), said
    assert said["all"] == (False, None)
    looks.during(by_link, "all", tells)
    looks.place = None
    assert tells() == (True, True), "the next request works them out anew"
    looks.error = errno.EACCES
    assert looks.during(by_link, "all", tells)[0] is True, "a folder shut for good is an answer, and is kept"


def test_a_panel_set_is_not_shown_while_the_data_folder_is_not_told(app, admin, looks, monkeypatch):  # noqa: F811
    """Whether its dataset lies in the data folder is not known then."""
    by_link = app.layout / "by-link"
    os.symlink(app.layout / "data", by_link)
    monkeypatch.setitem(app.config, "data_dir", str(by_link))
    put_access(admin, True)
    grant(admin, "dir", app.layout / "data" / "pub")
    held = {"owner": "someone", "name": "s", "panels": [], "datasetAbs": str(app.layout / "data" / "out.zarr")}
    with app.test_request_context():
        said = looks.each(by_link, lambda: (access.g.__dict__.pop("_access_grants", None), access.unreadable_dataset(BOB, held))[1])
    assert None not in said.values(), said
