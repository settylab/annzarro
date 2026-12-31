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

**Cell names of a long axis are hashes.** An axis of :data:`CHUNKED_FROM` cell names or more (the length of its index itself: a categorical's codes, a
nullable's values, never X's shape) is kept as a ``name_set.NameSet`` (64-bit hashes, about :data:`HASHED_PER_NAME` bytes a name whatever its length: 56 MB at
3,000,000, against 400 to 770 MB as strings); a shorter axis, and the genes, as a ``set`` of strings.

**What a read holds is bounded** by :data:`NAMES_READ_LIMIT`, for the whole process: ``core.names_gateway`` makes every byte of the names and counts it beside
what the set holds so far (:meth:`_Strings.nbytes`, ``name_set.Builder.nbytes``), and one read runs at a time (``names_gateway.turn``, taken here around making
room, the read and keeping the set). Names that are not read raise ``names_gateway.NotRead``, whose ``cause`` is told where they were asked for: ``check`` notes
``names_not_checked``, and a stored set's redaction uses its free-text mode. **That answer is kept too** (:data:`_refused`), under the same signature: asking
again does not read again. A read that took longer than ``names_gateway.READ_S`` is kept as refused for ``names_gateway.SLOW_KEPT_S`` only (the slowness may pass),
and for a store without a signature too; a request that waited ``names_gateway.WAIT_S`` for another read is not kept, nor is one whose store changed during the read. Askers that find a read of their own
dataset under way share its result.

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
import time
from collections import OrderedDict
from contextlib import contextmanager
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from annzarro.core import names_gateway

MAX_FILES = 20000         # chosen: an axis of more files than this is not fingerprinted, so its names are not cached
CHUNKED_FROM = 500_000    # chosen: an axis of at least this many names is kept as hashes (a ``NameSet``), a shorter one as strings; the read is guarded either way
PER_NAME = 140            # chosen (measured: 3,000,000 names of 5 to 104 characters hold 401 MB, 134 bytes a name): bytes a name is expected to take, before it is read
HASHED_PER_NAME = 20      # chosen (measured: a NameSet of 3,000,000 names holds 56 MB, 19 bytes a name): bytes a name takes once the cell names are kept as hashes
HASHED_PEAK_PER_NAME = 32       # chosen: bytes a name takes while the hashes are joined, sorted and made distinct (the pieces, the joined array, the mask, the distinct array)
HASHED_FIXED = 40 << 20         # chosen: the head filter (16 MB), the bucket table (16 MB) and a margin
NAMES_READ_LIMIT = names_gateway.READ_LIMIT
MAX_REFUSED = 1024              # chosen: how many stores whose names are not read are remembered

_lock = threading.Lock()
_index_lock = threading.Lock()                       # one index is built at a time (a second asker waits and finds it built)
_entries: "OrderedDict[Tuple[str, str], list]" = OrderedDict()      # (resolved path, entity) -> [signature, names, scan index or None, bytes]
_refused: "OrderedDict[Tuple[str, str], tuple]" = OrderedDict()     # (resolved path, entity) -> (signature, cause, until when by the gateway's clock) of names not read


class _Flight:
    """A read under way: the askers that find it wait for ``done`` and take ``names`` when ``sig`` is theirs."""
    __slots__ = ("sig", "done", "names", "error")

    def __init__(self, sig: Tuple[Any, ...]) -> None:
        self.sig, self.done, self.names, self.error = sig, threading.Event(), None, None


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
                        target = entry.stat() if entry.is_symlink() else None      # a link: the file it points to is the one read
                    except OSError:
                        continue
                    files.append((entry.path, st.st_mtime_ns, st.st_size, st.st_ctime_ns, st.st_ino))
                    if target is not None:
                        files.append((entry.path + "\0->", target.st_mtime_ns, target.st_size, target.st_ctime_ns, target.st_ino))
                    if len(files) > MAX_FILES:
                        return None
        except OSError:
            continue
    return (token, tuple(sorted(files)))


def hashed_peak(count: int) -> int:
    """The bytes the cell names of ``count`` names hold at their peak while they are kept as hashes (:mod:`annzarro.agent.name_set`)."""
    return HASHED_FIXED + HASHED_PEAK_PER_NAME * count


