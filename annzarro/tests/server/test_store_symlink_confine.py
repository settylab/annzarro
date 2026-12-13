"""A symlink inside a zarr store that points outside it is never followed.

A store is a tree of files; a chunk, a metadata file or a whole subdirectory that is a symlink to somewhere outside the
store would make the server answer with the bytes of that other file. These tests link a copy of a valid array (whose values
are the marker) into a store, from outside it, and ask the data routes for it: the answer must be a refusal that carries
neither the marker nor a size, with login off (any absolute path) and with login on (a store inside the data directory).
A link that stays inside the store keeps working. Both zarr formats the installed zarr writes are run.
"""
import os
import shutil

import numpy as np
import pytest

from annzarro.server.auth import AuthManager
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat

MARKER = 211
N = 8
FORMATS = [2] + ([3] if zarr_compat.ZARR_V3 else [])
PASSWORD = "pw-for-tests"
METADATA = (".zarray", "zarr.json")


def _store(path, fmt, leak_value=1):
    root = zarr_compat.open_group(str(path), zarr_format=fmt)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    zarr_compat.write_array(root, "X", np.zeros((3, 2), dtype=np.float32))
    for name, n in (("obs", 3), ("var", 2)):
        g = root.create_group(name)
        g.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.2.0", "_index": "_index", "column-order": []})
        zarr_compat.write_array(g, "_index", np.array([f"{name}{i}" for i in range(n)]))
    uns = root.create_group("uns")
    leak = np.full(N, leak_value, dtype=np.uint8)
    if zarr_compat.ZARR_V3:                      # no compressor: the chunk file is the array's raw bytes
        uns.create_array("leak", data=leak, compressors=None)
    else:
        uns.create_dataset("leak", data=leak, compressor=None)
    zarr_compat.write_array(uns, "real", np.arange(N, dtype=np.int32))
    return str(path)


def _array_files(directory):
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(directory) for f in fs)


def _chunk(directory):
    files = [f for f in _array_files(directory) if os.path.basename(f) not in METADATA + (".zattrs", ".zgroup")]
    assert len(files) == 1, files
    return files[0]


def _link_out(link, target):
    os.remove(link)
    os.symlink(target, link)


@pytest.fixture(params=FORMATS, ids=lambda f: f"zarr-format-{f}")
def world(request, tmp_path):
    """data/evil.zarr (a valid store) and outside/donor.zarr (an array of MARKER values to link in)."""
    fmt = request.param
    data = tmp_path / "data"
    data.mkdir()
    store = _store(data / "evil.zarr", fmt)
    donor = _store(tmp_path / "outside" / "donor.zarr", fmt, leak_value=MARKER)
    return {"data": str(data), "store": store, "donor": donor, "tmp": tmp_path}


def _clients(world):
    """(label, client, dataset_path) for login off with the absolute path and login on with the store in the data dir."""
    tmp = world["tmp"]
    off = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": world["data"],
                      "log_file": str(tmp / "off.log")}).test_client()
    manager = AuthManager(user_file=str(tmp / "users.json"))
    manager.add_user("bob", PASSWORD, is_admin=False)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": world["data"], "log_file": str(tmp / "on.log"),
                      "auth_enabled": True, "user_file": str(tmp / "users.json"), "secret_key": "test-only-secret"})
    on = app.test_client()
    assert on.post("/login", data={"username": "bob", "password": PASSWORD}).status_code == 302
    return [("login-off", off, world["store"]), ("login-on", on, world["store"])]


def _routes(store, key, data):
    return [("/api/v1/data/uns/" + key, {"dataset_path": store}),
            ("/api/v1/datasets/" + os.path.relpath(store, data) + "/uns/" + key, None)]


def _assert_refused(response):
    body = response.get_data(as_text=True)
    assert response.status_code >= 400, body[:200]
    payload = response.get_json(silent=True) or {}
    assert MARKER not in (payload.get("data") or []) and "data" not in payload, body[:300]
    assert "reshape" not in body and "array of size" not in body, body[:300]


def _get_all(world, key):
    for label, client, store in _clients(world):
        for url, query in _routes(store, key, world["data"]):
            yield label, client.get(url, query_string=query)


def test_the_unlinked_store_reads(world):
    for label, response in _get_all(world, "leak"):
        assert response.status_code == 200, (label, response.get_data(as_text=True)[:300])
        assert [int(v) for v in (response.get_json()["data"])] == [1] * N


def test_a_chunk_linked_outside_the_store_is_refused(world):
    _link_out(_chunk(os.path.join(world["store"], "uns", "leak")), _chunk(os.path.join(world["donor"], "uns", "leak")))
    for label, response in _get_all(world, "leak"):
        _assert_refused(response)


def test_array_metadata_linked_outside_the_store_is_refused(world):
    leak = os.path.join(world["store"], "uns", "leak")
    name = next(m for m in METADATA if os.path.exists(os.path.join(leak, m)))
    outside = os.path.join(world["tmp"], "outside", "meta")
    shutil.copy(os.path.join(leak, name), outside)
    _link_out(os.path.join(leak, name), outside)
    for label, response in _get_all(world, "leak"):
        _assert_refused(response)


def test_the_store_attributes_linked_outside_the_store_are_refused(world):
    root = world["store"]
    name = ".zattrs" if os.path.exists(os.path.join(root, ".zattrs")) else "zarr.json"      # format 2 / format 3
    outside = os.path.join(world["tmp"], "outside", "attrs")
    shutil.copy(os.path.join(root, name), outside)
    _link_out(os.path.join(root, name), outside)
    for label, response in _get_all(world, "leak"):
        _assert_refused(response)


def test_a_subdirectory_linked_outside_the_store_is_refused(world):
    os.symlink(os.path.join(world["donor"], "uns", "leak"), os.path.join(world["store"], "uns", "linked"))
    for label, response in _get_all(world, "linked"):
        _assert_refused(response)


def test_a_link_that_stays_inside_the_store_still_reads(world):
    os.symlink(os.path.join(world["store"], "uns", "real"), os.path.join(world["store"], "uns", "alias"))
    for label, response in _get_all(world, "alias"):
        assert response.status_code == 200, (label, response.get_data(as_text=True)[:300])
        assert [int(v) for v in response.get_json()["data"]] == list(range(N))


def test_a_store_that_is_itself_a_link_still_reads(world):
    link = os.path.join(world["data"], "linked.zarr")
    os.symlink(world["store"], link)
    world = dict(world, store=link)
    for label, response in _get_all(world, "real"):
        assert response.status_code == 200, (label, response.get_data(as_text=True)[:300])


def test_a_read_error_does_not_report_an_array_size(world):
    """A chunk of the wrong size is a read error; the answer says it failed, not how big the chunk is."""
    chunk = _chunk(os.path.join(world["store"], "uns", "leak"))
    with open(chunk, "r+b") as fh:
        fh.truncate(N - 1)
    for label, response in _get_all(world, "leak"):
        body = response.get_data(as_text=True)
        assert response.status_code >= 400, (label, body[:200])
        assert "cannot reshape" not in body and "array of size" not in body, (label, body[:300])
