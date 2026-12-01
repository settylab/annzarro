"""``GET /data/obsp/<key>?format=sparse``: one row as the cells that have a value, and the refusals of a costly read."""
import json

import numpy as np
import pytest

from annzarro.core import read_guard, subset as cell_subset, zarr_reader
from annzarro.server.core import create_app
from annzarro.tests.core.cell_sources_store import make_cell_store
from annzarro.tests.core.gene_score_store import N_OBS
from annzarro.tests.server.rich_store import make_rich_store

URL = "/api/v1/data/obsp/"


@pytest.fixture
def api(tmp_path):
    path, e = make_cell_store(tmp_path / "s.zarr", "csc", "zarr")
    zarr_reader.clear_cache()
    cell_subset.clear()
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log")}).test_client()

    def get(key, subset=None, **query):
        query.setdefault("dataset_path", path)
        query.setdefault("format", "sparse")
        if subset is not None:
            query["subset"] = json.dumps(subset)
        return client.get(URL + key, query_string=query)
    yield get, e
    zarr_reader.clear_cache()
    cell_subset.clear()


def test_a_csr_row_is_its_stored_entries(api):
    get, e = api
    resp = get("knn_csr", dataset_rows="41")
    assert resp.status_code == 200
    out = resp.get_json()
    row = e["knn"].tocsr()[41]
    assert out["format"] == "sparse" and out["n"] == N_OBS
    assert out["columns"] == sorted(row.indices.tolist())
    want = np.asarray(e["knn"].toarray()[41])[out["columns"]]
    assert np.allclose(out["data"], want)


def test_a_row_by_position_equals_by_dataset_row_without_a_subset(api):
    get, _ = api
    assert get("knn_csr", rows="9").get_json() == get("knn_csr", dataset_rows="9").get_json()


def test_the_sparse_reply_is_small_where_the_dense_one_is_a_whole_row(api):
    get, e = api
    sparse = get("knn_csr", rows="3").get_data()
    dense = get("knn_csr", rows="3", format="json").get_data()
    assert len(sparse) < len(dense)


def test_a_csc_row_over_the_scan_limit_is_refused_with_the_numbers(api, tmp_path):
    get, e = api
    assert get("knn_csc", rows="3").status_code == 200
    stored = int(e["knn"].nnz)
    path = get("knn_csc", rows="3").request.args["dataset_path"]
    low = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "low.log"),
                      "limits": {"obsp_row_scan_max_entries": stored - 1}}).test_client()
    out = low.get(URL + "knn_csc", query_string={"dataset_path": path, "rows": "3", "format": "sparse"})
    assert out.status_code == 422
    body = out.get_json()
    assert body["reason"] == "obsp_row_too_costly" and body["entries"] == stored and body["limit"] == stored - 1
    assert low.get(URL + "knn_csr", query_string={"dataset_path": path, "rows": "3", "format": "sparse"}).status_code == 200


def test_a_dense_row_over_the_read_limit_is_a_413(api, monkeypatch):
    get, _ = api
    monkeypatch.setattr(read_guard, "limit_bytes", lambda: 64)
    out = get("dense_p", rows="3")
    assert out.status_code == 413 and out.get_json()["reason"] == "read_too_large"


@pytest.mark.parametrize("query,reason", [({}, "rows_required"), ({"rows": "1,2"}, "one_row_required"),
                                          ({"rows": "1", "cols": "0"}, "cols_not_allowed")])
def test_one_whole_row_is_asked_for(api, query, reason):
    get, _ = api
    out = get("knn_csr", **query)
    assert out.status_code == 400 and out.get_json()["reason"] == reason


def test_a_missing_key_and_a_row_outside_are_refused(api):
    get, _ = api
    assert get("nope", rows="1").status_code == 404
    out = get("knn_csr", rows=str(N_OBS))
    assert out.status_code in (400, 404, 422)


def test_the_dense_reply_of_the_same_row_is_unchanged(api):
    get, e = api
    resp = get("knn_csr", rows="5", format="json")
    assert resp.status_code == 200
    assert np.allclose(np.array(resp.get_json()["data"]).ravel(), e["knn"].toarray()[5])


def test_a_subset_cuts_the_columns_to_the_cells_shown(tmp_path):
    path = make_rich_store(tmp_path / "rich.zarr")
    zarr_reader.clear_cache()
    cell_subset.clear()
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log")}).test_client()
    spec = {"n": 37, "seed": 5}
    dense = np.array(client.get(URL + "conn", query_string={"dataset_path": path, "subset": json.dumps(spec),
                                                            "rows": "4"}).get_json()["data"]).ravel()
    out = client.get(URL + "conn", query_string={"dataset_path": path, "subset": json.dumps(spec), "rows": "4",
                                                 "format": "sparse"}).get_json()
    assert out["n"] == 37
    got = np.zeros(37)
    got[out["columns"]] = out["data"]
    assert np.array_equal(got, dense)
    zarr_reader.clear_cache()
    cell_subset.clear()
