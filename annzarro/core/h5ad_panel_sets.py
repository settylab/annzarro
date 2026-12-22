"""Saving panel sets into an .h5ad file (the h5ad half of ``core/dataset_panel_sets.py``).

HDF5 has no transaction, so the rule is: write only new objects, make them durable, and expose a single link insert.
No existing dataset or group is rewritten, resized or deleted; the one existing object that changes is the group that
receives the link. In order, under the dataset's exclusive gate (``core/h5ad_gate.py``: none of this server's own
handles is open):

1. the lock probe (``lock_state``): a file another program holds locked is never written; where locking cannot be
   detected the write needs the caller's confirmation;
2. the file is opened ``r+`` with HDF5's own lock (``locking=True``), so HDF5 holds the exclusive lock for the whole write;
3. every new object is created anonymously, linked to nothing (a string dataset for a set, groups for missing
   ancestors, built bottom-up so a whole missing subtree hangs off one anonymous root);
4. flush and fsync: the new bytes are durable and nothing refers to them;
5. a write-intent marker is recorded, then ONE link is inserted into the lowest existing group, flushed and fsynced
   (an overwrite links the new object as ``.az-new-<id>``, then unlinks the old one and moves the new one onto the key);
6. the file is closed, read back through the normal reader, and the marker is removed.

On a file system that clones files (APFS, XFS with reflink, Btrfs) the whole sequence runs on a clone that nobody else can
see, and the clone replaces the file by one rename: atomic, an interruption leaves the original untouched. Whether a
clone is possible is found out by trying (``try_clone``), never by looking at file system names.

Steps 3 and 4 only append, so an interruption up to there leaves the file exactly as readable as before. Step 5 is not
atomic: the flush writes the link storage of one group and then the end-of-file address as separate writes, a window of
milliseconds; a kill, power cut or full disk inside it can leave that group unreadable (never X, obs, var or another
group). The marker is what tells the server so: ``interrupted_write`` reports it, and ``repair`` makes the file
readable again for other tools.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import logging
import os
import secrets
import shutil
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import h5py

from . import dataset_schema, h5ad_gate
from annzarro.utils import private_files

__all__ = ["try_clone", "CLONE_ENABLED", "lock_state", "lock_info", "H5Backend", "marker_path", "interrupted_write", "repair", "sweep_clones", "NOT_LOCKED_STATES"]

_NEW = ".az-new-"
NOT_LOCKED_STATES = ("free", "undetectable")
_STRING = {"encoding-type": "string", "encoding-version": "0.2.0"}
_DICT = {"encoding-type": "dict", "encoding-version": "0.1.0"}


# ---- the lock probe ----------------------------------------------------------------------------

def _locking_disabled() -> bool:
    return os.environ.get("HDF5_USE_FILE_LOCKING", "").strip().upper() in ("FALSE", "0", "NO", "OFF")


def lock_state(path: str, state_dir: Optional[str] = None, gate_timeout: float = 2.0) -> str:
    """Whether another program holds the .h5ad file at ``path`` locked: ``free``, ``in_use``, ``undetectable`` or
    ``unknown`` (our own readers did not let go within ``gate_timeout`` seconds). Writes nothing and opens no HDF5
    handle (opening ``r+`` a file with a version 3 superblock sets its "open for writing" flag, which is a write).

    POSIX: ``flock(LOCK_EX | LOCK_NB)`` on a descriptor of the file, the lock HDF5 takes, so every program that has
    the file open with HDF5 locking holds it. Windows: HDF5 takes no lock, so the file is opened with share mode 0:
    any other open handle is ``in_use``. ``HDF5_USE_FILE_LOCKING=FALSE`` in the server's environment is
    ``undetectable`` whatever the system says: the operator declared that locking does not work on this storage.
    """
    from ..server import atomic_store
    path = str(path)

    def probe() -> str:
        if _locking_disabled():
            return "undetectable"
        if os.name == "nt":
            return _probe_windows(path)
        return _probe_flock(path)

    if h5ad_gate.holds_exclusive(path):
        return probe()
    try:
        with h5ad_gate.exclusive(path, state_dir, timeout=gate_timeout):
            return probe()
    except atomic_store.LockTimeout:
        return "unknown"


def lock_info(path: str, state_dir: Optional[str] = None) -> Dict[str, Any]:
    """What the write-check endpoint reports about the file: ``{"lock", "stale_write_flag", "holders"}``.

    ``lock`` as ``lock_state``; ``stale_write_flag`` is whether the superblock carries a write flag while the lock is
    ``free`` (a live writer shows as ``in_use`` instead); ``holders`` names the programs that have the file open, in the
    desktop app only (None elsewhere and when none is found)."""
    from . import h5ad_write_flag
    state = lock_state(path, state_dir)
    marked = h5ad_write_flag.write_flag_set(path)
    names = h5ad_write_flag.holders(path) if state == "in_use" or marked else None
    return {"lock": state, "stale_write_flag": bool(marked and state in ("free", "undetectable")), "holders": names}


def _probe_flock(path: str) -> str:
    import fcntl
    from . import store_confine
    store_confine.check_h5_path(path)
    try:
        fd = os.open(path, os.O_RDWR)
    except PermissionError:
        fd = os.open(path, os.O_RDONLY)            # a read-only file: Linux still takes the lock; the save refuses elsewhere
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
                return "in_use"
            if exc.errno in (errno.ENOLCK, errno.ENOSYS, errno.EOPNOTSUPP, errno.EINVAL):
                return "undetectable"
            raise
        fcntl.flock(fd, fcntl.LOCK_UN)
        return "free"
    finally:
        os.close(fd)


def _probe_windows(path: str) -> str:  # pragma: no cover - exercised on Windows only
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(path, 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)   # read+write, share mode 0, OPEN_EXISTING
    if handle in (None, wintypes.HANDLE(-1).value):
        return "in_use" if ctypes.get_last_error() == 32 else "free"        # ERROR_SHARING_VIOLATION
    kernel32.CloseHandle(handle)
    return "free"


# ---- the write-intent marker and the notice ------------------------------------------------------------

def marker_path(path: str, state_dir: Optional[str] = None) -> str:
    real = os.path.realpath(path)
    return os.path.join(h5ad_gate.state_root(state_dir), "dataset-writes",
                        hashlib.sha1(real.encode("utf-8", "replace")).hexdigest() + ".json")


def _write_marker(path: str, state_dir: Optional[str], group: str) -> None:
    from ..server import atomic_store
    name = marker_path(path, state_dir)
    private_files.private_dir(os.path.dirname(name))
    atomic_store.write_json(name, {"path": os.path.realpath(path), "group": group, "time": time.time()})


def _drop_marker(path: str, state_dir: Optional[str]) -> None:
    with contextlib.suppress(OSError):
        os.remove(marker_path(path, state_dir))


def _reads(group) -> bool:
    """Whether the group's own link storage can be listed (its members' health is theirs)."""
    try:
        list(group.keys())
        return True
    except Exception:
        return False


def interrupted_write(path: str, state_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """``{"group", "message"}`` when a save into this file did not finish AND the group it was changing no longer reads, else None.

    A marker whose group still reads (the write stopped before the link) is dropped. Opens the file read-only; the
    caller holds the gate or has none to hold.
    """
    name = marker_path(path, state_dir)
    try:
        with open(name, encoding="utf-8") as fh:
            marker = json.load(fh)
    except (OSError, ValueError):
        return None
    group = marker.get("group") if isinstance(marker, dict) else None
    from . import store_confine
    try:
        store_confine.check_h5_path(path)
        with h5py.File(path, "r", locking=False, driver="sec2") as f:
            store_confine.verify_h5(f, path)
            ok = isinstance(group, str) and group in f and _reads(f[group])
    except store_confine.StoreEscapeError:
        raise                                       # not a damaged file: refused, as every read of it is
    except Exception:
        ok = False
    if ok:
        _drop_marker(path, state_dir)
        return None
    return {"group": group, "message": "A save into this file was interrupted and its panel sets cannot be read. The data is "
                                       f"intact. Run `annzarro store repair {os.path.basename(path)}` to make the file readable by other tools again."}


# ---- clones ----------------------------------------------------------------------------------------

def sweep_clones(path: str) -> int:
    """Delete the stray clones (``.<name>.az-new-*``) an interrupted save left beside the file; how many."""
    directory, base = os.path.split(os.path.realpath(path))
    prefix = f".{base}{_NEW}"
    dealt = 0
    try:
        names = os.listdir(directory)
    except OSError:
        return 0
    for name in names:
        if name.startswith(prefix):
            with contextlib.suppress(OSError):
                os.remove(os.path.join(directory, name))
                dealt += 1
    return dealt


#: The clone route can be switched off (tests of the in-place route; a deployment that wants it never).
CLONE_ENABLED = True
_FICLONE = 0x40049409


def _clone_file(src: str, dst: str) -> None:
    """Make ``dst`` a clone of ``src`` that shares every block: ``clonefile(2)`` on macOS, ``ioctl(FICLONE)`` on Linux.
    Raises OSError on any failure (and leaves no ``dst``); a plain copy is never made."""
    if sys.platform == "darwin":
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        libc.clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
        if libc.clonefile(os.fsencode(src), os.fsencode(dst), 0) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))
        return
    if sys.platform.startswith("linux"):
        import fcntl
        source = os.open(src, os.O_RDONLY)
        try:
            was = os.fstat(source)
            target = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, was.st_mode & 0o700)
            try:
                fcntl.ioctl(target, _FICLONE, source)
                _keep_access(target, source, was)
            except BaseException:
                os.close(target)
                target = None
                with contextlib.suppress(OSError):
                    os.remove(dst)
                raise
            finally:
                if target is not None:
                    os.close(target)
        finally:
            os.close(source)
        return
    raise OSError(errno.ENOTSUP, "no clone call on this platform")


_ACL = "system.posix_acl_access"


def _acl(where) -> Optional[bytes]:
    """The access list of a file (path or descriptor) as Linux stores it, or None where it has none. A list that is there and cannot be
    read is an OSError."""
    if not hasattr(os, "getxattr"):
        return None
    try:
        return os.getxattr(where, _ACL)
    except OSError as exc:
        if exc.errno in (errno.ENODATA, errno.ENOTSUP, errno.EOPNOTSUPP):
            return None
        raise


def _keep_access(fd: int, source: int, was) -> None:
    """Give the open file ``fd`` the group, the mode and the access list of the file ``source`` it replaces (``was``: its stat result).
    With a list, the mode's group bits are the list's mask and not the group's own rights, so the list is set before them. A list
    that cannot be kept is an OSError: no clone, the save goes into the file itself."""
    acl = _acl(source)
    if acl is None:
        if _acl(fd) is not None:                     # from the folder's default list
            os.removexattr(fd, _ACL)
        _keep_mode(fd, was)
        return
    if os.fstat(fd).st_gid != was.st_gid:
        os.fchown(fd, -1, was.st_gid)
    os.setxattr(fd, _ACL, acl)
    os.fchmod(fd, was.st_mode & 0o7777)


def _keep_mode(fd: int, was) -> None:
    """Give the open file ``fd`` the group and the mode of the file it replaces (``was``, a stat result), whatever the umask. Where
    the group cannot be kept, the new file's group gets no more than everybody has."""
    mode = was.st_mode & 0o7777
    if os.fstat(fd).st_gid != was.st_gid:
        try:
            os.fchown(fd, -1, was.st_gid)
        except OSError:
            mode = mode & 0o1707 | (mode & 0o007) << 3
    os.fchmod(fd, mode)                              # cannot be set: no clone, the save goes into the file itself


