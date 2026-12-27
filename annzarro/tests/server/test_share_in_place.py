"""A shared dataset that is changed where it stands: other cells, genes or columns make the link wait for its owner; other values and a panel set do not."""
import contextlib
import json
import os
import shutil

import anndata
import h5py
import numpy as np
import pytest
import zarr

from annzarro.core import dataset_panel_sets, freshness, h5ad_reader
from annzarro.server import share_links, share_stamp
from annzarro.tests import zarr_compat
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_guest import site     # noqa: F401
from annzarro.tests.server.test_share_routes import API, made, share_links_of

OBS, HELD, OPEN = "/api/v1/data/obs", (401, "share_waits", "waits"), (200, None, "open")
FORMS = ["zarr2", "zarr2-loose", "h5ad"] + (["zarr3", "zarr3-loose"] if zarr_compat.ZARR_V3 else [])


@pytest.fixture
def shared(site, request, monkeypatch):     # noqa: F811
    """``(app, the dataset in the form asked for, a guest, the link)``; "loose": without consolidated metadata."""
    app, data = site
    form, own = request.param, os.path.join(data, "a.zarr")
    if not form.startswith("zarr2"):
        whole = anndata.read_zarr(own)
        whole.uns = {k: v for k, v in whole.uns.items() if k == "run"}
        shutil.rmtree(own)
        if form == "h5ad":
            own = os.path.join(data, "a.h5ad")
            whole.write_h5ad(own)
        else:
            monkeypatch.setattr(anndata.settings, "zarr_write_format", 3)
            whole.write_zarr(own)
            zarr.consolidate_metadata(own)
            assert os.path.exists(os.path.join(own, "obs", "zarr.json"))
    if form.endswith("-loose"):
        zarr_compat.drop_consolidated(own)
        if form == "zarr2-loose":           # the fixture's "var" holds an empty copy of its own
            with open(os.path.join(own, "var", ".zgroup"), "w", encoding="utf-8") as handle:
                json.dump({"zarr_format": 2}, handle)
    monkeypatch.setattr(share_stamp, "SETTLE_S", 0, raising=False)
    alice, jane = Browser(app, "alice"), Browser(app)
    link = made(alice, own)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200
    assert how(app, own, jane, link["id"]) == OPEN
    return app, own, jane, link["id"]


def how(app, own, jane, lid):
    reply = jane.get(OBS, query_string={"dataset_path": own})
    return reply.status_code, (reply.get_json() or {}).get("reason"), share_links_of(app)[lid]["state"]


@contextlib.contextmanager
def inside(own, group):
    """The group or array ``group``, to be written to."""
    if own.endswith(".h5ad"):
        with h5py.File(own, "r+") as root:
            yield root[group]
    else:
        yield zarr.open(own, path=group, mode="a")


@contextlib.contextmanager
def names(own, axis):
    """The array of the names of ``axis``: newer AnnData writes a group with the values and a mask."""
    with inside(own, f"{axis}/_index") as found:
        group = not hasattr(found, "shape")
    with inside(own, f"{axis}/_index" + ("/values" if group else "")) as values:
        yield values


def many(own, axis):
    with names(own, axis) as values:
        return values.shape[0]


def _add(group, name, data):
    if isinstance(group, h5py.Group):
        group.create_dataset(name, data=data)
    else:
        zarr_compat.new_array(group, name, data=data)


def _name(axis):
    def change(own):
        with names(own, axis) as values:
            values[:1] = np.array(["NEWNAME"], dtype=object)
    return change


def _column(axis):
    def change(own):
        n = many(own, axis)
        with inside(own, axis) as group:
            _add(group, "NEWCOLUMN", np.arange(n))
            group.attrs["column-order"] = [*group.attrs["column-order"], "NEWCOLUMN"]
    return change


def _column_away(own):
    with inside(own, "obs") as group:
        del group["leiden"]
        group.attrs["column-order"] = [c for c in group.attrs["column-order"] if c != "leiden"]


def _entry(name):
    def change(own):
        n = many(own, "obs")
        with inside(own, name) as group:
            _add(group, "NEWENTRY", np.zeros((n, 2)))
    return change


