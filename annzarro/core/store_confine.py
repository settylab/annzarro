"""Keep a local zarr store's reads (and an h5ad file's) inside the data folders, when the server is set to.

``server.follow_symlinks_outside`` (default true) leaves the readers exactly as they always were: a link in a dataset is
followed wherever it points. Set to false, every local path the server reads for a dataset must resolve (realpath) inside
one of the data folders (``data_dir``, ``allowed_dirs`` and the folders an admin added; ``server.confinement.allowed_roots``
is the one source of truth, handed in by ``configure``). That includes a dataset whose root is a link leading elsewhere.

``Confinement(root).check(key)`` walks a key's path below the store root with one ``lstat`` per component and resolves only
a component that is a link; ``check_path`` does the same for a path. ``local_store(path)`` is the one place the server builds a
store over a local directory (zarr 3 ``LocalStore``, zarr 2 ``DirectoryStore``); the raw readers (``string_chunks``,
``moments_cache``, ``fingerprint``) call ``check_path`` before they open a file themselves. A refusal is ``StoreEscapeError``,
a ``PermissionError`` whose text names neither the target nor its size.

Limits: between the check and the open a writer of the folder could swap a component for a link. zarr and HDF5 open the files
themselves, so the descriptor cannot be compared with what was judged; only the readers that open a file here do that
(``open_checked``). The folders' owners must be trusted writers.
"""
import os
import stat
import threading
import time
from typing import Any, Callable, Optional, Sequence

from annzarro.utils.real_place import real_place

REFUSAL = "refusing to read outside the data folders"
NOT_TOLD = "not read: where this file lies could not be told"

_lock = threading.Lock()
_active = False
_roots_fn: Optional[Callable[[], Sequence[str]]] = None
_roots_cache = (0.0, ())
ROOTS_TTL_S = 2.0
#: how long a directory found not to be a link is not looked at again (shard reads open many chunks of one directory)
DIR_TTL_S = 2.0
_dirs: dict = {}
_DIRS_MAX = 50000


class StoreEscapeError(PermissionError):
    """A path the server was about to read resolves outside the data folders."""

    own_words = True            # user_error.client_text

    def __init__(self, words=REFUSAL):
        super().__init__(words)


class SomeRoots(tuple):
    """What ``roots_fn`` gives while the place of one data folder cannot be told: it counts for this once and is not kept."""


def configure(follow_symlinks_outside: bool, roots_fn: Optional[Callable[[], Sequence[str]]]) -> None:
    """Switch the confinement on (``follow_symlinks_outside`` false) and say where the data folders are: ``roots_fn()`` is
    their real paths, asked at most every ``ROOTS_TTL_S`` seconds (an admin may add folders while the server runs)."""
    global _active, _roots_fn, _roots_cache
    with _lock:
        _active = not follow_symlinks_outside
        _roots_fn = roots_fn
        _roots_cache = (0.0, ())
        _dirs.clear()
        _H5_SCANNED.clear()


def active() -> bool:
    return _active


def _roots() -> Sequence[str]:
    global _roots_cache
    at, roots = _roots_cache
    now = time.monotonic()
    if roots and now - at < ROOTS_TTL_S:
        return roots
    fn = _roots_fn
    try:
        found = fn() if fn else ()
        now = 0.0 if isinstance(found, SomeRoots) else now
        roots = tuple(os.fspath(r) for r in found)      # real paths: not looked at here again, one of them may lie on a disk that is silent
    except Exception:
        roots = ()                                      # fail closed: nothing is inside
    _roots_cache = (now, roots)
    return roots


def inside_data_folders(real: str) -> bool:
    for root in _roots():
        if real == root or real.startswith(root.rstrip(os.sep) + os.sep):
            return True
    return False


def check_real(path) -> str:
    """The realpath of ``path`` when the confinement is off or it lies inside the data folders; else StoreEscapeError.
    With the confinement on, a path whose place cannot be told counts as outside."""
    if not _active:
        return os.path.realpath(os.fspath(path))
    try:
        real = real_place(path)
    except OSError as exc:
        raise StoreEscapeError(NOT_TOLD) from exc
    if not inside_data_folders(real):
        raise StoreEscapeError()
    return real


