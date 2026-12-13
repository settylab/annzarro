"""What the routes answer when something fails: a message we wrote is shown, library text is not."""
import errno
import os

import pytest

from annzarro.server import session_store
from annzarro.server.core import create_app


@pytest.fixture
def client(tmp_path):
    (tmp_path / "data").mkdir()
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    return app.test_client(), tmp_path / "data"


def test_a_message_we_wrote_is_shown_and_library_text_is_not(tmp_path):
    from annzarro.core.user_error import UserFacingError
    from annzarro.server.routes import data_routes
    (tmp_path / "data").mkdir()
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    with app.test_request_context():
        response, status = data_routes._reader_error_response(UserFacingError("Re-save it with a current anndata"), "/d/x.h5ad")
        assert status == 400 and "Re-save it with a current anndata" in response.get_json()["error"]
        response, status = data_routes._reader_error_response(ValueError("cannot reshape array of size 7 into shape (8,)"), "/d/x.zarr")
        body = response.get_data(as_text=True)
        assert status == 400 and "reshape" not in body and "array of size" not in body
    c = app.test_client()
    r = c.get("/api/v1/data/obs", query_string={"dataset_path": "https://example.org/x.h5ad"})
    assert r.status_code == 400 and "Remote .h5ad files are not supported" in r.get_json()["error"]


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs a directory that cannot be read")
def test_listing_a_directory_that_cannot_be_read_is_a_403_without_the_path(client):
    c, data = client
    locked = data / "locked"
    locked.mkdir()
    os.chmod(locked, 0)
    try:
        r = c.get("/api/v1/directories/list", query_string={"path": str(locked)})
    finally:
        os.chmod(locked, 0o700)
    assert r.status_code == 403
    assert r.get_json() == {"error": "Permission denied", "reason": "permission_denied"}


def test_listing_failing_for_another_reason_stays_generic(client, monkeypatch):
    c, data = client

    def boom(*a, **k):
        raise OSError(errno.EIO, "disk exploded at /secret/place")
    monkeypatch.setattr(os, "scandir", boom)
    r = c.get("/api/v1/directories/list", query_string={"path": str(data)})
    assert r.status_code == 500 and "secret" not in r.get_data(as_text=True)


def test_saving_a_panel_set_on_a_full_disk_says_so(client, monkeypatch):
    c, data = client

    def full(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(session_store, "write", full)
    r = c.post("/api/v1/sessions/save", json={"name": "s", "dataset": str(data / "d.zarr")})
    assert r.status_code == 507
    assert r.get_json()["error"] == "No space left on the server"


def test_saving_failing_for_another_reason_stays_generic(client, monkeypatch):
    c, data = client

    def bad(*a, **k):
        raise OSError(errno.EIO, "no good at /secret/place")
    monkeypatch.setattr(session_store, "write", bad)
    r = c.post("/api/v1/sessions/save", json={"name": "s", "dataset": str(data / "d.zarr")})
    assert r.status_code == 500 and r.get_json()["error"] == "Failed to save session"


def test_a_hint_we_wrote_survives_but_the_library_text_around_it_does_not(tmp_path):
    from annzarro.core.zarr_reader import StoreReadError
    from annzarro.server.routes import data_routes
    (tmp_path / "data").mkdir()
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    with app.test_request_context():
        exc = StoreReadError("Failed to read a: cannot reshape array of size 7 into shape (8,) The array is sharded",
                             public="The array is sharded; the server must honour the Range header.")
        response, status = data_routes._reader_error_response(exc, "/d/x.zarr")
        body = response.get_data(as_text=True)
    assert "Range header" in body and "reshape" not in body and "array of size" not in body
