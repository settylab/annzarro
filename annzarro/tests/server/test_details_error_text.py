"""A library's error text goes to the log; the dataset details and the store check answer in AnnZarro's own words.
Each test injects an error carrying a marker."""
import anndata as ad
import numpy as np
import pytest

from annzarro.core import h5ad_reader, remote, store_check, store_details, zarr_open, zarr_reader
from annzarro.server import atomic_store
from annzarro.server.core import create_app
from annzarro.server.routes import dataset_details

MARKER = "MARKER-7f3a /secret/place size 98765"


def boom(kind=RuntimeError):
    def raiser(*args, **kwargs):
        raise kind(MARKER)
    return raiser


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "data" / "d.zarr"
    path.parent.mkdir()
    ad.AnnData(np.arange(12, dtype=np.float32).reshape(4, 3)).write_zarr(path)
    return str(path)


def test_the_details_route_answers_without_the_library_text(store, tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    monkeypatch.setattr(store_details, "_describe_group", boom())
    reply = app.test_client().get("/api/v1/datasets/details", query_string={"path": store, "check": "0"})
    assert reply.status_code == 200 and "MARKER" not in reply.get_data(as_text=True), reply.get_data(as_text=True)
    assert reply.get_json()["error"] == "Cannot read d.zarr as AnnData"


@pytest.mark.parametrize("trust_listing", [False, True])
def test_a_store_that_fails_to_open_is_described_in_our_words(store, monkeypatch, trust_listing):
    monkeypatch.setattr(zarr_open, "open_group", boom(OSError))
    with pytest.raises(store_details.StoreDetailsError) as refused:
        store_details.describe_store(store, trust_listing=trust_listing)
    assert "MARKER" not in str(refused.value) and "Cannot open d.zarr" in str(refused.value)


def test_a_store_check_that_cannot_open_says_so_in_our_words(store, monkeypatch):
    monkeypatch.setattr(zarr_open, "open_group", boom(OSError))
    said = dataset_details._run_check(store, 5.0)["error"]
    assert "MARKER" not in said and said == "Cannot open d.zarr"


def test_a_remote_store_check_does_not_pass_library_text_on(monkeypatch):
    monkeypatch.setattr(remote, "open_remote_group", boom(OSError))
    said = dataset_details._run_check("s3://bucket/d.zarr", 5.0)["error"]
    assert said == "Cannot open d.zarr"


def test_a_remote_refusal_of_ours_is_still_said(monkeypatch):
    def refuse(url, policy):
        raise remote.RemoteAccessDenied("Remote datasets are turned off on this server")
    monkeypatch.setattr(remote, "open_remote_group", refuse)
    said = dataset_details._run_check("s3://bucket/d.zarr", 5.0)["error"]
    assert said == "Remote datasets are turned off on this server"


def test_a_message_the_store_check_wrote_is_still_said(tmp_path):
    said = dataset_details._run_check(str(tmp_path / "none.zarr"), 5.0)["error"]
    assert "does not exist" in said


def test_a_file_that_is_being_written_is_busy_and_not_unreadable(tmp_path, monkeypatch):
    path = tmp_path / "data" / "d.h5ad"
    path.parent.mkdir()
    ad.AnnData(np.arange(12, dtype=np.float32).reshape(4, 3)).write_h5ad(path)
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(path.parent),
                         "log_file": str(tmp_path / "t.log")}).test_client()

    def busy(*args, **kwargs):
        raise atomic_store.LockTimeout("d.h5ad is being written (waited 10 s)")

    def details():
        return client.get("/api/v1/datasets/details", query_string={"path": str(path), "check": "0"})

    def listed():
        return client.get("/api/v1/datasets/folder").get_json()["entries"][0]
    with monkeypatch.context() as patch:
        patch.setattr(h5ad_reader, "_open", busy)                      # busy from the first read on
        reply = details()
        assert (reply.status_code, reply.get_json().get("reason")) == (503, "busy"), reply.get_json()
        assert reply.headers["Retry-After"]
        assert listed()["error"] == "This dataset is busy; try again in a moment."
    assert listed()["cells"] == 4 and "error" not in listed()
    with monkeypatch.context() as patch:
        patch.setattr(store_details, "_describe_h5ad", busy)           # counted, then busy
        assert details().status_code == 503
    reply = details()                                                  # neither answer was kept
    assert reply.status_code == 200 and reply.get_json()["readable"] and reply.get_json()["cells"] == 4, reply.get_json()