def try_clone(path: str) -> Optional[str]:
    """Clone the file at ``path`` to ``<dir>/.<name>.az-new-<id>.h5ad`` and return the clone's path, or None when it cannot
    be done (any error: not supported, another device, no permission on the directory...). The attempt is the
    detection; nothing is left behind on failure."""
    if not CLONE_ENABLED:
        return None
    real = os.path.realpath(path)
    directory, base = os.path.split(real)
    clone = os.path.join(directory, f".{base}{_NEW}{secrets.token_hex(4)}.h5ad")      # readable by the normal reader
    try:
        _clone_file(real, clone)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(clone)
        return None
    return clone


# ---- building objects ----------------------------------------------------------------------------------

def _anon_text(f, text: str, attrs: Optional[Dict[str, str]] = None):
    ds = f.create_dataset(None, data=text, dtype=h5py.string_dtype())
    for key, value in (attrs or _STRING).items():
        ds.attrs[key] = value
    return ds


def _anon(f, value):
    """An anonymous object holding ``value``: a string dataset, or a group for a dict (built bottom-up)."""
    if not isinstance(value, dict):
        return _anon_text(f, value)
    group = h5py.Group(h5py.h5g.create(f.id, None))
    for key, value_ in _DICT.items():
        group.attrs[key] = value_
    for name, item in value.items():
        group[name] = _anon(f, item)
    return group


