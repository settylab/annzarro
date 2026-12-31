"""What a read for a dataset may reach: never the server's own files, and, when the server is set to, only the data folders.

The server's own folders and files (state, cache and configuration: the run directory, grants, the users table, panel
sets, logs) are never dataset content. A local read for a dataset whose final real path lies in one of them is refused,
whatever links point there and whatever ``server.follow_symlinks_outside`` says (``configure``'s ``own_fn``). A data
folder that itself lies inside one of those folders is data. Everything below about links applies besides.

``server.follow_symlinks_outside`` (default true) leaves the readers exactly as they always were: a link in a dataset is
followed wherever it points. Set to false, every local path the server reads for a dataset must resolve (realpath) inside
one of the data folders (``data_dir``, ``allowed_dirs`` and the folders an admin added; ``server.confinement.allowed_roots``
is the one source of truth, handed in by ``configure``). That includes a dataset whose root is a link leading elsewhere.

``Confinement(root).check(key)`` walks a key's path below the store root with one ``lstat`` per component and resolves only
a component that is a link; the walk runs with links followed too, for the own folders, and then looks at every component
every time (a directory swapped for a link is seen at once). Only where there are no own folders to keep (a program that
never configured them) is a directory seen to be no link not looked at again for ``DIR_TTL_S``. ``check_path`` does the same
for a path. ``local_store(path)`` is the one place the server builds a
store over a local directory (zarr 3 ``LocalStore``, zarr 2 ``DirectoryStore``); the raw readers (``string_chunks``,
``moments_cache``, ``fingerprint``) call ``check_path`` before they open a file themselves. A refusal is ``StoreEscapeError``,
a ``PermissionError`` whose text names neither the target nor its size.

Limits: between the check and the open a writer of the folder could swap a component for a link (and a file the walk found
regular for a pipe, which blocks one thread opening it: no content is read). zarr and HDF5 open the files
themselves, so the descriptor cannot be compared with what was judged; only the readers that open a file here do that
(``open_checked``). The folders' owners must be trusted writers.
"""
import glob
import logging
import os
import re
import stat
import sys
import threading
import time
from typing import Any, Callable, Optional, Sequence, Tuple

REFUSAL = "refusing to read outside the data folders"
OWN_REFUSAL = "refusing to read AnnZarro's own files"
EXTERNAL_REFUSAL = "this file links to other files; reading them is off (server.follow_h5ad_external_files)"
UNJUDGEABLE_REFUSAL = "refusing to read a file whose links cannot be judged: cannot tell where this file's links lead"

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_active = False
_follow_h5 = True                   # server.follow_h5ad_external_files: an .h5ad that links to other files may be read (the server sets it)
_roots_fn: Optional[Callable[[], Sequence[str]]] = None
_roots_cache = (0.0, ())
ROOTS_TTL_S = 2.0
_own_fn: Optional[Callable[[], Tuple[Sequence[str], Sequence[str]]]] = None
_own_cache = None                   # (at, _Own)
_verdicts: dict = {}                # real directory -> (until, whether it lies in one of the server's own folders)
_epoch = 0                          # counts configure() calls: a store made before one judges its root again
#: how long a directory found not to be a link is not looked at again (shard reads open many chunks of one directory)
DIR_TTL_S = 2.0
_dirs: dict = {}
_DIRS_MAX = 50000


class StoreEscapeError(PermissionError):
    """A path the server was about to read resolves outside the data folders, or into the server's own folders."""

    own_words = True            # user_error.client_text

    def __init__(self, text: str = REFUSAL):
        super().__init__(text)


def configure(follow_symlinks_outside: bool, roots_fn: Optional[Callable[[], Sequence[str]]],
              own_fn: Optional[Callable[[], Tuple[Sequence[str], Sequence[str]]]] = None,
              *, follow_h5ad_external_files: bool) -> None:
    """Switch the confinement on (``follow_symlinks_outside`` false) and say where the data folders are: ``roots_fn()`` is
    their real paths, asked at most every ``ROOTS_TTL_S`` seconds (an admin may add folders while the server runs).
    ``own_fn()`` is ``(folders, files)`` of the server's own, which no dataset read may reach, confinement on or off.
    ``follow_h5ad_external_files`` (keyword, no default: a caller that forgets it is a TypeError) false: an .h5ad whose walk finds
    an external link, a virtual dataset (any source, the file itself too) or external storage is refused before any data is
    read, and no file it names is opened (only whether one is an own file is asked, by its real path); true judges and
    follows them as always. The server's default is false; a program that never calls this follows them (the command-line tools)."""
    global _active, _follow_h5, _roots_fn, _roots_cache, _own_fn, _own_cache, _epoch, _h5_lists_total
    with _lock:
        _active = not follow_symlinks_outside
        _follow_h5 = bool(follow_h5ad_external_files)
        _roots_fn = roots_fn
        _roots_cache = (0.0, ())
        _own_fn = own_fn
        _own_cache = None
        _epoch += 1
        _dirs.clear()
        _verdicts.clear()
        _H5_SCANNED.clear()
        _H5_LISTS.clear()
        _h5_lists_total = 0
    if own_fn is not None or not follow_symlinks_outside or not follow_h5ad_external_files:
        install_h5_guard()


_left_fn: Optional[Callable[[str], None]] = None


def on_leave(fn: Optional[Callable[[str], None]]) -> None:
    """``fn(root)`` is told the real path of a dataset when a file link in it leads out of it, whoever reads and whether or not the link is
    followed. ``None``: nobody is told."""
    global _left_fn
    _left_fn = fn


def links_of(real: str) -> tuple:
    """The ``(kind, name)`` of every other file that the HDF5 file at ``real`` names (``self``: a virtual source in the file itself)."""
    return _link_list(real)


def active() -> bool:
    return _active


def state() -> tuple:
    """What ``configure`` was last given, for ``restore`` (a test puts the module back as it found it)."""
    return (not _active, _roots_fn, _own_fn, _follow_h5)


