"""An .h5ad whose X is a sparse group (CSR or CSC) opens everywhere a dense X does (#221).

/data/info answered 500 "'Group' object has no attribute 'shape'" for such a file while /datasets/info answered 200.
The files are written with h5py in the layout anndata uses: a group with encoding-type csr_matrix / csc_matrix, a
``shape`` attribute and data / indices / indptr datasets.
"""
import h5py
import numpy as np
import pytest

N_OBS, N_VARS = 6, 4
DENSE = np.array([[1, 0, 0, 2], [0, 0, 3, 0], [4, 5, 0, 0], [0, 0, 0, 0], [0, 6, 0, 7], [8, 0, 9, 0]], dtype="float32")


def _strings(f, group, name, values):
    f[group].create_dataset(name, data=np.array(values, dtype=object), dtype=h5py.string_dtype())


def _write(path, kind):
    with h5py.File(path, "w") as f:
        f.attrs["encoding-type"] = "anndata"
        f.attrs["encoding-version"] = "0.1.0"
        if kind == "dense":
            f.create_dataset("X", data=DENSE)
        else:
            import scipy.sparse as sp
            m = sp.csr_matrix(DENSE) if kind == "csr" else sp.csc_matrix(DENSE)
            g = f.create_group("X")
            g.attrs["encoding-type"] = "csr_matrix" if kind == "csr" else "csc_matrix"
            g.attrs["encoding-version"] = "0.1.0"
            g.attrs["shape"] = np.array(DENSE.shape, dtype="int64")
            g.create_dataset("data", data=m.data)
            g.create_dataset("indices", data=m.indices)
            g.create_dataset("indptr", data=m.indptr)
        for name, n in (("obs", N_OBS), ("var", N_VARS)):
            g = f.create_group(name)
            g.attrs["encoding-type"] = "dataframe"
            g.attrs["encoding-version"] = "0.2.0"
            g.attrs["_index"] = "_index"
            g.attrs.create("column-order", data=np.array([], dtype=object), dtype=h5py.string_dtype())
            _strings(f, name, "_index", ["%s%d" % (name[0], i) for i in range(n)])
    return str(path)


@pytest.fixture(params=["dense", "csr", "csc"])
def served(request, tmp_path):
    from annzarro.server.core import create_app
    import annzarro.core as core
    path = _write(tmp_path / ("x_%s.h5ad" % request.param), request.param)
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log")}).test_client()
    yield client, path
    core.h5ad_reader_obj.clear_cache()


def test_data_info_answers_with_the_shape_of_the_matrix(served):
    client, path = served
    r = client.get("/api/v1/data/info", query_string={"dataset_path": path})
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert (body["n_obs"], body["n_vars"]) == (N_OBS, N_VARS) and list(body["shape"]) == [N_OBS, N_VARS]


def test_datasets_info_agrees(served):
    client, path = served
    r = client.get("/api/v1/datasets/info", query_string={"path": path})
    assert r.status_code == 200, r.get_data(as_text=True)


def test_the_structure_and_a_gene_read_work(served):
    client, path = served
    r = client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": path})
    assert r.status_code == 200, r.get_data(as_text=True)
    r = client.get("/api/v1/data/X", query_string={"dataset_path": path, "gene": "v1"})
    assert r.status_code in (200, 404), r.get_data(as_text=True)


def _add_group_categories(path):
    """A categorical obs column whose categories are an encoded group (nullable-string-array: values + mask), the layout
    newer anndata/pandas write. Its length used to be read as ``categories.shape`` and answered 500 on /data/info with the
    same message as #221."""
    s = h5py.string_dtype()
    with h5py.File(path, "a") as f:
        g = f["obs"].create_group("cell_type")
        g.attrs["encoding-type"] = "categorical"
        g.attrs["encoding-version"] = "0.2.0"
        g.attrs["ordered"] = False
        g.create_dataset("codes", data=np.array([0, 1, 0, 1, 2, 2], dtype="int8"))
        c = g.create_group("categories")
        c.attrs["encoding-type"] = "nullable-string-array"
        c.attrs["encoding-version"] = "0.1.0"
        c.create_dataset("values", data=np.array(["a", "b", "c"], dtype=object), dtype=s)
        c.create_dataset("mask", data=np.array([False, False, False]))
        f["obs"].attrs.create("column-order", data=np.array(["cell_type"], dtype=object), dtype=s)


def test_a_categorical_whose_categories_are_a_group_is_counted_not_a_500(served):
    client, path = served
    _add_group_categories(path)
    r = client.get("/api/v1/data/info", query_string={"dataset_path": path})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert "cell_type" in r.get_json()["obs_columns"]
    r = client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": path})
    assert r.status_code == 200, r.get_data(as_text=True)
    col = r.get_json()["obs"]["columns_info"]["cell_type"] if "columns_info" in r.get_json().get("obs", {}) else None
    assert col is None or col.get("n_categories") == 3


def test_the_labels_and_counts_of_a_column_with_group_categories_are_right(served):
    """Reading the VALUES of such a column (a plot coloured by it): codes 0,1,0,1,2,2 over categories a,b,c."""
    client, path = served
    _add_group_categories(path)
    r = client.get("/api/v1/data/obs", query_string={"dataset_path": path, "columns": "cell_type"})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["data"]["cell_type"] == ["a", "b", "a", "b", "c", "c"]
    base = {"dataset_path": path, "columns": "cell_type"}
    r = client.get("/api/v1/data/obs", query_string=dict(base, format="f32", categorical="codes", categories="ranked"))
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.headers["X-Annzarro-Categories-Total"] == "3"
    from annzarro.tests.server.test_many_categories import decode
    ranks, _ = decode(r)
    r = client.get("/api/v1/data/obs", query_string=dict(base, category_ranks="0,1,2"))
    assert r.status_code == 200, r.get_data(as_text=True)
    named = r.get_json()["labels"]
    assert sorted(named) == ["a", "b", "c"]
    assert sorted(named[int(k)] for k in ranks.tolist()) == ["a", "a", "b", "b", "c", "c"]


def test_a_masked_category_is_a_missing_label_as_on_the_zarr_path(served):
    client, path = served
    _add_group_categories(path)
    with h5py.File(path, "a") as f:
        f["obs/cell_type/categories/mask"][2] = True            # category "c" is missing
    r = client.get("/api/v1/data/obs", query_string={"dataset_path": path, "columns": "cell_type"})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["data"]["cell_type"] == ["a", "b", "a", "b", None, None]