def _fsync(f) -> None:
    f.flush()
    try:
        os.fsync(f.id.get_vfd_handle())
    except Exception:
        try:
            fd = os.open(f.filename, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)


# ---- the writer ----------------------------------------------------------------------------------------

class H5Backend:
    """What ``dataset_panel_sets`` needs of a store to write into it (``replace``, ``remove``, ``bump_schema``,
    ``finish``), for one .h5ad file; created under the dataset's exclusive gate. The file is opened ``r+`` on the
    first write, never before (reads of the state go through the normal read-only reader)."""

    def __init__(self, path: str, lock: str, state_dir: Optional[str] = None, work_path: Optional[str] = None):
        self.path = str(path)
        self.work = str(work_path or path)          # the file the objects are written into (a clone, on the clone route)
        self.cloned = False                         # True once the clone route was taken: ``work`` is the clone
        self.lock = lock                            # "free" or "undetectable" (the caller confirmed)
        self.state_dir = state_dir
        self.file = None
        self.linked = False
        self.marked = False

    # -- the handle -----------------------------------------------------------------------------------

    def _file(self):
        if self.file is not None:
            return self.file
        from . import dataset_panel_sets as ps, store_confine
        store_confine.check_h5_path(self.path)      # the file to be written lies inside the data folders
        if self.work == self.path:
            clone = try_clone(self.path)
            if clone:
                self.work, self.cloned = clone, True
                store_confine.check_h5_path(self.work)   # the clone is a new file, and one the readers' checks apply to
        locking = True if self.lock == "free" else "best-effort"
        try:
            try:
                self.file = h5py.File(self.work, "r+", locking=locking, driver="sec2")
            except TypeError:                         # h5py older than 3.5: HDF5's default (locking on) applies
                self.file = h5py.File(self.work, "r+", driver="sec2")
        except OSError as exc:
            self._drop_clone()
            if "lock" in str(exc).lower() and self.lock == "free":
                raise ps._refuse("in_use") from exc
            raise ps._refuse("write_failed", why=ps._why(exc)) from exc
        try:
            store_confine.verify_h5(self.file, self.work)       # the file that was opened, as every read does
        except Exception as exc:
            f, self.file = self.file, None
            with contextlib.suppress(Exception):
                f.close()
            self._drop_clone()
            if isinstance(exc, store_confine.StoreEscapeError):
                raise
            raise ps._refuse("write_failed", why="the file could not be checked") from exc
        self._sweep(self.file)
        return self.file

    def _sweep(self, f) -> None:
        """Resolve an overwrite an earlier save did not finish: a staged ``.az-new-*`` link names its key in the
        attribute ``az-target``; with the key still there the old set wins and the stage goes, with the key gone the
        new one is moved into place."""
        from . import dataset_panel_sets as ps
        for chain in (("uns", ps.GROUP, ps.SUBTREE, ps.SETS), ("uns", ps.GROUP, ps.SUBTREE)):
            group = _walk(f, chain)
            if group is None:
                continue
            for name in [n for n in group.keys() if n.startswith(_NEW)]:
                target = None
                with contextlib.suppress(Exception):
                    raw = group[name].attrs.get("az-target")
                    target = raw.decode() if isinstance(raw, bytes) else raw
                self._intend(chain)
                if isinstance(target, str) and target and target not in group:
                    group.move(name, target)
                else:
                    del group[name]
                self.linked = True
        _fsync(f)

    # -- the marker -------------------------------------------------------------------------------------

    def _drop_clone(self) -> None:
        if self.cloned:
            with contextlib.suppress(OSError):
                os.remove(self.work)
            self.work, self.cloned = self.path, False

    def _intend(self, parts: Tuple[str, ...]) -> None:
        if self.cloned:
            return                                   # the original is not touched until the swap: nothing to record
        _write_marker(self.path, self.state_dir, "/".join(parts) if parts else "/")
        self.marked = True

    # -- the operations -----------------------------------------------------------------------------------

    def replace(self, parts: Tuple[str, ...], value) -> None:
        from . import dataset_panel_sets as ps
        f = self._file()
        node, found = f, 0
        for part in parts:
            if part in node and isinstance(node[part], (h5py.Group, h5py.Dataset)):
                node = node[part]
                found += 1
            else:
                break
        now = dataset_schema.format_version(dataset_schema.CURRENT_VERSION)
        if found == len(parts):                                   # overwrite: link the new one under a staging name first
            parent = _walk(f, parts[:-1])
            new = _anon(f, value)
            new.attrs["az-target"] = parts[-1]
            stage = _NEW + secrets.token_hex(4)
            _fsync(f)
            self._intend(parts[:-1])
            parent[stage] = new
            self.linked = True
            _fsync(f)
            del parent[parts[-1]]
            parent.move(stage, parts[-1])
            with contextlib.suppress(Exception):
                del parent[parts[-1]].attrs["az-target"]
            _fsync(f)
            return
        parent = _walk(f, parts[:found])
        if found == len(parts) - 1:
            new = _anon(f, value)
            name = parts[-1]
        else:
            name, subtree = ps._wrap(parts[found:], value, now)
            new = _anon(f, subtree)
        _fsync(f)
        self._intend(parts[:found])
        parent[name] = new
        self.linked = True
        _fsync(f)

    def remove(self, parts: Tuple[str, ...]) -> bool:
        f = self._file()
        parent = _walk(f, parts[:-1])
        if parent is None or parts[-1] not in parent:
            return False
        self._intend(parts[:-1])
        del parent[parts[-1]]
        self.linked = True
        _fsync(f)
        return True

    def bump_schema(self) -> None:
        """Raise ``uns/annzarro/schema_version`` to the current version when it is below it (or absent)."""
        from . import dataset_panel_sets as ps
        f = self._file()
        group = _walk(f, ("uns", ps.GROUP))
        if group is None:
            return
        text = None
        if "schema_version" in group and isinstance(group["schema_version"], h5py.Dataset):
            raw = group["schema_version"][()]
            text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        declared = dataset_schema.parse_version(text) if text else None
        if declared is not None and declared >= dataset_schema.CURRENT_VERSION:
            return
        if text and declared is None:
            return
        if "schema" not in group:
            self.replace(("uns", ps.GROUP, "schema"), dataset_schema.SCHEMA_NAME)
        self.replace(("uns", ps.GROUP, "schema_version"), dataset_schema.format_version(dataset_schema.CURRENT_VERSION))

    # -- the end ------------------------------------------------------------------------------------------

    def finish(self, ok: bool = True) -> None:
        """Close the file, and, when the operation succeeded, read the result back and drop the marker (in place) or swap
        the clone in (clone route). After a failure the marker stays when a link step began in place (the server then
        checks the file), else it goes; a clone is deleted."""
        from . import dataset_panel_sets as ps
        f, self.file = self.file, None
        if f is not None:
            try:
                try:
                    _fsync(f)
                finally:
                    f.close()
            except BaseException:
                self._drop_clone()                  # in place, the marker stays: the server then checks the file
                raise
        if not ok:
            if self.cloned:
                self._drop_clone()
            elif not self.linked:
                _drop_marker(self.path, self.state_dir)
            return
        try:
            listing = ps.read_listing(self.work)
            if listing.get("unreadable"):
                raise OSError("the panel sets cannot be read back")
        except Exception as exc:
            self._drop_clone()
            logging.getLogger(__name__).error("%s could not be read back after a save: %s", self.path, exc)
            raise ps._refuse("write_failed", why="the file could not be read back after the save") from exc
        if self.cloned:
            clone = self.work
            try:
                os.replace(clone, os.path.realpath(self.path))
            except OSError as exc:
                self._drop_clone()
                raise ps._refuse("write_failed", why=ps._why(exc)) from exc
            self.work, self.cloned = self.path, False
            _fsync_dir(os.path.dirname(os.path.realpath(self.path)))
            return
        if self.marked:
            _drop_marker(self.path, self.state_dir)


