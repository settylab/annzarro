"""Library error text never reaches a client (the panel-set routes, the dataset information, the site files, the write reason).

Each test plants a marker in an error as a library would raise it and asserts the marker is absent from the answer; our own
sentences, and the operating system's plain wording, stay."""
import errno
import inspect
import json
import os

import pytest

from annzarro.core import dataset_info, dataset_panel_sets as ps
from annzarro.core.user_error import UserFacingError
from annzarro.core.zarr_reader import StoreReadError, UnsupportedEncodingError
from annzarro.tests.server.test_dataset_panel_sets_routes import BASE, make_client, post, q, write_on

MARK = "LIBRARY-INTERNALS-7731 /opt/lib/site-packages/x.py size 4096"


def _clean(response):
    body = response.get_data(as_text=True)
    assert "LIBRARY-INTERNALS" not in body and "/opt/lib" not in body and "4096" not in body, body[:300]
    return body


def test_the_panel_set_listing_does_not_echo_a_read_error(tmp_path, monkeypatch):
    app, client, store = make_client(tmp_path, "v2", {}, **write_on())

    def boom(*a, **k):
        raise RuntimeError(MARK)
    monkeypatch.setattr(ps, "read_listing", boom)
    r = client.get(BASE, query_string=q(store))
    assert r.status_code == 500 and r.get_json()["error"] == "Failed to read the dataset's panel sets"
    _clean(r)


def test_a_panel_set_save_does_not_echo_a_write_error_or_a_library_value_error(tmp_path, monkeypatch):
    app, client, store = make_client(tmp_path, "v2", {}, **write_on())
    doc = {"name": "A", "view": {"layout": {"hierarchy": []}}}
    for exc, status in ((RuntimeError(MARK), 500), (ValueError(MARK), 400)):
        def boom(*a, _e=exc, **k):
            raise _e
        monkeypatch.setattr(ps, "save_set", boom)
        r = post(client, "save", store, {"name": "A", "set": doc})
        assert r.status_code == status, r.get_data(as_text=True)
        _clean(r)


def test_our_own_request_errors_keep_their_words(tmp_path):
    app, client, store = make_client(tmp_path, "v2", {}, **write_on())
    r = post(client, "default", store, {"key": 7})
    assert r.status_code == 400 and "key is a set's key" in r.get_json()["error"]


def test_the_write_reason_is_the_operating_systems_wording_without_a_path(caplog):
    why = ps._why(OSError(errno.ENOSPC, "No space left on device", "/srv/atlas/secret-place.zarr/uns/x"))
    assert why == "No space left on device"
    assert "LIBRARY-INTERNALS" not in ps._why(OSError(MARK))                    # no strerror: a fixed sentence
    assert ps._why(OSError(MARK)) == "the file system refused the write"


def test_a_dataset_that_cannot_be_opened_is_reported_without_the_library_text(tmp_path, monkeypatch):
    from annzarro.core import store_check
    store = tmp_path / "s.zarr"
    store.mkdir()
    (store / ".zgroup").write_text('{"zarr_format": 2}')

    def boom(path, _):
        raise store_check.StoreCheckError(f"Cannot open {path}: {MARK}", safe=False)
    monkeypatch.setattr(store_check, "_open", boom)
    with pytest.raises(dataset_info.InfoError) as info:
        dataset_info._open_group(str(store), remote=False)
    assert "LIBRARY-INTERNALS" not in str(info.value) and str(info.value) == "Cannot open s.zarr"


