"""The cell and gene names a check reads, kept between calls: some datasets, each until its store changes, within the server's name-index budget.

Reading three million names and putting them in a ``set`` takes seconds, and every call of the checker on one dataset would do it again. The
sets are kept here, each with the scan index of its names (:func:`index`, ``redact.LengthIndex``) the first time it is asked for.

**Memory: one budget.** The bytes of the sets count under the limit the name search indices already have (``server.name_index_max_mb``,
``core.name_index.budget_bytes``): they are registered with ``name_index.register_bytes``, so ``name_index.cached_bytes()``, and with it the health
page and the metrics' ``name_index_bytes``, include them, and a reset (``server.cache_reset.reset_all``) clears them. A set of 3,000,000
barcode-like names holds about 400 MB (:data:`PER_NAME` bytes a name: the string and its slot in the table), the index 16 MB more. **Room is made
before a read:** the least recently used sets are dropped until the expected bytes fit (the axis length is known from the store's structure), and
a set that would not fit the whole budget (or does not once read, or that the search indices leave no room for) is **not kept**: it is read for the
call, its index is built for the call and both are freed with it. Axes of more than ``check.NAMES_CAP`` names are never read at all.

**One read at a time.** Concurrent misses on one dataset share one read (the first reads, the others wait for its set), so K cold checks of one
store hold one set, not K.

**What a hit means.** The key is the resolved path and the axis; the entry is used while the store's *signature* is the same: the freshness
token of the store (``core.freshness.token``: its stat() fingerprint and its generation, which every refresh bumps) and, of every file under the
axis (``obs`` or ``var``; a zarr group's own mtime does not move when an array inside it is rewritten in place, so the files are read), its path,
size, modification time, **change time and inode**: ``os.utime`` (``cp -p``, ``rsync -t``) puts a modification time back but cannot put back the
change time, and a file replaced by another has another inode. A store with no cheap signature (remote, not permitted, an axis of more than
:data:`MAX_FILES` files) is never cached: it is read each time. The names are read **past the reader's own cache** (``disable_caching``; the zarr
reader keeps the names it read until ``freshness.bump``, so a read after a signature change would have returned the old names).

**Cost of the signature.** It walks the axis on every call: measured 2 to 3 ms for a small store, 71 to 75 ms at 20,000 files on a node's local
disk and 120 to 309 ms at 20,000 files on /fh/fast. Past :data:`MAX_FILES` files the walk stops and the names are read each time.
"""
import os
import sys
import threading
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

MAX_FILES = 20000         # chosen: an axis of more files than this is not fingerprinted, so its names are not cached
CHUNKED_FROM = 500_000    # chosen: an axis of at least this many names is read one chunk at a time (see :func:`read_set`); a shorter one through the reader's ``get_cell_gene_names``
PER_NAME = 140            # chosen (measured: 3,000,000 names of 5 to 104 characters hold 401 MB, 134 bytes a name): bytes a name is expected to take, before it is read

_lock = threading.Lock()
_index_lock = threading.Lock()                       # one index is built at a time (a second asker waits and finds it built)
_entries: "OrderedDict[Tuple[str, str], list]" = OrderedDict()      # (resolved path, entity) -> [signature, names, scan index or None, bytes]


class _Flight:
    """A read under way: the askers that find it wait for ``done`` and take ``names`` when ``sig`` is theirs."""
    __slots__ = ("sig", "done", "names")

    def __init__(self, sig: Tuple[Any, ...]) -> None:
        self.sig, self.done, self.names = sig, threading.Event(), None


_flights: Dict[Tuple[str, str], _Flight] = {}


def signature(path: str, entity: str) -> Optional[Tuple[Any, ...]]:
    """What says the names of ``entity`` at ``path`` are the ones read before; None when the store has no cheap signature."""
    from annzarro.core import freshness
    token = freshness.token(path)
    if token is None or token.startswith("remote|"):
        return None
    axis = os.path.join(path, "obs" if entity == "cells" else "var")
    if not os.path.isdir(path):
        return (token,)                                   # a file: the token holds its mtime and size
    files: List[Tuple[str, int, int, int, int]] = []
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
                    files.append((entry.path, st.st_mtime_ns, st.st_size, st.st_ctime_ns, st.st_ino))
                    if len(files) > MAX_FILES:
                        return None
        except OSError:
            continue
    return (token, tuple(sorted(files)))


PIECE = 65536             # chosen: items decoded together from a raw chunk (the text and the list of its parts are this many names, not the chunk's)


def _add_joined(out: Set[str], joined: bytes, lengths: Any) -> None:
    """Add the items of a raw chunk (newline-joined bytes, and each item's byte length) to ``out``, :data:`PIECE` items at a time. An item that holds
    a newline makes its piece split into other than its count: that piece is cut by the lengths."""
    import numpy as np
    lengths = np.asarray(lengths, dtype=np.int64)
    ends = np.cumsum(lengths + 1)            # where each item and its separator end
    n = len(ends)
    for lo in range(0, n, PIECE):
        hi = min(lo + PIECE, n)
        a = int(ends[lo - 1]) if lo else 0
        b = int(ends[hi - 1]) - 1                                         # without the last separator
        parts = joined[a:b].decode("utf-8").split("\n")
        if len(parts) != hi - lo:
            parts, at = [], a
            for size in np.asarray(lengths)[lo:hi].tolist():
                parts.append(joined[at:at + size].decode("utf-8"))
                at += size + 1
        out.update(parts)


