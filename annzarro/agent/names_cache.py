"""The cell and gene names a check reads, kept between calls: a few datasets, each until its store changes.

Reading three million names and putting them in a ``set`` takes seconds, and every call of the checker on one dataset would do it again. The
sets are kept here, **at most** :data:`KEEP` of them (least recently used out first), each with the scan index of its names (:func:`index`)
(:func:`index`, which the redactor's scan reads) the first time they are asked for.

**Memory.** A set of 3,000,000 barcode-like names holds about 350 MB (the strings and the table), and the index is small unless the names start with very many different four-character prefixes: with
:data:`KEEP` = 2 a process may hold about 700 MB of names between calls, which is why the number is small and why only axes of at most
``check.NAMES_CAP`` names are read at all (a larger axis is never cached). ``clear()`` drops them.

**What a hit means.** The key is the resolved path and the axis; the entry is used while the store's *signature* is the same: the freshness
token of the store (``core.freshness.token``: its stat() fingerprint and its generation, which every refresh bumps) and the path, size and
modification time of every file under the axis (``obs`` or ``var``; a zarr group's own mtime does not move when an array inside it is
rewritten in place, so the files are read). A store with no cheap signature (remote, not permitted, an axis of more than
:data:`MAX_FILES` files) is never cached: it is read each time.
"""
import os
import threading
from collections import OrderedDict
from typing import Any, Callable, List, Optional, Set, Tuple

KEEP = 2                  # chosen: datasets whose names are kept (the memory consequence is in the module docstring)
MAX_FILES = 20000         # chosen: an axis of more files than this is not fingerprinted, so its names are not cached

_lock = threading.Lock()
_entries: "OrderedDict[Tuple[str, str], list]" = OrderedDict()      # (resolved path, entity) -> [signature, names, scan index or None]


def signature(path: str, entity: str) -> Optional[Tuple[Any, ...]]:
    """What says the names of ``entity`` at ``path`` are the ones read before; None when the store has no cheap signature."""
    from annzarro.core import freshness
    token = freshness.token(path)
    if token is None or token.startswith("remote|"):
        return None
    axis = os.path.join(path, "obs" if entity == "cells" else "var")
    if not os.path.isdir(path):
        return (token,)                                   # a file: the token holds its mtime and size
    files: List[Tuple[str, int, int]] = []
    stack = [axis]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    files.append((entry.path, st.st_mtime_ns, st.st_size))
                    if len(files) > MAX_FILES:
                        return None
        except OSError:
            continue
    return (token, tuple(sorted(files)))


def names_of(path: str, entity: str, read: Callable[[], Optional[Set[str]]]) -> Optional[Set[str]]:
    """The names ``read()`` gives, from the cache when the store is unchanged since they were read. ``None`` from ``read`` is not kept. The
    same set object is returned for the same store, so ``redact.name_index`` and :func:`index` can tell it again."""
    try:
        key = (os.path.realpath(path), entity)
        sig = signature(path, entity)
    except Exception:                                    # a path that cannot be stat'ed is read, not cached
        return read()
    if sig is None:
        return read()
    with _lock:
        held = _entries.get(key)
        if held is not None and held[0] == sig:
            _entries.move_to_end(key)
            return held[1]
    found = read()
    if found is None:
        return None
    with _lock:
        _entries[key] = [sig, found, None]
        _entries.move_to_end(key)
        while len(_entries) > KEEP:
            _entries.popitem(last=False)
    return found


def index(names: Any) -> Any:
    """The scan index of ``names`` (``redact.LengthIndex``: the distinct lengths of the names and, for many lengths, the first characters of its names)
    when ``names`` is a cached set (built once, kept with it); None for any other object."""
    with _lock:
        entry = next((e for e in _entries.values() if e[1] is names), None)
    if entry is None:
        return None
    if entry[2] is None:
        from annzarro.agent.plotspec.redact import LengthIndex
        entry[2] = LengthIndex(names)
    return entry[2]


def clear() -> None:
    with _lock:
        _entries.clear()
