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
    store_confine.configure(True, None, follow_h5ad_external_files=True)


def _confine(*folders):
    store_confine.configure(False, lambda: [str(f) for f in folders], follow_h5ad_external_files=True)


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
    store_confine.configure(True, None, follow_h5ad_external_files=True)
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
    h5ad_reader._open(str(data / "plain.h5ad")).close()
    for name in ("linked", "inner", "ext", "root-link"):               # any link to another file is refused, even one that stays inside
        with pytest.raises(StoreEscapeError):
            h5ad_reader._open(str(data / f"{name}.h5ad"))


# --- .h5ad: a file that points to another file is refused ---------------------------------------------------------------

@pytest.fixture
def h5(tmp_path):
    h5py = pytest.importorskip("h5py")
    for d in ("data/sub", "outside", "cwd"):
        (tmp_path / d).mkdir(parents=True)
    for where, value in (("outside/secret.h5", 11), ("cwd/abs.h5", 5)):
        with h5py.File(tmp_path / where, "w") as f:
            f["s"] = np.arange(3) * value
    return tmp_path, h5py


def _open(path):
    from annzarro.core import h5ad_reader
    return h5ad_reader._open(str(path))


def _refused(path):
    with pytest.raises(StoreEscapeError) as info:
        _open(path)
    assert str(path) not in str(info.value) and "secret" not in str(info.value)       # the refusal names no path


def test_a_plain_h5ad_still_reads(h5):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "plain.h5ad", "w") as f:
        f["X"] = np.zeros(3)
        f["g/y"] = np.ones(2)
    _confine(tmp / "data")
    with _open(tmp / "data" / "plain.h5ad") as handle:
        assert handle["g/y"].shape == (2,)
    with _open(tmp / "data" / "plain.h5ad"):                  # and again, from what was remembered
        pass


def test_any_external_link_storage_or_virtual_source_is_refused_when_following_is_off(h5):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "link.h5ad", "w") as f:
        f["e"] = h5py.ExternalLink(str(tmp / "data" / "sub" / "inside.h5"), "/s")         # even one that stays inside
    with h5py.File(tmp / "data" / "raw.h5ad", "w") as f:
        f.create_dataset("X", shape=(3,), dtype="i8", external=[(str(tmp / "data" / "sub" / "raw.bin"), 0, 24)])
    layout = h5py.VirtualLayout(shape=(3,), dtype="i8")
    layout[:] = h5py.VirtualSource(str(tmp / "data" / "sub" / "inside.h5"), "s", shape=(3,))
    with h5py.File(tmp / "data" / "vds.h5ad", "w") as f:
        f.create_virtual_dataset("v", layout)
    for name in ("link", "raw", "vds"):
        _open(tmp / "data" / f"{name}.h5ad").close()          # followed by default
    _confine(tmp / "data")
    for name in ("link", "raw", "vds"):
        _refused(tmp / "data" / f"{name}.h5ad")


def test_a_chain_is_refused_at_its_first_link(h5):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "B.h5", "w") as f:
        f["x"] = h5py.ExternalLink(str(tmp / "outside" / "secret.h5"), "/s")
    with h5py.File(tmp / "data" / "A.h5ad", "w") as f:
        f["ext"] = h5py.ExternalLink("B.h5", "/")
    _confine(tmp / "data")
    _refused(tmp / "data" / "A.h5ad")


def test_bypass_a_an_absolute_name_that_falls_back_to_the_base_name_is_refused(h5, monkeypatch):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "A.h5ad", "w") as f:
        f["e"] = h5py.ExternalLink("/nonexistent/dir/abs.h5", "/s")         # HDF5 retries "abs.h5" from the working directory
    monkeypatch.chdir(tmp / "cwd")
    _confine(tmp / "data")
    _refused(tmp / "data" / "A.h5ad")


def test_bypass_b_a_relative_name_beside_a_link_to_the_file_is_refused(h5):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "sub" / "Breal.h5ad", "w") as f:
        f["e"] = h5py.ExternalLink("bt.h5", "/s")
    os.symlink(tmp / "data" / "sub" / "Breal.h5ad", tmp / "data" / "B.h5ad")
    os.symlink(tmp / "outside" / "secret.h5", tmp / "data" / "bt.h5")        # beside the link, not beside the real file
    _confine(tmp / "data")
    _refused(tmp / "data" / "B.h5ad")


def test_bypass_c_a_target_that_appears_after_the_first_open_is_refused(h5):
    tmp, h5py = h5
    with h5py.File(tmp / "data" / "C.h5ad", "w") as f:
        f["e"] = h5py.ExternalLink("later.h5", "/s")
    _confine(tmp / "data")
    _refused(tmp / "data" / "C.h5ad")                                          # refused before the target exists
    os.symlink(tmp / "outside" / "secret.h5", tmp / "data" / "later.h5")
    _refused(tmp / "data" / "C.h5ad")