def restore(saved: tuple) -> None:
    configure(*saved[:3], follow_h5ad_external_files=saved[3])


def _roots() -> Sequence[str]:
    global _roots_cache
    at, roots = _roots_cache
    now = time.monotonic()
    if roots and now - at < ROOTS_TTL_S:
        return roots
    fn = _roots_fn
    try:
        roots = tuple(os.path.realpath(r) for r in (fn() if fn else ()))
    except Exception:
        roots = ()                                      # fail closed: nothing is inside
    _roots_cache = (now, roots)
    return roots


def inside_data_folders(real: str) -> bool:
    for root in _roots():
        if real == root or real.startswith(root.rstrip(os.sep) + os.sep):
            return True
    return False


def _checking() -> bool:
    """Whether local reads are judged at all: the confinement is on, or there are own folders to keep out."""
    return _active or _own_fn is not None or not _follow_h5


def _fold(path: str) -> str:
    """A file name as macOS and Windows file systems compare it (folders are compared by identity as well)."""
    return path.casefold() if sys.platform in ("darwin", "win32") else path


def _identity(path: str) -> Optional[Tuple[int, int]]:
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return None
    return (st.st_dev, st.st_ino) if st.st_ino else None


class _Own:
    """The server's own folders and files as real paths and as (device, inode), the data folders inside those folders, and the
    own folders that datasets may lie in (``shared``: an own folder that is itself a data folder, or one of ``shared`` inside a
    data folder). Of a shared folder only a dataset is data: a zarr store or an ``.h5ad`` file."""

    def __init__(self, folders, files, data_roots, shared=()):
        folders = [os.path.realpath(f) for f in folders]
        self.folders = {_fold(f) for f in folders}
        files = [os.path.realpath(f) for f in files]
        self.folder_paths, self.file_paths = folders, files
        self.folder_ids = {i for i in map(_identity, folders) if i}
        self.files = [(_fold(os.path.dirname(f)), _fold(os.path.basename(f))) for f in files]
        self.file_ids = {i for i in map(_identity, files) if i}
        self.data = set()
        self.shared = set()
        for root in data_roots:
            if self.is_folder(root):
                self.shared.add(_fold(root))
                continue
            parent = os.path.dirname(root)
            while parent != os.path.dirname(parent):
                if self.is_folder(parent):              # strictly inside an own folder: the whole subtree is data
                    self.data.add(_fold(root))
                    break
                parent = os.path.dirname(parent)
        for folder in map(os.path.realpath, shared):
            if self.is_folder(folder) and any((folder + os.sep).startswith(r.rstrip(os.sep) + os.sep) for r in data_roots):
                self.shared.add(_fold(folder))

    def is_folder(self, real: str) -> bool:
        return _fold(real) in self.folders or (bool(self.folder_ids) and self._has_now(_identity(real), self.folder_ids, self.folder_paths))

    @staticmethod
    def _has_now(identity, ids, paths) -> bool:
        """Whether one of ``paths`` has ``identity``. ``ids`` were taken a moment ago; a file written anew since has another number, and the file
        system may have given the old one to a dataset, so a hit is looked at again."""
        return identity in ids and any(_identity(path) == identity for path in paths)

    def is_file_by_number(self, st: os.stat_result) -> bool:
        """Whether this is one of the own files under another name (a hard link)."""
        return self._has_now((st.st_dev, st.st_ino), self.file_ids, self.file_paths)

    def is_file(self, real: str) -> bool:
        """One of the own files, or what is written beside it: ``<name>.lock``, ``<name>.1``, ``.<name>_….tmp``."""
        if not self.files:
            return False
        folder, name = _fold(os.path.dirname(real)), _fold(os.path.basename(real))
        for own_folder, own in self.files:
            if folder == own_folder and (name == own or name.startswith(own + ".") or name.startswith("." + own.lstrip(".") + "_")):
                return True
        return False


def _own() -> _Own:
    global _own_cache
    cached = _own_cache
    now = time.monotonic()
    if cached is not None and now - cached[0] < ROOTS_TTL_S:
        return cached[1]
    try:
        folders, files, *shared = _own_fn()
        own = _Own(folders, files, _roots(), *shared)
    except Exception:
        logger.exception("Could not name AnnZarro's own folders")
        if cached is None:
            raise StoreEscapeError(OWN_REFUSAL) from None       # fail closed: nothing is read that cannot be judged
        own = cached[1]
    _own_cache = (now, own)
    return own


#: what a directory is: data, AnnZarro's own, or its own but shared with a data folder (datasets may lie directly in it)
_DATA, _OWN, _SHARED = 0, 1, 2
_STORE_MARKERS = (".zgroup", ".zarray", "zarr.json", ".zmetadata")


def _dir_kind(real: str, own: _Own) -> int:
    """The kind of the directory ``real``; the nearest data folder or own folder above it decides, and below a shared folder a
    directory with zarr metadata (a dataset) is data."""
    now = time.monotonic()
    hit = _verdicts.get(real)
    if hit is not None and hit[0] > now:
        return hit[1]
    if _fold(real) in own.data:
        kind = _DATA
    elif own.is_folder(real):
        kind = _SHARED if _fold(real) in own.shared else _OWN
    else:
        parent = os.path.dirname(real)
        kind = _DATA if parent == real else _dir_kind(parent, own)
        if kind == _SHARED and any(os.path.lexists(os.path.join(real, m)) for m in _STORE_MARKERS):
            kind = _DATA
    if len(_verdicts) >= _DIRS_MAX:
        _verdicts.clear()
    _verdicts[real] = (now + DIR_TTL_S, kind)
    return kind


def _dir_is_own(real: str, own: _Own) -> bool:
    return _dir_kind(real, own) != _DATA