def _fsync_dir(directory: str) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _walk(f, parts: Tuple[str, ...]):
    node = f
    for part in parts:
        if part not in node or not isinstance(node[part], h5py.Group):
            return None
        node = node[part]
    return node


def _save_header(f, parent, name) -> Tuple[int, bytes]:
    """``(address, first 512 bytes)`` of the object header of ``parent[name]``, read from the file."""
    addr = parent.id.links.get_info(name.encode()).u            # the hard link's target address; opens nothing
    f.flush()
    with open(f.filename, "rb") as fh:
        fh.seek(addr)
        return addr, fh.read(512)


def _restore_header(path: str, saved: Tuple[int, bytes]) -> None:
    """Put back the header bytes a failed unlink changed (HDF5 lowers the link count before it tries to release the
    group's storage, and does not raise it again when that fails)."""
    addr, data = saved
    with open(path, "r+b") as fh:
        fh.seek(addr)
        if fh.read(len(data)) != data:
            fh.seek(addr)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())


def _member_reads(parent, name) -> bool:
    """Whether ``parent[name]`` is a group whose links list. No handle on it is kept: a handle still open while the group is
    unlinked would make HDF5 release the group's storage at close, which is what fails when it is damaged."""
    try:
        child = parent[name]
        return isinstance(child, h5py.Group) and _reads(child)
    except Exception:
        return False
    finally:
        child = None


