"""What a restricted user is shown opens the dataset it was shown for, through the app: the reply's names, old names, the recent list."""
import errno
import json
import os

import pytest

from annzarro.server import access, path_display
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)
from annzarro.tests.server.admin_helpers import grants_at


@pytest.fixture
def shelf(hosted, tmp_path):  # noqa: F811
    """``give(path, ...)`` makes ``d.zarr`` in each folder and grants bob the folder; the data folder is ``hosted.data``."""
    root = str(tmp_path / "shelf")
    hosted.config["allowed_dirs"] = [root]

    def give(*folders, grant=True):
        for folder in folders:
            make_rich_store(os.path.join(folder, "d.zarr"))
            if grant:
                access.add_grant(hosted.config, "bob", "dir", folder, actor="alice")
    return root, give


def _opened(app, name):
    """The real path bob's request for ``name`` reads, or the status it is refused with."""
    from flask import request
    seen = []
    app.before_request_funcs.setdefault(None, []).append(lambda: seen.append(request.args.get("dataset_path")))
    status = login(app, "bob").get("/api/v1/data/info", query_string={"dataset_path": name}).status_code
    app.before_request_funcs[None].pop()
    return seen[-1] if status == 200 else status


def _shown(app, path):
    with app.test_request_context():
        return access.display_path("bob", path)


def test_an_old_name_that_could_mean_two_datasets_opens_neither(hosted, shelf):  # noqa: F811
    """Also where one of them lies in the data folder, at just the place the old name spells."""
    root, give = shelf
    here, there = f"{hosted.data}/a/pub", f"{root}/a/pub"
    give(here, f"{root}/b/pub")
    give(there, grant=False)
    access.add_grant(hosted.config, "bob", "dir", f"{root}/a", actor="alice")
    assert _opened(hosted, "a/pub/d.zarr") == 404
    for folder in (here, there):
        assert _opened(hosted, _shown(hosted, f"{folder}/d.zarr")) == f"{folder}/d.zarr"


def test_a_name_from_before_a_second_grant_does_not_open_the_second(hosted, shelf):  # noqa: F811
    root, give = shelf
    give(f"{root}/pub")
    old = _shown(hosted, f"{root}/pub/d.zarr")
    assert (old, _opened(hosted, old)) == ("pub/d.zarr", f"{root}/pub/d.zarr")
    give(f"{hosted.data}/pub")
    assert _opened(hosted, old) == 404


def test_a_name_of_the_data_folder_opens_where_nothing_else_bears_it(hosted, shelf):  # noqa: F811
    """A link of a user without restrictions names a dataset of the data folder so."""
    root, give = shelf
    give(f"{hosted.data}/pub", f"{root}/pub")
    os.rename(f"{root}/pub/d.zarr", f"{root}/pub/other.zarr")
    assert _opened(hosted, "pub/d.zarr") == f"{hosted.data}/pub/d.zarr"


def test_the_recent_list_looks_up_the_dataset_that_was_shown(hosted, shelf):  # noqa: F811
    """``a/pub`` is a folder below the grant ``a`` of the other root, and ``pub`` the grant ``a/pub`` of the data folder."""
    root, give = shelf
    give(f"{hosted.data}/a/pub")
    make_rich_store(f"{root}/a/pub/there.zarr")
    access.add_grant(hosted.config, "bob", "dir", f"{root}/a", actor="alice")
    names = {_shown(hosted, f"{hosted.data}/a/pub/d.zarr"): "ok", _shown(hosted, f"{root}/a/pub/there.zarr"): "ok", "a/pub/d.zarr": "unavailable"}
    assert list(names) == ["pub/d.zarr", "a/pub/there.zarr", "a/pub/d.zarr"]
    found = login(hosted, "bob").post("/api/v1/datasets/lookup", json={"paths": list(names)}).get_json()
    entries = next(value for value in found.values() if isinstance(value, list))
    assert ["unavailable" if entry.get("status") == "unavailable" else "ok" for entry in entries] == list(names.values()), found


