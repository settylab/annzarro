"""The clone route of saving panel sets into an .h5ad file (``core/h5ad_panel_sets.py``): clone, add, swap by rename.

The route is taken exactly when the clone call succeeds, so the tests make that call succeed (a copy standing in for a
clone, on any file system) or fail with each error; one test asks the real call on this machine's file system and
asserts only that the route and the call agree."""
import errno
import hashlib
import os
import shutil
import stat

import h5py
import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_panel_sets as hp
from annzarro.tests.core.panel_sets_store import make_store, sample_set
from annzarro.tests.core.test_dataset_panel_sets_h5ad import Crash, Holder, data_fingerprint


@pytest.fixture(autouse=True)
def clone_route(monkeypatch):
    monkeypatch.setattr(hp, "CLONE_ENABLED", True)


@pytest.fixture
def path(tmp_path):
    return make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")


def fake_clone(calls=None):
    def clone(src, dst):
        if calls is not None:
            calls.append((src, dst))
        shutil.copy2(src, dst)           # stands in for the clone: same content, same mode, its own inode
    return clone


def strays(path):
    d = os.path.dirname(path)
    return [n for n in os.listdir(d) if ".az-new-" in n]


def keys(path):
    return [s["key"] for s in ps.read_listing(path)["sets"]]


def test_a_save_on_the_clone_route_swaps_the_new_file_in(path, monkeypatch):
    calls = []
    monkeypatch.setattr(hp, "_clone_file", fake_clone(calls))
    before = os.stat(path)
    data = data_fingerprint(path)
    ps.save_set(path, "B", sample_set("B"), default=True)
    after = os.stat(path)
    assert len(calls) == 1 and calls[0][1].startswith(os.path.dirname(os.path.realpath(path)) + os.sep + ".") and ".az-new-" in calls[0][1]
    assert after.st_ino != before.st_ino, "the clone route puts a new file in place"
    assert stat.S_IMODE(after.st_mode) == stat.S_IMODE(before.st_mode)
    assert keys(path) == ["A", "B"] and ps.read_listing(path)["default"] == "B"
    assert data_fingerprint(path, offsets=False) == {k: (None, *v[1:]) for k, v in data.items()}, "the data is the same"
    assert strays(path) == []
    assert not os.path.exists(hp.marker_path(path)), "the original was never touched, so there is nothing to record"


