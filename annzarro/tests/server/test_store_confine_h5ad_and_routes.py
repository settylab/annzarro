"""``server.follow_symlinks_outside`` off, at the route level: an .h5ad file reached through a link out of the data folders, the
desktop write-flag routes on such a file, and the data routes of a zarr store whose arrays are linked out (both zarr formats).
Each is refused with an answer that carries neither content nor size; with the setting at its default the same reads work."""
import hashlib
import os
import shutil

import h5py
import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat
from annzarro.tests.core.test_h5ad_write_flag import make_file
from annzarro.tests.server.test_h5ad_sparse_x import _write as write_h5ad

MARK = 211


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)


def _client(tmp_path, follow, desktop=False):
    if desktop:
        os.environ["ANNZARRO_ELECTRON_MODE"] = "1"
    try:
        app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                          "log_file": str(tmp_path / "t.log"), "follow_symlinks_outside": follow})
    finally:
        os.environ.pop("ANNZARRO_ELECTRON_MODE", None)
    return app.test_client()


def _digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


# --- .h5ad ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def h5_world(tmp_path):
    data, outside = tmp_path / "data", tmp_path / "outside"
    data.mkdir()
    outside.mkdir()
    write_h5ad(outside / "elsewhere.h5ad", "dense")
    write_h5ad(data / "here.h5ad", "dense")
    os.symlink(outside / "elsewhere.h5ad", data / "linked.h5ad")
    # a chain: this file links to a file in the data folder that links outside
    with h5py.File(outside / "secret.h5", "w") as f:
        f["s"] = np.arange(5) * 11
    with h5py.File(data / "hop.h5", "w") as f:
        f["x"] = h5py.ExternalLink(str(outside / "secret.h5"), "/s")
    write_h5ad(data / "chain.h5ad", "dense")
    with h5py.File(data / "chain.h5ad", "a") as f:
        f["hop"] = h5py.ExternalLink("hop.h5", "/")
    return tmp_path


H5_ROUTES = [("/api/v1/data/info", {}), ("/api/v1/datasets/info", {}), ("/api/v1/data/dataset_structure", {}),
             ("/api/v1/data/X", {"gene": "v1"}), ("/api/v1/data/obs", {"columns": "x"})]


def _query(url, path, extra):
    return ({"path": path} if url == "/api/v1/datasets/info" else {"dataset_path": path, **extra})


def test_an_h5ad_reached_through_a_link_out_is_refused_by_every_data_route(h5_world):
    client = _client(h5_world, False)
    for name in ("linked.h5ad", "chain.h5ad"):
        path = str(h5_world / "data" / name)
        for url, extra in H5_ROUTES:
            r = client.get(url, query_string=_query(url, path, extra))
            body = r.get_data(as_text=True)
            if name == "chain.h5ad" and url == "/api/v1/datasets/info":
                continue                      # the listing reads no link of the file: only opening it (the data routes) does
            assert r.status_code >= 400 and "elsewhere" not in body and "secret" not in body, (name, url, r.status_code, body[:200])


def test_an_h5ad_inside_the_data_folders_reads_whatever_the_setting(h5_world):
    path = str(h5_world / "data" / "here.h5ad")
    for follow in (True, False):
        r = _client(h5_world, follow).get("/api/v1/data/info", query_string={"dataset_path": path})
        assert r.status_code == 200, (follow, r.get_data(as_text=True)[:200])


def test_by_default_an_h5ad_link_out_reads(h5_world):
    r = _client(h5_world, True).get("/api/v1/data/info", query_string={"dataset_path": str(h5_world / "data" / "linked.h5ad")})
    assert r.status_code == 200, r.get_data(as_text=True)[:200]


# --- the desktop write-flag routes ----------------------------------------------------------------------------------