def test_a_clean_file_that_gains_a_link_is_scanned_again(h5):
    tmp, h5py = h5
    path = tmp / "data" / "D.h5ad"
    with h5py.File(path, "w") as f:
        f["X"] = np.zeros(3)
    _confine(tmp / "data")
    _open(path).close()
    with h5py.File(path, "a") as f:
        f["e"] = h5py.ExternalLink(str(tmp / "outside" / "secret.h5"), "/s")
    _refused(path)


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


def test_the_zarr3_store_confines_listings_and_existence(tree):
    zarr = pytest.importorskip("zarr")
    if int(zarr.__version__.split(".")[0]) < 3:
        pytest.skip("zarr 3 store")
    import asyncio
    _confine(tree / "store")
    store = store_confine.local_store(tree / "store")

    async def run():
        for call in (lambda: store.list_dir("a/out-dir"), lambda: store.list_prefix("a/out-dir/")):
            with pytest.raises(StoreEscapeError):
                [k async for k in call()]
        with pytest.raises(StoreEscapeError):
            await store.exists("a/out-dir/file")
        assert await store.exists("a/b/file")
        assert [k async for k in store.list_dir("a/b")] == ["file"]
    asyncio.run(run())


def test_a_file_rewritten_in_place_with_its_times_put_back_is_scanned_again(h5):
    tmp, h5py = h5
    path = tmp / "data" / "E.h5ad"
    with h5py.File(path, "w") as f:
        f["X"] = np.zeros(3)
        f["pad"] = np.zeros(64)
    _confine(tmp / "data")
    _open(path).close()                                           # clean, remembered
    before = os.stat(path)
    donor = tmp / "donor.h5ad"
    with h5py.File(donor, "w") as f:
        f["X"] = np.zeros(3)
        f["pad"] = np.zeros(64)
        f["e"] = h5py.ExternalLink(str(tmp / "outside" / "secret.h5"), "/s")
    blob = donor.read_bytes()
    with open(path, "r+b") as fh:                                  # the same inode and size, new content
        fh.write(blob[:before.st_size].ljust(before.st_size, b"\0"))
    if os.stat(path).st_size != before.st_size:
        pytest.skip("the rewritten file changed size")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))    # mtime put back; ctime cannot be
    _refused(path)


class _CoarseStat:
    """A ``stat`` result whose times are whole seconds, as a file system with a one-second timestamp tick reports them."""

    def __init__(self, st):
        self._st = st

    def __getattr__(self, name):
        return getattr(self._st, name)

    st_mtime_ns = property(lambda self: self._st.st_mtime_ns // 10**9 * 10**9)
    st_ctime_ns = property(lambda self: self._st.st_ctime_ns // 10**9 * 10**9)


def test_a_rewrite_in_the_same_timestamp_tick_is_scanned_again_on_a_coarse_file_system(h5, monkeypatch):
    """The nexus (a network file system) reported equal times for a file and its in-place rewrite, so the remembered clean
    scan wrongly stood. A file changed a moment ago is not remembered."""
    tmp, h5py = h5
    path = tmp / "data" / "F.h5ad"
    with h5py.File(path, "w") as f:
        f["X"] = np.zeros(3)
        f["pad"] = np.zeros(64)
    monkeypatch.setattr(store_confine, "_stat", lambda p: _CoarseStat(os.stat(p)))
    _confine(tmp / "data")
    _open(path).close()                                            # clean
    before = os.stat(path)
    donor = tmp / "donor.h5ad"
    with h5py.File(donor, "w") as f:
        f["X"] = np.zeros(3)
        f["pad"] = np.zeros(64)
        f["e"] = h5py.ExternalLink(str(tmp / "outside" / "secret.h5"), "/s")
    blob = donor.read_bytes()
    if len(blob) < before.st_size:
        blob = blob.ljust(before.st_size, b"\0")
    with open(path, "r+b") as fh:
        fh.write(blob[:before.st_size])
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    _refused(path)


def test_an_old_clean_file_is_remembered_and_a_new_one_is_not(h5, monkeypatch):
    tmp, h5py = h5
    path = tmp / "data" / "G.h5ad"
    with h5py.File(path, "w") as f:
        f["X"] = np.zeros(3)
    _confine(tmp / "data")
    _open(path).close()
    assert not store_confine._H5_SCANNED                           # written a moment ago: not remembered
    monkeypatch.setattr(store_confine, "RACY_NS", 0)
    _open(path).close()
    assert len(store_confine._H5_SCANNED) == 1                     # old enough: remembered