def is_own(real: str, st: Optional[os.stat_result] = None) -> bool:
    """Whether the real path ``real`` is one of the server's own files or lies in one of its own folders. ``st`` is its
    stat where the caller has it (else it is taken here)."""
    if _own_fn is None:
        return False
    own = _own()
    if st is None:
        try:
            st = os.stat(real)
        except (OSError, ValueError):
            st = None
    if st is not None and stat.S_ISDIR(st.st_mode):
        return _dir_is_own(real, own)
    if own.is_file(real) or (st is not None and own.is_file_by_number(st)):
        return True
    kind = _dir_kind(os.path.dirname(real), own)
    if kind == _SHARED and real.lower().endswith(".h5ad"):
        return False
    return kind != _DATA


_said: dict = {}


def _refuse_own(path: str) -> StoreEscapeError:
    """The refusal for ``path`` (as the request named it); the log says which, once in a while, and nothing of the target."""
    now = time.monotonic()
    if now - _said.get(path, -60.0) >= 60.0:
        if len(_said) >= 256:
            _said.clear()
        _said[path] = now
        logger.warning("Refused to read %s: it leads into AnnZarro's own files", path)
    return StoreEscapeError(OWN_REFUSAL)


def _refuse_unjudgeable(path: str) -> StoreEscapeError:
    """The refusal for an .h5ad whose links could not be read or followed; the log says which file, once in a while."""
    now = time.monotonic()
    key = ("unjudgeable", path)
    if now - _said.get(key, -60.0) >= 60.0:
        if len(_said) >= 256:
            _said.clear()
        _said[key] = now
        logger.warning("Refused to read %s: it cannot be judged where the file's links lead", path)
    return StoreEscapeError(UNJUDGEABLE_REFUSAL)


def _refuse_external(path: str) -> StoreEscapeError:
    """The refusal for an .h5ad that links to other files while ``server.follow_h5ad_external_files`` is off; the log names the
    file the request named, once in a while, never what it links to."""
    now = time.monotonic()
    key = ("external", path)
    if now - _said.get(key, -60.0) >= 60.0:
        if len(_said) >= 256:
            _said.clear()
        _said[key] = now
        logger.warning("Refused to read %s: it links to other files and server.follow_h5ad_external_files is off", path)
    return StoreEscapeError(EXTERNAL_REFUSAL)


def refusal_in(exc: BaseException) -> Optional[StoreEscapeError]:
    """The StoreEscapeError ``exc`` is, or carries (zarr raises the failures of concurrent reads as a group)."""
    if isinstance(exc, StoreEscapeError):
        return exc
    for inner in getattr(exc, "exceptions", ()):
        found = refusal_in(inner)
        if found is not None:
            return found
    return None


def check_real(path) -> str:
    """The realpath of ``path`` when a dataset read may reach it; else StoreEscapeError."""
    path = os.fspath(path)
    real = os.path.realpath(path)
    if is_own(real):
        raise _refuse_own(path)
    if _active and not inside_data_folders(real):
        raise StoreEscapeError()
    return real


def leads_to_own(path) -> bool:
    """Whether ``path`` resolves into the server's own files (for listings, which show no such entry and enter no such folder;
    an own folder that is also a data folder is listed)."""
    if _own_fn is None:
        return False
    real = os.path.realpath(os.fspath(path))
    if os.path.isdir(real):
        return _dir_kind(real, _own()) == _OWN
    return is_own(real)


def permitted(path) -> bool:
    """False when a dataset read may not reach ``path`` (for stat and listing calls)."""
    if not _checking():
        return True
    try:
        check_real(path)
    except (StoreEscapeError, OSError):
        return False
    return True


class Confinement:
    """The check for one store root: ``check(key)`` for a zarr key, ``check_path(path)`` for a path below the root."""

    def __init__(self, root):
        self.root = os.fspath(root)
        self._root_ok = (-1, 0.0, "", None)     # (epoch, until, the root's real path, its (device, inode))

    def _root_real(self) -> str:
        # the root itself (a link into the own folders, or out of the data folders); decided again as the folders may change
        epoch, until, real, ident = self._root_ok
        now = time.monotonic()
        current = None
        if _own_fn is not None:                      # a root swapped for a link (or another folder) is judged at once
            try:
                st = os.lstat(self.root)
                current = (st.st_dev, st.st_ino, st.st_mode)
                if stat.S_ISLNK(st.st_mode):         # a link root: what it leads to is part of its identity
                    followed = os.stat(self.root)
                    current += (followed.st_dev, followed.st_ino)
            except OSError:
                pass
        if epoch != _epoch or now >= until or current != ident:
            real = check_real(self.root)
            self._root_ok = (_epoch, now + ROOTS_TTL_S, real, current)
        return real

    def check(self, key: str) -> None:
        """Raise StoreEscapeError when a dataset read of the file ``key`` (``/``-separated, below the root) may not happen: it
        resolves into the server's own files, or, with the confinement on, outside the data folders. A key that does not
        exist is fine (the store reports it absent) unless the folder it would be in is one of the server's own. With the
        confinement on, a key that is not a plain relative path (a leading ``/``, ``..``, an empty component, a backslash
        or NUL) is refused."""
        if not _checking():
            return
        real = self._root_real()
        if key == "":
            return
        parts = key.split("/")
        if key.startswith("/") or "\\" in key or "\0" in key or "" in parts or ".." in parts:
            if _active:
                raise StoreEscapeError()
            if "\0" not in key:
                check_real(os.path.join(self.root, key))
            return
        parts = [p for p in parts if p != "."]
        if not parts:
            return
        path, root = self.root, real
        last = len(parts) - 1
        now = time.monotonic()
        for i, part in enumerate(parts):
            path = os.path.join(path, part)
            if i < last:
                # with own folders to keep, every component is looked at every time: a directory swapped for a link is seen
                hit = _dirs.get(path) if _own_fn is None else None
                if hit is not None and hit[0] > now:
                    real = hit[1]                            # a real directory a moment ago (DIR_TTL_S)
                    continue
            try:
                st = os.lstat(path)
            except (FileNotFoundError, NotADirectoryError):
                if _own_fn is not None and _dir_is_own(real, _own()):
                    raise _refuse_own(path) from None
                return
            except OSError:
                if _active:
                    raise StoreEscapeError() from None
                check_real(path)
                return
            if stat.S_ISLNK(st.st_mode):
                if _left_fn is not None and not (os.path.realpath(path) + os.sep).startswith(root.rstrip(os.sep) + os.sep):
                    _left_fn(root)
                if _active:
                    real = check_real(path)                  # confined: every link on the way is judged
                else:
                    real = os.path.realpath(path)            # followed: the final real path is what is judged
                if i < last:
                    continue
                st = None
            else:
                real = os.path.join(real, part)
                if i < last:
                    if stat.S_ISDIR(st.st_mode) and _own_fn is None:
                        if len(_dirs) >= _DIRS_MAX:
                            _dirs.clear()
                        _dirs[path] = (now + DIR_TTL_S, real)
                    continue
            if is_own(real, st):
                raise _refuse_own(path)

    def check_path(self, path) -> None:
        """``check`` for a path below the root (relative to it, or absolute)."""
        if not _checking():
            return
        path = os.fspath(path)
        rel = os.path.relpath(path, self.root) if os.path.isabs(path) else path
        self.check(rel.replace(os.sep, "/"))