def read_set(path: str, entity: str, count: int = 0) -> Set[str]:
    """The names of ``entity`` at ``path`` as a set, read past the reader's own cache (``disable_caching``). An axis of :data:`CHUNKED_FROM` names or more
    is read one chunk at a time and the set built chunk by chunk: ``get_cell_gene_names`` first reads the whole array and then a list of it, which at
    3,000,000 names of 5 to 104 characters held about 200 MB beside the finished set (measured: 110 bytes a name at 500,000, in the reader's read);
    the chunks hold what they need and no more. A store whose names are not a plain string array (a categorical group), a chunk that cannot be decoded
    as UTF-8 and any other failure fall back to ``get_cell_gene_names``."""
    from annzarro.core import get_reader
    reader = get_reader(path)
    if count >= CHUNKED_FROM and hasattr(reader, "iter_cell_gene_name_chunks"):
        try:
            chunks = reader.iter_cell_gene_name_chunks(path, entity)
            if chunks is not None:
                out: Set[str] = set()
                for chunk in chunks:
                    if isinstance(chunk, tuple):                            # (joined, lengths): the items of a raw chunk, newline-joined
                        joined, lengths = chunk
                        _add_joined(out, joined, lengths)
                    else:
                        out.update(chunk)
                return out
        except Exception:
            pass
    return set(reader.get_cell_gene_names(path, entity, disable_caching=True))


def nbytes() -> int:
    """The bytes the kept sets and their indices hold (registered with ``core.name_index``; takes no lock)."""
    return sum(e[3] for e in list(_entries.values()))


def _size(names: Any) -> int:
    """The bytes of a set of strings: the table, the string objects (49 bytes each and their characters; a name with other than ASCII text takes more)."""
    return sys.getsizeof(names) + 49 * len(names) + sum(map(len, names))


def _budget_left() -> int:
    """The bytes the budget leaves the name sets: what the name search indices hold is not theirs."""
    from annzarro.core import name_index
    return name_index.budget_bytes() - name_index.indices_bytes()


def _make_room(need: int, key: Tuple[str, str]) -> bool:
    """Drop the least recently used sets (and a stale one of ``key``) until ``need`` more bytes fit; False when they do not fit the budget at all."""
    left = _budget_left()
    with _lock:
        _entries.pop(key, None)
        if need > left:
            return False                                 # larger than the whole budget: nothing is dropped for a set that is not kept
        total = nbytes()
        while _entries and total + need > left:
            total -= _entries.popitem(last=False)[1][3]
        return total + need <= left


def names_of(path: str, entity: str, read: Callable[[], Optional[Set[str]]]) -> Optional[Set[str]]:
    """The names ``read()`` gives, from the cache when the store is unchanged since they were read. ``None`` from ``read`` is not kept. The
    same set object is returned for the same store, so ``redact.name_index`` and :func:`index` can tell it again. ``read.expected``, when it has
    one, is how many names it will read (the room is made for them before it runs)."""
    try:
        key = (os.path.realpath(path), entity)
        sig = signature(path, entity)
    except Exception:                                    # a path that cannot be stat'ed is read, not cached
        return read()
    if sig is None:
        return read()
    while True:
        with _lock:
            held = _entries.get(key)
            if held is not None and held[0] == sig:
                _entries.move_to_end(key)
                return held[1]
            flight = _flights.get(key)
            mine = flight is None
            if mine:
                flight = _flights[key] = _Flight(sig)
        if mine:
            break
        flight.done.wait()
        if flight.sig == sig and flight.names is not None:
            return flight.names
    try:
        expected = getattr(read, "expected", None)
        keep = True
        if isinstance(expected, int) and expected > 0:
            keep = _make_room(expected * PER_NAME, key)             # room first: the old sets go before the new one is read, never beside it
        found = read()
        if found is None:
            return None
        if keep:
            size = _size(found)
            keep = _make_room(size, key)
            if keep:
                with _lock:
                    _entries[key] = [sig, found, None, size]
                    _entries.move_to_end(key)
        flight.names = found
        return found
    finally:
        with _lock:
            _flights.pop(key, None)
        flight.done.set()


def index(names: Any) -> Any:
    """The scan index of ``names`` (``redact.LengthIndex``: the distinct lengths of the names and, for many lengths, the filter of their first characters)
    when ``names`` is a set kept here (built once, kept with it); None for any other object."""
    with _lock:
        entry = next((e for e in _entries.values() if e[1] is names), None)
    if entry is None:
        return None
    if entry[2] is None:
        with _index_lock:
            if entry[2] is None:
                from annzarro.agent.plotspec.redact import LengthIndex
                built = LengthIndex(names)
                entry[3] += built.nbytes()
                entry[2] = built
    return entry[2]


def clear(dataset_path: Optional[str] = None) -> None:
    """Drop every kept set, or those of ``dataset_path`` (by its resolved path)."""
    with _lock:
        if dataset_path is None:
            _entries.clear()
            return
        try:
            real = os.path.realpath(dataset_path)
        except Exception:
            real = dataset_path
        for key in [k for k in _entries if k[0] in (real, dataset_path)]:
            del _entries[key]


def _register() -> None:
    from annzarro.core import name_index
    name_index.register_bytes("names_cache", nbytes)


_register()
