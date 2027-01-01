"""Values whose files are gone while the store's listing still names them (a copy that stopped half way) are refused by name; zarr reads them as zeros."""
import json
import os
import shutil
import time

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import scipy.sparse as sp
import zarr

import annzarro
from annzarro.core import lost_arrays, store_confine
from annzarro.server.core import create_app

#: What is gone -> how it is asked for
READS = {"obs/depth": "obs?columns=depth", "obs/kind/codes": "obs?columns=kind", "obs/kind/categories": "obs?columns=kind", "obs/kind": "obs?columns=kind",
         "obs/3": "obs?columns=3", "obs/_index": "cells", "var/_index": "genes", "var/length": "var?columns=length", "obsm/X_umap": "obsm/X_umap",
         "layers/a": "layer/a?cols=1", "X": "X?cols=1", "layers/s/indptr": "layer/s?cols=1", "layers/s/indices": "layer/s?cols=1", "layers/s/data": "layer/s?cols=1"}


@pytest.fixture(params=[2, 3])
def path(request, tmp_path):
    if request.param == 3 and int(zarr.__version__.split(".")[0]) < 3:
        pytest.skip("needs zarr >= 3")
    path = tmp_path / "data" / "d.zarr"
    path.parent.mkdir()
    ones = np.ones((60, 5), dtype="f4")
    x = ad.AnnData(ones, obs=pd.DataFrame({"depth": np.arange(60) + 1.0, "3": np.arange(60) + 1.0, "kind": pd.Categorical(["b", "a"] * 30)}, index=[f"c{i}" for i in range(60)]),
                   var=pd.DataFrame({"length": np.arange(5) + 1.0}, index=[f"g{i}" for i in range(5)]), obsm={"X_umap": ones[:, :2]}, layers={"a": ones, "s": sp.csr_matrix(ones)})
    before = ad.settings.zarr_write_format
    ad.settings.zarr_write_format = request.param
    try:
        x.write_zarr(path)
    finally:
        ad.settings.zarr_write_format = before
    zarr.consolidate_metadata(str(path))
    return path


NAMES = {f"{table}/_index": f"The names of the {what} are not there: {table} names its index column '_index' and does not have it. Write the dataset anew with its names."
         for table, what in (("obs", "cells"), ("var", "genes"))}
LISTED = int(zarr.__version__.split(".")[0]) >= 3


def _app(path, **config):
    return create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(path.parent), "log_file": str(path.parent.parent / "t.log"), **config})


def _get(path, address, **config):
    app = _app(path, **config)
    reply = app.test_client().get(f"/api/v1/data/{address}{'&' if '?' in address else '?'}dataset_path={path}&format=json")
    reply.app = app              # Flask 2.2 reads a reply's JSON by its app, which nobody else holds
    return reply


@pytest.mark.parametrize("source", READS)
def test_it_is_refused_by_name(path, source):
    assert _get(path, READS[source]).status_code == 200, "the case: there before"
    from annzarro.core import zarr_reader
    zarr_reader.clear_cache()
    shutil.rmtree(os.path.join(path, *source.split("/")))
    reply = _get(path, READS[source])
    print("GONE", annzarro.__file__, path, source, reply.status_code, reply.get_data()[:300])
    if source in NAMES and not LISTED:                  # zarr 2 reads no listing: the names are known not to be there
        assert reply.get_json()[READS[source]][:3] == ["0", "1", "2"]
        return
    assert reply.status_code != 200, reply.get_data()[:200]
    said = reply.get_json()
    said = said.get("message") or said["error"]
    if source.endswith("/_index"):
        assert said == NAMES[source]
    elif LISTED or source.startswith("layers/s"):
        assert "its files are not there" in said and f"'{source}" in said
    else:
        print("ZARR 2 reads no listing:", said)         # what is not there is not known: "No obs column 'depth' in this dataset."


