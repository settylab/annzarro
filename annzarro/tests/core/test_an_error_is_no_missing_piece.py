"""An error of the storage as a dataset is read is told: what could not be read is not taken for what is not there, which zarr reads as zeros."""
import errno
import os
import pathlib

import numpy as np
import pytest
import zarr

from annzarro.core import store_confine
from annzarro.server.core import create_app

ZARR2 = int(zarr.__version__.split(".")[0]) < 3
zarr2 = pytest.mark.skipif(not ZARR2, reason="zarr 2's way of asking")
zarr3 = pytest.mark.skipif(ZARR2, reason="zarr 3's way of asking")
N = 8
DEPTH = [float(n) for n in range(1, N + 1)]
# address, one piece of it, what a right reply holds
READS = {"column": ("obs?columns=depth", "obs/depth/0", lambda said: said["data"]["depth"] == DEPTH),
         "gene": ("X?rows=0,1,2,3,4,5,6,7&cols=1", "X/0.0", lambda said: said["data"] == [[v] for v in DEPTH]),
         "grouping": ("obs?columns=kind", "obs/kind/codes/0", lambda said: said["data"]["kind"] == ["a", "b"] * (N // 2)),
         "grouping's own words": ("obs?columns=kind", "obs/kind/.zattrs", lambda said: said["data"]["kind"] == ["a", "b"] * (N // 2)),
         "sparse layer": ("layer/s?rows=0,1,2,3,4,5,6,7&cols=1", "layers/s/data/0", lambda said: said["data"] == [[v] for v in DEPTH]),
         "sparse layer's own words": ("layer/s?rows=0,1,2,3,4,5,6,7&cols=1", "layers/s/.zattrs", lambda said: said["data"] == [[v] for v in DEPTH])}


@pytest.fixture
def path(tmp_path):
    """Made with zarr alone, so that every zarr the package takes can be asked."""
    path = tmp_path / "data" / "d.zarr"
    path.parent.mkdir()
    more = {} if ZARR2 else {"zarr_format": 2}
    root = zarr.open_group(str(path), mode="w", **more)

    def array(group, name, values, **attrs):
        values = np.asarray(values)
        made = (getattr(group, "create_array", None) or group.create_dataset)(name, shape=values.shape, chunks=values.shape, dtype=values.dtype)
        made[...] = values
        made.attrs.update(attrs)
    array(root, "X", np.tile(np.array(DEPTH, "f4")[:, None], (1, 3)), **{"encoding-type": "array", "encoding-version": "0.2.0"})
    for table, count, columns in (("obs", N, ["depth", "kind"]), ("var", 3, [])):
        group = root.create_group(table)
        group.attrs.update({"_index": "_index", "column-order": columns, "encoding-type": "dataframe", "encoding-version": "0.2.0"})
        array(group, "_index", np.array([f"{table}{i}" for i in range(count)], "U8"))
    array(root["obs"], "depth", np.array(DEPTH, "f4"), **{"encoding-type": "array", "encoding-version": "0.2.0"})
    kind = root["obs"].create_group("kind")
    kind.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
    array(kind, "codes", np.array([0, 1] * (N // 2), "i1"))
    array(kind, "categories", np.array(["a", "b"], "U1"))
    sparse = root.create_group("layers").create_group("s")
    sparse.attrs.update({"encoding-type": "csr_matrix", "encoding-version": "0.1.0", "shape": [N, 3]})
    for name, values in (("data", np.array(DEPTH, "f4")), ("indices", np.ones(N, "i4")), ("indptr", np.arange(N + 1, dtype="i4"))):
        array(sparse, name, values)
    return path


class Erring:
    """The storage errs at the looks ``which`` (from 1, or "all") at one place, asked by ``os.stat``."""

    def __init__(self, monkeypatch, place, which, kind=errno.EIO):
        self.looks, real = 0, os.stat

        def look(path, *args, **kwargs):
            if isinstance(path, (str, os.PathLike)) and os.path.abspath(os.fspath(path)) == str(place):
                self.looks += 1
                if which == "all" or self.looks in which:
                    raise OSError(kind, os.strerror(kind), str(path))
            return real(path, *args, **kwargs)
        monkeypatch.setattr(os, "stat", look)


def client(path, **config):
    return create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(path.parent), "log_file": str(path.parent.parent / "t.log"), **config}).test_client()


def get(asked, path, address):
    return asked.get(f"/api/v1/data/{address}&dataset_path={path}&format=json")


def store(path):
    return store_confine.local_store(path)


@zarr2
@pytest.mark.parametrize("which", [(1,), (1, 2), (1, 3), "all"], ids=str)
@pytest.mark.parametrize("what", READS)
def test_a_reply_is_right_or_an_error(path, monkeypatch, what, which):
    address, piece, right = READS[what]
    asked = client(path)
    with monkeypatch.context() as during:
        disk = Erring(during, path / piece, which)
        reply = get(asked, path, address)
        assert disk.looks, "the case: the piece was looked at"
    assert reply.status_code >= 400 or right(reply.get_json()), reply.get_json()
    assert str(path / piece) not in reply.get_data(as_text=True)
    if which == "all":
        assert reply.status_code >= 400
    for again in (asked, client(path)):
        reply = get(again, path, address)
        assert reply.status_code == 200 and right(reply.get_json()), "nothing of the read that erred is kept"


@zarr2
def test_a_second_piece_errs_after_the_first_was_read(tmp_path, monkeypatch):
    zarr.open_group(str(tmp_path / "m.zarr"), mode="w").create_dataset("m", data=np.ones((20,), "f4"), chunks=(10,))
    array = zarr.open_group(store(tmp_path / "m.zarr"), mode="r")["m"]
    assert array[:10].sum() == 10
    Erring(monkeypatch, tmp_path / "m.zarr" / "m" / "1", "all")
    with pytest.raises(OSError):
        array[10:]
    with pytest.raises(OSError):
        array[:]


@zarr2
@pytest.mark.parametrize("which", [(1,), "all"], ids=str)
@pytest.mark.parametrize("place", ["obs/depth/.zarray", "obs"])
def test_the_members_are_all_named_or_an_error_is_raised(path, monkeypatch, place, which):
    whole = sorted(zarr.open_group(store(path), mode="r")["obs"])
    assert whole == ["_index", "depth", "kind"]
    obs = zarr.open_group(store(path), mode="r")["obs"]
    disk = Erring(monkeypatch, path / place, which)
    if which == "all":
        with pytest.raises(OSError):
            sorted(obs)
    else:
        assert sorted(obs) == whole
    assert disk.looks


@zarr2
def test_a_folder_that_may_not_be_looked_into_leaves_the_rest_readable(path, monkeypatch):
    shut = path / "obs" / "kind"
    real = os.stat
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: (_ for _ in ()).throw(PermissionError(errno.EACCES, "Permission denied", str(p)))
                        if isinstance(p, (str, os.PathLike)) and os.fspath(p).startswith(str(shut) + os.sep) else real(p, *a, **k))
    obs = zarr.open_group(store(path), mode="r")["obs"]
    assert sorted(obs) == ["_index", "depth"] and obs["depth"][:].tolist() == DEPTH
    assert client(path).get(f"/api/v1/data/dataset_structure?dataset_path={path}").status_code == 200


@zarr2
@pytest.mark.parametrize("kind", [errno.EACCES, errno.ELOOP, errno.ENAMETOOLONG], ids=errno.errorcode.get)
def test_what_lasts_is_not_there_as_a_name_and_an_error_as_a_piece(path, monkeypatch, kind):
    local = store(path)
    assert "obs/" + "n" * 300 + "/.zarray" not in local and "obs/a\0b/.zarray" not in local
    with monkeypatch.context() as during:
        Erring(during, path / "obs" / "depth" / ".zarray", "all", kind)
        assert "obs/depth/.zarray" not in local
    Erring(monkeypatch, path / "obs" / "depth" / "0", "all", kind)
    with pytest.raises(OSError):
        local["obs/depth/0"]


def test_a_piece_left_out_is_the_fill_value(path):
    os.remove(path / "obs" / "depth" / "0")
    assert zarr.open_group(store(path), mode="r")["obs"]["depth"][:].tolist() == [0.0] * N


def test_an_array_that_is_gone_is_told(path):
    root = zarr.open_group(store(path), mode="r")
    depth = root["obs"]["depth"]
    for name in os.listdir(path / "obs" / "depth"):
        os.remove(path / "obs" / "depth" / name)
    with pytest.raises(Exception, match="its files are not there"):
        depth[:]


@zarr3
@pytest.mark.parametrize("at", ["open", "read"])
@pytest.mark.parametrize("way", ["get", "get_partial_values", "get_sync"])
def test_no_way_of_reading_takes_an_error_for_nothing(path, monkeypatch, way, at):
    import asyncio
    from zarr.core.buffer import default_buffer_prototype
    local, piece, buffers, real = store(path), path / "obs" / "depth" / "0", default_buffer_prototype(), pathlib.Path.open
    if not hasattr(zarr.storage.LocalStore, way):
        pytest.skip("this zarr has no such way")

    class Broken:
        def __init__(self, file):
            self.file = file

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.file.close()

        def __getattr__(self, name):
            return getattr(self.file, name)

        def read(self, *args):
            raise OSError(errno.EIO, os.strerror(errno.EIO))

    def erring(self, *args, **kwargs):
        if self != piece:
            return real(self, *args, **kwargs)
        if at == "open":
            raise OSError(errno.EIO, os.strerror(errno.EIO), str(self))
        return Broken(real(self, *args, **kwargs))

    def read():
        if way == "get_sync":
            return local.get_sync("obs/depth/0", prototype=buffers)
        return asyncio.run(local.get("obs/depth/0", buffers) if way == "get" else local.get_partial_values(buffers, [("obs/depth/0", None)]))
    assert read()
    monkeypatch.setattr(pathlib.Path, "open", erring)
    with pytest.raises(OSError):
        read()
