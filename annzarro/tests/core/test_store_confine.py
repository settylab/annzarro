"""``store_confine``: a key of a local store that is a symlink leaving the store is refused; one that stays inside reads."""
import os

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.core.store_confine import Confinement, StoreEscapeError


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "store"
    (root / "a" / "b").mkdir(parents=True)
    (root / "a" / "b" / "file").write_bytes(b"x")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "file").write_bytes(b"secret")
    os.symlink(tmp_path / "outside" / "file", root / "a" / "out-file")
    os.symlink(tmp_path / "outside", root / "a" / "out-dir")
    os.symlink(root / "a" / "b", root / "a" / "in-dir")
    os.symlink(root / "a" / "b" / "file", root / "a" / "in-file")
    os.symlink(root, tmp_path / "root-link")
    return tmp_path


def test_links_out_are_refused_and_links_in_pass(tree):
    c = Confinement(tree / "store")
    for key in ("a/out-file", "a/out-dir", "a/out-dir/file", "a/../../outside/file"):
        with pytest.raises(StoreEscapeError) as info:
            c.check(key)
        assert "secret" not in str(info.value) and str(tree) not in str(info.value)
    for key in ("a/b/file", "a/in-dir/file", "a/in-file", "a/missing", "a/b/file/under-a-file", ""):
        c.check(key)


def test_a_root_that_is_a_link_is_confined_to_where_it_leads(tree):
    c = Confinement(tree / "root-link")
    c.check("a/in-dir/file")
    with pytest.raises(StoreEscapeError):
        c.check("a/out-file")


def test_check_path_takes_absolute_and_relative_paths(tree):
    c = Confinement(tree / "store")
    c.check_path(tree / "store" / "a" / "b" / "file")
    c.check_path("a/b/file")
    with pytest.raises(StoreEscapeError):
        c.check_path(tree / "store" / "a" / "out-file")


def test_the_store_does_not_read_a_linked_key(tree):
    import zarr
    store = store_confine.local_store(tree / "store")
    if int(zarr.__version__.split(".")[0]) >= 3:
        import asyncio
        from zarr.core.buffer import default_buffer_prototype
        proto = default_buffer_prototype()
        assert asyncio.run(store.get("a/b/file", proto)).to_bytes() == b"x"
        with pytest.raises(StoreEscapeError):
            asyncio.run(store.get("a/out-file", proto))
    else:
        assert store["a/b/file"] == b"x"
        with pytest.raises(StoreEscapeError):
            store["a/out-file"]


def test_the_raw_string_chunk_reader_does_not_follow_a_link_out(tmp_path):
    from annzarro.core import string_chunks
    root = tmp_path / "store"
    arr = root / "obs" / "names"
    arr.mkdir(parents=True)
    (arr / ".zarray").write_text('{"zarr_format": 2, "shape": [2], "chunks": [2], "dtype": "|O", "compressor": null, '
                                 '"fill_value": "", "filters": [{"id": "vlen-utf8"}], "order": "C"}')
    outside = tmp_path / "outside-chunk"
    outside.write_bytes(np.array([2], dtype="<u4").tobytes() + b"\x01\x00\x00\x00a\x01\x00\x00\x00b")
    os.symlink(outside, arr / "0")
    raw = string_chunks._LocalVlenArray.open(str(arr), str(root))
    assert raw is not None and raw.items(0, np.array([0, 1])) is None          # refused: the caller reads through zarr
    # the same chunk in place is read raw
    os.remove(arr / "0")
    (arr / "0").write_bytes(outside.read_bytes())
    assert raw.items(0, np.array([0, 1])) == ["a", "b"]
