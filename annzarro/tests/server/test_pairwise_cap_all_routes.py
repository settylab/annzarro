"""
The multi-row pairwise cap (max_pairwise_response_elements, 2M by default) holds on EVERY route that can return
obsp/varp rows, counting the columns the read really returns: check() in core/read_guard.py, which
zarr_reader.get_obsp_varp calls for every caller, sizes the read itself, so no route alias can ask for fewer.

Two aliases slipped past the route-level count before this (v0.8.2.post2):
* /data/by_path with a 3-part path ``obsp/<key>/x``: the route counted one column (a 3-part path names a column
  only for obsm/varm), the reader returned whole rows;
* /data/paginated with ``cols=``: the route counted the asked columns, get_obsp_paginated reads whole rows.

Synthetic stores 70,000 and 1,296,799 cells wide: obsp N x N float32, one chunk per row, NaN fill, three rows
stored (a few MB on disk). For each route: 1000 full-width rows are refused 413 before any chunk is read, a
request under max_response_elements but over the pairwise cap is refused too, and one row is served.
"""
import numpy as np
import pytest
from annzarro.tests import zarr_compat

import importlib

zr = importlib.import_module("annzarro.core.zarr_reader")   # the module (annzarro.core.zarr_reader is also an instance)
from annzarro.server.core import create_app
from annzarro.server.routes import data_routes

WIDTHS = [70_000, 1_296_799]
KEY = "pairwise"


def _array(group, name, **kw):
    """An empty array under zarr 2 (create_dataset) or 3 (create_array)."""
    return group.create_array(name, **kw) if zarr_compat.ZARR_V3 else group.create_dataset(name, **kw)


def _store(path, n_obs, n_var):
    g = zarr_compat.open_group(path, mode="w", zarr_format=2)
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    for name, size, prefix in (("obs", n_obs, "c"), ("var", n_var, "g")):
        f = g.create_group(name)
        f.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe",
                        "encoding-version": "0.2.0"})
        a = zarr_compat.write_strings(f, "_index", [f"{prefix}{i}" for i in range(size)], chunks=(min(size, 200_000),))
        a.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    X = _array(g, "X", shape=(n_obs, n_var), dtype="float32", chunks=(min(n_obs, 200_000), min(n_var, 1000)),
                       fill_value=0.0)
    X.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    for grp in ("obsm", "varm", "obsp", "varp", "layers", "uns"):
        g.create_group(grp).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    for grp, n in (("obsp", n_obs), ("varp", n_var)):
        if n < 1000:
            continue
        p = _array(g[grp], KEY, shape=(n, n), dtype="float32", chunks=(1, n), fill_value=np.nan)
        p.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        for r in (0, 1, 2):
            p[r, :] = np.arange(n, dtype="float32")
    zarr_compat.consolidate(path)
    return str(path)


@pytest.fixture(scope="module", params=WIDTHS, ids=lambda n: f"{n}wide")
def world(request, tmp_path_factory):
    n = request.param
    data = tmp_path_factory.mktemp(f"pw{n}") / "data"
    data.mkdir()
    # varp only on the 70k store (var = n); the 1.3M store keeps var small (an X of 1.3M x 1.3M is not needed)
    store = _store(data / "pw.zarr", n, n if n <= 70_000 else 2)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data),
                      "log_file": str(data.parent / "l.log"), "user_file": str(data.parent / "users.json"),
                      "secret_key": "test-only-secret"})
    data_routes._LISTING_PROBE_CACHE.clear()
    return app.test_client(), store, n


@pytest.fixture
def reads(monkeypatch):
    """Every pairwise chunk read (zarr_reader._read_pairwise), to show refusals happen before reading."""
    seen = []
    real = zr.ZarrReader._read_pairwise

    def spy(self, *a, **k):
        seen.append(a[2] if len(a) > 2 else None)
        return real(self, *a, **k)

    monkeypatch.setattr(zr.ZarrReader, "_read_pairwise", spy)
    return seen


def _rows(n):
    return ",".join(str(i) for i in range(n))


