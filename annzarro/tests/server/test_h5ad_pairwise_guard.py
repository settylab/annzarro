"""
An .h5ad's obsp/varp read goes through the same read guard as a zarr store's: H5adReader.get_obsp_varp calls
read_guard.check (rows required, the multi-row pairwise reply cap counted on the columns returned,
server.max_read_mb) and holds the read budget. Before, an h5ad pairwise read relied on the route checks alone
(found in review of the #570 row-cap release; :8766 serves h5ad inputs).

Synthetic h5ad, 70,000 cells: obsp "dense" N x N float32 chunked one row per chunk with NaN fill (3 rows
written, so the file stays small), obsp "csr" N x N CSR with a few entries.
"""
import importlib

import h5py
import numpy as np
import pytest

from annzarro.core.read_guard import ResponseTooLargeError
from annzarro.server.core import create_app
from annzarro.server.routes import data_routes

h5r = importlib.import_module("annzarro.core.h5ad_reader")
N = 70_000


def _strings(group, name, values):
    ds = group.create_dataset(name, data=np.array(values, dtype=object), dtype=h5py.string_dtype())
    ds.attrs["encoding-type"] = "string-array"
    ds.attrs["encoding-version"] = "0.2.0"


def _frame(f, name, n, prefix):
    g = f.create_group(name)
    g.attrs.update({"_index": "_index", "column-order": np.array([], dtype=object).astype(h5py.string_dtype()),
                    "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    _strings(g, "_index", [f"{prefix}{i}" for i in range(n)])


def _h5ad(path):
    with h5py.File(path, "w") as f:
        f.attrs["encoding-type"] = "anndata"
        f.attrs["encoding-version"] = "0.1.0"
        _frame(f, "obs", N, "c")
        _frame(f, "var", 2, "g")
        X = f.create_dataset("X", shape=(N, 2), dtype="float32", fillvalue=0.0)
        X.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        for grp in ("obsm", "varm", "obsp", "varp", "layers", "uns"):
            f.create_group(grp).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
        d = f["obsp"].create_dataset("dense", shape=(N, N), dtype="float32", chunks=(1, N), fillvalue=np.nan)
        d.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        for r in (0, 1, 2):
            d[r, :] = np.arange(N, dtype="float32")
        c = f["obsp"].create_group("csr")
        c.attrs.update({"encoding-type": "csr_matrix", "encoding-version": "0.1.0", "shape": np.array([N, N])})
        indptr = np.zeros(N + 1, dtype=np.int64); indptr[1:] = np.minimum(np.arange(1, N + 1), 5)
        c.create_dataset("indptr", data=indptr)
        c.create_dataset("indices", data=np.arange(5, dtype=np.int32))
        c.create_dataset("data", data=np.ones(5, dtype="float32"))
    return str(path)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    data = tmp_path_factory.mktemp("h5pw") / "data"
    data.mkdir()
    store = _h5ad(data / "pw.h5ad")
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data),
                      "log_file": str(data.parent / "l.log"), "user_file": str(data.parent / "users.json"),
                      "secret_key": "test-only-secret"})
    data_routes._LISTING_PROBE_CACHE.clear()
    return app.test_client(), store


@pytest.fixture
def reads(monkeypatch):
    seen = []
    real = h5r._matrix
    monkeypatch.setattr(h5r, "_matrix", lambda *a, **k: (seen.append(1), real(*a, **k))[1])
    return seen


def _rows(n):
    return ",".join(str(i) for i in range(n))


@pytest.mark.parametrize("key", ["dense", "csr"])
def test_the_reader_refuses_an_over_budget_multi_row_read_before_reading(world, reads, key):
    _, store = world
    with pytest.raises(ResponseTooLargeError):
        h5r.h5adReader().get_obsp_varp(key, "cells", dataset_path=store, row_indices=list(range(2_000_000 // N + 1)))
    assert reads == []


@pytest.mark.parametrize("key", ["dense", "csr"])
def test_the_reader_serves_one_full_width_row(world, key):
    _, store = world
    got = h5r.h5adReader().get_obsp_varp(key, "cells", dataset_path=store, row_indices=[1])
    assert got.shape == (1, N)


@pytest.mark.parametrize("key", ["dense", "csr"])
@pytest.mark.parametrize("rows", [1000, 2_000_000 // N + 1], ids=["1000rows", "just-over-2M"])
def test_the_obsp_route_refuses_over_budget_h5ad_requests(world, reads, key, rows):
    client, store = world
    r = client.get(f"/api/v1/data/obsp/{key}", query_string={"dataset_path": store, "rows": _rows(rows)})
    assert r.status_code == 413, r.get_data(as_text=True)[:300]
    assert r.get_json()["reason"] == "response_too_large"
    assert reads == []


@pytest.mark.parametrize("key", ["dense", "csr"])
def test_the_obsp_route_serves_one_h5ad_row(world, key):
    client, store = world
    r = client.get(f"/api/v1/data/obsp/{key}", query_string={"dataset_path": store, "rows": "1"})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert len(r.get_json()["data"][0]) == N


def test_rows_are_required_on_h5ad_too(world):
    _, store = world
    from annzarro.core.read_guard import RowsRequiredError
    with pytest.raises(RowsRequiredError):
        h5r.h5adReader().get_obsp_varp("dense", "cells", dataset_path=store, row_indices=None)