def permitted(path) -> bool:
    """False when the confinement is on and ``path`` resolves outside the data folders (for stat and listing calls)."""
    if not _active:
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
        self._root_ok_for = None

    def _root_ok(self) -> None:
        # the root itself (a link out of the data folders is refused too); decided again when the folders change
        _roots()
        stamp = _roots_cache[0]
        if self._root_ok_for == stamp and stamp:
            return
        check_real(self.root)
        self._root_ok_for = _roots_cache[0]

    def check(self, key: str) -> None:
        """Raise StoreEscapeError when, with the confinement on, the file ``key`` (``/``-separated, below the root) resolves
        outside the data folders. A key that does not exist is fine: the store reports it absent. A key that is not a plain
        relative path (a leading ``/``, ``..``, an empty component, a backslash or NUL) is refused."""
        if not _active:
            return
        self._root_ok()
        if key == "":
            return
        parts = key.split("/")
        if key.startswith("/") or "\\" in key or "\0" in key or "" in parts or ".." in parts:
            raise StoreEscapeError()
        parts = [p for p in parts if p != "."]
        path = self.root
        last = len(parts) - 1
        now = time.monotonic()
        for i, part in enumerate(parts):
            path = os.path.join(path, part)
            if i < last and _dirs.get(path, 0.0) > now:
                continue                                     # a real directory a moment ago (DIR_TTL_S)
            try:
                mode = os.lstat(path).st_mode
            except (FileNotFoundError, NotADirectoryError):
                return
            except OSError:
                raise StoreEscapeError() from None
            if stat.S_ISLNK(mode):
                check_real(path)
            elif i < last and stat.S_ISDIR(mode):
                if len(_dirs) >= _DIRS_MAX:
                    _dirs.clear()
                _dirs[path] = now + DIR_TTL_S

    def check_path(self, path) -> None:
        """``check`` for a path below the root (relative to it, or absolute)."""
        if not _active:
            return
        path = os.fspath(path)
        rel = os.path.relpath(path, self.root) if os.path.isabs(path) else path
        self.check(rel.replace(os.sep, "/"))


def below(root, path) -> bool:
    """Whether ``path``, built from ``root`` and a name the dataset itself gives, is still a path below ``root`` (by its text: links are judged
    where the file is opened)."""
    return os.path.abspath(path).startswith(os.path.abspath(root).rstrip(os.sep) + os.sep)


def open_checked(path, mode: str = "rb"):
    """``open(path, mode)`` for a file read or written with the confinement on: the path is resolved and judged, the resolved
    path is opened, and then it is resolved again and the descriptor must be the file that resolves now (device and inode), so
    a component swapped for a link between the judgment and the open is refused (the file is closed before anything is read or
    written)."""
    if not _active:
        return open(path, mode)
    real = check_real(path)
    fh = open(real, mode)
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


def _h5_referenced(obj, followed: set):
    """The objects that the attributes of an HDF5 object (a low-level id) refer to. A reference that leads to nothing, or of a kind h5py
    cannot read, is passed over: a reader cannot follow it either. ``followed``: the values already met in this file, which are not
    followed again (HDF5 can store one attribute once for many objects)."""
    import h5py
    import numpy as np
    names = []
    h5py.h5a.iterate(obj, names.append)
    for name in names:                      # by name: opening by number counts through all the attributes each time
        attr = h5py.h5a.open(obj, name)
        kind = attr.get_type()
        if not isinstance(kind, h5py.h5t.TypeReferenceID) or attr.get_space().get_simple_extent_type() == h5py.h5s.NULL:
            continue
        if kind.equal(h5py.h5t.STD_REF_OBJ):
            dtype = h5py.ref_dtype
        elif kind.equal(h5py.h5t.STD_REF_DSETREG):
            dtype = h5py.regionref_dtype
        else:
            continue
        stored = np.zeros(attr.shape, dtype=f"V{kind.get_size()}")
        attr.read(stored, mtype=kind)
        stored = (dtype is h5py.regionref_dtype, stored.tobytes())      # the same bytes lead elsewhere as the other kind
        if stored in followed:
            continue
        followed.add(stored)
        values = np.empty(attr.shape, dtype=dtype)
        attr.read(values)
        for ref in values.reshape(-1):
            if ref:
                try:
                    target = h5py.h5r.dereference(ref, obj)
                except Exception:
                    continue
                if target is not None:
                    yield target