def test_the_write_flag_routes_do_not_follow_a_link_out(tmp_path, monkeypatch):
    monkeypatch.delenv("HDF5_USE_FILE_LOCKING", raising=False)
    data, outside = tmp_path / "data", tmp_path / "outside"
    data.mkdir()
    outside.mkdir()
    victim = make_file(outside / "victim.h5ad")
    # a flagged file: set the write flag by hand in a copy of the real file's superblock
    from annzarro.core import h5ad_write_flag as wf
    sb = wf.read_superblock(victim)
    assert sb is not None
    with open(victim, "r+b") as fh:
        fh.seek(sb["flag_at"])
        fh.write(bytes([sb["flags"] | 1]))
    os.symlink(victim, data / "v.h5ad")
    before = _digest(victim)
    client = _client(tmp_path, False, desktop=True)
    base = "/api/v1/dataset/write-flag"
    q = {"dataset_path": str(data / "v.h5ad")}
    assert client.get(base, query_string=q).status_code == 403
    r = client.post(base + "/clear", query_string=q, json={"confirm": True})
    assert r.status_code == 403, r.get_data(as_text=True)
    assert client.post(base + "/restore", query_string=q, json={"confirm": True}).status_code == 403
    assert _digest(victim) == before                 # the file outside was not written
    with pytest.raises(store_confine.StoreEscapeError):
        wf.clear_write_flag(str(data / "v.h5ad"), state_dir=str(tmp_path / "state"), no_lock_check=True)
    assert _digest(victim) == before


# --- zarr data routes with the arrays linked out (both formats) -------------------------------------------------------

def _build(path, fmt, v):
    r = zarr_compat.open_group(str(path), zarr_format=fmt)
    r.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    kw = {"compressors": None} if zarr_compat.ZARR_V3 else {"compressor": None}

    def mk(g, n, d):
        return g.create_array(n, data=d, **kw) if zarr_compat.ZARR_V3 else g.create_dataset(n, data=d, **kw)
    mk(r, "X", np.full((4, 3), v, dtype=np.float32))
    for name, n in (("obs", 4), ("var", 3)):
        g = r.create_group(name)
        g.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.2.0", "_index": "_index",
                        "column-order": ["c"] if name == "obs" else []})
        zarr_compat.write_array(g, "_index", np.array([f"{name}{i}" for i in range(n)]))
        if name == "obs":
            mk(g, "c", np.full(4, v, dtype=np.int32))
    mk(r.create_group("obsm"), "X_umap", np.full((4, 2), v, dtype=np.float32))
    mk(r.create_group("layers"), "L", np.full((4, 3), v, dtype=np.float32))
    r.create_group("uns")
    return str(path)


def _chunks(directory):
    return [os.path.join(d, f) for d, _, fs in os.walk(directory) for f in fs
            if f not in (".zarray", ".zattrs", ".zgroup", "zarr.json")]


ZARR_ROUTES = [("/api/v1/data/X", {"row_indices": "0,1", "col_indices": "0,1"}),
               ("/api/v1/data/layer/L", {"row_indices": "0,1", "col_indices": "0,1"}),
               ("/api/v1/data/obs", {"columns": "c", "indices": "0,1"}),
               ("/api/v1/data/obsm/X_umap", {"indices": "0,1"})]


@pytest.mark.parametrize("fmt", [2] + ([3] if zarr_compat.ZARR_V3 else []))
def test_x_obs_obsm_and_layer_routes_refuse_chunks_linked_out(tmp_path, fmt):
    data = tmp_path / "data"
    data.mkdir()
    store = _build(data / "ds.zarr", fmt, 1.0)
    donor = _build(tmp_path / "outside" / "donor.zarr", fmt, float(MARK))
    for member in ("X", "layers/L", "obs/c", "obsm/X_umap"):
        for chunk in _chunks(os.path.join(store, member)):
            donor_chunk = os.path.join(donor, os.path.relpath(chunk, store))
            os.remove(chunk)
            os.symlink(donor_chunk, chunk)
    off = _client(tmp_path, False)                    # the setting is process-wide: the last app made decides
    for url, extra in ZARR_ROUTES:
        r = off.get(url, query_string={"dataset_path": store, **extra})
        body = r.get_data(as_text=True)
        assert r.status_code >= 400, (url, body[:200])
        assert str(float(MARK)) not in body and "211.0" not in body, (url, body[:200])
        assert "reshape" not in body and "array of size" not in body
    on = _client(tmp_path, True)
    for url, extra in ZARR_ROUTES:
        r = on.get(url, query_string={"dataset_path": store, **extra})
        assert r.status_code == 200 and "211" in r.get_data(as_text=True), (url, r.get_data(as_text=True)[:200])