def test_our_own_store_check_sentence_is_kept(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(dataset_info.InfoError) as info:
        dataset_info._open_group(str(tmp_path / "plain"), remote=False)
    assert "does not look like a zarr store" in str(info.value)


def test_an_error_while_reading_the_parts_does_not_carry_the_library_text(tmp_path, monkeypatch):
    from annzarro.tests.core.panel_sets_store import make_store
    store = make_store("v2", tmp_path, {}, default=None, name="atlas")

    def boom(*a, **k):
        raise RuntimeError(MARK)
    monkeypatch.setattr(dataset_info, "_about_from", boom)
    with pytest.raises(dataset_info.InfoError) as info:
        dataset_info.read_info(store, ("about",))
    assert "LIBRARY-INTERNALS" not in str(info.value) and str(info.value).endswith("as AnnData")

    def open_boom(*a, **k):
        raise RuntimeError(MARK)
    monkeypatch.setattr(dataset_info, "_open_group", open_boom)
    with pytest.raises(dataset_info.InfoError) as info:
        dataset_info.read_info(store, ("about",))
    assert "LIBRARY-INTERNALS" not in str(info.value)


def test_a_site_file_problem_names_the_file_the_admin_configured_and_not_the_library_detail(tmp_path, monkeypatch):
    from annzarro.server.site import Site
    problems = []
    monkeypatch.setattr(os.path, "getsize", lambda p: (_ for _ in ()).throw(OSError(errno.EACCES, "Permission denied", "/internal/lib/x")))
    assert Site._read("imprint", str(tmp_path / "imprint.md"), problems) is None
    assert problems == [f"site.imprint.file {str(tmp_path / 'imprint.md')!r} cannot be read: Permission denied"]
    monkeypatch.undo()
    bad = tmp_path / "bad.md"
    bad.write_bytes(b"\xff\xfe\x00bad")
    problems = []
    assert Site._read("imprint", str(bad), problems) is None
    assert problems == [f"site.imprint.file {str(bad)!r} cannot be read as UTF-8 text"]


# ---- the one place that decides, and the answers that go through it

def test_an_error_is_told_in_our_words_and_logged_in_the_librarys(caplog):
    from annzarro.core.store_confine import StoreEscapeError
    from annzarro.core.user_error import client_text, own
    from annzarro.core.zarr_reader import MissingKeyError, StoreReadError
    assert client_text(OSError(errno.EACCES, MARK), "Not readable") == "Not readable"
    assert "LIBRARY-INTERNALS" in caplog.text
    assert client_text(KeyError(MARK), "Key not found") == "Key not found"
    assert client_text(StoreReadError(MARK, public="Consolidate it."), "Not readable") == "Not readable: Consolidate it."
    assert client_text(StoreReadError("Click Refresh.", reason="stale_metadata"), "Not readable") == "Click Refresh."
    for ours in (UserFacingError("ours"), MissingKeyError("ours"), own(KeyError("ours")), own(FileNotFoundError("ours"))):
        assert client_text(ours, "Not readable") == "ours"
    assert client_text(StoreEscapeError(), "Not readable") == "refusing to read outside the data folders"


def _raising(exc):
    def boom(*args, **kwargs):
        raise exc
    return boom


@pytest.mark.parametrize("exc", [PermissionError(errno.EACCES, MARK), ImportError(MARK), KeyError(MARK), ValueError(MARK),
                                 RuntimeError(MARK), OSError(MARK), FileNotFoundError(errno.ENOENT, MARK)], ids=lambda e: type(e).__name__)
def test_no_answer_about_a_dataset_that_cannot_be_opened_carries_the_library_text(tmp_path, monkeypatch, exc):
    import re
    from annzarro.core import h5ad_reader, zarr_open
    from annzarro.core.zarr_reader import ZarrReader
    app, client, store = make_client(tmp_path, "v2", {})
    h5 = os.path.join(os.path.dirname(store), "d.h5ad")
    with open(h5, "wb") as f:
        f.write(b"\x89HDF\r\n\x1a\n")
    monkeypatch.setattr(zarr_open, "open_group", _raising(exc))
    monkeypatch.setattr(ZarrReader, "_get_root", _raising(exc))
    monkeypatch.setattr(h5ad_reader, "_open", _raising(exc))
    app.config["PROPAGATE_EXCEPTIONS"] = False         # answered as a running server answers, with a 500 that says nothing
    asked, told = 0, []
    for rule in app.url_map.iter_rules():
        if not re.match(r"/api/v1/(data|datasets?|zarr)(/|$)", str(rule)):
            continue
        for path in (store, h5):
            url = re.sub(r"<(?:[a-z]+:)?(\w+)>", lambda arg: os.path.basename(path) if arg.group(1) == "dataset_path" else "x", str(rule))
            query = {name: path for name in ("dataset_path", "path")} | {"key": "x", "data_path": "X", "column": "x", "q": "x", "wait": "0"}
            for verb in sorted(rule.methods & {"GET", "POST"}):
                reply = client.open(url, method=verb, query_string=query, json={"dataset_path": path} if verb == "POST" else None)
                asked += 1
                if "LIBRARY-INTERNALS" in reply.get_data(as_text=True):
                    told.append((verb, str(rule), os.path.basename(path), reply.status_code, reply.get_data(as_text=True)[:200]))
    assert asked > 60 and not told, told


def test_a_column_that_cannot_be_read_is_named_without_the_library_text(tmp_path, monkeypatch):
    import anndata
    import numpy as np
    import pandas as pd
    from annzarro.core import h5ad_reader
    from annzarro.core.zarr_reader import ZarrReader
    from annzarro.server.core import create_app
    data = tmp_path / "data"
    data.mkdir()
    table = anndata.AnnData(np.ones((3, 2), dtype="float32"), obs=pd.DataFrame({"good": [1.0, 2.0, 3.0], "bad": [1.0, 2.0, 3.0]},
                                                                              index=["a", "b", "c"]))
    table.write_h5ad(data / "d.h5ad")
    table.write_zarr(data / "d.zarr")
    real_h5, real_zarr = h5ad_reader._column, ZarrReader._get_categorical_values

    def h5_column(f, node, *args, **kwargs):
        if node.name.endswith("/bad"):
            raise OSError(MARK)
        return real_h5(f, node, *args, **kwargs)

    def zarr_column(self, node, *args, **kwargs):
        if str(getattr(node, "path", "")).endswith("bad"):
            raise OSError(MARK)
        return real_zarr(self, node, *args, **kwargs)
    monkeypatch.setattr(h5ad_reader, "_column", h5_column)
    monkeypatch.setattr(ZarrReader, "_get_categorical_values", zarr_column)
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(data),
                         "log_file": str(tmp_path / "t.log")}).test_client()
    for name in ("d.h5ad", "d.zarr"):
        reply = client.get("/api/v1/data/obs", query_string={"dataset_path": str(data / name)})
        body = reply.get_json()
        assert reply.status_code == 200 and body["data"]["good"] == [1.0, 2.0, 3.0], (name, body)
        assert body["errors"]["bad"] == {"reason": "read_failed", "error": "Reading obs column 'bad' failed"}, (name, body["errors"])