def _h5_has_refs(handle) -> bool:
    """Whether an HDF5 handle holds any link to another file: an external link, an external-storage dataset or a virtual-dataset
    source. Walks every object a reader can get to, once each; reads no data. anndata writes no link to another file. This is the
    one place that decides it."""
    import h5py
    seen, followed = set(), set()
    stack = [h5py.h5o.open(handle.id, b"/")]
    while stack:
        obj = stack.pop()
        addr = h5py.h5o.get_info(obj).addr
        if addr in seen:
            continue
        seen.add(addr)
        if isinstance(obj, h5py.h5g.GroupID):
            links = []
            obj.links.iterate(lambda name, info: links.append((name, info.type)), info=True)
            for name, kind in links:
                if kind == h5py.h5l.TYPE_EXTERNAL:
                    return True
                if kind == h5py.h5l.TYPE_HARD:
                    stack.append(h5py.h5o.open(obj, name))
        elif isinstance(obj, h5py.h5d.DatasetID):
            plist = obj.get_create_plist()
            if plist.get_layout() == h5py.h5d.VIRTUAL or plist.get_external_count():
                return True
        stack.extend(_h5_referenced(obj, followed))
    return False


def check_h5_path(path) -> None:
    """Before an h5ad file is opened: with the confinement on, the file must resolve inside the data folders."""
    if _active:
        check_real(path)


def _stat(path):
    return os.stat(path)


def verify_h5(handle, path) -> None:
    """After an h5ad file is opened: with the confinement on, the handle is the file that was judged (device and inode, where
    the HDF5 driver shows a descriptor) and the file holds no link to any other file (external link, external-storage dataset,
    virtual-dataset source): such a file is refused, since following one would need every place HDF5 may look judged. A file
    found clean is remembered by its device, inode, mtime, ctime and size (ctime cannot be set back), so a changed file is scanned again; a file changed within the last few seconds is not remembered at all, because on a file system with coarse timestamps a rewrite in the same tick would look unchanged."""
    if not _active:
        return
    real = check_real(path)
    st = _stat(real)
    try:
        fd = handle.id.get_vfd_handle()
        got = os.fstat(fd)
    except Exception:
        got = None                       # a driver without a descriptor: the judgment before the open stands
    if got is not None and (got.st_dev, got.st_ino) != (st.st_dev, st.st_ino):
        raise StoreEscapeError()
    key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
    if key in _H5_SCANNED:
        return
    if _h5_has_refs(handle):
        raise StoreEscapeError()
    if abs(time.time_ns() - st.st_ctime_ns) < RACY_NS:      # racy: scanned again on the next open
        return
    if len(_H5_SCANNED) >= _H5_SCANNED_MAX:
        _H5_SCANNED.clear()
    _H5_SCANNED[key] = True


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
            for key, _ in key_ranges:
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

    _ZARR2_STORE = ConfinedDirectoryStore
    return _ZARR2_STORE


def _zarr3() -> bool:
    import zarr
    return int(zarr.__version__.split(".")[0]) >= 3


def store_class():
    """The local store class to build on: zarr's own (``LocalStore``, ``DirectoryStore``) while the confinement is off, so the
    default path has none of this module in it; the confined subclass while it is on. Either says when an array is lost (``lost_arrays``)."""
    from .lost_arrays import telling
    if _zarr3():
        from zarr.storage import LocalStore

        from .unconsolidated import own_members
        return telling(own_members(_zarr3_class() if _active else LocalStore))
    if not _active:
        from zarr.storage import DirectoryStore
        return telling(DirectoryStore)
    return telling(_zarr2_class())


def local_store(path, read_only: bool = True) -> Any:
    """A store over the local directory ``path``: zarr's own while the confinement is off, else one that refuses a key resolving
    outside the data folders. Every local path goes to zarr through here."""
    cls = store_class()
    return cls(str(path), read_only=read_only) if _zarr3() else cls(str(path))


def open_array(root, array_dir: Optional[str] = None):
    """The zarr array at ``array_dir`` (default: ``root`` itself) of the store at ``root``, read-only, confined to ``root``."""
    import zarr
    if not _active:
        return zarr.open_array(store=local_store(root if array_dir is None else array_dir), mode="r")
    store = local_store(root)
    rel = "" if array_dir is None else os.path.relpath(os.fspath(array_dir), os.fspath(root)).replace(os.sep, "/")
    if rel in ("", "."):
        return zarr.open_array(store=store, mode="r")
    return zarr.open_array(store=store, path=rel, mode="r")