def test_a_reader_that_held_the_old_file_still_reads_the_old_content(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    old = h5py.File(path, "r", locking=False)               # another program's handle (not ours: it would hold the gate)
    try:
        ps.save_set(path, "B", sample_set("B"))
        assert sorted(old["uns/annzarro/panel_sets/sets"]) == ["A"], "the old inode keeps the old content"
    finally:
        old.close()
    assert keys(path) == ["A", "B"]


def test_overwrite_delete_and_default_on_the_clone_route(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    ps.save_set(path, "A", sample_set("A", constants={"focusedGene": "G2"}), overwrite=True)
    assert ps.read_set(path, "A")["set"]["constants"] == {"focusedGene": "G2"}
    ps.set_default(path, None)
    assert ps.read_listing(path)["default"] is None
    ps.delete_set(path, "A")
    assert keys(path) == [] and strays(path) == []


@pytest.mark.parametrize("code", [errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.EINVAL, errno.EACCES, errno.EPERM, errno.ENOSPC])
def test_a_failed_clone_selects_the_in_place_route_and_leaves_nothing(path, monkeypatch, code):
    def refuse(src, dst):
        raise OSError(code, os.strerror(code))
    monkeypatch.setattr(hp, "_clone_file", refuse)
    before = os.stat(path)
    ps.save_set(path, "B", sample_set("B"))
    assert os.stat(path).st_ino == before.st_ino, "no clone: the file was written in place"
    assert keys(path) == ["A", "B"] and strays(path) == []


def test_a_clone_call_that_fails_halfway_does_not_leave_its_file(path, monkeypatch):
    def half(src, dst):
        open(dst, "wb").write(b"partial")
        raise OSError(errno.EIO, "io")
    monkeypatch.setattr(hp, "_clone_file", half)
    ps.save_set(path, "B", sample_set("B"))
    assert strays(path) == [] and keys(path) == ["A", "B"]


def test_the_route_agrees_with_the_real_clone_call_on_this_file_system(path):
    """Whatever this machine's file system is: the in-place route runs exactly when the clone call fails."""
    probe = hp.try_clone(path)
    cloneable = probe is not None
    if probe:
        os.remove(probe)
    before = os.stat(path).st_ino
    ps.save_set(path, "B", sample_set("B"))
    assert (os.stat(path).st_ino != before) == cloneable
    assert keys(path) == ["A", "B"] and strays(path) == []


def test_a_clone_is_never_a_plain_copy(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", lambda s, d: (_ for _ in ()).throw(OSError(errno.ENOTSUP, "no")))
    monkeypatch.setattr(shutil, "copy2", lambda *a, **k: pytest.fail("a copy was made"))
    monkeypatch.setattr(shutil, "copyfile", lambda *a, **k: pytest.fail("a copy was made"))
    ps.save_set(path, "B", sample_set("B"))


def test_a_file_another_program_has_open_is_refused_on_this_route_too(path, monkeypatch):
    called = []
    monkeypatch.setattr(hp, "_clone_file", fake_clone(called))
    with open(path, "rb") as fh:
        before = fh.read()
    with Holder(path):
        with pytest.raises(ps.PanelSetError) as err:
            ps.save_set(path, "B", sample_set("B"))
        assert err.value.reason == "in_use"
    assert called == [], "nothing is cloned for a file that is locked"
    with open(path, "rb") as fh:
        assert fh.read() == before


def test_a_crash_while_building_leaves_the_original_untouched_and_the_next_write_deletes_the_clone(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    with open(path, "rb") as fh:
        before = fh.read()
    real = hp._fsync
    calls = {"n": 0}

    def dying(f):
        calls["n"] += 1
        if calls["n"] == 3:
            raise Crash()
        return real(f)
    with monkeypatch.context() as m:
        m.setattr(hp, "_fsync", dying)
        m.setattr(hp.H5Backend, "_drop_clone", lambda self: None)          # a dead process cleans up nothing
        with pytest.raises(Crash):
            ps.save_set(path, "B", sample_set("B"))
    with open(path, "rb") as fh:
        assert fh.read() == before
    assert len(strays(path)) == 1 and keys(path) == ["A"]
    ps.save_set(path, "C", sample_set("C"))
    assert strays(path) == [] and keys(path) == ["A", "C"]


def test_an_error_while_building_removes_the_clone_and_changes_nothing(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    with open(path, "rb") as fh:
        before = fh.read()
    monkeypatch.setattr(hp, "_anon", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        ps.save_set(path, "B", sample_set("B"))
    with open(path, "rb") as fh:
        assert fh.read() == before
    assert strays(path) == []


def test_a_failed_flush_removes_the_clone(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    before = open(path, "rb").read()

    def full(f):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(hp, "_fsync", full)
    with pytest.raises(Exception, match="No space left"):
        ps.save_set(path, "B", sample_set("B"))
    assert strays(path) == [] and open(path, "rb").read() == before


def test_a_failed_swap_removes_the_clone(path, monkeypatch):
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    real = os.replace

    def broken(src, dst):
        if ".az-new-" in str(src):
            raise OSError(errno.EXDEV, "cross-device")
        return real(src, dst)
    monkeypatch.setattr(os, "replace", broken)
    with open(path, "rb") as fh:
        before = fh.read()
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "B", sample_set("B"))
    assert err.value.reason == "write_failed"
    with open(path, "rb") as fh:
        assert fh.read() == before
    assert strays(path) == []


def test_a_symlinked_dataset_keeps_its_link_and_the_target_gets_the_new_file(path, tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("symbolic links need privileges on Windows")
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    link = tmp_path / "link.h5ad"
    os.symlink(path, link)
    ps.save_set(str(link), "B", sample_set("B"))
    assert os.path.islink(link) and keys(path) == ["A", "B"]