#: (id, slot, request builder) -- every route that can return obsp/varp rows
ROUTES = [
    ("obsp", "obsp", lambda s, rows: ("/api/v1/data/obsp/" + KEY, {"dataset_path": s, "rows": rows})),
    ("obsp-dataset_rows", "obsp", lambda s, rows: ("/api/v1/data/obsp/" + KEY, {"dataset_path": s, "dataset_rows": rows})),
    ("varp", "varp", lambda s, rows: ("/api/v1/data/varp/" + KEY, {"dataset_path": s, "rows": rows})),
    ("by_path", "obsp", lambda s, rows: ("/api/v1/data/by_path", {"dataset_path": s, "path": "obsp/" + KEY, "rows": rows})),
    ("by_path-3part", "obsp", lambda s, rows: ("/api/v1/data/by_path", {"dataset_path": s, "path": f"obsp/{KEY}/x", "rows": rows})),
    ("by_path-varp-3part", "varp", lambda s, rows: ("/api/v1/data/by_path", {"dataset_path": s, "path": f"varp/{KEY}/x", "rows": rows})),
    ("paginated", "obsp", lambda s, rows: ("/api/v1/data/paginated", {"dataset_path": s, "matrix_type": "obsp", "key": KEY, "rows": rows})),
    ("paginated-cols", "obsp", lambda s, rows: ("/api/v1/data/paginated", {"dataset_path": s, "matrix_type": "obsp", "key": KEY, "rows": rows, "cols": "0"})),
    ("statistics", "obsp", lambda s, rows: ("/api/v1/data/statistics", {"dataset_path": s, "data_path": "obsp/" + KEY, "rows": rows})),
]


def _skip_absent(slot, n):
    if slot == "varp" and n > 70_000:
        pytest.skip("varp is tested on the 70k-wide store (var = 70,000)")


@pytest.mark.parametrize("route_id,slot,build", ROUTES, ids=[r[0] for r in ROUTES])
def test_a_thousand_full_width_rows_are_refused_before_reading(world, reads, route_id, slot, build):
    client, store, n = world
    _skip_absent(slot, n)
    url, q = build(store, _rows(1000))
    r = client.get(url, query_string=q)
    assert r.status_code == 413, (route_id, r.status_code, r.get_data(as_text=True)[:300])
    assert r.get_json()["reason"] == "response_too_large"
    assert reads == [], f"{route_id}: read before refusing"


@pytest.mark.parametrize("route_id,slot,build", ROUTES, ids=[r[0] for r in ROUTES])
def test_rows_under_the_general_cap_but_over_the_pairwise_cap_are_refused(world, reads, route_id, slot, build):
    client, store, n = world
    _skip_absent(slot, n)
    rows = 10_000_000 // n          # rows x n <= 10M (max_response_elements) but > 2M
    assert rows > 1 and rows * n > 2_000_000
    url, q = build(store, _rows(rows))
    r = client.get(url, query_string=q)
    assert r.status_code == 413, (route_id, rows, r.status_code, r.get_data(as_text=True)[:300])
    assert r.get_json()["reason"] == "response_too_large"
    assert reads == []


@pytest.mark.parametrize("route_id,slot,build", ROUTES, ids=[r[0] for r in ROUTES])
def test_one_full_width_row_is_served(world, route_id, slot, build):
    client, store, n = world
    _skip_absent(slot, n)
    url, q = build(store, "1")
    r = client.get(url, query_string=q)
    assert r.status_code == 200, (route_id, r.status_code, r.get_data(as_text=True)[:300])


def test_the_core_check_refuses_whatever_the_caller(world):
    """zarr_reader.get_obsp_varp itself refuses (any caller: cell sources, subsets, future routes)."""
    _, store, n = world
    from annzarro.core.read_guard import ResponseTooLargeError
    with pytest.raises(ResponseTooLargeError):
        zr.ZarrReader().get_obsp_varp(KEY, "cells", dataset_path=store, row_indices=list(range(2_000_000 // n + 1)))
    got = zr.ZarrReader().get_obsp_varp(KEY, "cells", dataset_path=store, row_indices=[1])
    assert got.shape == (1, n) and got[0, 5] == 5.0
