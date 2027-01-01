"""
A restricted user opens a dataset by a name they were shown; any other name is answered as one that names nothing.

Each test asks twice, once with the right folder in the name and once with the folder beside it, and compares whole replies.
"""
import json
import os

import pytest

from annzarro.server import access, panel_sets, path_display
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401
from annzarro.tests.server.test_restricted_own_texts import S, clear, same_but_for, upload

API = "/api/v1/"
IN = {"dataset_path": "in.zarr"}


def document(**fields):
    return {"name": "mine", "dataset": "in.zarr", "view": {}, "overwrite": True, **fields}


#: Every way a request names a dataset or a folder.
WAYS = {
    "dataset_path": lambda c, name: c.get(API + "data/info", query_string={"dataset_path": name}),
    "dataset_path of a post": lambda c, name: c.post(API + "data/cell_groups", query_string={"dataset_path": name}, json={}),
    "dataset_id": lambda c, name: c.get(API + "data/info", query_string={"dataset_id": name}),
    "path of details": lambda c, name: c.get(API + "datasets/details", query_string={"path": name}),
    "path of info": lambda c, name: c.get(API + "datasets/info", query_string={"path": name}),
    "directory": lambda c, name: c.get(API + "directories/list", query_string={"path": name}),
    "folder": lambda c, name: c.get(API + "datasets/folder", query_string={"folder": name}),
    "folder of the search": lambda c, name: c.get(API + "datasets/search", query_string={"q": "in", "folder": name}),
    "folder of the text search": lambda c, name: c.get(API + "datasets/text-search", query_string={"q": "in", "folder": name}),
    "dir": lambda c, name: c.get(API + "core/datasets", query_string={"dir": name}),
    "url": lambda c, name: c.get(API + "zarr/url", query_string={"url": name}),
    "address": lambda c, name: c.get(API + f"datasets/{name.replace('..', '%2e%2e')}/info"),
    "lookup": lambda c, name: c.post(API + "datasets/lookup", json={"paths": [name, "in.zarr"]}),
    "dataset of a set": lambda c, name: c.post(S + "save", json=document(dataset=name)),
    "store of a set": lambda c, name: c.post(S + "save", json=document(view={"store": {"path": name}})),
    "dataset inside a set": lambda c, name: c.post(S + "save", json=document(panels=[{"dataset_path": name}])),
    "dataset of a file": lambda c, name: upload(c, document(dataset=name), overwrite="true")}


def names_of(app):
    """Pairs of names for ``in.zarr``: with its folder, and with the one beside it."""
    above = os.path.relpath(os.path.dirname(app.data), os.environ["HOME"])
    for start in ("..", "x/../..", "./..", "in.zarr/../..", f"~/{above}", "/proc/self/cwd", "/proc/self/cwd/../" + os.path.basename(os.path.dirname(app.data)),
                  "/dev/fd/../cwd"):
        yield f"{start}/data/in.zarr", f"{start}/datb/in.zarr"


@pytest.fixture
def looked(monkeypatch):
    """What the file system was asked for."""
    asked = []
    for function in ("stat", "lstat", "scandir", "listdir"):
        def noting(path=".", *rest, _real=getattr(os, function), **named):
            asked.append(os.fspath(path) if not isinstance(path, int) else "")
            return _real(path, *rest, **named)
        monkeypatch.setattr(os, function, noting)
    return asked


def test_each_way_is_a_route_that_answers(hosted):  # noqa: F811
    """So that no 404 below is that of an address that is not there."""
    bob = login(hosted, "bob")
    for way, ask in WAYS.items():
        reply = ask(bob, "in.zarr")
        assert reply.status_code == 200 or way in ("url", "dataset_path of a post", "folder", "folder of the search", "folder of the text search"), (way, reply.status_code)
        with hosted.test_request_context(reply.request.path, method=reply.request.method) as made:
            assert made.request.endpoint not in (None, "static") and "<path:path>" not in str(made.request.url_rule), way


@pytest.mark.parametrize("way", WAYS)
def test_a_name_nobody_was_shown_is_answered_alike_whatever_it_names(hosted, monkeypatch, looked, way):  # noqa: F811
    monkeypatch.chdir(os.path.dirname(hosted.data))
    bob, told = login(hosted, "bob"), []
    for right, beside in names_of(hosted):
        clear(hosted)
        looked.clear()
        replies = [WAYS[way](bob, name) for name in (beside, right)]
        found = [same_but_for(name, reply) for name, reply in zip((beside, right), replies)]
        if found[0] != found[1]:
            told.append((right, *found))
        told += [(right, "looked for", path) for path in looked if str(path).startswith((hosted.data[:-1] + "b", "/proc/self/cwd")) or "/.." in str(path)]
        if way not in ("lookup", "dir", "dataset of a file"):       # these answer for each entry, with an empty list, and store what was sent
            assert replies[0].status_code == 404, (right, replies[0].get_data(as_text=True)[:200])
    assert not told, told[:4]