def test_folders_at_the_top_of_the_file_system_keep_their_names_in_a_reply(monkeypatch):
    """``/data/pub`` and ``/data2/pub``: their whole path is their name, and the rule of the data folder must not cut it shorter."""
    reals = ("/data/pub", "/data2/pub", "/data3")
    grants = grants_at(*reals)
    monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
    monkeypatch.setattr(path_display, "_roots", lambda: ["/data", "/data2", "/data3"])
    for real in reals:
        for spell in (str, lambda path: path.replace("/", "%2F")):
            shown = path_display.hide(json.dumps({"path": spell(f"{real}/d.zarr")}), "bob")
            name = json.loads(shown)["path"].replace("%2F", "/")
            assert name == access.display_path("bob", f"{real}/d.zarr") and path_display.resolve("bob", name) == f"{real}/d.zarr"


def test_the_names_are_worked_out_once_for_a_listing(monkeypatch):
    calls, anchors = [], path_display.anchors
    grants = grants_at("/s/a/pub", "/s/b/pub")
    monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
    monkeypatch.setattr(path_display, "anchors", lambda found: calls.append(1) or anchors(found))
    assert [access.display_path("bob", f"/s/a/pub/{i}.zarr") for i in range(3)] == [f"a/pub/{i}.zarr" for i in range(3)] and len(calls) == 1
    assert access.display_path("bob", "/s/c/x.zarr") == "x.zarr"


def test_an_old_name_with_many_grants_costs_no_look_at_each(hosted, shelf, monkeypatch):  # noqa: F811
    """Where nothing is at the name's own place, the answer is the same whatever the grants hold."""
    root, give = shelf
    for i in range(30):
        os.makedirs(f"{root}/{i}/pub")
        access.add_grant(hosted.config, "bob", "dir", f"{root}/{i}/pub", actor="alice")
    give(f"{root}/0/pub", grant=False)
    os.makedirs(f"{hosted.data}/pub")           # the names' own place is bob's too, so that it is looked at
    access.add_grant(hosted.config, "bob", "dir", f"{hosted.data}/pub", actor="alice")
    bob, looked, every = login(hosted, "bob"), [], []
    for way, seen in (("stat", (looked, every)), ("lstat", (every,)), ("readlink", (every,)), ("scandir", (every,)), ("listdir", (every,))):
        monkeypatch.setattr(os, way, lambda path=".", *a, _do=getattr(os, way), _seen=seen, **k: [one.append(str(path)) for one in _seen] and _do(path, *a, **k))
    names = [f"pub/{name}.zarr" for name in "defgh"]
    found = bob.post("/api/v1/datasets/lookup", json={"paths": names}).get_json()["results"]
    assert [entry.get("status") for entry in found] == ["unavailable"] * 5
    assert bob.get("/api/v1/data/info", query_string={"dataset_path": names[0]}).status_code == 404
    checks = [path for path in looked if path.endswith(tuple(names))]
    assert 5 <= len(checks) <= 13, (len(checks), checks[:8])
    looks = [path for path in every if path.endswith(tuple(names))]
    assert len(looks) <= 36, (len(looks), looks[:8])        # of every kind: fewer than two for each grant and name


def test_a_name_that_is_not_the_users_is_answered_with_the_same_work(hosted, shelf, monkeypatch):  # noqa: F811
    root, give = shelf
    give(f"{hosted.data}/pub", grant=False)
    give(f"{root}/a/pub", f"{root}/b/pub")
    bob, counts = login(hosted, "bob"), []
    for name in ("pub/d.zarr", "pub/n.zarr"):
        looked, real = [], {way: getattr(os, way) for way in ("stat", "lstat", "listdir")}

        def ask():
            return bob.post("/api/v1/datasets/lookup", json={"paths": [name]}).get_json()["results"][0]["status"]
        assert ask() == "unavailable"
        with monkeypatch.context() as patch:
            for way, do in real.items():
                patch.setattr(os, way, lambda path, *a, _do=do, **k: looked.append(str(path)) or _do(path, *a, **k))
            assert ask() == "unavailable"
        counts.append(len([path for path in looked if path.startswith(os.path.dirname(hosted.data))]))
    assert counts[0] == counts[1] > 0, counts