_LOST = {"sets": "The panel sets of this file were lost; the data and the rest of uns are intact.",
         "annzarro": "The panel sets and the attribution (uns/annzarro) were lost; the data and the rest of uns are intact.",
         "uns": "All of uns was lost (palettes, parameters, attribution, panel sets); the data (X, obs, var, ...) is intact."}


def _copy_around(src: str, dst: str, bad: Tuple[str, ...]) -> None:
    """Write a copy of the file ``src`` at ``dst`` in which the group at ``bad`` (path parts) is an empty group. As with ``cp``, the
    copy has the mode of ``src``, less the umask, from the moment it exists. An access list is not copied: the copy of a file with one
    is its owner's alone."""
    from . import dataset_panel_sets as ps
    with h5py.File(src, "r", locking=False, driver="sec2") as s:
        try:
            shared = 0o700 if _acl(src) else 0o777
            os.close(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, os.stat(src).st_mode & shared | 0o600))
        except FileExistsError:
            raise ps.PanelSetError("repair_failed", f"{dst} exists already; give a new file name.") from None
        try:
            _copy_members(s, dst, bad)
        except BaseException:
            with contextlib.suppress(OSError):
                os.remove(dst)                      # made above, so it is ours
            raise


def _copy_members(s, dst: str, bad: Tuple[str, ...]) -> None:
    with h5py.File(dst, "w", driver="sec2") as d:       # keeps the file made for it, and its mode
        for key, value in s.attrs.items():
            d.attrs[key] = value

        def walk(sg, dg, prefix):
            for name in list(sg.keys()):
                parts = prefix + (name,)
                if parts == bad:
                    fresh = dg.create_group(name)
                    for key, value in _DICT.items():
                        fresh.attrs[key] = value
                elif parts == bad[:len(parts)]:
                    sub = dg.create_group(name)
                    for key, value in sg[name].attrs.items():
                        sub.attrs[key] = value
                    walk(sg[name], sub, parts)
                else:
                    s.copy(sg[name], dg, name=name)
        walk(s, d, ())


