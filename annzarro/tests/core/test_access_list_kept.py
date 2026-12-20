"""A file with an access list (POSIX ACL): a save that swaps in a clone keeps the list, and a repaired copy gives nobody more."""
import errno
import os
import shutil
import stat
import struct
import sys

import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_panel_sets as hp
from annzarro.tests.core.test_dataset_panel_sets_h5ad import damage, make_store, sample_set

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux access lists")

ACCESS, DEFAULT = "system.posix_acl_access", "system.posix_acl_default"
NOBODY = 0xFFFFFFFF


def _list(owner, named, group, mask, other):
    """The list as Linux stores it: owner, one named account (this one), group, mask, others."""
    rows = [(0x01, owner, NOBODY), (0x02, named, os.getuid()), (0x04, group, NOBODY), (0x10, mask, NOBODY), (0x20, other, NOBODY)]
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *row) for row in rows)


#: The named account reads and writes; the group has nothing, though the mode says 0660.
LIST = _list(6, 6, 0, 6, 0)


def _set(path, name, value):
    try:
        os.setxattr(path, name, value)
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
            pytest.skip("this file system has no access lists")
        raise


def _get(path):
    try:
        return os.getxattr(path, ACCESS)
    except OSError as exc:
        if exc.errno == errno.ENODATA:
            return None
        raise


def _mode(path):
    return oct(stat.S_IMODE(os.stat(path).st_mode))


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
    path = make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")
    os.chmod(path, 0o600)
    yield path
    os.umask(before)


def _save(path):
    """Save a set; whether a new file was put in place."""
    inode = os.stat(path).st_ino
    ps.save_set(path, "B", sample_set("B"))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]
    assert [n for n in os.listdir(os.path.dirname(path)) if ".az-new-" in n] == []
    return os.stat(path).st_ino != inode


def test_a_save_keeps_the_access_list(path):
    _set(path, ACCESS, LIST)
    assert _save(path)
    assert (_get(path), _mode(path)) == (LIST, "0o660")


def test_the_group_gets_nothing_before_the_list_is_there(path, monkeypatch):
    _set(path, ACCESS, LIST)
    real, seen = os.fchmod, []

    def fchmod(fd, mode):
        real(fd, mode)
        seen.append(_get(fd) == LIST or not os.fstat(fd).st_mode & 0o070)
    monkeypatch.setattr(os, "fchmod", fchmod)
    assert _save(path)
    assert seen and all(seen)


@pytest.mark.parametrize("call", ["getxattr", "setxattr"])
def test_where_the_list_cannot_be_kept_the_save_goes_into_the_file_itself(path, monkeypatch, call):
    _set(path, ACCESS, LIST)

    def refuse(*args, **kwargs):
        raise PermissionError(errno.EPERM, "not here")
    with monkeypatch.context() as m:
        m.setattr(os, call, refuse)
        swapped = _save(path)
    assert (swapped, _get(path), _mode(path)) == (False, LIST, "0o660")


def test_a_file_without_a_list_gets_none_from_its_folder(path):
    _set(os.path.dirname(path), DEFAULT, _list(7, 7, 5, 7, 5))
    assert _save(path)
    assert (_get(path), _mode(path)) == (None, "0o600")


def test_the_repaired_copy_of_a_file_with_a_list_is_its_owners(path, tmp_path):
    damage(path, "uns/annzarro/panel_sets/sets", "links")
    _set(path, ACCESS, _list(6, 0, 0, 6, 4))                  # others may read; the named account and the group may not
    out = str(tmp_path / "fixed.h5ad")
    assert hp.repair(path, copy_to=out)["copy"] == out
    assert (_get(out), _mode(out)) == (None, "0o600")