CHANGES = {"a cell's name": _name("obs"), "a gene's name": _name("var"), "a column of the cells": _column("obs"), "a column of the genes": _column("var"),
           "a column taken away": _column_away, "an entry in obsm": _entry("obsm"), "an entry in uns": _entry("uns")}


@pytest.mark.parametrize("shared", FORMS, indirect=True)
@pytest.mark.parametrize("what", CHANGES)
def test_other_cells_genes_or_columns_in_place_make_the_link_wait(shared, what):
    app, own, jane, lid = shared
    CHANGES[what](own)
    assert how(app, own, jane, lid) == HELD


@pytest.mark.parametrize("shared", FORMS, indirect=True)
def test_other_values_in_place_leave_the_link_open(shared):
    app, own, jane, lid = shared
    with inside(own, "obs") as group:
        group["total_counts"][:3] = 7
    assert how(app, own, jane, lid) == OPEN


@pytest.mark.parametrize("shared", ["h5ad"], indirect=True)
def test_an_h5ad_file_with_other_values_keeps_its_link_while_others_read_it(shared):
    app, own, jane, lid = shared
    with inside(own, "obs") as group:
        group["total_counts"][:3] = 7
    alice = Browser(app, "alice")
    with h5ad_reader._open(own), h5ad_reader._open(own):
        assert how(app, own, jane, lid) == OPEN
        made(alice, own)
        share_links.hold(app.config, lid, "replaced")
        assert alice.post(f"{API}/links/{lid}/go-on", {}).status_code == 200


@pytest.mark.parametrize("shared", FORMS, indirect=True)
def test_a_panel_set_in_the_dataset_leaves_the_link_open(shared):
    app, own, jane, lid = shared
    for name in ("one", "two")[:1 if own.endswith(".h5ad") else 2]:       # an .h5ad file written twice in a minute is "busy" first
        dataset_panel_sets.save_set(own, name, {"view": {"v": 1, "layout": []}, "name": name}, state_dir=app.config.get("state_dir"))
        assert how(app, own, jane, lid) == OPEN


@pytest.mark.parametrize("shared", ["zarr2-loose"], indirect=True)
def test_a_column_of_the_genes_in_raw_makes_the_link_wait(shared):
    app, own, jane, _ = shared
    raw = os.path.join(own, "raw")
    shutil.rmtree(raw)
    os.mkdir(raw)
    shutil.copy(os.path.join(own, "var", ".zgroup"), raw)
    for name in ("X", "var"):
        shutil.copytree(os.path.join(own, name), os.path.join(raw, name))
    link = made(Browser(app, "alice"), own)
    jane = Browser(app)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200
    assert how(app, own, jane, link["id"]) == OPEN
    before = [os.stat(folder).st_mtime_ns for folder in (own, raw)]
    var = os.path.join(raw, "var")                      # by its files alone: a library may touch the folders above as well
    with open(os.path.join(var, ".zattrs"), encoding="utf-8") as handle:
        attrs = json.load(handle)
    shutil.copytree(os.path.join(var, attrs["column-order"][0]), os.path.join(var, "NEWCOLUMN"))
    with open(os.path.join(var, ".zattrs"), "w", encoding="utf-8") as handle:
        json.dump({**attrs, "column-order": [*attrs["column-order"], "NEWCOLUMN"]}, handle)
    assert [os.stat(folder).st_mtime_ns for folder in (own, raw)] == before
    assert how(app, own, jane, link["id"]) == HELD


