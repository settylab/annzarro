"""A library's error text goes to the log; the client of the dataset information route gets our own sentence. What AnnZarro
says about its own refusals (a busy, flagged or refused file) is still said. Each test injects an error carrying a marker."""
from concurrent.futures import ThreadPoolExecutor

import pytest
import zarr

from annzarro.core import dataset_info, h5ad_reader, h5ad_write_flag, store_check, store_confine
from annzarro.core.user_error import UserFacingError
from annzarro.server import atomic_store
from annzarro.server.core import create_app

MARKER = "MARKER-7f3a /secret/place size 98765"


def boom(kind=RuntimeError):
    def raiser(*args, **kwargs):
        raise kind(MARKER)
    return raiser


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "data" / "d.zarr"
    path.parent.mkdir()
    zarr.open_group(str(path), mode="w")
    return str(path)


@pytest.mark.parametrize("on_disk", [True, False])
def test_a_store_that_fails_to_read_says_so_in_our_words(store, monkeypatch, on_disk):
    monkeypatch.setattr(dataset_info, "_structure_from", boom())
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(store, ["structure"], on_disk=on_disk)
    assert "MARKER" not in str(refused.value) and "Cannot read d.zarr as AnnData" in str(refused.value)


def test_a_store_that_fails_to_open_says_so_in_our_words(store, monkeypatch):
    def refuse(path, policy):
        try:
            raise OSError(MARKER)
        except OSError as exc:
            raise store_check.StoreCheckError(f"Cannot open {path}: {exc}") from exc
    monkeypatch.setattr(store_check, "_open", refuse)
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(store, ["structure"])
    assert "MARKER" not in str(refused.value) and "Cannot open d.zarr" in str(refused.value)


def test_a_store_that_is_not_there_still_says_so(tmp_path):
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(str(tmp_path / "none.zarr"), ["structure"])
    assert "does not exist" in str(refused.value)


def test_the_info_route_answers_without_the_library_text(store, tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    monkeypatch.setattr(dataset_info, "_structure_from", boom())
    reply = app.test_client().get("/api/v1/datasets/info", query_string={"path": store, "parts": "structure"})
    assert reply.status_code == 422 and "MARKER" not in reply.get_data(as_text=True), reply.get_data(as_text=True)


#: errors AnnZarro raises itself while it opens or reads an ``.h5ad``: a busy or flagged file must not be told as a broken one
OURS = {
    "stale_write_flag": lambda: h5ad_write_flag.StaleWriteFlagError(h5ad_write_flag.STALE_MESSAGE.format(file="d.h5ad")),
    "busy": lambda: atomic_store.LockTimeout("d.h5ad is being written (waited 10 s)"),
    "outside_the_folders": store_confine.StoreEscapeError,
    "ours": lambda: UserFacingError("Remote .h5ad files are not supported"),
}


@pytest.mark.parametrize("where", ["at_open", "at_read"])
@pytest.mark.parametrize("which", sorted(OURS))
def test_our_own_sentence_survives_read_info(tmp_path, monkeypatch, which, where):
    path = tmp_path / "d.h5ad"
    path.write_bytes(b"\x89HDF\r\n\x1a\n")
    error = OURS[which]()

    def refuse(*args, **kwargs):
        raise error
    if where == "at_open":
        monkeypatch.setattr(h5ad_reader, "_open", refuse)
    else:
        monkeypatch.setattr(dataset_info, "_open_group", lambda *args, **kwargs: ({}, lambda: None))
        monkeypatch.setattr(dataset_info, "_structure_from", refuse)
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(str(path), ["structure"])
    said = error.public if which == "busy" else error           # the message of a lock names the file with its full path
    assert str(refused.value) == f"Cannot read d.h5ad as AnnData: {said}"


def test_the_info_route_says_that_a_busy_file_is_busy(tmp_path, monkeypatch):
    path = tmp_path / "data" / "d.h5ad"
    path.parent.mkdir()
    path.write_bytes(b"\x89HDF\r\n\x1a\n")

    def busy(*args, **kwargs):
        raise atomic_store.LockTimeout("d.h5ad is being written (waited 10 s)")
    monkeypatch.setattr(h5ad_reader, "_open", busy)
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    reply = app.test_client().get("/api/v1/datasets/info", query_string={"path": str(path), "parts": "structure"})
    assert (reply.status_code, reply.get_json()["reason"]) == (503, "busy"), reply.get_data(as_text=True)
    assert reply.headers["Retry-After"]


def test_every_read_of_a_file_that_is_being_written_is_busy(tmp_path):
    """The real gate is held, as a save into the file holds it."""
    import anndata
    import numpy as np
    import pandas as pd
    from annzarro.core import h5ad_gate
    path = tmp_path / "data" / "d.h5ad"
    path.parent.mkdir()
    frame = pd.DataFrame({"x": [1.0, 2.0, 3.0]}, index=["a", "b", "c"])
    anndata.AnnData(np.ones((3, 2), dtype="float32"), obs=frame, uns={"k": "v"}, obsm={"t": frame.copy()}).write_h5ad(path)
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(path.parent),
                         "log_file": str(tmp_path / "t.log"), "lock_timeout_s": 0.2}).test_client()
    answers = {}
    with h5ad_gate.exclusive(str(path)):
        for route in ("data/cells", "data/genes", "data/names?entity=cells&rows=0", "data/obs", "data/var", "data/X", "data/info",
                      "data/dataset_structure", "data/uns/k", "data/obsm/t", "datasets/info", "datasets/details",
                      "dataset/panel-sets"):
            name, _, more = route.partition("?")
            asked = dict(part.split("=") for part in more.split("&")) if more else {}
            # another thread: the one that holds the gate may read
            with ThreadPoolExecutor(1) as other:
                reply = other.submit(lambda: client.get(f"/api/v1/{name}", query_string={"dataset_path": str(path), "path": str(path), **asked})).result()
            body = reply.get_json(silent=True) or {}
            if (reply.status_code, body.get("reason")) != (503, "busy") or str(tmp_path) in reply.get_data(as_text=True):
                answers[name] = (reply.status_code, body)
    assert not answers, answers
    assert client.get("/api/v1/data/cells", query_string={"dataset_path": str(path)}).status_code == 200


def test_one_place_decides_whose_words_an_error_has():
    from annzarro.core.user_error import is_own, own
    assert str(dataset_info._cannot_read("/x/d.h5ad", own(ValueError("Words of ours.")))) == "Cannot read d.h5ad as AnnData: Words of ours."
    busy = atomic_store.LockTimeout("/x/d.h5ad is being written (waited 10 s)")
    assert not is_own(busy) and "/x/" not in str(dataset_info._cannot_read("/x/d.h5ad", busy))
    assert "busy" in str(dataset_info._cannot_read("/x/d.h5ad", busy))


def test_a_marked_error_keeps_its_sentence_on_the_data_routes(store, tmp_path):
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                         "log_file": str(tmp_path / "t.log")}).test_client()
    reply = client.get("/api/v1/data/obs", query_string={"dataset_path": "s3://bucket/../d.zarr"})
    assert reply.status_code == 400 and "must not contain" in reply.get_json()["error"], reply.get_json()