def _table(names: int) -> int:
    """The bytes of the table of a ``set`` of ``names`` entries (16 bytes a slot, a power of two of slots with at most 3/5 of them used: an upper bound of what
    CPython's set grows to)."""
    return 16 << (names * 5 // 3 + 1).bit_length()


class _Strings:
    """The sink of a read that keeps strings: a ``set``. :meth:`nbytes` is what it holds: twice its table as it will be after the next piece (a resize holds the
    old and the new; :func:`_table`) and the string objects (``sys.getsizeof`` each, counted once per occurrence: an upper bound)."""

    def __init__(self) -> None:
        self.out: Set[str] = set()
        self._strings = 0                 # bytes of the string objects

    def nbytes(self) -> int:
        return 2 * max(sys.getsizeof(self.out), _table(len(self.out) + names_gateway.PIECE_ROWS)) + self._strings

    def add(self, names: List[str]) -> None:
        self.out.update(names)
        self._strings += sum(map(sys.getsizeof, names))

    def finish(self) -> Set[str]:
        return self.out


def axis_count(path: str, entity: str) -> int:
    """How many names the axis has, from the length of its index itself (a categorical's codes, a nullable's values; never X's shape)."""
    from annzarro.core import get_reader
    return int(get_reader(path).name_stream(path, entity).count)


def read_set(path: str, entity: str) -> Any:
    """The names of ``entity`` at ``path`` (a :class:`~annzarro.agent.name_set.NameSet` for the cells of an axis of :data:`CHUNKED_FROM` names or more, else a
    ``set`` of strings). Raises ``names_gateway.NotRead`` when they are not read (also when the wait took too long), and the store's own failure."""
    from annzarro.core import get_reader
    with names_gateway.turn():
        stream = get_reader(path).name_stream(path, entity)
        hashed = entity == "cells" and stream.count >= CHUNKED_FROM
        if hashed and hashed_peak(stream.count) > NAMES_READ_LIMIT:
            raise names_gateway.NotRead("the hashes alone would not fit", names_gateway.Cause.LARGE)
        from annzarro.agent.name_set import Builder
        sink: Any = Builder() if hashed else _Strings()
        budget = names_gateway.Budget(NAMES_READ_LIMIT, sink.nbytes)
        for piece in stream.pieces(budget):
            sink.add(piece)
            budget.hold(0, "the names")                                  # what the sink gained, beside what the read holds
        if hashed:
            budget.hold(hashed_peak(sink.rows) - sink.nbytes(), "the hashes joined")
        return sink.finish()


@contextmanager
def _told():
    """A failure of the store becomes the ``NotRead`` that says so."""
    try:
        yield
    except names_gateway.NotRead:
        raise
    except Exception as exc:
        raise names_gateway.NotRead(f"reading the names failed: {exc}", names_gateway.Cause.FAILED) from exc


def names(path: str, entity: str, most: Optional[int] = None) -> Any:
    """The names of ``entity`` at ``path``, kept between calls while the store is unchanged: what supports ``in``. Raises ``names_gateway.NotRead`` when they are
    not read: an axis of more than ``most`` names, :func:`read_set`'s causes, or a failure of the store."""
    with _told():
        count = axis_count(path, entity)
        if most is not None and count > most:
            raise names_gateway.NotRead(f"{count:,} names", names_gateway.Cause.MANY)

        def read() -> Any:
            return read_set(path, entity)
        read.expected = count                                            # type: ignore[attr-defined]   # the room for them is made before they are read
        return names_of(path, entity, read)


def listed(path: str, entity: str) -> List[Any]:
    """The names in the order of their rows, read each time. Raises ``names_gateway.NotRead`` as :func:`names` does; that is kept, apart from the set's."""
    from annzarro.core import get_reader
    with _told():
        key, sig = (os.path.realpath(path), f"{entity} listed"), signature(path, entity)
        with _lock:
            _recall(key, sig)
        try:
            return get_reader(path).name_stream(path, entity).listed().tolist()
        except names_gateway.NotRead as exc:
            _keep_refusal(key, sig, exc.cause)
            raise


def nbytes() -> int:
    """The bytes the kept sets and their indices hold (registered with ``core.name_index``; takes no lock)."""
    return sum(e[3] for e in list(_entries.values()))


def _size(names: Any) -> int:
    """The bytes of a set of strings: the table, the string objects (49 bytes each and their characters; a name with other than ASCII text takes more).
    A ``NameSet`` knows its own."""
    if hasattr(names, "nbytes"):
        return names.nbytes()
    return sys.getsizeof(names) + 49 * len(names) + sum(map(len, names))


def _budget_left() -> int:
    """The bytes the budget leaves the name sets: what the name search indices hold is not theirs."""
    from annzarro.core import name_index
    return name_index.budget_bytes() - name_index.indices_bytes()


def _drop_to(limit: int) -> None:
    """Drop the least recently used sets until the kept ones hold at most ``limit`` bytes (registered with ``core.name_index``; takes no lock of it)."""
    with _lock:
        total = nbytes()
        while _entries and total > limit:
            total -= _entries.popitem(last=False)[1][3]


def _make_room(need: int, key: Tuple[str, str], entry: Optional[list] = None) -> bool:
    """Drop the least recently used sets (and a stale one of ``key``) until ``need`` more bytes fit, and keep ``entry`` as the one of ``key``; False when
    they do not fit the budget at all."""
    left = _budget_left()                                # before the lock: the indices' lock is taken first, never inside this one
    with _lock:
        _entries.pop(key, None)
        if need > left:
            return False                                 # larger than the whole budget: nothing is dropped for a set that is not kept
        total = nbytes()
        while _entries and total + need > left:
            total -= _entries.popitem(last=False)[1][3]
        if entry is not None and total + need <= left:
            _entries[key] = entry
        return total + need <= left


def _recall(key: Tuple[str, str], sig: Optional[Tuple[Any, ...]]) -> None:
    """Raise what the names of ``key`` were refused for, while that is kept. The caller holds :data:`_lock`."""
    kept = _refused.get(key)
    if kept is not None and kept[0] == sig and names_gateway.clock() < kept[2]:
        raise names_gateway.NotRead("the names were not read before", kept[1])


def _keep_refusal(key: Tuple[str, str], sig: Optional[Tuple[Any, ...]], cause: names_gateway.Cause) -> None:
    if cause in (names_gateway.Cause.BUSY, names_gateway.Cause.CHANGED):           # nothing is known of this store, or of what it is now
        return
    slow = cause is names_gateway.Cause.SLOW
    if sig is None and not slow:                                         # nothing would tell that the store changed
        return
    with _lock:
        _refused[key] = (sig, cause, names_gateway.clock() + names_gateway.SLOW_KEPT_S if slow else float("inf"))
        _refused.move_to_end(key)
        while len(_refused) > MAX_REFUSED:
            _refused.popitem(last=False)


def names_of(path: str, entity: str, read: Callable[[], Any]) -> Any:
    """The names ``read()`` gives, from the cache when the store is unchanged since they were read; the ``NotRead`` it raises is kept too. The
    same set object is returned for the same store, so ``redact.name_index`` and :func:`index` can tell it again. ``read.expected``, when it has
    one, is how many names it will read (the room is made for them before it runs). Raises ``NotRead`` as well when other reads took too long."""
    try:
        key = (os.path.realpath(path), entity)
        sig = signature(path, entity)
    except Exception:                                    # a path that cannot be stat'ed is read, not cached
        return read()
    if sig is None:
        with _lock:
            _recall(key, sig)
        try:
            return read()
        except names_gateway.NotRead as exc:
            _keep_refusal(key, sig, exc.cause)
            raise
    until = time.monotonic() + names_gateway.WAIT_S
    while True:
        with _lock:
            held = _entries.get(key)
            if held is not None and held[0] == sig:
                _entries.move_to_end(key)
                return held[1]
            _recall(key, sig)
            flight = _flights.get(key)
            mine = flight is None
            if mine:
                flight = _flights[key] = _Flight(sig)
        if mine:
            break
        if not flight.done.wait(max(until - time.monotonic(), 0)):
            raise names_gateway.NotRead("the read of these names did not end", names_gateway.Cause.BUSY)
        if flight.sig == sig:
            if flight.error is not None:
                raise flight.error                          # the failure of the one read, not a read each
            return flight.names
    try:
        with names_gateway.turn():
            expected = getattr(read, "expected", None)
            if isinstance(expected, int) and expected > 0:
                per = HASHED_PER_NAME if entity == "cells" and expected >= CHUNKED_FROM else PER_NAME      # the cell names of a long axis are kept as hashes
                _make_room(expected * per, key)                         # the old sets go before the new one is read
            found = flight.names = read()
            size = _size(found)
            _make_room(size, key, [sig, found, None, size])
            return found
    except BaseException as exc:
        flight.error = exc
        if isinstance(exc, names_gateway.NotRead):
            _keep_refusal(key, sig, exc.cause)
        raise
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
            _refused.clear()
            return
        try:
            real = os.path.realpath(dataset_path)
        except Exception:
            real = dataset_path
        for kept in (_entries, _refused):
            for key in [k for k in kept if k[0] in (real, dataset_path)]:
                del kept[key]


def _register() -> None:
    from annzarro.core import name_index
    name_index.register_bytes("names_cache", nbytes, _drop_to)


_register()
