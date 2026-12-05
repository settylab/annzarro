"""
A multi-row obsp/varp reply is capped by ``max_pairwise_response_elements`` (default 2M), lower than the general
``max_response_elements`` (10M), because a pairwise row is as wide as the dataset. Measured on v0.8.2 with a
1,296,799-cell matrix: 7 full-width rows fit under 10M elements and their JSON reply held ~2 GB in the worker.
One row is always allowed (the unit a cell focus asks for). Refusals are 413 before anything is read.
"""
import numpy as np
import pytest

from annzarro.server.core import create_app
from annzarro.server.routes import data_routes
from annzarro.tests import zarr_compat

N = 3_000          # one row = 3,000 elements; 1000 rows = 3,000,000 > the 2M default


def _array(group, name, **kw):
    """An empty array under zarr 2 (create_dataset) or 3 (create_array)."""
    if zarr_compat.ZARR_V3:
        return group.create_array(name, **kw)
    return group.create_dataset(name, **kw)


def _store(path, n=N):
    g = zarr_compat.open_group(path, mode="w", zarr_format=2)
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    for name, size, prefix in (("obs", n, "c"), ("var", 2, "g")):
        f = g.create_group(name)
        f.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe",
                        "encoding-version": "0.2.0"})
        a = zarr_compat.write_strings(f, "_index", [f"{prefix}{i}" for i in range(size)], chunks=(size,))
        a.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    X = _array(g, "X", shape=(n, 2), dtype="float32", chunks=(n, 2), fill_value=0.0)
    X.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    for grp in ("obsm", "varm", "obsp", "varp", "layers", "uns"):
        g.create_group(grp).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    # one chunk per row, NaN fill, a few rows stored: the layout of the 1.3M-cell stores this cap is for
    p = _array(g["obsp"], "pairwise", shape=(n, n), dtype="float32", chunks=(1, n), fill_value=np.nan)
    p.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    for r in (0, 1, 2):
        p[r, :] = np.arange(n, dtype="float32")
    zarr_compat.consolidate(path)
    return path


@pytest.fixture
def make(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    store = _store(data / "pw.zarr")
    data_routes._LISTING_PROBE_CACHE.clear()

    def client(**config):
        app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data),
                          "log_file": str(tmp_path / "l.log"), "user_file": str(tmp_path / "users.json"),
                          "secret_key": "test-only-secret", **config})
        return app.test_client()

    yield client, str(store)
    data_routes._LISTING_PROBE_CACHE.clear()


def _get(client, store, rows, **extra):
    return client.get("/api/v1/data/obsp/pairwise",
                      query_string={"dataset_path": store, "rows": ",".join(map(str, rows)), **extra})


def test_one_full_width_row_is_allowed(make):
    client, store = make[0](), make[1]
    r = _get(client, store, [0])
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    row = r.get_json()["data"][0]
    assert len(row) == N and row[:3] == [0.0, 1.0, 2.0]


def test_one_row_is_allowed_even_when_wider_than_the_cap(make):
    client = make[0](max_pairwise_response_elements=10)
    assert _get(client, make[1], [1]).status_code == 200


def test_a_thousand_full_width_rows_are_refused_before_reading(make, monkeypatch):
    client, store = make[0](), make[1]
    read = []
    real = data_routes.process_file.extract_obsp_varp
    monkeypatch.setattr(data_routes.process_file, "extract_obsp_varp",
                        lambda *a, **k: (read.append(a), real(*a, **k))[1])
    r = _get(client, store, range(1000))
    assert r.status_code == 413
    body = r.get_json()
    assert body["reason"] == "response_too_large" and body["requested"] == 1000 * N
    assert body["limit"] == 2_000_000 and "max_pairwise_response_elements" in body["error"]
    assert read == [], "refused after reading"


def test_rows_under_the_general_cap_but_over_the_pairwise_one_are_refused(make):
    # the gap this cap closes: 7 rows x 3,000 = 21,000 is under max_response_elements
    client = make[0](max_pairwise_response_elements=20_000)
    r = _get(client, make[1], range(7))
    assert r.status_code == 413 and r.get_json()["limit"] == 20_000
    assert _get(client, make[1], range(6)).status_code == 200          # 18,000 fits


def test_the_lower_of_the_two_caps_applies(make):
    client = make[0](max_response_elements=5_000, max_pairwise_response_elements=2_000_000)
    r = _get(client, make[1], range(2))
    assert r.status_code == 413
    body = r.get_json()
    assert body["limit"] == 5_000 and "(max_response_elements)" in body["error"]


def test_cols_narrow_a_multi_row_request_under_the_cap(make):
    client = make[0](max_pairwise_response_elements=20_000)
    r = _get(client, make[1], range(100), cols="0,1,2")                # 300 elements
    assert r.status_code == 200
    assert len(r.get_json()["data"]) == 100
