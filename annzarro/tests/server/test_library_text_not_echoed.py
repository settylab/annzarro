"""Library error text never reaches a client (the panel-set routes, the dataset information, the site files, the write reason).

Each test plants a marker in an error as a library would raise it and asserts the marker is absent from the answer; our own
sentences, and the operating system's plain wording, stay."""
import errno
import json
import os

import pytest

from annzarro.core import dataset_info, dataset_panel_sets as ps
from annzarro.core.user_error import UserFacingError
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