def below(root, path) -> bool:
    """Whether ``path``, built from ``root`` and a name the dataset itself gives, is still a path below ``root`` (by its text: links are judged
    where the file is opened)."""
    return os.path.abspath(path).startswith(os.path.abspath(root).rstrip(os.sep) + os.sep)


def open_checked(path, mode: str = "rb", **kwargs):
    """``open(path, mode)`` for a file of a dataset: the path is resolved and judged, the resolved
    path is opened, and then it is resolved again and the descriptor must be the file that resolves now (device and inode), so
    a component swapped for a link between the judgment and the open is refused (the file is closed before anything is read or
    written)."""
    if not _checking():
        return open(path, mode, **kwargs)
    real = check_real(path)
    fh = open(real, mode, **kwargs)
    try:
        again = check_real(real)
        a, b = os.fstat(fh.fileno()), os.stat(again)
        if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
            raise StoreEscapeError()
    except BaseException:
        fh.close()
        raise
    return fh


#: a file whose ctime is this close to now is "racy": a rewrite in the same timestamp tick would leave its (mtime, ctime, size)
#: unchanged on a file system with coarse times (a network mount), so its clean scan is not remembered
RACY_NS = 5_000_000_000
_H5_SCANNED: dict = {}
_H5_SCANNED_MAX = 256


#: the links of each HDF5 file seen, by the identity (device, inode, mtime, ctime, size) of the file as it was OPENED: the tuple of
#: (kind, name) its objects hold. A file's links cannot change without changing that identity (ctime cannot be set back), so a
#: file's object tree is read once however often it is judged; where the names lead is resolved again at every judgment, as
#: that can change without the file. Not remembered: a file changed within ``RACY_NS``, one whose descriptor is not known, a
#: list of more than ``_H5_LIST_MAX`` links. Bounded in files and in total links; cleared when full (the files are read again).
_H5_LISTS: dict = {}
_H5_LISTS_MAX = 4096
_H5_LIST_MAX = 4096
_H5_LISTS_TOTAL_MAX = 65536
_h5_lists_total = 0


#: h5py returns at most 256 bytes of an external-storage name (``get_external``); a name that long may have been cut
_H5_EXTERNAL_NAME_MAX = 255


class _Unjudgeable(Exception):
    """A link of an HDF5 file whose name could not be read: what it leads to cannot be judged, so the file is refused."""


def _dataset_refs(dataset):
    """``(kind, name)`` of the files a dataset (an HDF5 ``DatasetID``) is stored in or built from: external storage and virtual
    sources. A name that cannot be read, or an external-storage name h5py may have cut, raises ``_Unjudgeable``."""
    import h5py
    try:
        plist = dataset.get_create_plist()
        for i in range(plist.get_external_count()):
            stored = plist.get_external(i)[0]
            if len(stored) >= _H5_EXTERNAL_NAME_MAX:
                raise _Unjudgeable()               # h5py gives at most 256 bytes of it, HDF5 uses all of it
            yield "storage", os.fsdecode(stored)
        if plist.get_layout() == h5py.h5d.VIRTUAL:
            for i in range(plist.get_virtual_count()):
                source = plist.get_virtual_filename(i)
                yield ("self" if source == "." else "virtual"), source
    except _Unjudgeable:
        raise
    except Exception as exc:
        raise _Unjudgeable() from exc


def _referenced_objects(obj, followed: set):
    """The objects the attributes of an HDF5 object (a low-level id) refer to. A reference of ``categories`` that cannot be followed cannot be
    judged (``_Unjudgeable``); one of another attribute that leads to nothing, or of a kind h5py cannot read, is passed over.
    ``followed``: the values already followed in this file, which are not followed again (HDF5 can store one attribute once for many
    objects); a set for each file, since the same bytes are another object in another one."""
    import h5py
    import numpy as np
    names = []
    try:
        h5py.h5a.iterate(obj, names.append)
    except Exception as exc:
        raise _Unjudgeable() from exc
    for name in names:                      # by name: opening by number counts through all the attributes each time
        strict = True
        try:
            attr = h5py.h5a.open(obj, name)
            strict = attr.name == b"categories"
            kind = attr.get_type()
            if not isinstance(kind, h5py.h5t.TypeReferenceID) or attr.get_space().get_simple_extent_type() == h5py.h5s.NULL:
                continue
            region = kind.equal(h5py.h5t.STD_REF_DSETREG)
            stored = np.zeros(attr.shape, dtype=f"V{kind.get_size()}")
            attr.read(stored, mtype=kind)
            stored = (strict, region, stored.tobytes())      # the same bytes lead elsewhere as the other kind
            if stored in followed:
                continue
            values = np.empty(attr.shape, dtype=h5py.regionref_dtype if region else h5py.ref_dtype)
            attr.read(values)
            followed.add(stored)                             # only what could be read
        except Exception as exc:
            if strict:
                raise _Unjudgeable() from exc
            continue
        for ref in values.reshape(-1):
            if ref:
                try:
                    target = h5py.h5r.dereference(ref, obj)
                    h5py.h5o.get_info(target)
                except Exception as exc:
                    if strict:
                        raise _Unjudgeable() from exc
                    continue
                yield target


