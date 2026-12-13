"""Keep a local zarr store's reads inside the store.

A store is a tree of files, and a file in it may be a symlink. A link that stays inside the store is harmless and keeps
working. A link that leaves it (a chunk, a ``.zarray``, a ``.zattrs``, or a whole subdirectory pointing at some other file
of the server's machine) would make the server read that file as if it were store data, so every key a local store reads
or writes is checked here: the path below the store's root is walked one component at a time with ``lstat`` (the root
itself may be a symlink, the way a dataset linked into the data directory is: confinement is relative to the root's
realpath), and a component that is a symlink must resolve to somewhere inside the root.

``local_store(path)`` is the one place the server builds a store over a local directory (zarr 3 ``LocalStore`` and zarr 2
``DirectoryStore``); the raw readers (``string_chunks``, ``moments_cache``) call ``Confinement.check_path`` before they
open a file themselves. A refusal is ``StoreEscapeError``, a ``PermissionError`` whose text names neither the target nor
its size.

The check is lstat per path component below the root (three to five for a chunk), no realpath of the whole path, and
the root's realpath is taken once. Between the check and the open a writer of the store could swap a component for a
link; closing that needs O_NOFOLLOW on every component, which zarr's own readers do not offer.
"""
import os
import stat
from typing import Any, Optional

REFUSAL = "refusing to read outside the dataset"


class StoreEscapeError(PermissionError):
    """A key of a store resolves outside the store (a symlink that leaves it)."""

    def __init__(self):
        super().__init__(REFUSAL)


class Confinement:
    """The check for one store root: ``check(key)`` for a zarr key, ``check_path(path)`` for a path below the root."""

    def __init__(self, root):
        self.root = os.fspath(root)
        self.real = os.path.realpath(self.root)
        self._prefix = self.real.rstrip(os.sep) + os.sep

    def _inside(self, real: str) -> bool:
        return real == self.real or real.startswith(self._prefix)

    def check(self, key: str) -> None:
        """Raise StoreEscapeError when the file ``key`` (``/``-separated, below the root) resolves outside the root.
        A key that does not exist is fine: the store reports it absent."""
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
            if stat.S_ISLNK(mode) and not self._inside(os.path.realpath(path)):
                raise StoreEscapeError()

    def check_path(self, path) -> None:
        """``check`` for a path below the root (relative to it, or absolute)."""
        path = os.fspath(path)
        rel = os.path.relpath(path, self.root) if os.path.isabs(path) else path
        self.check(rel.replace(os.sep, "/"))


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
    """The confined local store class of the installed zarr (``LocalStore`` or ``DirectoryStore`` underneath)."""
    return _zarr3_class() if _zarr3() else _zarr2_class()


def local_store(path, read_only: bool = True) -> Any:
    """A store over the local directory ``path`` that refuses a key leaving it."""
    if _zarr3():
        return _zarr3_class()(str(path), read_only=read_only)
    return _zarr2_class()(str(path))


def open_array(root, array_dir: Optional[str] = None):
    """The zarr array at ``array_dir`` (default: ``root`` itself) of the store at ``root``, read-only, confined to ``root``."""
    import zarr
    store = local_store(root)
    rel = "" if array_dir is None else os.path.relpath(os.fspath(array_dir), os.fspath(root)).replace(os.sep, "/")
    if rel in ("", "."):
        return zarr.open_array(store=store, mode="r")
    return zarr.open_array(store=store, path=rel, mode="r")