@pytest.mark.parametrize("source", NAMES)
def test_a_table_whose_names_no_listing_has_goes_by_numbers_and_says_so(path, source):
    """Not listed and not there: known not to be there, unlike files that a listing still has."""
    table = source.split("/")[0]
    shutil.rmtree(os.path.join(path, table, "_index"))
    if (path / ".zmetadata").exists():
        os.remove(path / ".zmetadata")
    root = json.loads((path / "zarr.json").read_text()) if (path / "zarr.json").exists() else {}
    if root.pop("consolidated_metadata", None):
        (path / "zarr.json").write_text(json.dumps(root))
    what = READS[source]
    names = _get(path, what)
    found = _get(path, f"names?entity={what}&q=1")
    said = _get(path, "dataset_structure").get_json()["numbered"]
    listed = _app(path).test_client().get("/api/v1/datasets").get_json()
    print("NAMES", source, names.status_code, found.status_code, found.get_data(as_text=True)[:200], said, "LIST", listed)
    got = names.get_json()[what]
    assert got == [str(i) for i in range(len(got))] and len(got) > 1
    assert found.status_code == 200 and said["axes"] == [what]
    assert not listed[0].get("error")


def test_a_table_that_names_no_index_is_numbered_as_before(path):
    shutil.rmtree(path / "obs" / "_index")
    obs = zarr.open_group(str(path), mode="r+", **({"use_consolidated": False} if LISTED else {}))["obs"]
    del obs.attrs["_index"]
    zarr.consolidate_metadata(str(path))
    assert _get(path, "cells").get_json()["cells"] == [str(i) for i in range(60)]


def test_so_it_is_where_links_out_of_the_data_folders_are_not_followed(path):
    shutil.rmtree(path / "obs" / "depth")
    try:
        reply = _get(path, READS["obs/depth"], follow_symlinks_outside=False)
        print("CONFINED", store_confine._active, reply.get_json())
        assert store_confine._active and reply.status_code != 200
        assert not LISTED or "'obs/depth' is listed in this dataset" in reply.get_json()["error"]
    finally:
        store_confine.configure(True, None)


@pytest.mark.parametrize("separator", [".", "/"])
def test_an_array_that_leaves_out_its_empty_pieces_reads_as_before_for_one_look(tmp_path, monkeypatch, separator):
    """What a store may leave out are zeros, and reading them costs no more than before."""
    root = zarr.open_group(str(tmp_path / "e.zarr"), mode="w")
    more = {"chunk_key_encoding": {"name": "v2", "separator": separator}} if int(zarr.__version__.split(".")[0]) >= 3 else {"dimension_separator": separator}
    made = (getattr(root, "create_array", None) or root.create_dataset)("m", shape=(1000, 40), chunks=(10, 10), dtype="f4", **more)
    made[:10, :10] = 1
    looks, described = [], lost_arrays._described
    monkeypatch.setattr(lost_arrays, "_described", lambda folder: looks.append(folder) or described(folder))
    took = {}
    for who, kind in (("before", None), ("now", store_confine.local_store)):
        if kind is None:
            monkeypatch.setattr(lost_arrays, "telling", lambda base: base)
        else:
            monkeypatch.undo()
            monkeypatch.setattr(lost_arrays, "_described", lambda folder: looks.append(folder) or described(folder))
        array = zarr.open_group(store_confine.local_store(tmp_path / "e.zarr"), mode="r")["m"]
        looks.clear()
        began = time.monotonic()
        values = array[:]
        took[who] = time.monotonic() - began, len(looks)
        assert values.shape == (1000, 40) and values.sum() == 100
    print("EMPTY PIECES", separator, took)
    assert took["before"][1] == 0 and 0 < took["now"][1] <= 120


def test_a_single_piece_that_is_not_there_is_zeros_as_zarr_has_it(path):
    """It cannot be told from one that was left out, for it is all zeros: only an array of which nothing is left is told."""
    folder = path / "obs" / "depth"
    pieces = [os.path.join(d, name) for d, _, names in os.walk(folder) for name in names if name not in (".zarray", ".zattrs", "zarr.json")]
    for piece in pieces:
        os.remove(piece)
    assert _get(path, READS["obs/depth"]).get_json()["data"]["depth"] == [0.0] * 60
