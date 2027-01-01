"""A local path is taken as it is, whatever characters a folder or a dataset has in its name. Run the file with every zarr."""
import json
import os
import shutil
import sys

import numpy as np
import pytest
import zarr

from annzarro.core import dataset_annotate, dataset_info, store_confine, zarr_open
from annzarro.core import dataset_panel_sets as dps
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat

FORMATS = [2, 3] if zarr_compat.ZARR_V3 else [2]
SET = {"view": {"v": 1, "layout": []}}
OURS, OTHER = 7, 99

#: Names with special characters, each with further names that stand in the same place.
SIGNS = {"plain": ("run_1", []), "hash": ("run#1", ["run"]), "question": ("run?1", ["run"]), "semicolon": ("run;1", ["run"]),
         "colons": ("run::1", ["run", "1"]), "percent": ("run%231", ["run#1", "run"]), "percent slash": ("run%2F1", ["run"]),
         "tilde": ("~run", ["run"]), "space at the end": ("run ", ["run"]), "spaces": (" run 1", ["run 1", "run"]), "star": ("run*1", ["run", "runs1"]),
         "brackets": ("run[1]", ["run1", "run"]), "braces": ("run{1}", ["run1", "run"]), "dollar": ("$HOME", []), "ampersand": ("run&a=1", ["run"]),
         "at": ("me@run:1", ["run", "me"]), "all": ("a#b?c;d::e%23f", ["a", "a#b", "a#b?c", "e%23f", "e#f"]),
         "hash first": ("#2", ["other"]), "question first": ("?2", ["other"]), "semicolon first": (";2", ["other"]), "colons first": ("::2", ["other", "2"])}
#: Paths as they stand on another system, given relative to the working directory.
RELATIVE = {"file": "file:run.zarr", "memory": "memory:run.zarr", "address in folders": "file:/run.zarr", "drive": "C:run.zarr",
            "windows": "C:\\Users\\me\\run#1\\a.zarr", "share": "\\\\host\\share\\run#1.zarr", "home": "~/run.zarr"}

WINDOWS = sys.platform == "win32"
if WINDOWS:                                 # the names that it allows
    SIGNS = {k: (name, others) for k, (name, others) in SIGNS.items() if not set(name) & set('?:*') and not name.endswith(" ")}


def make(path, value, fmt=None):
    """A small dataset whose every number is ``value``."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    kept = os.path.join(os.environ["PLAIN_PLACE"], f"{value}-{fmt}.zarr")
    if not os.path.exists(kept):
        root = zarr_compat.open_group(kept, zarr_format=fmt)
        root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
        zarr_compat.write_array(root, "X", np.full((3, 2), value, dtype=np.float32))
        for name, n in (("obs", 3), ("var", 2)):
            group = root.create_group(name)
            group.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.2.0", "_index": "_index", "column-order": []})
            zarr_compat.write_array(group, "_index", np.array([f"{name}{i}" for i in range(n)]))
        uns = root.create_group("uns")
        uns.attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
        zarr_compat.write_array(uns, "number", np.full(4, value, dtype=np.int32))
        zarr_compat.consolidate(kept)
    shutil.copytree(kept, path, dirs_exist_ok=True)
    return str(path)


def contents(top, but):
    """Every file and folder below ``top`` with its content, those of the dataset ``but`` left out."""
    out = {}
    for here, folders, files in os.walk(top):
        folders[:] = [f for f in folders if os.path.join(here, f) != but]
        out[here] = None
        for name in files:
            with open(os.path.join(here, name), "rb") as handle:
                out[os.path.join(here, name)] = handle.read()
    return out


@pytest.fixture(params=FORMATS, ids=lambda f: f"format{f}")
def fmt(request):
    return request.param


@pytest.fixture(params=["folder", "name"])
def world(request, tmp_path, fmt, monkeypatch, sign):
    """(all that is here, the dataset): the sign in the folder that holds the dataset, or in the dataset's own name."""
    monkeypatch.setenv("PLAIN_PLACE", str(tmp_path / "kept"))
    os.mkdir(tmp_path / "kept")
    top, (name, others) = str(tmp_path / "data"), SIGNS[sign]
    path = os.path.join(top, name, "a.zarr") if request.param == "folder" else os.path.join(top, "in", name + ".zarr")
    for other in others:
        there = os.path.join(top if request.param == "folder" else os.path.join(top, "in"), other)
        for place in (there, there + ".zarr", os.path.join(there, "a.zarr")):
            make(place, OTHER, fmt)
        with open(os.path.join(there, "notes.txt"), "w", encoding="utf-8") as handle:
            handle.write("a note")
    make(path, OURS, fmt)
    return top, path


@pytest.fixture(params=SIGNS, ids=[s.replace(" ", "-") for s in SIGNS])
def sign(request):
    return request.param


def read_back(path):
    """What stands in the dataset."""
    root = zarr.open_group(store_confine.local_store(path), mode="r")
    return root, set(root["uns"]["annzarro"]) if "annzarro" in root["uns"] else set()