def _h5_refs(handle, tolerant: bool):
    """``(kind, file name)`` of every link to another file an HDF5 handle holds: an external link (``"link"``), an
    external-storage dataset (``"storage"``) or a virtual-dataset source (``"virtual"``). Walks the groups and datasets by hard
    link and by object reference (an attribute that refers to an object, as a legacy categorical does), once each, with HDF5's
    own calls (names as bytes, so a name that is not UTF-8 is read as HDF5 reads it); reads no data. anndata writes none of them.
    A failure to read a link's NAME or to follow a reference raises ``_Unjudgeable`` (fail closed, links followed or not: HDF5 may
    follow what this cannot read). ``tolerant``: a member object HDF5 cannot OPEN is passed over, since HDF5 cannot follow it
    either."""
    import h5py
    seen, followed = set(), set()
    stack = [h5py.h5o.open(handle.id, b"/")]
    while stack:
        obj = stack.pop()
        if isinstance(obj, h5py.h5g.GroupID):
            try:
                names = []
                obj.links.iterate(names.append)
            except Exception as exc:
                raise _Unjudgeable() from exc
            for name in names:
                try:
                    kind = obj.links.get_info(name).type
                    if kind == h5py.h5l.TYPE_EXTERNAL:
                        yield "link", os.fsdecode(obj.links.get_val(name)[0])
                        continue
                    if kind != h5py.h5l.TYPE_HARD:
                        continue
                except Exception as exc:
                    raise _Unjudgeable() from exc
                try:
                    member = h5py.h5o.open(obj, name)
                    addr = h5py.h5o.get_info(member).addr
                except Exception:
                    if not tolerant:
                        raise
                    continue
                if addr not in seen:
                    seen.add(addr)
                    stack.append(member)
        elif isinstance(obj, h5py.h5d.DatasetID):
            yield from _dataset_refs(obj)
        for target in _referenced_objects(obj, followed):
            try:
                addr = h5py.h5o.get_info(target).addr
            except Exception as exc:
                raise _Unjudgeable() from exc
            if addr not in seen:
                seen.add(addr)
                stack.append(target)


_H5_PREFIXES = {"link": "HDF5_EXT_PREFIX", "virtual": "HDF5_VDS_PREFIX", "storage": "HDF5_EXTFILE_PREFIX"}
_PRINTF_BLOCK = re.compile(r"%\d*b")


def _h5_holder(holder: str) -> str:
    """The name HDF5 knows the file by, with its directory resolved as the kernel resolves it: where a relative name in the file is
    looked for beside it. HDF5 builds the directory from the name the file was opened with (cwd joined to it), links in it
    unresolved and ``..`` left for the kernel, so the directory is resolved physically here and the file's own name is kept
    (a link to a file: the names in the file are looked for beside the LINK)."""
    holder = os.fspath(holder)
    cwd = None if os.path.isabs(holder) else _cwd()
    joined = holder if cwd is None else os.path.join(cwd, holder)
    return os.path.join(os.path.realpath(os.path.dirname(joined)), os.path.basename(joined))


def _cwd():
    """The working directory, or None when it is gone (a server started in a folder since removed): HDF5 finds nothing by a
    relative name there either."""
    try:
        return os.getcwd()
    except OSError:
        return None


def _h5_targets(kind: str, name, holder: str):
    """The files that exist where HDF5 may look for ``name``, named in the file ``holder`` (as HDF5 opened it): a place for each way
    HDF5 resolves a name, and for a relative name the working directory too: the prefix variable of the kind (``HDF5_EXT_PREFIX``
    for external links, ``HDF5_VDS_PREFIX`` for virtual sources, ``HDF5_EXTFILE_PREFIX`` for external storage; ``${ORIGIN}`` is
    the directory of the holder), the directory beside the holder (as it was opened and where it really is), the name as it is
    (absolute, or from the working directory). An absolute name is also looked for by its last part beside the holder. The
    readers set no prefix property of their own. A virtual source is a printf pattern: ``%b`` is any block number (taken as
    ``*``), ``%%`` a percent sign; the pattern is the stored name only, the directories it is joined to are literal."""
    name = os.fsdecode(name)
    beside = {os.path.dirname(_h5_holder(holder)), os.path.dirname(os.path.realpath(holder))}
    cwd = _cwd()
    bases = [*beside] + ([cwd] if cwd else [])
    value = os.environ.get(_H5_PREFIXES[kind], "")
    for entry in dict.fromkeys([value, *value.split(os.pathsep)]):      # HDF5 reads the value whole or in parts, by kind
        if entry:
            bases += [entry] + [entry.replace("${ORIGIN}", b) for b in beside]   # as it stands (read literally), and substituted
            if entry.startswith("${ORIGIN}"):                                    # HDF5 substitutes the first, at the start, only
                bases += [b + entry[len("${ORIGIN}"):] for b in beside]
    bases = [b for b in dict.fromkeys(bases) if cwd or os.path.isabs(b)]
    absolute = os.path.isabs(name)
    printf = kind == "virtual" and bool(_PRINTF_BLOCK.search(name))
    forms = [name]
    if kind == "virtual" and not printf and "%%" in name:
        forms.append(name.replace("%%", "%"))

    def pattern(text):
        return "*".join(glob.escape(piece.replace("%%", "%")) for piece in _PRINTF_BLOCK.split(text))
    for form in forms:
        for base, rel in ([(None, form)] + [(b, os.path.basename(form)) for b in bases]) if absolute else [(b, form) for b in bases]:
            if printf:
                text = pattern(rel)
                yield from glob.iglob(text if base is None else os.path.join(glob.escape(base), text))
            else:
                place = rel if base is None else os.path.join(base, rel)
                if os.path.exists(place):
                    yield place


