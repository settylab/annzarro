"""``store_confine`` with ``server.follow_symlinks_outside`` off: a path that resolves outside the data folders is refused; one
that stays inside reads. With it on (the default) nothing is checked."""
import os

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.core.store_confine import Confinement, StoreEscapeError


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None)


def _confine(*folders):
    store_confine.configure(False, lambda: [str(f) for f in folders])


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
    _confine(tree / "store")
    c = Confinement(tree / "store")
    for key in ("a/out-file", "a/out-dir", "a/out-dir/file", "a/../../outside/file"):
        with pytest.raises(StoreEscapeError) as info:
            c.check(key)
        assert "secret" not in str(info.value) and str(tree) not in str(info.value)
    for key in ("a/b/file", "a/in-dir/file", "a/in-file", "a/missing", "a/b/file/under-a-file", ""):
        c.check(key)


def test_nothing_is_checked_by_default(tree):
    c = Confinement(tree / "store")
    for key in ("a/out-file", "a/out-dir/file", "a/b/file"):
        c.check(key)


def test_a_root_that_is_a_link_leading_into_the_folders_reads_and_one_leading_out_is_refused(tree):
    _confine(tree / "store")
    c = Confinement(tree / "root-link")
    c.check("a/in-dir/file")
    with pytest.raises(StoreEscapeError):
        c.check("a/out-file")
    os.symlink(tree / "outside", tree / "out-root")
    with pytest.raises(StoreEscapeError):
        Confinement(tree / "out-root").check("file")


def test_a_second_data_folder_widens_what_is_allowed(tree):
    _confine(tree / "store", tree / "outside")
    Confinement(tree / "store").check("a/out-file")


def test_check_path_takes_absolute_and_relative_paths(tree):
    _confine(tree / "store")
    c = Confinement(tree / "store")
    c.check_path(tree / "store" / "a" / "b" / "file")
    c.check_path("a/b/file")
    with pytest.raises(StoreEscapeError):
        c.check_path(tree / "store" / "a" / "out-file")


def test_the_store_does_not_read_a_linked_key(tree):
    import zarr
    _confine(tree / "store")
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
    _confine(tmp_path / "store")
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


def test_open_checked_refuses_a_file_outside_and_opens_one_inside(tree):
    _confine(tree / "store")
    with store_confine.open_checked(tree / "store" / "a" / "in-file") as fh:
        assert fh.read() == b"x"
    with pytest.raises(StoreEscapeError):
        store_confine.open_checked(tree / "store" / "a" / "out-file")
    store_confine.configure(True, None)
    with store_confine.open_checked(tree / "store" / "a" / "out-file") as fh:
        assert fh.read() == b"secret"


def test_an_h5ad_that_links_outside_the_data_folders_is_refused(tmp_path):
    h5py = pytest.importorskip("h5py")
    from annzarro.core import h5ad_reader
    data = tmp_path / "data"
    data.mkdir()
    outside = tmp_path / "outside.h5"
    with h5py.File(outside, "w") as f:
        f["secret"] = np.arange(3)
    inside_other = data / "other.h5"
    with h5py.File(inside_other, "w") as f:
        f["fine"] = np.arange(3)
    plain = data / "plain.h5ad"
    with h5py.File(plain, "w") as f:
        f["X"] = np.zeros(3)
    linked = data / "linked.h5ad"
    with h5py.File(linked, "w") as f:
        f["X"] = np.zeros(3)
        f["out"] = h5py.ExternalLink(str(outside), "/secret")
    inner = data / "inner.h5ad"
    with h5py.File(inner, "w") as f:
        f["X"] = np.zeros(3)
        f["in"] = h5py.ExternalLink(str(inside_other), "/fine")
    ext = data / "ext.h5ad"
    with h5py.File(ext, "w") as f:
        f.create_dataset("X", shape=(3,), dtype="i8", external=[(str(outside), 0, 24)])
    elsewhere = tmp_path / "elsewhere.h5ad"
    with h5py.File(elsewhere, "w") as f:
        f["X"] = np.zeros(3)
    os.symlink(elsewhere, data / "root-link.h5ad")
    # the default follows everything
    for name in ("plain", "linked", "inner", "ext", "root-link"):
        h5ad_reader._open(str(data / f"{name}.h5ad")).close()
    _confine(data)
    for name in ("plain", "inner"):
        h5ad_reader._open(str(data / f"{name}.h5ad")).close()
    for name in ("linked", "ext", "root-link"):
        with pytest.raises(StoreEscapeError):
            h5ad_reader._open(str(data / f"{name}.h5ad"))


# --- .h5ad: chains, search places, a folder swapped after the first open ----------------------------------------------

@pytest.fixture
def h5(tmp_path):
    h5py = pytest.importorskip("h5py")
    data, outside, cwd = tmp_path / "data", tmp_path / "outside", tmp_path / "cwd"
    for d in (data / "sub", outside, cwd / "sub"):
        d.mkdir(parents=True)
    with h5py.File(outside / "secret.h5", "w") as f:
        f["s"] = np.arange(5) * 11
    with h5py.File(cwd / "sub" / "c.h5", "w") as f:
        f["s"] = np.arange(3)
    with h5py.File(data / "B.h5", "w") as f:
        f["x"] = h5py.ExternalLink(str(outside / "secret.h5"), "/s")
    with h5py.File(data / "sub" / "x.h5", "w") as f:
        f["s"] = np.zeros(4)
    return tmp_path, h5py