def test_each_write_is_in_the_dataset_that_was_named(world):
    top, path = world
    before = contents(top, path)
    for change in (lambda: dps.save_set(path, "one", SET), lambda: dps.save_set(path, "two", SET, default=True),
                   lambda: dps.save_set(path, "one", {**SET, "description": "other words"}, overwrite=True), lambda: dps.set_default(path, "one"),
                   lambda: dps.delete_set(path, "two"), lambda: dataset_annotate.annotate_store(path, {"title": "Made up"}, "# Words")):
        raised = None
        try:
            change()
        except Exception as exc:
            raised = exc
        now = contents(top, path)
        assert [name for name in before if name not in now] == []
        assert now == before
        if raised:
            raise raised
    listing = dps.read_listing(path)
    assert [s["key"] for s in listing["sets"]] == ["one"] and listing["default"] == "one"
    root, members = read_back(path)
    assert {"panel_sets", "title"} <= members and "README" in set(root["uns"]) and (root["X"][:] == OURS).all()
    with open(dps._listing_file(path, zarr_compat.store_format(path)), encoding="utf-8") as handle:
        assert "uns/annzarro/title" in json.dumps(json.load(handle)), "the listing of the dataset itself"


def test_each_read_gives_the_numbers_of_its_own_dataset(world):
    top, path = world
    before = contents(top, "")
    assert (zarr_open.open_group(path)["X"][:] == OURS).all()
    assert (dataset_info._open_on_disk(path)["uns"]["number"][:] == OURS).all()
    assert (store_confine.open_array(path, os.path.join(path, "X"))[:] == OURS).all()
    assert (store_confine.open_array(os.path.join(path, "X"))[:] == OURS).all()
    assert contents(top, "") == before


@pytest.mark.parametrize("follow, linked", [(True, False), pytest.param(False, True, marks=pytest.mark.skipif(WINDOWS, reason="a link needs a right of its own"))],
                         ids=["itself", "by a link and links are kept in"])
def test_the_server_reads_and_saves_in_the_dataset_that_was_asked_for(world, tmp_path, follow, linked):
    top, path = world
    if linked:
        os.symlink(path, os.path.join(top, "link.zarr"))
    before, asked = contents(top, path), os.path.join(top, "link.zarr") if linked else path
    try:
        app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": top, "log_file": str(tmp_path / "t.log"), "follow_symlinks_outside": follow,
                          "server": {"dataset_panel_sets": {"write": "all"}}})
        client = app.test_client()
        read = client.get("/api/v1/data/uns/number", query_string={"dataset_path": asked})
        assert read.status_code == 200 and read.get_json()["data"] == [OURS] * 4, read.get_data(as_text=True)[:300]
        ask = {"query_string": {"dataset_path": asked}}
        for route, body in (("save", {"name": "one", "set": SET}), ("default", {"key": "one"}), ("delete", {"key": "one"})):
            reply = client.post(f"/api/v1/dataset/panel-sets/{route}", json=body, **ask)
            assert reply.status_code == 200, (route, reply.get_json())
            assert contents(top, path) == before, route
    finally:
        store_confine.configure(True, None)


@pytest.mark.skipif(WINDOWS, reason="Windows does not allow these names")
@pytest.mark.parametrize("name", RELATIVE.values(), ids=[k.replace(" ", "-") for k in RELATIVE])
def test_a_name_as_it_stands_on_another_system_is_a_name(tmp_path, monkeypatch, fmt, name):
    monkeypatch.setenv("PLAIN_PLACE", str(tmp_path / "kept"))
    monkeypatch.setenv("HOME", str(tmp_path / "here" / "home"))
    for folder in ("kept", "here", "here/home"):
        os.mkdir(tmp_path / folder)
    monkeypatch.chdir(tmp_path / "here")
    for other in ("run.zarr", "home/run.zarr", "C:\\Users\\me\\run", "\\\\host\\share\\run"):
        make(other, OTHER, fmt)
    make(name, OURS, fmt)
    mine = os.path.join(str(tmp_path / "here"), name)
    before = contents(str(tmp_path / "here"), mine)
    assert (zarr_open.open_group(name)["X"][:] == OURS).all()
    dps.save_set(name, "one", SET)
    dataset_annotate.annotate_store(name, {"title": "Made up"}, None)
    assert contents(str(tmp_path / "here"), mine) == before
    assert {"panel_sets", "title"} <= read_back(name)[1]


def test_a_write_makes_a_folder_of_its_own(tmp_path):
    """The folder a write prepares its member in is made by the write itself."""
    there = tmp_path / (dps._NEW + "0000")
    there.mkdir()
    (there / "notes.txt").write_text("a note", encoding="utf-8")
    with pytest.raises(FileExistsError):
        dps._stage(str(tmp_path), "0000", "one", "text", 2)
    assert [p.name for p in there.iterdir()] == ["notes.txt"]