def _open_h5(real: str):
    """The HDF5 file at ``real`` open for reading, or None when it is not an HDF5 file. HDF5 refuses to open a file that is open
    already here with another locking setting (AnnZarro's own readers hold it with the default, ``None``), so all three are tried;
    a file that has HDF5's signature and still cannot be opened cannot be judged (``_Unjudgeable``): HDF5 may open it later."""
    import h5py
    for locking in (False, True, None):
        try:
            return h5py.File(real, "r", locking=locking, driver="sec2")
        except (OSError, ValueError, TypeError):
            continue
    try:
        is_hdf5 = bool(h5py.h5f.is_hdf5(os.fsencode(real)))
    except Exception:
        is_hdf5 = True                                   # not told apart: judged as if it were
    if is_hdf5:
        raise _Unjudgeable()
    return None


def _link_list(real: str, handle=None, ident=None):
    """The ``(kind, name)`` links of the HDF5 file at the real path ``real``, each once. ``handle``: the file already open
    here, with ``ident`` its identity as opened (None when its descriptor is not known: then nothing is remembered). Else the
    file is looked up by its identity and, if unknown, opened (only a regular file: a pipe or a device is not read), and
    remembered under the identity of the file that was OPENED, not of what the path named before. A file that is gone, is not
    a regular file or is not HDF5 has none."""
    global _h5_lists_total
    import h5py
    if handle is None:
        try:
            st = os.stat(real)
        except OSError:
            return ()
        if not stat.S_ISREG(st.st_mode):
            return ()
        hit = _H5_LISTS.get((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size))
        if hit is not None:
            return hit
        handle = _open_h5(real)
        if handle is None:
            return ()                                    # not an HDF5 file
        opened = handle
        try:
            got = os.fstat(handle.id.get_vfd_handle())
            ident = (got.st_dev, got.st_ino, got.st_mtime_ns, got.st_ctime_ns, got.st_size)
        except Exception:
            ident = None
    else:
        opened = None
        hit = _H5_LISTS.get(ident) if ident is not None else None
        if hit is not None:
            return hit
    try:
        refs = tuple(dict.fromkeys(_h5_refs(handle, tolerant=not _active)))
    finally:
        if opened is not None:
            opened.close()
    if ident is not None and len(refs) <= _H5_LIST_MAX and abs(time.time_ns() - ident[3]) >= RACY_NS:
        with _lock:
            if len(_H5_LISTS) >= _H5_LISTS_MAX or _h5_lists_total + len(refs) > _H5_LISTS_TOTAL_MAX:
                _H5_LISTS.clear()
                _h5_lists_total = 0
            _H5_LISTS[ident] = refs
            _h5_lists_total += len(refs)
    return refs


def _expand(kind: str, name, holder: str, seen: set, queue: list) -> bool:
    """Look where HDF5 may find the file ``name`` (of ``kind``), named in ``holder``: True when one is an own file; a file to be
    walked in turn (not external storage, which is raw bytes) is put on ``queue`` unless seen under that directory."""
    if kind == "self":
        return False                              # a virtual source in the file itself leads nowhere else
    for target in _h5_targets(kind, name, holder):
        found = os.path.realpath(target)
        if is_own(found):
            return True
        if kind == "storage":
            continue
        named = _h5_holder(target)
        key = (found, os.path.dirname(named))
        if key in seen:
            continue
        seen.add(key)
        _h5_scope_add(found)                      # a file the readers may reach by a link: their reads of it are judged too
        queue.append((found, named, None, None))
    return False


def _walk_files(queue: list, seen: set) -> bool:
    """Walk the files on ``queue`` (and the files their links lead to): True when anything leads to an own file."""
    while queue:
        real, holder, current, identity = queue.pop()
        for kind, name in _link_list(real, current, identity):
            if _expand(kind, name, holder, seen, queue):
                return True
    return False


def _leads_to_own_directly(refs, holder: str) -> bool:
    """With the links not followed: whether a name the file holds leads to one of the server's own files, asked of the real
    path of each place HDF5 may find it (a stat, nothing is opened or read). A file the first one leads to is not looked at:
    the file is refused whatever it holds, so only the direct links are asked."""
    for kind, name in refs:
        if kind != "self":
            for target in _h5_targets(kind, name, holder):
                if is_own(os.path.realpath(target)):
                    return True
    return False


def _h5_leads(handle, path: str, ident=None):
    """``(whether the file links to another file, whether anything it leads to is one of the server's own files)``. Every file it
    leads to is walked in turn (a link may hop), none left unjudged, each as HDF5 would open it: the names in a linked file are
    looked for beside the name HDF5 opened it with. Each file's links come from ``_link_list`` (read once, then remembered);
    where they lead is looked at again each time. A file seen again under another directory is walked again: its names resolve
    differently."""
    top = os.path.realpath(path)
    start = _h5_holder(path)
    seen = {(top, os.path.dirname(start))}
    refs = _link_list(top, handle, ident)
    if not _follow_h5:
        return bool(refs), _leads_to_own_directly(refs, start)
    queue = []
    for kind, name in refs:
        if _expand(kind, name, start, seen, queue):
            return True, True
    return any(kind != "self" or not _follow_h5 for kind, _ in refs), _walk_files(queue, seen)


