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

REFUSAL = "refusing to read outside the data folders"

_lock = threading.Lock()
_active = False
_roots_fn: Optional[Callable[[], Sequence[str]]] = None
_roots_cache = (0.0, ())
ROOTS_TTL_S = 2.0


class StoreEscapeError(PermissionError):
    """A path the server was about to read resolves outside the data folders."""

    def __init__(self):
        super().__init__(REFUSAL)


def configure(follow_symlinks_outside: bool, roots_fn: Optional[Callable[[], Sequence[str]]]) -> None:
    """Switch the confinement on (``follow_symlinks_outside`` false) and say where the data folders are: ``roots_fn()`` is
    their real paths, asked at most every ``ROOTS_TTL_S`` seconds (an admin may add folders while the server runs)."""
    global _active, _roots_fn, _roots_cache
    with _lock:
        _active = not follow_symlinks_outside
        _roots_fn = roots_fn
        _roots_cache = (0.0, ())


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


def check_real(path) -> str:
    """The realpath of ``path`` when the confinement is off or it lies inside the data folders; else StoreEscapeError."""
    real = os.path.realpath(os.fspath(path))
    if _active and not inside_data_folders(real):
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
        outside the data folders. A key that does not exist is fine: the store reports it absent."""
        if not _active:
            return
        self._root_ok()
        parts = [p for p in key.split("/") if p not in ("", ".")]
        if ".." in parts:
            raise StoreEscapeError()
        path = self.root
        for part in parts:
            path = os.path.join(path, part)
            try:
                mode = os.lstat(path).st_mode
            except (FileNotFoundError, NotADirectoryError):
                return
            except OSError:
                raise StoreEscapeError() from None
            if stat.S_ISLNK(mode):
                check_real(path)

    def check_path(self, path) -> None:
        """``check`` for a path below the root (relative to it, or absolute)."""
        if not _active:
            return
        path = os.fspath(path)
        rel = os.path.relpath(path, self.root) if os.path.isabs(path) else path
        self.check(rel.replace(os.sep, "/"))


def open_checked(path, mode: str = "rb"):
    """``open(path, mode)`` for a file read with the confinement on: the path is resolved and judged, then the descriptor that
    was opened is compared with the file judged (device and inode), so a link flipped in between is refused."""
    if not _active:
        return open(path, mode)
    real = check_real(path)
    fh = open(real, mode)
    try:
        a, b = os.fstat(fh.fileno()), os.stat(real)
        if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
            raise StoreEscapeError()
    except BaseException:
        fh.close()
        raise
    return fh


_H5_JUDGED: dict = {}
_H5_JUDGED_MAX = 256


def _h5_targets(handle, base: str):
    """Every file an h5ad handle points to besides itself: external links, external-storage datasets, virtual-dataset sources.
    Walks the file's groups and datasets by hard link, once each; reads no data."""
    import h5py
    seen = set()
    stack = [handle]
    while stack:
        group = stack.pop()
        for name in list(group.keys()):
            link = group.get(name, getlink=True)
            if isinstance(link, h5py.ExternalLink):
                yield os.path.join(base, link.filename)
                continue
            if not isinstance(link, h5py.HardLink):
                continue
            obj = group[name]
            addr = h5py.h5o.get_info(obj.id).addr
            if addr in seen:
                continue
            seen.add(addr)
            if isinstance(obj, h5py.Group):
                stack.append(obj)
                continue
            for ext in (getattr(obj, "external", None) or ()):
                for root in (base, os.getcwd()):
                    yield os.path.join(root, os.fsdecode(ext[0]))
            if getattr(obj, "is_virtual", False):
                for source in obj.virtual_sources():
                    if source.file_name != ".":
                        yield os.path.join(base, source.file_name)


def check_h5_path(path) -> None:
    """Before an h5ad file is opened: with the confinement on, the file must resolve inside the data folders."""
    if _active:
        check_real(path)


def verify_h5(handle, path) -> None:
    """After an h5ad file is opened: with the confinement on, the handle is the file that was judged (device and inode, where
    the HDF5 driver shows a descriptor) and none of the files it links to lies outside the data folders. A file's answer is
    kept until it changes."""
    if not _active:
        return
    real = check_real(path)
    st = os.stat(real)
    try:
        fd = handle.id.get_vfd_handle()
        got = os.fstat(fd)
    except Exception:
        got = None                       # a driver without a descriptor: the judgment before the open stands
    if got is not None and (got.st_dev, got.st_ino) != (st.st_dev, st.st_ino):
        raise StoreEscapeError()
    key = (real, st.st_mtime_ns, st.st_size, _roots_cache[1])
    if key in _H5_JUDGED:
        return
    base = os.path.dirname(real)
    for target in _h5_targets(handle, base):
        check_real(target)
    if len(_H5_JUDGED) >= _H5_JUDGED_MAX:
        _H5_JUDGED.clear()
    _H5_JUDGED[key] = True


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
    default path has none of this module in it; the confined subclass while it is on."""
    if _zarr3():
        if not _active:
            from zarr.storage import LocalStore
            return LocalStore
        return _zarr3_class()
    if not _active:
        from zarr.storage import DirectoryStore
        return DirectoryStore
    return _zarr2_class()


def local_store(path, read_only: bool = True) -> Any:
    """A store over the local directory ``path``: zarr's own while the confinement is off, else one that refuses a key resolving
    outside the data folders."""
    cls = store_class()
    return cls(str(path), read_only=read_only) if _zarr3() else cls(str(path))


def store_arg(path, read_only: bool = True) -> Any:
    """What to hand ``zarr.open_group`` for the local store at ``path``: the plain path while the confinement is off (zarr builds
    its own store, exactly as it always did), the confined store while it is on."""
    return local_store(path, read_only) if _active else str(path)


def open_array(root, array_dir: Optional[str] = None):
    """The zarr array at ``array_dir`` (default: ``root`` itself) of the store at ``root``, read-only, confined to ``root``."""
    import zarr
    if not _active:
        return zarr.open_array(os.fspath(array_dir if array_dir is not None else root), mode="r")
    store = local_store(root)
    rel = "" if array_dir is None else os.path.relpath(os.fspath(array_dir), os.fspath(root)).replace(os.sep, "/")
    if rel in ("", "."):
        return zarr.open_array(store=store, mode="r")
    return zarr.open_array(store=store, path=rel, mode="r")