def test_a_link_out_of_a_granted_folder_does_not_make_a_name_unclear(hosted, shelf, tmp_path):  # noqa: F811
    """What it leads to is not the user's, so the name opens the one dataset of theirs that bears it."""
    root, give = shelf
    give(f"{hosted.data}/pub")
    make_rich_store(tmp_path / "elsewhere" / "d.zarr")
    os.makedirs(f"{root}/pub")
    os.symlink(tmp_path / "elsewhere" / "d.zarr", f"{root}/pub/d.zarr")
    access.add_grant(hosted.config, "bob", "dir", f"{root}/pub", actor="alice")
    assert _shown(hosted, f"{hosted.data}/pub/d.zarr") != "pub/d.zarr"
    assert _opened(hosted, "pub/d.zarr") == f"{hosted.data}/pub/d.zarr"


def test_the_recent_list_opens_neither_of_two_datasets_an_old_name_could_mean(hosted, shelf):  # noqa: F811
    root, give = shelf
    give(f"{hosted.data}/pub", f"{root}/pub")
    names = ["pub/d.zarr", _shown(hosted, f"{hosted.data}/pub/d.zarr"), _shown(hosted, f"{root}/pub/d.zarr")]
    found = login(hosted, "bob").post("/api/v1/datasets/lookup", json={"paths": names}).get_json()["results"]
    assert [entry.get("status") == "unavailable" for entry in found] == [True, False, False], found


def test_an_old_name_with_a_parent_folder_in_it_is_compared_whole(hosted, shelf):  # noqa: F811
    """``x/pub`` was the name of a folder while ``y/pub`` was the only other ``pub``."""
    root, give = shelf
    give(f"{root}/x/pub", f"{root}/y/pub")
    old = _shown(hosted, f"{root}/x/pub/d.zarr")
    assert (old, _opened(hosted, old)) == ("x/pub/d.zarr", f"{root}/x/pub/d.zarr")
    give(f"{hosted.data}/x/pub")
    assert _opened(hosted, old) == 404


@pytest.fixture
def failing(monkeypatch):
    """``failing(at, act)``: ``{which look at the path ``at`` failed: what act() says}``: none, each alone, then all. The grants are worked out anew each time."""
    looks = {"at": None, "fails": None, "n": 0, "error": errno.EIO}
    for way in ("stat", "lstat", "readlink"):
        def ask(path, *args, _do=getattr(os, way), **kwargs):
            if looks["at"] is not None and isinstance(path, (str, os.PathLike)) and os.fspath(path) == looks["at"]:
                looks["n"] += 1
                if looks["fails"] in ("all", looks["n"]):
                    raise OSError(looks["error"], "made-up error", looks["at"])
            return _do(path, *args, **kwargs)
        monkeypatch.setattr(os, way, ask)

    def during(at, fails, act, after):
        access._resolved.clear()
        looks.update(at=at, fails=fails, n=0)
        try:
            said = act()
        finally:
            looks["at"] = None
        return (said, after()) if after else said

    def each(at, act, after=None, error=errno.EIO):
        looks["error"] = error
        said = {None: during(at, None, act, after)}
        assert looks["n"], "the case: the path is looked at"
        return {**said, **{which: during(at, which, act, after) for which in [*range(1, looks["n"] + 1), "all"]}}
    return each


def _two_of_one_name(app, first, second, give):
    """bob is given ``first``, is shown a name for it, and is given ``second`` too: ``(that name, {each name shown now: its dataset})``."""
    give(first)
    old = _shown(app, f"{first}/d.zarr")
    assert (old, _opened(app, old)) == ("pub/d.zarr", f"{first}/d.zarr")
    give(second)
    names = {_shown(app, f"{folder}/d.zarr"): f"{folder}/d.zarr" for folder in (first, second)}
    assert len(names) == 2 and old not in names
    return old, names


