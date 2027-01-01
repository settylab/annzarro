"""An array that a store's listing names and that is not on disk is refused, where zarr would read it as its fill value.

In a zarr store a piece (chunk) that is not there stands for the fill value, so an array of which nothing is left reads as zeros: after a copy
that stopped half way, say, or a column removed by hand, while the consolidated listing still names it. What tells the two apart is the array's own
description beside its pieces (``.zarray``; ``zarr.json``). ``telling(base)`` is a local store class that looks for it where a piece is missing; a
read that finds all its pieces costs nothing more. An array that has its description and has lost pieces cannot be told from one that never had them.
"""
import asyncio
import errno
import json
import os
import stat
import time

from annzarro.utils.real_place import lasting

_DOCS = (".zarray", ".zgroup", ".zattrs", ".zmetadata", "zarr.json")
#: An array found on disk is not looked for again for so long, by the same store
FOUND_S = 2.0

_classes = {}


class LostArrayError(RuntimeError):
    own_words = True            # user_error.client_text

    def __init__(self, name, how="is listed in this dataset"):
        super().__init__(f"'{name}' {how}, but its files are not there: they were removed, or a copy of the dataset is not complete.")


def lost_array(exc):
    """The :class:`LostArrayError` that ``exc`` is or was raised from, or None."""
    while exc is not None and not isinstance(exc, LostArrayError):
        exc = exc.__cause__
    return exc


def _described(folder):
    """Whether the array of ``folder`` describes itself there; None: neither an array nor a group does."""
    if os.path.exists(os.path.join(folder, ".zarray")):
        return True
    if os.path.exists(os.path.join(folder, ".zgroup")):
        return False
    try:
        with open(os.path.join(folder, "zarr.json"), "rb") as f:
            return json.load(f).get("node_type") == "array"
    except (FileNotFoundError, NotADirectoryError):
        return None


def _above(key):
    parts = str(key).split("/")
    return ["/".join(parts[:n]) for n in range(len(parts) - 1, -1, -1)]


class _Looks:
    """What :func:`telling` adds to a store class."""

    def _to_look(self, key):
        """Whether anything is to be asked of the disk about ``key``, which is not there."""
        found, now = self.__dict__.get("_found_arrays") or {}, time.monotonic()
        return not str(key).endswith(_DOCS) and not any(found.get(folder, 0) > now for folder in _above(key))

    def _missing(self, key):
        """``key`` is not on disk: raise when the array it is a piece of is not either."""
        if not self._to_look(key):
            return
        parts = str(key).split("/")
        root = os.fspath(getattr(self, "root", None) or self.path)
        found = self.__dict__.setdefault("_found_arrays", {})
        group = ""
        for folder in _above(key):
            described = _described(os.path.join(root, folder))
            if described:
                found[folder] = time.monotonic() + FOUND_S
                return
            if described is False:
                group = folder
                break
        # the array lies right below the group or deeper, and the piece's own part of the key goes: "0.0", "0/0", "c/0/0"
        name, least = parts[:-1], group.count("/") + 2 if group else 1
        while len(name) > least and name[-1].isdigit():
            name.pop()
        if len(name) > least and name[-1] == "c":
            name.pop()
        raise LostArrayError("/".join(name) or key)


def _kind(base):
    if hasattr(base, "get_partial_values"):
        return _Zarr3
    return _Zarr2Many if hasattr(base, "getitems") else _Zarr2


def telling(base):
    """``base``, a local store class of zarr's or a subclass, that raises :class:`LostArrayError`. Made once for each."""
    if base not in _classes:
        _classes[base] = type("Telling" + base.__name__, (_kind(base), base), {})
    return _classes[base]


class _Zarr3(_Looks):
    async def get(self, key, *args, **kwargs):
        value = await super().get(key, *args, **kwargs)
        if value is None and self._to_look(key):
            await asyncio.to_thread(self._missing, key)
        return value

    async def get_partial_values(self, prototype, key_ranges, *args, **kwargs):
        key_ranges = list(key_ranges)
        values = await super().get_partial_values(prototype, key_ranges, *args, **kwargs)
        for (key, _), value in zip(key_ranges, values):
            if value is None and self._to_look(key):
                await asyncio.to_thread(self._missing, key)
        return values

    def get_sync(self, key, *args, **kwargs):
        value = super().get_sync(key, *args, **kwargs)
        if value is None:
            self._missing(key)
        return value


class _Zarr2(_Looks):
    """zarr 2 asks ``os.path.isfile`` and ``isdir``, which take every error of the storage for "not there": pieces then read as zeros, attributes
    as none. So what it does not find is looked for once more here, and an error is raised."""

    def _on_disk(self, key, piece=False):
        """The mode of what lies at ``key``; 0: nothing. An error that lasts, such as a folder this account may not read, counts as nothing too,
        for the rest of the dataset is read, but not for a ``piece`` of an array."""
        try:
            return os.stat(os.path.join(self.path, self._normalize_key(key))).st_mode
        except OSError as exc:
            if isinstance(exc, (FileNotFoundError, NotADirectoryError)) or (lasting(exc) and not piece):
                return 0
            raise
        except ValueError:                  # a name that no path can have
            return 0

    def __contains__(self, key):
        return super().__contains__(key) or stat.S_ISREG(self._on_disk(key))

    def listdir(self, path=None):
        names = super().listdir(path)
        return super().listdir(path) if not names and stat.S_ISDIR(self._on_disk(path or "")) else names

    def __getitem__(self, key):
        try:
            return super().__getitem__(key)
        except KeyError:
            if not stat.S_ISREG(self._on_disk(key, piece=not str(key).endswith(_DOCS))):
                self._missing(key)
                raise
        try:
            return super().__getitem__(key)
        except KeyError:
            raise OSError(errno.EIO, os.strerror(errno.EIO), str(key)) from None


class _Zarr2Many(_Zarr2):
    """zarr 2.15 and later; the older ones ask a local store for one piece at a time, and take a ``getitems`` for a remote store's."""

    def getitems(self, keys, **kwargs):
        values = {}
        for key in keys:
            try:
                values[key] = self[key]
            except KeyError:
                pass
        return values
