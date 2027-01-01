"""A remote dataset whose metadata is damaged is told as that, one that is not there as not there."""
import functools
import http.server
import json
import threading

import pytest
import zarr

from annzarro.core import remote
from annzarro.core.zarr_reader import ZarrFormatError
from annzarro.server.core import create_app

pytest.importorskip("aiohttp")
pytestmark = pytest.mark.skipif(int(zarr.__version__.split(".")[0]) < 3, reason="zarr 3 alone calls a damaged one not found")


@pytest.fixture
def served(tmp_path, monkeypatch):
    for var in (remote.ENV_MODE, remote.ENV_ALLOWLIST, remote.ENV_CREDENTIALS):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(remote, "_engine", None)
    monkeypatch.setattr(remote, "_policy", remote.RemotePolicy())

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = zarr.open_group(str(tmp_path / "x.zarr"), mode="w", zarr_format=3)
    root.create_group("obs")
    zarr.consolidate_metadata(str(tmp_path / "x.zarr"))
    yield tmp_path / "x.zarr" / "zarr.json", f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_a_damaged_summary_is_told_as_damaged(served, tmp_path_factory):
    """The file was written half by another program, or by hand."""
    meta, base = served
    assert "obs" in remote.open_remote_group(f"{base}/x.zarr")
    doc = json.loads(meta.read_text())
    del doc["consolidated_metadata"]["metadata"]["obs"]["zarr_format"]
    meta.write_text(json.dumps(doc))
    with pytest.raises(ZarrFormatError, match="is there, but AnnZarro cannot read its metadata"):
        remote.open_remote_group(f"{base}/x.zarr")
    page = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path_factory.mktemp("data"))}).test_client()
    for address in ("info", "obs"):
        reply = page.get(f"/api/v1/data/{address}", query_string={"dataset_path": f"{base}/x.zarr"})
        assert reply.status_code == 400 and "it is damaged or not complete" in reply.get_json()["error"], address


def test_one_that_is_not_there_is_told_as_that(served):
    with pytest.raises(FileNotFoundError, match="does not exist"):
        remote.open_remote_group(f"{served[1]}/none.zarr")


def test_an_array_at_the_address_is_still_told_as_an_array(served):
    meta, base = served
    zarr.create_array(str(meta.parent.parent / "array.zarr"), shape=(4,), dtype="i4")
    with pytest.raises(ValueError, match="array") as said:
        remote.open_remote_group(f"{base}/array.zarr")
    assert not isinstance(said.value, ZarrFormatError)


def test_the_address_told_is_the_one_that_was_asked_for_and_none_holds_a_password(served):
    meta, base = served
    meta.write_text(meta.read_text().replace('"zarr_format"', '"zarr_formerly"'))
    with pytest.raises(ZarrFormatError) as said:
        remote.open_remote_group(f"{base}/x.zarr")
    assert f"at {base}/x.zarr is there" in str(said.value)
    with pytest.raises(ValueError, match="must not embed credentials") as said:
        remote.open_remote_group(f"{base}/x.zarr".replace("://", "://ann:secret@"))
    assert "secret" not in str(said.value)
