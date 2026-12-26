"""Whether a shared dataset is still the one the link was made for, and whether anything in it leads out of it (:mod:`share_links`)."""
from __future__ import annotations

import os
import time

from annzarro.core import store_confine

#: chosen: seconds a dataset's folder is looked through for links when a share link is made, and that its names may take to be read
LOOK_S, NAMES_S = 20, 5
_ROOT_FILES = (".zmetadata", "zarr.json", ".zattrs", ".zgroup")


class TooLarge(Exception):
    """The look for links did not end in time: nothing is known."""


def cheap(path):
    """What each request compares: the number, size and time of the dataset and of the files at its root. None: not there."""
    try:
        st = os.stat(path)
        parts = [["", st.st_ino] if os.path.isdir(path) else ["", st.st_ino, st.st_size, st.st_mtime_ns]]
    except OSError:
        return None
    for name in _ROOT_FILES if len(parts[0]) == 2 else ():
        try:
            st = os.stat(os.path.join(path, name))
            parts.append([name, st.st_ino, st.st_size, st.st_mtime_ns])
        except OSError:
            pass
    return parts


def full(path):
    """What it is judged by when the cheap look differs: the counts, the names of cells and genes and the metadata, without panel sets saved in
    it (``core/fingerprint.py``). ``{}``: it cannot be read; None: its names are still being read, ask again."""
    from annzarro.core import fingerprint
    from .routes.data_routes import get_reader
    try:
        found = fingerprint.get(get_reader(path), path, wait=NAMES_S)
    except Exception:
        return {}
    if found["status"] == "pending":
        return None
    known = found["fingerprint"]
    return {key: known.get(key) for key in ("v", "n_obs", "n_var", "cells", "genes", "meta")} if found["status"] == "ready" else {}


def inside(real, root) -> bool:
    return real == root or real.startswith(root.rstrip(os.sep) + os.sep)


def leads_out(path) -> bool:
    """Whether anything in the dataset is read from outside of it: a file link in a zarr folder, or another file that an .h5ad file names."""
    root = os.path.realpath(path)
    if not os.path.isdir(root):
        try:
            return any(kind != "self" for kind, _ in store_confine.links_of(root))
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
