"""A panel set saved into an .h5ad file leaves the file's mode and group as they were, where the save swaps in a clone of the file."""
import os
import shutil
import stat
import sys

import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_panel_sets as hp
from annzarro.tests.core.test_dataset_panel_sets_h5ad import make_store, sample_set

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the Linux clone call")


@pytest.fixture
def path(tmp_path, monkeypatch):
    """A file on a file system that clones: the one call that needs it copies the bytes instead."""
    import fcntl
    real = fcntl.ioctl

    def ioctl(fd, request, *args):
        if request != hp._FICLONE:
            return real(fd, request, *args)
        with os.fdopen(os.dup(args[0]), "rb") as src, os.fdopen(os.dup(fd), "wb") as dst:
            shutil.copyfileobj(src, dst)
        return 0
    monkeypatch.setattr(fcntl, "ioctl", ioctl)
    before = os.umask(0o022)
    yield make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")
    os.umask(before)


def _save(path):
    inode = os.stat(path).st_ino
    ps.save_set(path, "B", sample_set("B"))
    assert os.stat(path).st_ino != inode, "the clone route puts a new file in place"
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]
    return oct(stat.S_IMODE(os.stat(path).st_mode))


@pytest.mark.parametrize("mode", [0o664, 0o660, 0o666, 0o644, 0o600])
def test_a_save_keeps_the_mode_of_the_file(path, mode):
    os.chmod(path, mode)
    assert _save(path) == oct(mode)


def _clone_of_another_group(path, monkeypatch, fchown):
    """Clone the file as if it belonged to another group; the mode of the clone."""
    real, inode = os.fstat, os.stat(path).st_ino

    class Was:
        def __init__(self, st):
            self._st, self.st_gid = st, st.st_gid + 1

        def __getattr__(self, name):
            return getattr(self._st, name)

    def fstat(fd):
        st = real(fd)
        return Was(st) if st.st_ino == inode else st
    monkeypatch.setattr(os, "fstat", fstat)
    monkeypatch.setattr(os, "fchown", fchown)
    hp._clone_file(path, path + ".new")
    return oct(stat.S_IMODE(os.stat(path + ".new").st_mode))


def test_the_group_of_the_file_is_kept(path, monkeypatch):
    os.chmod(path, 0o664)
    asked = []
    mode = _clone_of_another_group(path, monkeypatch, lambda fd, uid, gid: asked.append((uid, gid)))
    assert (asked, mode) == ([(-1, os.stat(path).st_gid + 1)], oct(0o664))


@pytest.mark.parametrize("mode, kept", [(0o664, 0o644), (0o660, 0o600), (0o640, 0o600), (0o666, 0o666)])
def test_a_group_that_cannot_be_kept_gets_no_more_than_everybody(path, monkeypatch, mode, kept):
    os.chmod(path, mode)

    def refuse(fd, uid, gid):
        raise PermissionError(1, "not a member")
    assert _clone_of_another_group(path, monkeypatch, refuse) == oct(kept)


def test_where_the_mode_cannot_be_set_the_save_goes_into_the_file_itself(path, monkeypatch):
    os.chmod(path, 0o664)
    inode = os.stat(path).st_ino

    def refuse(fd, mode):
        raise PermissionError(1, "not here")
    monkeypatch.setattr(os, "fchmod", refuse)
    ps.save_set(path, "B", sample_set("B"))
    assert (os.stat(path).st_ino, oct(stat.S_IMODE(os.stat(path).st_mode))) == (inode, oct(0o664))
    assert [n for n in os.listdir(os.path.dirname(path)) if ".az-new-" in n] == []