def test_a_save_that_fails_gives_the_systems_wording_only():
    assert ps._why(OSError(errno.EACCES, MARK)) == os.strerror(errno.EACCES)
    assert ps._why(OSError(MARK)) == "the file system refused the write"


def test_an_h5ad_save_that_cannot_open_or_read_back_the_file_does_not_carry_the_library_text(tmp_path, monkeypatch):
    import h5py
    from annzarro.core import h5ad_panel_sets as hp
    path = tmp_path / "d.h5ad"
    with h5py.File(path, "w") as f:
        f.create_group("uns")
    doc = {"name": "A", "view": {"layout": {"hierarchy": []}}}
    real = h5py.File

    def no_write(name, mode="r", *args, **kwargs):
        if mode == "r+":
            raise OSError(errno.EIO, MARK)
        return real(name, mode, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(hp.h5py, "File", no_write)
        with pytest.raises(ps.PanelSetError) as refused:
            ps.save_set(str(path), "A", doc, state_dir=str(tmp_path / "state"))
    assert refused.value.reason == "write_failed" and "LIBRARY-INTERNALS" not in str(refused.value), str(refused.value)
    with monkeypatch.context() as patch:
        real_listing = ps.read_listing

        def listing(*args, **kwargs):
            if inspect.stack()[1].function == "finish":
                raise RuntimeError(MARK)
            return real_listing(*args, **kwargs)
        patch.setattr(ps, "read_listing", listing)
        with pytest.raises(ps.PanelSetError) as refused:
            ps.save_set(str(path), "A", doc, state_dir=str(tmp_path / "state"))
    assert refused.value.reason == "write_failed" and "read back" in str(refused.value)
    assert "LIBRARY-INTERNALS" not in str(refused.value), str(refused.value)


@pytest.mark.parametrize("plant,told", [
    (lambda: UnsupportedEncodingError("Unsupported AnnData encoding 'future'. Try updating annzarro."), "Unsupported AnnData encoding 'future'. Try updating annzarro."),
    (lambda: StoreReadError("The consolidated metadata is out of date. Click Refresh dataset.", reason="stale_metadata"),
     "The consolidated metadata is out of date. Click Refresh dataset."),
    (lambda: StoreReadError(MARK, public="Consolidate it again."), "Failed to read the names: Consolidate it again."),
    (lambda: RuntimeError(MARK), "Failed to read the names")], ids=["encoding", "stale", "mixed", "library"])
def test_names_that_cannot_be_read_keep_our_advice(tmp_path, monkeypatch, plant, told):
    from annzarro.core import process_file
    from annzarro.core.zarr_reader import ZarrReader
    app, client, store = make_client(tmp_path, "v2", {})
    monkeypatch.setattr(process_file, "_stream_names", lambda *args, **kwargs: None)           # the list, not the stream
    monkeypatch.setattr(ZarrReader, "_get_categorical_values", _raising(plant()))
    reply = client.get("/api/v1/data/cells", query_string={"dataset_path": store})
    assert (reply.status_code, reply.get_json()["message"]) == (500, told)


def test_streamed_names_that_cannot_be_read_keep_our_advice(tmp_path, monkeypatch):
    from annzarro.core.zarr_reader import ZarrReader
    app, client, store = make_client(tmp_path, "v2", {})
    for exc, told in ((UnsupportedEncodingError("Try updating annzarro."), "Try updating annzarro."), (OSError(MARK), "Failed to read the names")):
        monkeypatch.setattr(ZarrReader, "iter_cell_gene_name_chunks", lambda *args, _e=exc, **kwargs: _failing(_e))
        reply = client.get("/api/v1/data/cells", query_string={"dataset_path": store})
        assert (reply.status_code, reply.get_json()["message"]) == (500, told)


def _failing(exc):
    raise exc
    yield


def test_a_store_that_leads_outside_the_data_folders_is_still_said_to(tmp_path, monkeypatch):
    from annzarro.core import zarr_open
    from annzarro.core.store_confine import StoreEscapeError
    app, client, store = make_client(tmp_path, "v2", {})
    monkeypatch.setattr(zarr_open, "open_group", _raising(StoreEscapeError()))
    reply = client.get("/api/v1/data/cells", query_string={"dataset_path": store})
    assert reply.status_code == 400 and "refusing to read outside the data folders" in reply.get_json()["message"], reply.get_json()


def test_the_refusals_of_the_engine_and_the_reader_are_ours():
    from annzarro.core.gene_score import ScoreError
    from annzarro.core.h5ad_write_flag import StaleWriteFlagError
    from annzarro.core.read_guard import ReadBusyError, ReadTooLargeError
    from annzarro.core.user_error import client_text
    for exc in (ScoreError(404, "x", "ours"), StaleWriteFlagError("ours"), ReadBusyError("ours", 5), ReadTooLargeError("ours", 1, 2, [])):
        assert client_text(exc, "Not readable") == "ours"


def test_a_layer_that_cannot_be_compared_is_told_in_our_words(tmp_path, monkeypatch):
    from annzarro.core import moments_cache as mc
    from annzarro.core.gene_score import ScoreError
    from types import SimpleNamespace
    from annzarro import core
    monkeypatch.setattr(core, "get_reader", lambda path: None)
    (tmp_path / "a.npz").write_bytes(b"")
    monkeypatch.setattr(mc, "dataset_dir", lambda path: str(tmp_path))
    monkeypatch.setattr(mc, "_load", lambda path: SimpleNamespace(meta={"layer": "counts"}))
    for exc, told in ((OSError(MARK), "The layer cannot be read"), (ScoreError(404, "x", "This dataset has no layer 'counts'."), "This dataset has no layer 'counts'.")):
        monkeypatch.setattr(mc, "open_layer", _raising(exc))
        assert mc._inspect(str(tmp_path / "d.zarr"))["moments_stale"]["counts"]["error"] == told


def test_the_other_answers_about_a_store_do_not_carry_the_library_text(tmp_path, monkeypatch):
    from annzarro import core
    from annzarro.core import store_confine, zarr_reader as reader
    from annzarro.core.zarr_reader import ZarrReader, consolidated_staleness
    app, client, store = make_client(tmp_path, "v2", {})
    with monkeypatch.context() as patch:
        patch.setattr(core, "get_reader", _raising(ValueError(MARK)))
        reply = client.post("/api/v1/data/refresh", query_string={"dataset_path": store})
        assert (reply.status_code, reply.get_json()["error"]) == (400, "The dataset cannot be opened")
    with monkeypatch.context() as patch:
        patch.setattr(ZarrReader, "get_uns", _raising(KeyError(MARK)))
        reply = client.get("/api/v1/datasets/uns/x", query_string={"dataset_path": store})
        assert (reply.status_code, reply.get_json()["error"]) == (404, "Key not found")
    with monkeypatch.context() as patch:
        patch.setitem(ZarrReader.validate_zarr_url.__globals__, "open_remote_group", _raising(RuntimeError(MARK)))
        assert reader.validate_zarr_url("https://example.org/a.zarr") == (False, "Error validating zarr URL")
    import zarr
    zarr.consolidate_metadata(store)
    with monkeypatch.context() as patch:
        patch.setattr(store_confine, "permitted", lambda path, root=store: str(path) == str(root) or _raising(ValueError(MARK))())
        assert consolidated_staleness(store) == "it could not be compared with the store"