# ---- repair ------------------------------------------------------------------------------------------------

def repair(path: str, state_dir: Optional[str] = None, no_lock_check: bool = False,
           copy_to: Optional[str] = None) -> Dict[str, Any]:
    """Make the .h5ad file at ``path`` readable again after an interrupted save. Returns
    ``{"repaired", "lost", "group", "message"}``; ``repaired`` is False (and nothing changed) when every group on the path
    ``uns/annzarro/panel_sets/sets`` reads.

    Finds the lowest group on that path that does not read, unlinks it from its parent and links a fresh empty group
    of the same kind in its place. It works because the parent's link storage was not part of the interrupted write.
    ``lost`` is ``sets``, ``annzarro`` (the sets and the attribution) or ``uns`` (all of ``uns``). The data (X, obs, var,
    ...) is never touched.

    HDF5 can unlink a group only when the group's own storage can still be parsed (it walks it to release what it
    holds). A group damaged beyond that cannot be removed in place: the repair then says so, and with ``copy_to`` writes
    a repaired COPY of the file instead (every other object copied as it is; a full copy, so only on request). Runs under the dataset's gate and lock; refused (PanelSetError ``in_use``, ``cannot_lock``)
    while another program has the file open.
    """
    from . import dataset_panel_sets as ps
    path = str(path)
    if not os.path.isfile(path):
        raise ps.PanelSetError("unsupported_store", f"{path} is not a file.")
    with h5ad_gate.exclusive(path, state_dir):
        state = lock_state(path, state_dir)
        if state == "in_use":
            raise ps._refuse("in_use")
        if state == "undetectable" and not no_lock_check:
            raise ps._refuse("cannot_lock")
        locking = True if state == "free" else "best-effort"
        from . import store_confine
        store_confine.check_h5_path(path)
        try:
            f = h5py.File(path, "r+", locking=locking, driver="sec2")
        except TypeError:
            f = h5py.File(path, "r+", driver="sec2")
        except OSError as exc:
            if "lock" in str(exc).lower():
                raise ps._refuse("in_use") from exc
            raise ps.PanelSetError("unreadable", f"The file cannot be opened: {exc}") from exc
        try:
            try:
                store_confine.verify_h5(f, path)
                checked = True
            except store_confine.StoreEscapeError as exc:
                if not getattr(exc, "unjudged", False):
                    raise
                checked = False                                    # damaged, so not checked to its end: see verify_h5_link
            chain = ("uns", ps.GROUP, ps.SUBTREE, ps.SETS)
            lost = {"uns": "uns", ps.GROUP: "annzarro", ps.SUBTREE: "sets", ps.SETS: "sets"}
            parent = f
            for depth, name in enumerate(chain):
                if not checked:
                    store_confine.verify_h5_link(parent, name)
                if name not in parent:
                    break                                          # nothing there to be damaged
                if _member_reads(parent, name):
                    parent = parent[name]
                    continue
                # Unlink it (the file keeps the unreachable bytes). Parking it under another name would leave a group
                # that anndata, which reads every member of the root, then fails on. Removing the link changes the
                # parent's link storage, which is intact, and the object's own header; a header that is itself
                # damaged cannot be worked around, and is reported.
                saved = _save_header(f, parent, name)
                try:
                    del parent[name]
                except Exception as exc:
                    where = "/".join(chain[:depth + 1])
                    parent = None
                    with contextlib.suppress(Exception):
                        f.close()
                    _restore_header(path, saved)            # the failed release had already counted the link down
                    if copy_to:
                        _copy_around(path, copy_to, chain[:depth + 1])
                        return {"repaired": True, "lost": lost[name], "group": where, "copy": copy_to,
                                "message": f"{where} could not be unlinked in place, so a repaired copy was written to {copy_to}; "
                                           f"{_LOST[lost[name]]}"}
                    raise ps.PanelSetError("repair_failed", f"{where} cannot be removed in place ({exc}). The data is intact. "
                                           "Run the repair again with --copy-to NEW.h5ad to write a repaired copy "
                                           "(a full copy of the file), or copy the data into a new file with anndata.") from exc
                fresh = h5py.Group(h5py.h5g.create(f.id, None))
                for key, value in _DICT.items():
                    fresh.attrs[key] = value
                parent[name] = fresh
                _fsync(f)
                _drop_marker(path, state_dir)
                what = lost[name]
                return {"repaired": True, "lost": what, "group": "/".join(chain[:depth + 1]), "message": _LOST[what]}
            _drop_marker(path, state_dir)
            return {"repaired": False, "lost": None, "group": None, "message": "Nothing to repair: every group on the way to the panel sets reads."}
        finally:
            with contextlib.suppress(Exception):
                f.close()