def test_an_old_name_opens_neither_dataset_while_a_look_at_one_of_them_fails(hosted, shelf, failing):  # noqa: F811
    root, give = shelf
    old, names = _two_of_one_name(hosted, f"{root}/pub", f"{hosted.data}/pub", give)
    for at in names.values():
        said = failing(at, lambda: _opened(hosted, old))
        assert said[None] == 404 and set(said.values()) <= {404, 503}, (at, said)
    assert {name: _opened(hosted, name) for name in names} == names


@pytest.mark.parametrize("fails", ["the link to the data folder", "the link that is granted"])
def test_a_name_stays_its_own_grants_while_a_look_at_a_link_to_that_grant_fails(hosted, shelf, tmp_path, failing, fails):  # noqa: F811
    """And at the next request, on a sound disk, each name opens its own dataset."""
    root, give = shelf
    door = str(tmp_path / "door")
    if fails == "the link to the data folder":
        os.symlink(root, door)
        hosted.config["allowed_dirs"] = [door]
        old, names = _two_of_one_name(hosted, f"{root}/pub", f"{hosted.data}/pub", give)
    else:
        door, old, names = _granted_by_a_link(hosted, root, give)
    said = failing(door, lambda: _opened(hosted, old), after=lambda: {name: _opened(hosted, name) for name in names})
    assert {which: answer for which, (answer, _) in said.items() if answer not in (404, 503)} == {}
    assert {which: after for which, (_, after) in said.items() if after != names} == {}
    for name, own in names.items():
        said = failing(door, lambda name=name: _opened(hosted, name))
        assert said[None] == own and set(said.values()) <= {own, 404, 503}, (name, said)


def _granted_by_a_link(app, root, give):
    """bob is given ``root/pub`` by the link ``root/door``, and the folder ``pub`` of the data folder: ``(the link, the old name, the names now)``."""
    make_rich_store(f"{root}/pub/d.zarr")
    os.symlink(f"{root}/pub", f"{root}/door")
    access.add_grant(app.config, "bob", "dir", f"{root}/door", actor="alice")
    return f"{root}/door", *_two_of_one_name(app, f"{root}/pub", f"{app.data}/pub", lambda folder: folder == f"{app.data}/pub" and give(folder))


def test_on_a_server_just_started_the_others_are_listed_and_open_while_a_granted_link_cannot_be_followed(hosted, shelf, failing):  # noqa: F811
    """Each name the list shows opens its own dataset. With the disk back such a name opens that one or none, and the names shown then open theirs."""
    root, give = shelf
    door, _, names = _granted_by_a_link(hosted, root, give)
    own, shown = f"{hosted.data}/pub", []

    def listed_and_opened():
        path_display._places.clear()
        bob = login(hosted, "bob")
        entries = bob.get("/api/v1/datasets/folder").get_json()["entries"]
        shown[:] = [entry["path"] for entry in entries if entry["kind"] == "folder"]
        return {folder: _opened(hosted, f"{folder}/d.zarr") for folder in shown}

    def with_the_disk_back():
        return {folder: _opened(hosted, f"{folder}/d.zarr") for folder in shown}, {name: _opened(hosted, name) for name in names}
    said = failing(door, listed_and_opened, after=with_the_disk_back)
    assert len(said[None][0]) == 2, "the case: both are listed on a sound disk"
    for which, (opened, (later, after)) in said.items():
        assert f"{own}/d.zarr" in opened.values() and set(opened.values()) <= set(names.values()), (which, opened)
        assert all(later[folder] in (opened[folder], 404) for folder in opened), (which, opened, later)
        assert after == names, which


