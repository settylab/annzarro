"""The private server and serving directory of ``annzarro export`` (annzarro/export.py)."""
import http.server
import os
import threading
import urllib.error
import urllib.request

import pytest

from annzarro import export


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ANNZARRO_SERVER_STATE_DIR", raising=False)
    from annzarro.utils import paths
    monkeypatch.setattr(paths, "_state_dir", None)
    monkeypatch.setattr(paths, "_cache_dir", None)
    return tmp_path / "home"


def make_store(tmp_path):
    store = tmp_path / "data" / "s.zarr"
    store.mkdir(parents=True)
    return store


def test_the_serving_directory_is_in_the_users_cache_not_in_the_shared_temp_directory(tmp_path, home):
    base = export._serving_dir(make_store(tmp_path))
    assert home / "cache" / "export" in base.parents
    assert not str(base).startswith("/tmp/annzarro-export")
    assert (base / "s.zarr").is_symlink()


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_the_serving_directory_is_private_to_the_user(tmp_path, home):
    store = make_store(tmp_path)
    base = export._serving_dir(store)
    assert (base.stat().st_mode & 0o077) == 0
    base.chmod(0o755)                         # loosened since the last run: tightened again
    assert export._serving_dir(store) == base
    assert (base.stat().st_mode & 0o077) == 0


def test_the_serving_directory_is_the_same_on_every_run(tmp_path, home):
    store = make_store(tmp_path)
    assert export._serving_dir(store) == export._serving_dir(store)


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlinks")
def test_a_serving_directory_that_is_a_symlink_to_elsewhere_is_refused(tmp_path, home):
    store = make_store(tmp_path)
    key_dir = export._serving_dir(store)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    for child in key_dir.iterdir():
        child.unlink()
    key_dir.rmdir()
    key_dir.symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(export.ExportError, match="not a directory of yours"):
        export._serving_dir(store)


def test_the_local_server_answers_only_requests_with_its_token_and_names_itself(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    with export.LocalServer(data) as server:
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(server.root + "/api/v1/config", timeout=10)
        assert refused.value.code == 403
        request = urllib.request.Request(server.root + "/api/v1/config", headers={"X-AnnZarro-Token": server.token})
        with urllib.request.urlopen(request, timeout=10) as answer:
            assert answer.headers["X-AnnZarro-Instance"] == server.instance
        assert isinstance(server.get("/api/v1/config"), dict)
        assert len(server.token) >= 43 and len(server.instance) == 32
    assert server.proc.poll() is not None


def test_a_port_taken_by_someone_else_is_noticed_and_another_is_tried(tmp_path, monkeypatch):
    class Stranger(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    stranger = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stranger)
    threading.Thread(target=stranger.serve_forever, daemon=True).start()
    taken = stranger.server_address[1]
    real = export._free_port
    ports = iter([taken])
    monkeypatch.setattr(export, "_free_port", lambda: next(ports, None) or real())
    data = tmp_path / "data"
    data.mkdir()
    try:
        with export.LocalServer(data) as server:
            assert server.port != taken
            assert server.get("/api/v1/config") is not None
    finally:
        stranger.shutdown()


def test_every_start_makes_its_own_values(tmp_path, monkeypatch):
    heard = []

    class Stranger(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            heard.append(self.headers["X-AnnZarro-Token"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    stranger = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stranger)
    threading.Thread(target=stranger.serve_forever, daemon=True).start()
    real = export._free_port
    ports = iter([stranger.server_address[1]])
    monkeypatch.setattr(export, "_free_port", lambda: next(ports, None) or real())
    data = tmp_path / "data"
    data.mkdir()
    try:
        with export.LocalServer(data) as server:
            assert heard and heard[0], "the first start was not asked"
            assert server.token not in heard
            assert server.get("/api/v1/config") is not None
    finally:
        stranger.shutdown()
