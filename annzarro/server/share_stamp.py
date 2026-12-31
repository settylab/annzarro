"""Whether a shared dataset is still the one the link was made for, and whether anything in it leads out of it (:mod:`share_links`)."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import threading
import time

from annzarro.core import h5ad_gate, store_confine

#: chosen: seconds a dataset's folder is looked through for links when a share link is made, and that its names may take to be read
LOOK_S, NAMES_S = 20, 5
#: chosen: seconds a dataset stands still before a look at it is kept; the files of names looked at in each request, and how often where there are more
SETTLE_S, FILES, FILES_S = 2, 64, 60
_MARKS = (".zmetadata", "zarr.json", ".zattrs", ".zgroup")
_GROUPS = ("X", "obs", "var", "layers", "obsm", "varm", "obsp", "varp", "uns", "raw", os.path.join("raw", "var"))
_seen, _many, _indexes = {}, {}, {}         # of each dataset the last look and since when; the files of a folder; the name of an index
_reading = {}                               # of each dataset the lock of the one request that reads all its metadata

monotonic = time.monotonic


class TooLarge(Exception):
    """The look for links did not end in time: nothing is known."""


def _look(path):
    """The number and time of a file or folder, and the size of a file; None: not there."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_ino, st.st_mtime_ns] + ([] if stat.S_ISDIR(st.st_mode) else [st.st_size])


def _index_of(group):
    """The name of the array that holds the names of an axis, from the group's own attributes; read again when their file changes."""
    for mark in (".zattrs", "zarr.json"):
        path = os.path.join(group, mark)
        seen = _look(path)
        if seen is None:
            continue
        if _indexes.get(path, (None,))[0] != seen:
            try:
                with store_confine.open_checked(path, "rb") as handle:
                    told = json.loads(handle.read())
                told = told.get("attributes") or {} if mark == "zarr.json" else told
                name = told.get("_index")
            except (OSError, ValueError, AttributeError):
                name = None
            plain = isinstance(name, str) and name not in ("", ".", "..") and "\0" not in name and os.path.basename(name) == name
            _indexes[path] = (seen, name if plain else "_index")
        return _indexes[path][1]
    return "_index"


def _files_of(folder, always=False):
    """What is in ``folder`` as one mark. Of more than :data:`FILES` it is made once in :data:`FILES_S`, for the folder's own time tells the rest;
    not so with ``always``."""
    known = None if always else _many.get(folder)
    if known and monotonic() - known[0] < FILES_S:
        return known[1]
    try:
        with os.scandir(folder) as entries:
            found = sorted([entry.name, *(_look(entry.path) or [])] for entry in entries)
    except OSError:
        return None
    mark = hashlib.sha256(json.dumps(found).encode("utf-8", "surrogatepass")).hexdigest()
    if len(found) > FILES and not always:
        _many[folder] = (monotonic(), mark)
    return mark


def _names_of(group):
    """The folders the names of an axis may stand in: AnnData writes an array, or a group with ``values``; zarr 3 keeps the values of an array in ``c``."""
    array = os.path.join(group, _index_of(group))
    return [[_look(folder), _files_of(folder)] for folder in (array, *(os.path.join(array, *below) for below in (("c",), ("values",), ("values", "c"))))]


def cheap(path):
    """What each request compares, by the number, time and size of files, nothing read: ``number`` of the dataset, ``names``, where the names of its cells
    and genes stand, and ``rest``, its groups and what is right inside them. None: not there.

    A program that puts the old time back, or a change deeper inside ``uns``, is not seen."""
    root = _look(path)
    if root is None:
        return None
    if len(root) == 3:          # a file: whether its names or something else was written is not told apart
        return {"number": root[0], "names": root[1:], "rest": []}
    rest = [root[1], *(_look(os.path.join(path, mark)) for mark in _MARKS)]
    for group in _GROUPS:
        folder = os.path.join(path, group)
        rest.append([_look(folder), *(_look(os.path.join(folder, mark)) for mark in _MARKS[1:])])
    rest += [_files_of(os.path.join(path, group), always=True) for group in ("obsm", "varm")]
    # tables, with columns of their own: a new one is told by the time of its table alone
    return {"number": root[0], "names": [_names_of(os.path.join(path, axis)) for axis in ("obs", "var")], "rest": rest}


def settled(path, look) -> bool:
    """Whether ``look`` has stood still for :data:`SETTLE_S`, by this worker's own clock (the disk's may be another): nobody is writing any more."""
    seen = _seen.get(path)
    if seen is None or seen[0] != look:
        seen = _seen[path] = (look, monotonic())
    return monotonic() - seen[1] >= SETTLE_S


def full(path):
    """What it is judged by when the cheap look differs: the counts, the names of cells and genes and the metadata, without panel sets saved in
    it (``core/fingerprint.py``). ``{}``: it cannot be read; None: ask again, its names are still being read, it changed meanwhile, or another
    request of this worker is reading it (each reads every metadata file of the dataset)."""
    from annzarro.core import fingerprint
    from .routes.data_routes import get_reader
    reading = _reading.setdefault(path, threading.Lock())
    if not reading.acquire(blocking=False):
        return None
    try:
        before = cheap(path)
        found = fingerprint.get(get_reader(path), path, wait=NAMES_S)
        if found["status"] == "pending":
            return None
        known = {**found["fingerprint"], **fingerprint.metadata_part(path, on_disk=True)}         # as it is now: what is kept goes by times that a quick write
        # can share, and consolidated metadata may be older than a column that a guest would be told of
        if cheap(path) != before:
            return None
    except Exception:
        return {}
    finally:
        reading.release()
    return {key: known.get(key) for key in ("v", "n_obs", "n_var", "cells", "genes", "meta")} if found["status"] == "ready" else {}


def inside(real, root) -> bool:
    return real == root or real.startswith(root.rstrip(os.sep) + os.sep)


def leads_out(path) -> bool:
    """Whether anything in the dataset is read from outside of it: a file link in a zarr folder, or another file that an .h5ad file names."""
    root = os.path.realpath(path)
    if not os.path.isdir(root):
        try:
            hold = h5ad_gate.shared(root)       # as every read of it: a panel set being saved into the file is waited for
            try:
                return any(kind != "self" for kind, _ in store_confine.links_of(root))
            finally:
                if hold is not None:
                    hold.release()
        except Exception:           # a name in it that cannot be read
            return True
    until, folders = time.monotonic() + LOOK_S, [root]
    while folders:
        if time.monotonic() >= until:
            raise TooLarge()
        try:
            with os.scandir(folders.pop()) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        if not inside(os.path.realpath(entry.path), root):
                            return True
                    elif entry.is_dir(follow_symlinks=False):
                        folders.append(entry.path)
        except OSError:
            return True             # a folder that cannot be looked into
    return False