def check_h5_dataset(dataset) -> None:
    """Before a reader gets an HDF5 dataset: if it is stored in other files (external storage) or built from them (a virtual
    dataset), what those names lead to is judged now, as HDF5 would open them, hops included; an own file refuses it. This is the
    one place that judges what is READ, whatever path led to the dataset (a link, a name, an object reference no walk of the
    links would meet). With the confinement on, such a dataset is refused unless it has no such names. An ordinary dataset costs
    one property-list read."""
    if not _checking():
        return
    import h5py
    holder = None
    try:
        refs = tuple(dict.fromkeys(_dataset_refs(dataset.id)))
        if _follow_h5:
            refs = tuple(r for r in refs if r[0] != "self")      # a source in the file itself leads nowhere else
        if not refs:
            return
        holder = os.fsdecode(h5py.h5f.get_name(dataset.id))
        if _follow_h5:
            seen, queue = set(), []
            for kind, name in refs:
                if _expand(kind, name, holder, seen, queue):
                    raise _refuse_own(holder)
            if _walk_files(queue, seen):
                raise _refuse_own(holder)
        elif _leads_to_own_directly(refs, holder):
            raise _refuse_own(holder)
    except StoreEscapeError:
        raise
    except Exception:
        raise (StoreEscapeError() if _active else _refuse_unjudgeable(holder or "an .h5ad file")) from None
    if _active:
        raise StoreEscapeError()
    if not _follow_h5:
        raise _refuse_external(holder)


def install_h5_guard() -> None:
    """Make every h5py dataset object that is made judge the dataset first (``check_h5_dataset``), once for the process: the one
    place all of them pass (``Group[name]``, ``get``, ``values``, ``items``, ``visititems``, a dimension scale, a reference). It
    judges only a dataset whose file the readers opened or reached (``check_h5_path``, ``verify_h5``, the walk of the links; the file
    is told by its descriptor, a file that cannot be told is judged), so h5py used for anything else in the same interpreter,
    on files opened with a driver that shows a descriptor (h5py's default), is untouched, and only when the checks are on. It judges a dataset's OWN names
    (external storage, virtual sources), not the file that holds it: a dataset in an own HDF5 file is stopped by the walk of the
    links, which meets every external link. Idempotent, and put back if something removed it."""
    import h5py
    with _lock:
        if getattr(h5py.Dataset.__init__, "_annzarro_guard", False):
            return
        original = h5py.Dataset.__init__

        def guarded(self, *args, **kwargs):
            original(self, *args, **kwargs)
            if _checking() and _h5_in_scope(self):
                check_h5_dataset(self)
        guarded._annzarro_guard = True
        guarded.__wrapped__ = original
        h5py.Dataset.__init__ = guarded


#: the files the readers open, and the files their links lead to, by (device, inode): the guard on datasets (``install_h5_guard``)
#: judges a dataset only when its file is one of them, so h5py used for anything else in the same process is untouched (for files
#: opened with a driver that shows a descriptor; a file that cannot be told is judged). Oldest forgotten first at
#: ``_H5_SCOPE_MAX`` files; an inode number reused by an unrelated file is judged too, which fails closed.
_H5_SCOPE: dict = {}
_H5_SCOPE_MAX = 65536


def _h5_scope_add(real: str) -> None:
    try:
        st = os.stat(real)
    except OSError:
        return
    _h5_scope_key((st.st_dev, st.st_ino))


def _h5_scope_key(key: tuple) -> None:
    with _lock:
        if key in _H5_SCOPE:
            return
        if len(_H5_SCOPE) >= _H5_SCOPE_MAX:
            _H5_SCOPE.pop(next(iter(_H5_SCOPE)))
        _H5_SCOPE[key] = True


def _h5_in_scope(dataset) -> bool:
    """Whether the file holding ``dataset`` is one the readers opened or reached: the file that was OPENED (its descriptor), not
    a name given to a file since. A file that cannot be told (a driver without a descriptor, an in-memory file) is judged."""
    import h5py
    try:
        st = os.fstat(h5py.h5i.get_file_id(dataset.id).get_vfd_handle())
    except Exception:
        return True
    return (st.st_dev, st.st_ino) in _H5_SCOPE


def check_h5_path(path) -> None:
    """Before an h5ad file is opened: it must be a file a dataset read may reach. The file is then one the readers opened: the guard
    on the datasets they get from it (``install_h5_guard``) applies to it."""
    if _checking():
        _h5_scope_add(check_real(path))


def _stat(path):
    return os.stat(path)


def _unjudged(path) -> StoreEscapeError:
    """The refusal of a file that could not be judged to its end, no forbidden link met: the repair of a damaged file goes on after it, by
    ``verify_h5_link``. (Made here: held by the function that raises it, it would keep that function's HDF5 objects open.)"""
    refused = StoreEscapeError() if _active else _refuse_unjudgeable(os.fspath(path))
    refused.unjudged = True
    return refused


def verify_h5(handle, path) -> None:
    """After an h5ad file is opened: the handle is the file that was judged (device and inode, where the HDF5 driver shows a
    descriptor) and no link of the file (external link, external-storage dataset, virtual-dataset source), nor any link of a file
    it leads to, leads into the server's own files. With the confinement on, a file that holds any link to another file is refused,
    since following one would need every place HDF5 may look judged. A link whose name cannot be read refuses the file, links
    followed or not. A file with no link is remembered by the identity of the opened file (device, inode, mtime, ctime, size;
    ctime cannot be set back), so a changed file is scanned again; a file changed within the last few seconds is not remembered
    at all, because on a file system with coarse timestamps a rewrite in the same tick would look unchanged; nothing is remembered
    for a driver that shows no descriptor."""
    if not _checking():
        return
    real = check_real(path)
    st = _stat(real)
    try:
        fd = handle.id.get_vfd_handle()
        got = os.fstat(fd)
    except Exception:
        got = None                       # a driver without a descriptor: the judgment before the open stands
    if got is not None and (got.st_dev, got.st_ino) != (st.st_dev, st.st_ino):
        raise StoreEscapeError() if _active else _refuse_unjudgeable(os.fspath(path))
    ident = None if got is None else (got.st_dev, got.st_ino, got.st_mtime_ns, got.st_ctime_ns, got.st_size)
    if got is not None:
        _h5_scope_key((got.st_dev, got.st_ino))          # the file that was opened is one the readers opened
    if ident is not None and ident in _H5_SCANNED:
        return
    try:
        linked, own = _h5_leads(handle, os.fspath(path), ident)
    except Exception:
        raise _unjudged(path) from None
    if own:
        raise _refuse_own(os.fspath(path))
    if linked:
        if _active:
            raise StoreEscapeError()
        if not _follow_h5:
            raise _refuse_external(os.fspath(path))
        return                           # what a link leads to can change without this file changing: judged at every open
    if ident is None or abs(time.time_ns() - ident[3]) < RACY_NS:      # no descriptor, or racy: scanned again on the next open
        return
    if len(_H5_SCANNED) >= _H5_SCANNED_MAX:
        _H5_SCANNED.clear()
    _H5_SCANNED[ident] = True