def test_a_name_that_cannot_be_checked_is_not_said_to_be_missing(hosted, shelf, tmp_path, failing):  # noqa: F811
    """The old name of two, and the name of the one whose data folder is not told; a name that is nobody's is answered as ever."""
    root, give = shelf
    door = str(tmp_path / "door")
    os.symlink(root, door)
    hosted.config["allowed_dirs"] = [door]
    old, names = _two_of_one_name(hosted, f"{root}/pub", f"{hosted.data}/pub", give)
    theirs = next(name for name, path in names.items() if path.startswith(root))
    for name, sound in ((old, 404), (theirs, names[theirs])):
        said = failing(door, lambda: _opened(hosted, name))
        assert said[None] == sound and said["all"] == 503, (name, said)
    assert set(failing(door, lambda: _opened(hosted, "nobody/d.zarr")).values()) == {404}


def test_a_granted_link_that_is_shut_for_good_leaves_the_others_their_names(hosted, shelf, failing):  # noqa: F811
    root, give = shelf
    door, _, _ = _granted_by_a_link(hosted, root, give)
    path_display._places.clear()
    own = f"{hosted.data}/pub/d.zarr"
    assert set(failing(door, lambda: _opened(hosted, _shown(hosted, own)), error=errno.EACCES).values()) == {own}


def test_a_grant_outside_the_data_folders_changes_no_name_while_a_look_fails(hosted, shelf, tmp_path, failing):  # noqa: F811
    """Its folder was taken off the server's list. A name shown while the look at a data folder fails is the one shown before and after."""
    root, give = shelf
    door, gone = str(tmp_path / "door"), str(tmp_path / "gone")
    os.symlink(root, door)
    hosted.config["allowed_dirs"] = [door, gone]
    give(f"{gone}/pub", f"{root}/other", f"{hosted.data}/pub")
    hosted.config["allowed_dirs"] = [door]
    access._resolved.clear()
    own = f"{hosted.data}/pub/d.zarr"
    name = f"{os.path.basename(str(hosted.data))}/pub/d.zarr"
    assert (_shown(hosted, own), _opened(hosted, name), _opened(hosted, "pub/d.zarr")) == (name, own, own)

    def shown_and_opened():
        return _shown(hosted, own), _opened(hosted, name)
    assert set(failing(door, shown_and_opened, after=shown_and_opened).values()) == {((name, own),) * 2}


def test_beside_a_link_never_followed_a_grant_outside_the_data_folders_changes_no_name(hosted, shelf, tmp_path, failing):  # noqa: F811
    """On a server just started. An entry of the file that is no path at all does no harm either."""
    root, give = shelf
    gone, link = str(tmp_path / "gone"), f"{root}/link"
    hosted.config["allowed_dirs"] = [root, gone]
    give(f"{root}/other", grant=False)
    os.symlink(f"{root}/other", link)
    access.add_grant(hosted.config, "bob", "dir", link, actor="alice")
    give(f"{gone}/pub", f"{hosted.data}/pub")
    hosted.config["allowed_dirs"] = [root]
    access.update_entry(hosted.config, "bob", lambda entry: entry["grants"].append({"kind": "dir", "path": "/no\0path"}))
    own = f"{hosted.data}/pub/d.zarr"
    name = f"{os.path.basename(str(hosted.data))}/pub/d.zarr"

    def shown_and_opened():
        path_display._places.clear()
        return _shown(hosted, own), _opened(hosted, name)
    assert set(failing(link, shown_and_opened).values()) == {(name, own)}


def test_on_a_server_just_started_a_name_is_never_missing_while_a_data_folder_is_not_told(hosted, shelf, tmp_path, failing):  # noqa: F811
    """Which grants lie outside is not known then: the name opens its own dataset or cannot be checked, and opens it at the next request."""
    root, give = shelf
    door, gone, third = str(tmp_path / "door"), str(tmp_path / "gone"), str(tmp_path / "third")
    os.symlink(root, door)
    hosted.config["allowed_dirs"] = [door, gone, third]
    give(f"{gone}/pub", f"{root}/other", f"{third}/pub")
    hosted.config["allowed_dirs"] = [door, third]
    own = f"{third}/pub/d.zarr"

    def opened():
        path_display._places.clear()
        return _opened(hosted, "third/pub/d.zarr")
    said = failing(door, opened, after=lambda: _opened(hosted, "third/pub/d.zarr"))
    assert set(said.values()) == {(own, own)}, said