@pytest.mark.parametrize("name", ["../../../elsewhere", "whole", "..", ".", "", "a\0b"])
@pytest.mark.parametrize("shared", ["zarr2-loose"], indirect=True)
def test_nothing_outside_of_the_dataset_is_looked_at_whatever_its_index_is_called(shared, tmp_path, monkeypatch, name):
    _, own, _, _ = shared
    away = tmp_path / "elsewhere"
    away.mkdir()
    (away / "file").write_text("x")
    with open(os.path.join(own, "obs", ".zattrs"), encoding="utf-8") as handle:
        attrs = json.load(handle)
    with open(os.path.join(own, "obs", ".zattrs"), "w", encoding="utf-8") as handle:
        json.dump({**attrs, "_index": str(away) if name == "whole" else name}, handle)
    seen, look, files = [], share_stamp._look, share_stamp._files_of
    monkeypatch.setattr(share_stamp, "_look", lambda path: (seen.append(path), look(path))[1])
    monkeypatch.setattr(share_stamp, "_files_of", lambda path: (seen.append(path), files(path))[1])
    found = share_stamp.cheap(own)
    assert [path for path in seen if not os.path.abspath(path).startswith(own)] == []
    assert found["names"][0] == [[look(path), files(path)] for path in (os.path.join(own, "obs", "_index", *below) for below in ((), ("c",), ("values",), ("values", "c")))]


def _chunk(own):
    """The file of the first chunk of the cells' names."""
    folder = os.path.join(own, "obs", "_index")
    return next(p for p in (os.path.join(folder, "0"), os.path.join(folder, "c", "0")) if os.path.isfile(p))


@pytest.mark.parametrize("shared", ["zarr2"], indirect=True)
@pytest.mark.parametrize("bound", [64, 0])
def test_names_written_over_the_same_file_are_seen_though_the_folder_has_its_old_time(shared, tmp_path, monkeypatch, bound):
    """As ``rsync --inplace`` writes. Beyond the bound the files are looked at once in a while."""
    app, own, jane, lid = shared
    now = [100.0]
    monkeypatch.setattr(share_stamp, "monotonic", lambda: now[0], raising=False)
    monkeypatch.setattr(share_stamp, "FILES", bound, raising=False)
    assert how(app, own, jane, lid) == OPEN
    copy = str(tmp_path / "copy.zarr")
    shutil.copytree(own, copy)
    _name("obs")(copy)
    before = os.stat(os.path.dirname(_chunk(own))).st_mtime_ns
    with open(_chunk(copy), "rb") as new, open(_chunk(own), "r+b") as old:
        old.write(new.read())
        old.truncate()
    assert os.stat(os.path.dirname(_chunk(own))).st_mtime_ns == before
    now[0] += 61
    assert how(app, own, jane, lid) == HELD


@pytest.mark.parametrize("shared", ["zarr2", "h5ad"], indirect=True)
def test_the_names_are_not_judged_while_they_are_being_written(shared, monkeypatch):
    app, own, jane, lid = shared
    monkeypatch.setattr(share_stamp, "SETTLE_S", 2, raising=False)
    now = [100.0]
    monkeypatch.setattr(share_stamp, "monotonic", lambda: now[0], raising=False)
    said = []
    for step in (_name("obs"), _name("var")):
        step(own)
        said.append(how(app, own, jane, lid))
        now[0] += 1.5
        said.append(how(app, own, jane, lid))
    assert said == [(503, "busy", "open")] * 4
    now[0] += 1
    assert how(app, own, jane, lid) == HELD


@pytest.mark.parametrize("shared", ["zarr2"], indirect=True)
def test_a_look_that_was_judged_is_noted_once_it_stands_still_and_asked_no_more(shared, monkeypatch):
    app, own, jane, lid = shared
    monkeypatch.setattr(share_stamp, "SETTLE_S", 2, raising=False)
    now, asked, bumps, full, bump = [100.0], [], [], share_stamp.full, freshness.bump
    monkeypatch.setattr(share_stamp, "monotonic", lambda: now[0], raising=False)
    monkeypatch.setattr(share_stamp, "full", lambda path: (asked.append(path), full(path))[1])
    monkeypatch.setattr(freshness, "bump", lambda path, **k: (bumps.append(path), bump(path, **k)))
    os.utime(os.path.join(own, "uns"))
    assert how(app, own, jane, lid) == OPEN and asked                  # judged, but it may still be written to: asked again
    asked.clear()
    now[0] += 3
    assert how(app, own, jane, lid) == OPEN and asked
    asked.clear()
    for _ in range(3):
        assert how(app, own, jane, lid) == OPEN
    assert asked == [] and bumps == []                                 # and nobody else's answers were dropped for it