def verify_h5_link(group, name: str) -> None:
    """For the repair of a file too damaged for ``verify_h5`` to get to its end: the member ``name`` of ``group`` is in the group itself,
    or it is refused. Looks at the link only and opens nothing."""
    import h5py
    links = group.id.links
    if links.exists(name.encode()) and links.get_info(name.encode()).type != h5py.h5l.TYPE_HARD:
        raise StoreEscapeError()


_ZARR3_STORE = None


def _zarr3_class():
    """``LocalStore`` that checks every key it reads or writes (made once; zarr 3 only)."""
    global _ZARR3_STORE
    if _ZARR3_STORE is not None:
        return _ZARR3_STORE
    from zarr.storage import LocalStore

    class ConfinedLocalStore(LocalStore):
        def __init__(self, root, *args, **kwargs):
            super().__init__(root, *args, **kwargs)
            self._confine = Confinement(root)

        async def get(self, key, *args, **kwargs):
            self._confine.check(key)
            return await super().get(key, *args, **kwargs)

        async def get_partial_values(self, prototype, key_ranges, *args, **kwargs):
            key_ranges = list(key_ranges)
            for key in dict.fromkeys(key for key, _ in key_ranges):
                self._confine.check(key)
            return await super().get_partial_values(prototype, key_ranges, *args, **kwargs)

        def get_sync(self, key, *args, **kwargs):
            self._confine.check(key)
            return super().get_sync(key, *args, **kwargs)

        async def getsize(self, key):
            self._confine.check(key)
            return await super().getsize(key)

        async def exists(self, key):
            self._confine.check(key)
            return await super().exists(key)

        async def get_ranges(self, key, *args, **kwargs):
            self._confine.check(key)                      # here, not in the group the concurrent reads raise
            async for batch in super().get_ranges(key, *args, **kwargs):
                yield batch

        def list_dir(self, prefix):
            self._confine.check(prefix.rstrip("/"))
            return super().list_dir(prefix)

        def list_prefix(self, prefix):
            self._confine.check(prefix.rstrip("/"))
            return super().list_prefix(prefix)

        async def set(self, key, value):
            self._confine.check(key)
            return await super().set(key, value)

        async def set_if_not_exists(self, key, value):
            self._confine.check(key)
            return await super().set_if_not_exists(key, value)

        async def delete(self, key):
            self._confine.check(key)
            return await super().delete(key)

        def set_sync(self, key, value):
            self._confine.check(key)
            return super().set_sync(key, value)

        def delete_sync(self, key):
            self._confine.check(key)
            return super().delete_sync(key)

    _ZARR3_STORE = ConfinedLocalStore
    return _ZARR3_STORE


_ZARR2_STORE = None


def _zarr2_class():
    """``DirectoryStore`` that checks every key it reads or writes (made once; zarr 2 only)."""
    global _ZARR2_STORE
    if _ZARR2_STORE is not None:
        return _ZARR2_STORE
    from zarr.storage import DirectoryStore

    class ConfinedDirectoryStore(DirectoryStore):
        def __init__(self, path, *args, **kwargs):
            super().__init__(path, *args, **kwargs)
            self._confine = Confinement(path)

        def __getitem__(self, key):
            self._confine.check(key)
            return super().__getitem__(key)

        def __setitem__(self, key, value):
            self._confine.check(key)
            return super().__setitem__(key, value)

        def __delitem__(self, key):
            self._confine.check(key)
            return super().__delitem__(key)

        def __contains__(self, key):
            self._confine.check(key)
            return super().__contains__(key)

        def listdir(self, path=""):
            self._confine.check(path.strip("/"))
            return super().listdir(path)

        def getsize(self, path=None):
            self._confine.check((path or "").strip("/"))
            return super().getsize(path)

    _ZARR2_STORE = ConfinedDirectoryStore
    return _ZARR2_STORE


def _zarr3() -> bool:
    import zarr
    return int(zarr.__version__.split(".")[0]) >= 3


def store_class():
    """The local store class to build on: the checking subclass in a server (own folders, and the confinement when on); zarr's
    own (``LocalStore``, ``DirectoryStore``) where nothing is checked, as in the command-line tools."""
    if _zarr3():
        if not _checking():
            from zarr.storage import LocalStore
            return LocalStore
        return _zarr3_class()
    if not _checking():
        from zarr.storage import DirectoryStore
        return DirectoryStore
    return _zarr2_class()


def local_store(path, read_only: bool = True) -> Any:
    """A store over the local directory ``path`` that refuses a key a dataset read may not reach (zarr's own store where nothing
    is checked)."""
    cls = store_class()
    return cls(str(path), read_only=read_only) if _zarr3() else cls(str(path))


def store_arg(path, read_only: bool = True) -> Any:
    """What to hand ``zarr.open_group`` for the local store at ``path``: the plain path where nothing is checked (zarr builds
    its own store), else the checking store."""
    return local_store(path, read_only) if _checking() else str(path)


def open_array(root, array_dir: Optional[str] = None):
    """The zarr array at ``array_dir`` (default: ``root`` itself) of the store at ``root``, read-only, confined to ``root``."""
    import zarr
    if not _checking():
        return zarr.open_array(os.fspath(array_dir if array_dir is not None else root), mode="r")
    store = local_store(root)
    rel = "" if array_dir is None else os.path.relpath(os.fspath(array_dir), os.fspath(root)).replace(os.sep, "/")
    if rel in ("", "."):
        return zarr.open_array(store=store, mode="r")
    return zarr.open_array(store=store, path=rel, mode="r")