def _open(path):
    from annzarro.core import h5ad_reader
    return h5ad_reader._open(str(path))


def test_a_chain_of_links_is_judged_to_its_end(h5):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "A.h5ad", "w") as f:
        f["ext"] = h5py.ExternalLink("B.h5", "/")
    _open(tmp / "data" / "A.h5ad").close()             # the default follows it
    _confine(tmp / "data")
    with pytest.raises(StoreEscapeError):
        _open(tmp / "data" / "A.h5ad")


def test_a_link_that_would_be_found_from_the_working_directory_is_judged(h5, monkeypatch):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "C.h5ad", "w") as f:
        f["c"] = h5py.ExternalLink("sub/c.h5", "/s")        # not beside the file: HDF5 then looks from the working directory
    monkeypatch.chdir(tmp / "cwd")
    _confine(tmp / "data")
    with pytest.raises(StoreEscapeError):
        _open(tmp / "data" / "C.h5ad")


def test_a_search_prefix_variable_is_judged(h5, monkeypatch):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "P.h5ad", "w") as f:
        f["p"] = h5py.ExternalLink("secret.h5", "/s")
    monkeypatch.setenv("HDF5_EXT_PREFIX", str(tmp / "outside"))
    _confine(tmp / "data")
    with pytest.raises(StoreEscapeError):
        _open(tmp / "data" / "P.h5ad")


def test_a_virtual_dataset_source_outside_is_refused(h5):
    tmp, h5py = h5
    layout = h5py.VirtualLayout(shape=(5,), dtype="i8")
    layout[:] = h5py.VirtualSource(str(tmp / "outside" / "secret.h5"), "s", shape=(5,))
    with h5py.File(tmp / "data" / "V.h5ad", "w") as f:
        f.create_virtual_dataset("v", layout)
    _confine(tmp / "data")
    with pytest.raises(StoreEscapeError):
        _open(tmp / "data" / "V.h5ad")


def test_a_folder_swapped_for_a_link_after_the_first_open_is_refused(h5):
    tmp, h5py = h5
    (tmp / "outside" / "x.h5").write_bytes((tmp / "data" / "sub" / "x.h5").read_bytes())
    with h5py.File(tmp / "data" / "S.h5ad", "w") as f:
        f["e"] = h5py.ExternalLink("sub/x.h5", "/s")
    _confine(tmp / "data")
    _open(tmp / "data" / "S.h5ad").close()                 # judged and remembered
    os.rename(tmp / "data" / "sub", tmp / "data" / "sub.bak")
    os.symlink(tmp / "outside", tmp / "data" / "sub")      # S.h5ad itself is untouched
    with pytest.raises(StoreEscapeError):
        _open(tmp / "data" / "S.h5ad")


# --- the open races ---------------------------------------------------------------------------------------------------

def test_open_checked_refuses_a_directory_swapped_between_the_check_and_the_open(tmp_path, monkeypatch):
    data, outside = tmp_path / "data", tmp_path / "outside"
    (data / "ds" / "arr").mkdir(parents=True)
    (outside / "d").mkdir(parents=True)
    (data / "ds" / "arr" / "0").write_text("inside")
    (outside / "d" / "0").write_text("OUTSIDE SECRET")
    _confine(data)
    real_check, swapped = store_confine.check_real, []

    def racing(path):
        result = real_check(path)
        if not swapped:                                    # the attacker swaps once, right after the first judgment
            swapped.append(True)
            os.rename(data / "ds" / "arr", data / "ds" / "arr.bak")
            os.symlink(outside / "d", data / "ds" / "arr")
        return result
    monkeypatch.setattr(store_confine, "check_real", racing)
    with pytest.raises(StoreEscapeError):
        store_confine.open_checked(data / "ds" / "arr" / "0")
    assert swapped


def test_open_checked_refuses_a_descriptor_that_is_not_the_file_that_resolves_now(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "f").write_text("one")
    _confine(data)
    real_open = open

    def swapping_open(path, mode="r", *a, **k):
        fh = real_open(path, mode, *a, **k)
        os.rename(data / "f", data / "f.old")              # another file takes the name after ours was opened
        (data / "f").write_text("two")
        return fh
    monkeypatch.setattr("builtins.open", swapping_open)
    with pytest.raises(StoreEscapeError):
        store_confine.open_checked(data / "f")


# --- keys -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["/etc/passwd", "a//b", "a/../../b", "a\\b", "a\0b", "../x"])
def test_keys_that_are_not_plain_relative_paths_are_refused(tree, key):
    _confine(tree / "store")
    with pytest.raises(StoreEscapeError):
        Confinement(tree / "store").check(key)


def test_the_directory_verdicts_are_kept_briefly_and_a_link_is_never_assumed_safe(tree):
    _confine(tree / "store")
    c = Confinement(tree / "store")
    c.check("a/b/file")
    calls = []
    real_lstat = os.lstat

    def counting(p, *a, **k):
        calls.append(str(p))
        return real_lstat(p, *a, **k)
    import unittest.mock as mock
    with mock.patch("os.lstat", counting):
        c.check("a/b/file")
    assert calls == [str(tree / "store" / "a" / "b" / "file")]      # the file only: its directories were just seen
    with pytest.raises(StoreEscapeError):
        c.check("a/out-file")