@pytest.mark.parametrize("way", ["dir", "url"])
def test_a_name_does_not_start_from_the_folder_the_server_was_started_in(hosted, monkeypatch, way):  # noqa: F811
    monkeypatch.chdir(os.path.dirname(hosted.data))
    bob = login(hosted, "bob")
    right, beside = (same_but_for(name, WAYS[way](bob, name)) for name in ("data/in.zarr", "datb/in.zarr"))
    assert right == beside


def test_the_list_says_the_same_of_stored_sets_with_such_a_name(hosted):  # noqa: F811
    bob, folder, said = login(hosted, "bob"), clear(hosted), []
    for name in ("../data/in.zarr", "../datb/in.zarr"):
        with open(os.path.join(folder, "mine.json"), "w") as f:
            json.dump(document(dataset=name, owner="bob"), f)
        replies = [bob.get(S + "list"), bob.get(S + "load", query_string={"name": "mine"}),
                   bob.post(S + "duplicate", json={"source_name": "mine", "new_name": "two"})]
        assert replies[0].get_json()[0]["dataset_available"] is False
        said.append([same_but_for(name, reply) for reply in replies])
    assert said[0] == said[1]


@pytest.mark.parametrize("verb, route", [("get", "load"), ("get", "export"), ("delete", "delete")])
def test_the_place_of_a_panel_set_is_not_told(hosted, looked, verb, route):  # noqa: F811
    bob = login(hosted, "bob")
    folder = clear(hosted)
    assert bob.post(S + "save", json=document()).status_code == 200
    beside = folder[:-1] + ("b" if folder[-1] != "b" else "c")
    for also in ({}, {"name": "mine"}):
        said = set()
        for place in (folder, beside, os.path.join(folder, "..", os.path.basename(folder)), "/nowhere", "~", ""):
            for file in ("mine.json", "nope.json"):
                looked.clear()
                reply = getattr(bob, verb)(S + route, query_string={"file": os.path.join(place, file), **also})
                said.add((reply.status_code, reply.get_data(as_text=True).replace(file, "<file>")))
                assert not [path for path in looked if str(path).endswith(file)]
        assert len(said) == 1 and next(iter(said))[0] == 404, said
    # the page names a set by its name
    assert getattr(bob, verb)(S + route, query_string={"name": "mine"}).status_code == 200


def test_the_place_of_a_panel_set_still_works_for_who_is_told_it(hosted):  # noqa: F811
    carol, folder = login(hosted, "carol"), clear(hosted)
    assert carol.post(S + "save", json=document()).status_code == 200
    assert carol.get(S + "load", query_string={"file": os.path.join(folder, "mine.json")}).status_code == 200
    assert carol.get(S + "load", query_string={"file": folder + "b/mine.json"}).status_code == 400


# --- what stays --------------------------------------------------------------------------

def opens(client, name):
    """Whether each way that reads a store opens ``name``."""
    ways = ("dataset_path", "dataset_id", "path of details", "path of info", "lookup")
    replies = {way: WAYS[way](client, name) for way in ways}
    shown = {way: reply.status_code == 200 for way, reply in replies.items()}
    shown["lookup"] = "status" not in replies["lookup"].get_json()["results"][0]
    return shown


def all_open(client, name):
    shown = opens(client, name)
    assert all(shown.values()), (name, shown)


@pytest.mark.parametrize("folder", ["..old", "...", "..", "a..b", "~old"])
def test_a_folder_whose_name_begins_with_dots_is_a_folder(hosted, folder):  # noqa: F811
    """In the data directory and, by the name the page shows, outside it. Only the part ``..`` itself leads up."""
    bob = login(hosted, "bob")
    if folder == "..":
        assert not any(opens(bob, "../in.zarr").values())
        return
    make_rich_store(os.path.join(hosted.data, folder, "in.zarr"))
    access.add_grant(hosted.config, "bob", "store", os.path.join(hosted.data, folder, "in.zarr"), actor="alice")
    for name in (f"{folder}/in.zarr", f"x/../{folder}/in.zarr"):
        all_open(bob, name)
    assert bob.post(S + "save", json=document(dataset=f"{folder}/in.zarr")).status_code == 200
    assert bob.get(S + "list").get_json()[0]["dataset_available"] is True


