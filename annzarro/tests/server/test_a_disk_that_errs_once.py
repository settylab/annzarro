"""The storage gives an error once as a dataset's structure is read, then it is well: the error is told, and the next question has the dataset whole."""
import sys

import anndata as ad
import numpy as np
import pytest

import annzarro.core.h5ad_reader  # noqa: F401
import annzarro.core.zarr_reader  # noqa: F401
from annzarro.server.core import create_app

CELLS, GENES = 12, 5


@pytest.fixture(params=["zarr", "h5ad"])
def case(request, tmp_path, monkeypatch):
    """A client, the dataset's path, and what makes the storage err at the next reading of the structure."""
    data = ad.AnnData(X=np.arange(CELLS * GENES, dtype="float32").reshape(CELLS, GENES))
    path = tmp_path / f"a.{request.param}"
    (data.write_zarr if request.param == "zarr" else data.write_h5ad)(path)
    holder, name = ((sys.modules["annzarro.core.zarr_reader"], "extract_metadata") if request.param == "zarr"
                    else (sys.modules["annzarro.core.h5ad_reader"].h5adReader, "_extract_h5ad_shape"))
    real, errors = getattr(holder, name), []

    def read(*args, **kwargs):
        if errors:
            raise errors.pop()
        return real(*args, **kwargs)
    monkeypatch.setattr(holder, name, read)
    client = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(tmp_path)}).test_client()
    return client, str(path), errors


@pytest.mark.parametrize("address", ["dataset_structure", "info", "subset"])
def test_the_error_is_told_and_not_kept(case, address):
    client, path, errors = case
    errors.append(OSError(5, "Input/output error"))

    def ask():
        reply = client.get(f"/api/v1/data/{address}", query_string={"dataset_path": path})
        return reply.status_code, reply.get_json()
    code, said = ask()
    print("FIRST", address, code, str(said)[:200])
    assert not errors, "the case: the storage gave its error"
    assert code >= 400 and said["error"], "an error, not an empty dataset"
    code, said = ask()
    assert code == 200
    assert (said["n_total"] if address == "subset" else said["n_obs"]) == CELLS


def test_the_values_are_read_after_it(case):
    client, path, errors = case
    errors.append(OSError(5, "Input/output error"))
    client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": path})
    reply = client.get("/api/v1/data/X", query_string={"dataset_path": path, "rows": "0", "cols": "0,1", "format": "json"})
    assert reply.status_code == 200, reply.get_data()[:200]
    assert client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": path}).get_json()["shape"] == [CELLS, GENES]


@pytest.mark.parametrize("error", [FileNotFoundError(2, "No such file"), FileNotFoundError("nothing there"), NotADirectoryError(20, "Not a directory"),
                                   PermissionError(13, "Permission denied"), PermissionError("may not")], ids=repr)
def test_what_is_not_there_or_may_not_be_read_is_answered_as_before(tmp_path, monkeypatch, error):
    """An answer and no error of the storage: a dataset that opens in spite of it goes on opening."""
    path = tmp_path / "a.zarr"
    ad.AnnData(X=np.ones((CELLS, GENES), dtype="float32")).write_zarr(path)

    def read(*args, **kwargs):
        raise error
    monkeypatch.setattr(sys.modules["annzarro.core.zarr_reader"], "extract_metadata", read)
    from annzarro.core import get_reader
    assert get_reader(str(path)).get_metadata(str(path)) == {}


@pytest.mark.parametrize("what, code", [("an empty folder", 200), ("gone", 404)])
def test_a_folder_that_is_no_dataset_is_answered_as_before(tmp_path, what, code):
    from annzarro.core import zarr_reader
    path = tmp_path / "a.zarr"
    if what == "an empty folder":
        path.mkdir()
    sound = tmp_path / "sound.zarr"
    ad.AnnData(X=np.ones((CELLS, GENES), dtype="float32")).write_zarr(sound)
    assert zarr_reader.get_metadata(str(path)) == {}
    client = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(tmp_path)}).test_client()
    reply = client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": str(path)})
    assert reply.status_code == code
    assert code != 200 or reply.get_json()["shape"] == [0, 0]
    assert [entry["name"] for entry in client.get("/api/v1/datasets").get_json()] == ["sound.zarr"]