@pytest.mark.parametrize("by_link", [False, True])
@pytest.mark.parametrize("order", ["given, then taken", "taken, then given"])
def test_a_name_of_a_grant_that_was_taken_away_opens_no_other_dataset(hosted, shelf, order, by_link):  # noqa: F811
    """A link kept from before, or an address in the browser's list: the user presses it after an administrator changed the grants."""
    root, give = shelf
    first, second = f"{root}/a/pub", f"{root}/b/pub"
    give(first, second, grant=False)
    granted = first
    if by_link:
        granted = f"{root}/way"
        os.symlink(first, granted)
    access.add_grant(hosted.config, "bob", "dir", granted, actor="alice")
    old = _shown(hosted, f"{first}/d.zarr")
    assert (old, _opened(hosted, old)) == ("pub/d.zarr", f"{first}/d.zarr")
    steps = [lambda: access.add_grant(hosted.config, "bob", "dir", second, actor="alice"),
             lambda: access.remove_grant(hosted.config, "bob", granted)]
    for step in steps if order == "given, then taken" else steps[::-1]:
        step()
    assert _opened(hosted, old) == 404
    now = _shown(hosted, f"{second}/d.zarr")
    assert now != old and _opened(hosted, now) == f"{second}/d.zarr"
    access.add_grant(hosted.config, "bob", "dir", granted, actor="alice")
    assert _opened(hosted, _shown(hosted, f"{first}/d.zarr")) == f"{first}/d.zarr" and _opened(hosted, now) == f"{second}/d.zarr"


def test_what_a_removed_grant_leaves_gives_nothing(hosted, shelf):  # noqa: F811
    root, give = shelf
    give(f"{root}/a/pub")
    access.remove_grant(hosted.config, "bob", f"{root}/a/pub")
    assert _opened(hosted, "pub/d.zarr") == 404
    assert _opened(hosted, f"{root}/a/pub/d.zarr") == 404
    with hosted.test_request_context():
        assert not access.may_read("bob", f"{root}/a/pub/d.zarr")
        assert [one["name"] for one in access.grants_of("bob", hosted.config).active()] == ["in.zarr"]


@pytest.mark.parametrize("by_link", [False, True], ids=["the folder", "a link to it"])
def test_a_grant_that_is_given_again_has_its_name_again(hosted, shelf, tmp_path, by_link):  # noqa: F811
    root, give = shelf
    give(f"{root}/a/pub", grant=False)
    granted = f"{root}/a/pub"
    if by_link:
        granted = f"{root}/link"
        os.symlink(f"{root}/a/pub", granted)
    own = f"{root}/a/pub/d.zarr"
    access.add_grant(hosted.config, "bob", "dir", granted)
    name = _shown(hosted, own)
    assert _opened(hosted, name) == own
    access.remove_grant(hosted.config, "bob", granted)
    assert _opened(hosted, name) == 404 and access.entry_of("bob", hosted.config)["former"]
    access.add_grant(hosted.config, "bob", "dir", granted)
    assert (_shown(hosted, own), _opened(hosted, name)) == (name, own) and "former" not in access.entry_of("bob", hosted.config)


def test_a_grant_is_taken_away_where_its_place_does_not_answer(hosted, shelf, monkeypatch):  # noqa: F811
    root, give = shelf
    give(f"{root}/a/pub")
    monkeypatch.setattr(access, "in_time", lambda *_, **__: None)
    assert [grant["path"] for grant in access.remove_grant(hosted.config, "bob", f"{root}/a/pub")] == [f"{root}/a/pub"]
    assert [grant["path"] for grant in access.entry_of("bob", hosted.config)["grants"]] == [f"{hosted.data}/in.zarr"]