def test_a_granted_folder_outside_the_data_directory_opens_by_the_name_it_is_shown_under(hosted):  # noqa: F811
    above = os.path.dirname(hosted.data)
    for folder in ("shelf", "..shelf"):
        make_rich_store(os.path.join(above, folder, "far.zarr"))
        hosted.config["allowed_dirs"] = [os.path.join(above, "shelf"), os.path.join(above, "..shelf")]
        access.add_grant(hosted.config, "bob", "dir", os.path.join(above, folder), actor="alice")
    bob = login(hosted, "bob")
    for folder in ("shelf", "..shelf"):
        for name in (f"{folder}/far.zarr", f"{folder}/x/../far.zarr", os.path.join(above, folder, "far.zarr")):
            all_open(bob, name)
        for way in ("folder", "directory"):
            reply = WAYS[way](bob, folder)
            assert reply.status_code == 200 and "far.zarr" in reply.get_data(as_text=True), (way, folder)
        with hosted.test_request_context():
            assert path_display.resolve("bob", f"{folder}/far.zarr") == os.path.join(above, folder, "far.zarr")


def test_links_inside_a_grant_and_names_that_stay_inside_still_open(hosted):  # noqa: F811
    pub = os.path.join(hosted.data, "pub")
    make_rich_store(os.path.join(pub, "deep", "a.zarr"))
    os.symlink(os.path.join(pub, "deep"), os.path.join(pub, "short"))
    access.add_grant(hosted.config, "bob", "dir", pub, actor="alice")
    bob = login(hosted, "bob")
    for name in ("pub/short/a.zarr", "pub/x/../deep/a.zarr", "x/../in.zarr", "./in.zarr", "in.zarr/", "pub/deep/../../in.zarr",
                 f"{hosted.data}/in.zarr", f"{hosted.data}/pub/../in.zarr"):
        all_open(bob, name)
    for way, name in (("address", "in.zarr"), ("address", "pub/../in.zarr"), ("folder", "pub/deep/.."), ("directory", "pub/short"), ("directory", "pub/x/../deep")):
        assert WAYS[way](bob, name).status_code == 200, (way, name)


def test_a_name_comes_back_as_it_was_sent(hosted):  # noqa: F811
    bob = login(hosted, "bob")
    for name in ("../data/in.zarr", "x/../nope.zarr", "x/../../y.zarr"):
        for way in ("dataset_path", "path of details", "directory", "dataset of a set"):
            assert WAYS[way](bob, name).get_json()["error"].endswith(": " + name), (way, name)


def test_who_is_not_restricted_keeps_every_name(hosted, monkeypatch):  # noqa: F811
    monkeypatch.chdir(os.path.dirname(hosted.data))
    carol = login(hosted, "carol")
    for name in ("../data/in.zarr", "x/../in.zarr", f"{hosted.data}/../data/in.zarr"):
        all_open(carol, name)
    assert carol.get(S + "list").status_code == 200 and panel_sets.directory(hosted.config)


def _set_of_another(app, monkeypatch):
    """The data directory is given by a relative path, and carol, who is not restricted, saved a set as the listing names its dataset."""
    beside = os.path.join(os.path.dirname(app.data), "beside")
    os.makedirs(beside)
    monkeypatch.chdir(beside)
    monkeypatch.setitem(app.config, "data_dir", os.path.relpath(app.data))
    carol = login(app, "carol")
    assert carol.post(S + "save", json=document(name="hers", dataset=os.path.join(app.config["data_dir"], "in.zarr"))).status_code == 200
    return login(app, "bob")


def test_a_set_of_another_user_is_there_however_the_data_directory_is_written(hosted, monkeypatch):  # noqa: F811
    bob = _set_of_another(hosted, monkeypatch)
    assert [one["name"] for one in bob.get(S + "list").get_json()] == ["hers"]
    assert bob.get(S + "load", query_string={"name": "hers"}).status_code == 200


@pytest.mark.parametrize("owner", [None, "carol", "bob"])
def test_a_set_that_is_sent_is_read_as_the_senders_whoever_it_names(hosted, monkeypatch, owner):  # noqa: F811
    bob = _set_of_another(hosted, monkeypatch)
    replies = []
    for folder in ("data", "datb"):
        sent = document(dataset=f"../{folder}/in.zarr", **({"owner": owner} if owner else {}))
        replies.append(bob.post(S + "save", json=sent).status_code)
    assert replies == [404, 404]
    assert bob.post(S + "save", json=document()).status_code == 200
