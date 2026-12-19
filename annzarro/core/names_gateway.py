"""The one place the cell and gene names are read for an agent, within a fixed amount of memory.

The check, the redaction and the numbers an agent asks for need the names of an axis: up to three million of them, from a store anybody wrote. zarr and
HDF5 decode a chunk whole, whatever it decodes to, so **neither of them decodes a chunk of names here**: the raw chunk is fetched (its file; h5py's
``read_direct_chunk``) after its stored size was looked at, and decoded by a decoder of this module into a buffer no larger than the room that is left.

**The room.** A :class:`Budget` counts what a read holds: what the reader of the names keeps (its sink), the stored chunk, the decoded chunk, a decoder's own
scratch memory, and :data:`WORKSPACE` for the pieces being parsed. A chunk of a fixed-width array, of codes, of a mask or of string references decodes to its
rows times its item size (the CHUNK's rows, which may be more than the axis has) and to no other number: that product is compared with the room before the
file is opened. A chunk of variable-length strings states its size in its header (blosc, lz4, zstd) or is inflated until it ends or the room does (gzip, zlib).

**What is read** (:class:`ZarrArray`, :class:`H5Dataset`): one-dimensional arrays of a local store.

* zarr, formats 2 and 3: ``vlen-utf8`` strings and fixed-width text, bytes, numbers and flags, with no compressor or one of gzip, zlib, blosc, lz4 and zstd,
  and a crc32c checksum around it; in format 3 also in shards (:class:`_Shards`), whose index is checked as a whole before a chunk is fetched by it.
* .h5ad: contiguous and compact datasets of fixed-width items (HDF5 copies a slice: there is no chunk to decode), chunked ones with shuffle, gzip, lzf and
  fletcher32, and variable-length strings, whose references (a length, the address of a heap collection, an index in it) are summed before a string is made
  and whose strings are taken out of the file's global heap here.

Everything else (shards within shards, another codec or filter, a remote store, a virtual or external dataset) and everything that does not decode to what its
metadata says is :class:`NotRead`: the caller goes on without the names (``check`` withholds the free text), and nothing is handed to zarr or HDF5 instead.

**One read at a time** (:func:`turn`): the room is the process's, not a read's. Who waits longer than :data:`WAIT_S` gets ``NotRead``, and a read itself ends after
:data:`READ_S` seconds: the look at the clock is between two pieces, two chunks and two steps of a decoder in Python, so one call into a library may run past it.
**Why not:** every ``NotRead`` has a :class:`Cause`, whose value is the sentence an agent is told.

**Who comes here.** ``agent.names_cache`` for a set of names, and, while an agent's tool runs (:func:`bounded`), the readers' own methods that list names:
they ask :func:`active` and answer from :meth:`Index.listed`. The page's requests read as they always did.
"""
from __future__ import annotations

import contextvars
import enum
import os
import struct
import sys
import threading
import time
import zlib
from contextlib import contextmanager
from typing import Iterator, List, Optional

import numpy as np

from . import store_confine

READ_LIMIT = 500 << 20         # chosen: 600 MB for the names, less a margin of 100 MB for the rest of the call (the check, the redactor, the answer)
WORKSPACE = 32 << 20           # chosen over a measured 17 MB (test_names_gateway.py): what the piece being parsed holds besides the chunk
MADE_LIMIT = 8 << 30           # chosen: the bytes one read may decode in all; a small file can decode to any number of chunks, and others wait for the turn
CHUNK_WORK = 1 << 18           # chosen: the bytes a chunk counts for under MADE_LIMIT beside its own (a file opened, or a chunk that was never written): 32,768 chunks
WAIT_S = 10.0                  # chosen, as evaluate.TIME_BUDGET_S: how long a request waits for the read of another one
READ_S = 8.0                   # chosen: how long one read may take; under WAIT_S, so that who waits for it still gets the turn after it
SLOW_KEPT_S = 300.0            # chosen: how long names that took longer are not tried again (agent.names_cache)
PIECE_ROWS = 32768             # chosen: the most names handed over together
PIECE_BYTES = 1 << 20          # chosen: the encoded bytes parsed together (a longer name is taken alone)
GZIP_MEMBERS = 10_000          # chosen: the most members of one gzip chunk (each costs a new decoder)
ABSENT = 2 ** 64 - 1           # zarr's: the offset and the length of a chunk that a shard does not hold
FEED = 1 << 16                 # chosen: the compressed bytes handed to zlib together


clock = time.monotonic         # the tests give their own


class Cause(enum.Enum):
    """Why names are not read: the end of a sentence "... were not read: "."""
    MANY = "there are more than {most:,} of them"
    LARGE = "they are larger than what is read of names at once"
    FORM = "what the dataset stores of them cannot be read here"          # no bounded decoder, or bytes that do not decode
    REMOTE = "the dataset is remote"
    OLD = "the installed h5py is too old to read them a part at a time"
    FAILED = "reading them failed"
    NO_DATASET = "there is no dataset to read them from"
    SLOW = f"reading them took more than {READ_S:g} seconds. Ask again in {SLOW_KEPT_S / 60:g} minutes"
    BUSY = "another read of names did not end in time. Ask again"
    CHANGED = "the dataset was changed while they were read. Ask again"


class NotRead(Exception):
    """The names are not read: ``cause`` says why, for an agent; ``why`` says more, for a developer (it can quote the store)."""

    def __init__(self, why: str, cause: Cause = Cause.FORM):
        super().__init__(why)
        self.cause = cause


_turn = threading.RLock()
_bounded: contextvars.ContextVar = contextvars.ContextVar("names_bounded", default=False)


@contextmanager
def turn():
    """The right to read names: one thread of the process has it (and may ask again)."""
    if not _turn.acquire(timeout=WAIT_S):
        raise NotRead("another read of names is under way", Cause.BUSY)
    try:
        yield
    finally:
        _turn.release()


@contextmanager
def bounded():
    """While this runs, the readers list names through this module only."""
    token = _bounded.set(True)
    try:
        yield
    finally:
        _bounded.reset(token)


def active() -> bool:
    return _bounded.get()


class Budget:
    """The bytes a read may hold: ``limit`` less what is held (:meth:`hold`, undone at the end of a :meth:`frame`) and what ``sink()`` says the reader keeps. And
    its time, :data:`READ_S` from here on."""

    def __init__(self, limit: int, sink=None):
        self.limit, self.sink, self.used, self.made, self.until = limit, sink or (lambda: 0), 0, 0, clock() + READ_S

    def room(self) -> int:
        return self.limit - self.used - self.sink()

    def hold(self, size: int, what: str) -> None:
        if size > self.room():
            raise NotRead(f"{what} would hold {size:,} bytes, {self.room():,} are left", Cause.LARGE)
        self.used += size

    def make(self, size: int) -> None:
        self.on_time()
        self.made += size
        if self.made > MADE_LIMIT:
            raise NotRead(f"the names decode to more than {MADE_LIMIT:,} bytes", Cause.LARGE)

    def on_time(self) -> None:
        if clock() > self.until:
            raise NotRead(f"the names take more than {READ_S:g} s to read", Cause.SLOW)

    def timed(self, pieces: Iterator) -> Iterator:
        """``pieces``, with a look at the clock after each."""
        for piece in pieces:
            self.on_time()
            yield piece

    @contextmanager
    def frame(self):
        before = self.used
        try:
            yield
        finally:
            self.used = before


# ------------------------------------------------------------------------------------------------ the decoders: never more than they are told

def _inflate(data, wbits: int, expected: Optional[int], budget: Budget) -> np.ndarray:
    """A gzip (``wbits`` 31, several members too) or zlib (15) stream, inflated a megabyte at a time into ``expected`` bytes, or into the room there is (memory
    that is not written to is not held)."""
    limit = expected if expected is not None else max(min(budget.room(), 1040 * len(data) + FEED), 0)          # deflate makes at most 1,032 bytes of one
    out = np.zeros(limit, dtype=np.uint8)
    view, total, at, pending, members = memoryview(out), 0, 0, b"", 1
    inflater = zlib.decompressobj(wbits)
    while True:
        budget.on_time()
        if not pending:
            pending = bytes(data[at:at + FEED])
            at += len(pending)
        try:
            got = inflater.decompress(pending, min(1 << 20, limit - total + 1))
        except zlib.error as exc:
            raise NotRead(f"a compressed chunk does not decode: {exc}") from exc
        if total + len(got) > limit:
            raise NotRead(f"a chunk decodes to more than {limit:,} bytes", Cause.LARGE if expected is None else Cause.FORM)
        view[total:total + len(got)] = got
        total += len(got)
        if not inflater.eof:
            pending = inflater.unconsumed_tail
            if not pending and at >= len(data) and not got:
                raise NotRead("a compressed chunk ends before its end")
            continue
        pending = inflater.unused_data
        if wbits != 31 or (not pending and at >= len(data)):
            break
        members += 1
        if members > GZIP_MEMBERS:
            raise NotRead(f"a gzip chunk of more than {GZIP_MEMBERS:,} members")
        inflater = zlib.decompressobj(wbits)
    if expected is not None and total != expected:
        raise NotRead(f"a chunk decodes to {total:,} bytes, not {expected:,}")
    return out[:total]


def _lzf(data, expected: int, budget: Budget) -> np.ndarray:
    """An LZF block (h5py's ``lzf`` filter) of exactly ``expected`` bytes."""
    data, out, i, o, end, look = bytes(data), bytearray(expected), 0, 0, len(data), 0
    try:
        while i < end:
            if i >= look:
                budget.on_time()
                look = i + FEED
            c = data[i]
            i += 1
            if c < 32:                                                  # c + 1 bytes as they are
                n = c + 1
                piece = data[i:i + n]
                i += n
            else:                                                       # a repeat of what was written
                n = c >> 5
                if n == 7:
                    n += data[i]
                    i += 1
                back = ((c & 31) << 8) + data[i] + 1
                i += 1
                n += 2
                if back > o:
                    raise NotRead("an lzf chunk refers to bytes before its start")
                piece = bytes(out[o - back:min(o - back + n, o)])
                if back < n:
                    piece = (piece * (n // back + 1))[:n]
            if len(piece) != n or o + n > expected:
                raise NotRead("an lzf chunk does not decode to its size")
            out[o:o + n] = piece
            o += n
    except IndexError:
        raise NotRead("an lzf chunk ends before its end") from None
    if o != expected:
        raise NotRead("an lzf chunk does not decode to its size")
    return np.frombuffer(out, dtype=np.uint8)


def _zstd_content_size(header) -> Optional[int]:
    """The decoded size a zstd frame states in its header; None when it states none."""
    if bytes(header[:4]) != b"\x28\xb5\x2f\xfd" or len(header) <= 5:
        return None
    descriptor = header[4]
    single, flag, dictionary = (descriptor >> 5) & 1, descriptor >> 6, (0, 1, 2, 4)[descriptor & 3]
    at, width = 5 + (0 if single else 1) + dictionary, (1 if single else 0, 2, 4, 8)[flag]
    return int.from_bytes(header[at:at + width], "little") + (256 if flag == 1 else 0) if width else None


def _stated(name: str, data):
    """``(decoded size, scratch bytes)`` from the header of a blosc, lz4 or zstd chunk. blosc gives each of its threads three blocks of scratch; lz4 and zstd
    decode straight into the buffer."""
    if name == "blosc" and len(data) >= 16:
        size, block, stored = (int.from_bytes(data[k:k + 4], "little") for k in (4, 8, 12))
        if stored > len(data):
            raise NotRead("a blosc chunk ends before its end")
        from numcodecs import blosc
        return size, 3 * block * min(blosc.get_nthreads(), size // max(block, 1) + 1)
    if name == "lz4" and len(data) >= 4:
        return int.from_bytes(data[:4], "little"), 0
    return (_zstd_content_size(data) if name == "zstd" else None), 0


def _decompress(name: str, data, expected: Optional[int], budget: Budget) -> np.ndarray:
    if name in ("gzip", "zlib"):
        return _inflate(data, 31 if name == "gzip" else 15, expected, budget)
    if name == "lzf":
        return _lzf(data, expected, budget)
    size, scratch = _stated(name, data)
    if not size or (expected is not None and size != expected):
        raise NotRead(f"a {name} chunk states {size} decoded bytes" + (f", not {expected:,}" if expected is not None else ""))
    import numcodecs
    with budget.frame():
        budget.hold((size if expected is None else 0) + scratch, "a decoded chunk")          # an expected size is held already
        out = np.zeros(size, dtype=np.uint8)
        try:
            numcodecs.get_codec({"id": name}).decode(data, out=out)                          # raises when the chunk decodes to more
        except Exception as exc:                                                             # noqa: BLE001  each codec has its own
            raise NotRead(f"a {name} chunk does not decode to {size:,} bytes: {exc}") from exc
    return out


def _crc32c(data):
    """``data`` without the checksum that ends it."""
    body = memoryview(data)[:-4]
    try:
        import google_crc32c                                                                 # zarr 3 brings it; a store with this codec opens only there
    except ImportError:
        return body
    if len(data) < 4 or google_crc32c.value(body) != int.from_bytes(data[-4:], "little"):
        raise NotRead("a chunk does not match its checksum")
    return body


def _fletcher32(data, budget: Budget):
    import numcodecs
    with budget.frame():
        budget.hold(len(data), "a checked chunk")
        try:
            return numcodecs.Fletcher32().decode(data)
        except Exception as exc:                                                             # noqa: BLE001
            raise NotRead(f"a chunk does not match its checksum: {exc}") from exc


def _unshuffle(data, width: int, budget: Budget) -> np.ndarray:
    """The bytes of the items put together again: the filter wrote the first bytes of all items, then the second ones."""
    data, n = np.frombuffer(data, dtype=np.uint8), len(data) // max(width, 1)
    if width <= 1 or n <= 1:
        return data
    with budget.frame():
        budget.hold(len(data), "an unshuffled chunk")
        out = np.empty(len(data), dtype=np.uint8)
        out[:n * width].reshape(n, width)[...] = data[:n * width].reshape(width, n).T
        out[n * width:] = data[n * width:]
        return out


def _decode(steps, data, expected: Optional[int], budget: Budget) -> np.ndarray:
    """``data`` with ``steps`` (``(name, argument)``) undone one after the other, as bytes: exactly ``expected`` of them when that is known."""
    for name, argument in steps:
        if name == "crc32c":
            data = _crc32c(data)
        elif name == "fletcher32":
            data = _fletcher32(data, budget)
        elif name == "shuffle":
            data = _unshuffle(data, argument, budget)
        else:
            data = _decompress(name, data, expected, budget)
    if expected is not None and len(data) != expected:
        raise NotRead(f"a chunk decodes to {len(data):,} bytes, not {expected:,}")
    budget.make(len(data))
    return np.frombuffer(data, dtype=np.uint8) if not isinstance(data, np.ndarray) else data


# ------------------------------------------------------------------------------------------------ strings out of their encoded bytes

def _split(joined: bytes, lengths) -> List[str]:
    """The names of ``joined``, which a newline separates; by their byte ``lengths`` where a name holds a newline itself."""
    names = joined.decode("utf-8").split("\n")
    if len(names) != len(lengths):
        names, at = [], 0
        for size in lengths.tolist():
            names.append(joined[at:at + size].decode("utf-8"))
            at += size + 1
    return names


def _same_length(window: np.ndarray, most: int):
    """``(names, bytes)`` of the items at the start of ``window`` when all that fit it have the length of the first (barcodes do), else None."""
    width = 4 + int(window[:4].view("<u4")[0])
    n = min(window.size // width, most)
    if n < 2:
        return None
    records = window[:n * width].reshape(n, width)
    if not (np.ascontiguousarray(records[:, :4]).view("<u4") == width - 4).all():
        return None
    out = np.full((n, width - 3), 10, dtype=np.uint8)
    out[:, :-1] = records[:, 4:]
    return _split(out.tobytes()[:-1], np.full(n, width - 4)), n * width


def _zero_runs(window: np.ndarray, most: int):
    """``(names, bytes)`` of the items at the start of ``window`` found by their headers: the length of an item under 16 MiB ends in a zero byte that text
    follows, so a header ends where a run of zero bytes does. The first item starts at 0 and each next one must start where the one before it ended, so the
    items up to the first that does not are right whatever the names hold (a NUL, an empty name or a length of 256 only ends them early)."""
    zero = window == 0
    heads = np.flatnonzero(zero[:-1] & ~zero[1:])[:most + 1] - 3
    if not heads.size or heads[0] != 0:
        return [], 0
    lengths = window[heads[:, None] + np.arange(4)].view("<u4").ravel().astype(np.int64)
    after = heads + 4 + lengths
    broken = np.flatnonzero(after[:-1] != heads[1:])
    n = min(int(broken[0]) + 1 if broken.size else heads.size, most)
    n = min(n, int(np.searchsorted(after[:n], window.size, side="right")))
    if not n:
        return [], 0
    end = int(after[n - 1])
    keep = np.ones(end, dtype=bool)
    for k in range(4):
        keep[heads[:n] + k] = False
    keep[heads[1:n] + 3] = True                                                              # the last byte of a later header becomes the newline
    out = window[:end].copy()
    out[heads[1:n] + 3] = 10
    return _split(out[keep].tobytes(), lengths[:n]), end


def vlen_names(chunk: np.ndarray, rows: int, valid: int, budget: Budget) -> Iterator[List[str]]:
    """The first ``valid`` names of a decoded ``vlen-utf8`` chunk of ``rows`` items (a count, then a length and the bytes of each), a window at a time. Every
    window starts where an item does; where neither way of finding many items at once gets on, the items are taken one by one."""
    if chunk.size < 4 or int(chunk[:4].view("<u4")[0]) != rows:
        raise NotRead("a chunk of strings does not hold its rows")
    at, done, alone = 4, 0, 64
    while done < valid:
        if at + 4 > chunk.size:
            raise NotRead("a chunk of strings ends before its names do")
        window, most = chunk[at:at + PIECE_BYTES], min(valid - done, PIECE_ROWS)
        names, size = _same_length(window, most) or _zero_runs(window, most)
        if len(names) < min(alone, most):                                                    # slow going: more and more names one by one before the next try
            names, size, alone = [], 0, min(2 * alone, PIECE_ROWS)
            while len(names) < min(alone, most) and (not names or size < PIECE_BYTES):
                head = chunk[at + size:at + size + 4]
                length = int(head.view("<u4")[0]) if head.size == 4 else chunk.size
                start = at + size + 4
                if start + length > chunk.size:
                    raise NotRead("a name runs past the end of its chunk")
                if length > PIECE_BYTES:
                    if names:
                        break
                    with budget.frame():
                        budget.hold(5 * length, "a name")
                names.append(chunk[start:start + length].tobytes().decode("utf-8"))
                size += 4 + length
        else:
            alone = 64
        yield names
        at += size
        done += len(names)


# ------------------------------------------------------------------------------------------------ an array, one chunk at a time

class _Array:
    """A 1-D array of ``n`` rows. ``dtype`` is None for variable-length strings. :meth:`arrays` gives the rows of a fixed-width array as numpy slices,
    :meth:`pieces` the rows of any array as lists (a row with no value is None)."""

    n: int
    dtype: Optional[np.dtype]
    fill = None
    strip_nul = False                  # a fixed-width HDF5 string that ends at its first NUL

    def _chunks(self, budget: Budget, width: Optional[int]):
        """``(decoded bytes or None for a chunk that was never written, rows of the chunk, rows of it inside the array)`` of every chunk, in order; the
        bytes count as held until the next one is asked for. ``width``: the bytes of a row, None for ``vlen-utf8``."""
        rows, steps = self._layout(budget)
        if rows is None:                                                                     # no chunk to decode: slices, as they lie in the file
            yield from self._slices(budget, width)
            return
        for k, lo in enumerate(range(0, self.n, rows)):
            valid = min(rows, self.n - lo)
            budget.make(CHUNK_WORK)
            with budget.frame():
                expected = None if width is None else rows * width
                if expected is not None:
                    budget.hold(expected, "a chunk")                                         # before anything is opened
                with budget.frame():
                    data, skipped = self._fetch(k, lo, budget)
                    if data is not None:
                        data = _decode([s for s in steps if s not in skipped], data, expected, budget)
                if expected is None and data is not None:
                    budget.hold(len(data), "a chunk")
                if data is None:
                    budget.make(8 * valid)                                                   # rows of the fill value take their time too
                yield data, rows, valid
                data = None

    def arrays(self, budget: Budget) -> Iterator[np.ndarray]:
        step = max(min(PIECE_BYTES // max(self.dtype.itemsize, 1), PIECE_ROWS), 1)
        for data, _, valid in self._chunks(budget, self.dtype.itemsize):
            values = None if data is None else data.view(self.dtype)
            for a in range(0, valid, step):
                k = min(step, valid - a)
                yield np.full(k, self.fill, dtype=self.dtype) if values is None else values[a:a + k]

    def pieces(self, budget: Budget) -> Iterator[List]:
        if self.dtype is None:
            for data, rows, valid in self._chunks(budget, None):
                yield from _filled(self.fill, valid) if data is None else vlen_names(data, rows, valid, budget)
            return
        if self.dtype.itemsize > PIECE_BYTES:
            budget.hold(6 * self.dtype.itemsize, "a name")
        for values in self.arrays(budget):
            values = values.tolist()
            if self.dtype.kind == "S":
                values = [(v.split(b"\0", 1)[0] if self.strip_nul else v).decode("utf-8") for v in values]
            yield values


def _filled(value, n: int) -> Iterator[List]:
    for a in range(0, n, PIECE_ROWS):
        yield [value] * min(PIECE_ROWS, n - a)


def _array_meta(array) -> dict:
    """The metadata zarr itself decodes ``array`` with, as the dict its ``.zarray`` or ``zarr.json`` holds: from the opened array (a consolidated listing is what
    zarr read, when there is one), not what the file on disk says now."""
    meta = getattr(array, "metadata", None)
    if meta is not None and hasattr(meta, "to_dict"):
        return meta.to_dict()
    return {"zarr_format": 2, "dtype": array.dtype.str, "compressor": array.compressor.get_config() if array.compressor is not None else None,
            "filters": [f.get_config() for f in (array.filters or [])]}


class _Shards:
    """The chunks of an array that lie together in the files of shards (zarr format 3, ``sharding_indexed``; anndata's default). A shard holds its chunks in any
    order and, at its start or its end, an index: the offset and the length of each, or twice :data:`ABSENT` for one that was never written. One index is held
    at a time. Every chunk it lists must lie inside the shard, outside the index, and share no byte with another: so a shard never gives more stored bytes than
    it has, and what its chunks decode to counts as it does for any chunk."""

    def __init__(self, meta: dict):
        self.meta, self.config = meta, meta["codecs"][0].get("configuration") or {}
        self.at = (-1, None, None)                                                           # the shard at hand, the file it was in, its index

    def layout(self, budget: Budget) -> int:
        """The rows of a chunk. The index is sized by the metadata, and held for as long as the names are read."""
        if len(self.meta["codecs"]) != 1 or (self.config.get("codecs") or [{}])[0].get("name") == "sharding_indexed":
            raise NotRead("sharding_indexed with another codec around it, or within another, has no bounded decoder")
        outer, inner = ((c.get("chunk_shape") or ()) for c in (self.meta["chunk_grid"].get("configuration") or {}, self.config))
        if [type(n) for n in outer] != [int] or [type(n) for n in inner] != [int] or not 0 < inner[0] <= outer[0] or outer[0] % inner[0]:
            raise NotRead(f"shards of {outer} rows with chunks of {inner} are not understood")
        first, *rest = self.config.get("index_codecs") or [{}]
        order = {"little": "<u8", "big": ">u8"}.get((first.get("configuration") or {}).get("endian"))
        self.location, self.checked = self.config.get("index_location", "end"), bool(rest)
        if first.get("name") != "bytes" or order is None or [c.get("name") for c in rest] not in ([], ["crc32c"]) or self.location not in ("start", "end"):
            raise NotRead("the index of the shards has no bounded decoder")
        self.order, self.per, self.at = np.dtype(order), outer[0] // inner[0], (-1, None, None)
        self.size = 16 * self.per + 4 * self.checked
        budget.hold(self.size, "the index of a shard")
        return inner[0]

    def fetch(self, path, k: int, budget: Budget) -> Optional[bytes]:
        """The stored bytes of the chunk ``k`` of the array, None when it was never written; ``path(shard)`` is the file of a shard."""
        shard, k = divmod(k, self.per)
        at, file, index = self.at
        if at == shard and index is None:
            return None
        try:
            with store_confine.open_checked(path(shard), "rb") as fh:
                stat = os.fstat(fh.fileno())
                now = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
                if at != shard:
                    self.at = at, file, index = (-1, None, None)                             # one index at a time
                    index = self._index(fh, stat.st_size, budget)
                    self.at = (shard, now, index)
                elif now != file:
                    raise NotRead("a shard was changed while it was read", Cause.CHANGED)
                begin, length = index[k].tolist()
                if begin == length == ABSENT:
                    return None
                budget.hold(length, "a stored chunk")
                return self._bytes(fh, begin, length)
        except FileNotFoundError:
            if at == shard:                                                                  # its index was read, so it was there
                raise NotRead("a shard was changed while it was read", Cause.CHANGED) from None
            self.at = (shard, None, None)
            return None

    def _bytes(self, fh, at: int, size: int) -> bytes:
        data = os.pread(fh.fileno(), size, at)
        if len(data) != size:
            raise NotRead("a shard was cut while it was read", Cause.CHANGED)                 # its size was looked at before
        return data

    def _index(self, fh, stored: int, budget: Budget) -> np.ndarray:
        """The index of a shard of ``stored`` bytes, a row ``(offset, length)`` for each chunk, when all of them can be true."""
        if stored < self.size:
            raise NotRead("a shard is shorter than its index")
        budget.make(8 * self.size)                                                           # it is sorted: slow for its bytes
        low, high = (self.size, stored) if self.location == "start" else (0, stored - self.size)
        with budget.frame():
            budget.hold(4 * self.size, "the index of a shard")                               # what the comparisons below make, beside the index itself
            data = self._bytes(fh, 0 if low else high, self.size)
            index = np.frombuffer(_crc32c(data) if self.checked else data, dtype=self.order).reshape(-1, 2)
            there = (index != ABSENT).any(axis=1)
            begin, length = index[there, 0], index[there, 1]
            if (length > high - low).any() or (begin < low).any() or (begin > high - length).any():
                raise NotRead("the index of a shard places a chunk outside its shard")
            order = np.argsort(begin, kind="stable")
            begin, length = begin[order], length[order]
            if (begin[:-1] + length[:-1] > begin[1:]).any():
                raise NotRead("the index of a shard places chunks that share bytes")
        return index


class ZarrArray(_Array):
    """An array of a zarr store in a local ``directory`` (None for any other store, which is not read)."""

    def __init__(self, array, directory: Optional[str]):
        self.array, self.directory, self.n, self.key = array, directory, int(array.shape[0]), str
        self.meta, self.shards = _array_meta(array), None
        if (self.meta.get("codecs") or [{}])[0].get("name") == "sharding_indexed":
            self.shards = _Shards(self.meta)
            self.meta = {**self.meta, "codecs": self.shards.config.get("codecs") or [{}]}    # those of a chunk
        self.folders = self._folders()
        strings = self.meta.get("dtype") == "|O" or (self.meta.get("codecs") or [{}])[0].get("name") == "vlen-utf8"
        self.dtype = None if strings else np.dtype(array.dtype)
        self.fill = array.fill_value if array.fill_value is not None or self.dtype is None else np.zeros((), self.dtype)[()]

    def _layout(self, budget: Budget):
        meta, steps = self.meta, []
        if self.directory is None:
            raise NotRead("the names of a remote store are not read", Cause.REMOTE)
        rows = int(self.array.chunks[0]) or 1 if self.shards is None else self.shards.layout(budget)
        if self.dtype is not None and self.dtype.kind not in "SUiufb":
            raise NotRead(f"names of the type {self.dtype} are not read")
        if meta["zarr_format"] == 2:
            if [f.get("id") for f in (meta.get("filters") or [])] != ([] if self.dtype is not None else ["vlen-utf8"]):
                raise NotRead("a filter of the names has no bounded decoder")
            if meta.get("compressor"):
                steps = [(meta["compressor"]["id"], None)]
        else:
            first, *rest = meta["codecs"]
            if meta["chunk_grid"].get("name") != "regular" or first.get("name") not in ("vlen-utf8", "bytes"):
                raise NotRead(f"the {first.get('name')} layout of the names has no bounded decoder")
            if (first.get("configuration") or {}).get("endian") == "big" and self.dtype is not None:
                self.dtype = self.dtype.newbyteorder(">")
            steps = [(c.get("name"), None) for c in reversed(rest)]
            encoding = meta.get("chunk_key_encoding") or {}
            if encoding.get("name") == "default":
                self.key = ("c" + (encoding.get("configuration") or {}).get("separator", "/") + "{}").format
            elif encoding.get("name") != "v2":
                raise NotRead("the chunk files of the names cannot be told")
        compressors = [name for name, _ in steps if name != "crc32c"]
        if len(compressors) > 1 or len(steps) - len(compressors) > 1 or not set(compressors) <= {"gzip", "zlib", "blosc", "lz4", "zstd"}:
            raise NotRead(f"the codecs {[name for name, _ in steps]} of the names have no bounded decoder")
        return rows, steps

    def _folders(self):
        """What tells whether a file was made or removed beside the chunks: the folder of the array and that of its chunks, None for one that is not there."""
        out = []
        for name in (".", "c") if self.directory is not None else ():
            try:
                stat = os.stat(os.path.join(self.directory, name))
                out.append((stat.st_dev, stat.st_ino, stat.st_mtime_ns))
            except OSError:
                out.append(None)
        return out

    def _fetch(self, k: int, lo: int, budget: Budget):
        data = self._stored_chunk(k, budget)
        if data is None and (self.folders[0] is None or self._folders() != self.folders):     # not there: never written, or gone since the read began
            raise NotRead("chunks went away while they were read", Cause.CHANGED)
        return data, ()

    def _stored_chunk(self, k: int, budget: Budget) -> Optional[bytes]:
        if self.shards is not None:
            return self.shards.fetch(lambda shard: os.path.join(self.directory, self.key(shard)), k, budget)
        try:
            with store_confine.open_checked(os.path.join(self.directory, self.key(k)), "rb") as fh:
                stored = os.fstat(fh.fileno()).st_size
                budget.hold(stored, "a stored chunk")
                return fh.read(stored)
        except FileNotFoundError:
            return None


# ------------------------------------------------------------------------------------------------ an HDF5 dataset

_REFERENCE = np.dtype([("length", "<u4"), ("address", "<u8"), ("index", "<u4")])           # how a variable-length string stands in a dataset
_COLLECTION = np.dtype([("signature", "S4"), ("version", "<u4"), ("size", "<u8")])         # how a collection of the global heap begins
_FILTERS = {1: "zlib", 2: "shuffle", 3: "fletcher32", 32000: "lzf"}


class H5Dataset(_Array):
    """A 1-D dataset of an open .h5ad file."""

    def __init__(self, ds):
        import h5py
        self.ds, self.n, self.fill = ds, int(ds.shape[0]), ds.fillvalue
        text = h5py.check_string_dtype(ds.dtype)
        self.dtype = None if text is not None and text.length is None else np.dtype(ds.dtype)
        if self.dtype is None:
            self.fill = ""

    def _layout(self, budget: Budget):
        """``(rows of a chunk or None where there are no chunks, the filters in the order they are undone)``."""
        import h5py
        kind, plist = self.ds.id.get_type(), self.ds.id.get_create_plist()
        if self.dtype is None:
            known = self.ds.file.driver == "sec2" and self.ds.file.id.get_create_plist().get_sizes() == (8, 8)
        elif self.dtype.kind == "S":
            known, self.strip_nul = kind.get_strpad() in (h5py.h5t.STR_NULLPAD, h5py.h5t.STR_NULLTERM), kind.get_strpad() == h5py.h5t.STR_NULLTERM
        else:
            known = self.dtype.kind in "iufb" and kind.equal(h5py.h5t.py_create(self.ds.dtype, logical=True))
        layout = plist.get_layout()
        if not known or layout == h5py.h5d.VIRTUAL or plist.get_external_count() or (layout == h5py.h5d.COMPACT and self.dtype is None):
            raise NotRead("the names are stored in a way that has no bounded decoder")
        if layout != h5py.h5d.CHUNKED:
            return None, []
        filters = [plist.get_filter(k) for k in range(plist.get_nfilters())]
        steps = [(_FILTERS.get(code, f"filter {code}"), values[0] if code == 2 and values else None) for code, _, values, _ in filters]
        names = [name for name, _ in steps]
        if names not in [a + b + c for a in ([], ["shuffle"]) for b in ([], ["zlib"], ["lzf"]) for c in ([], ["fletcher32"])]:
            raise NotRead(f"the filters {names} of the names have no bounded decoder")
        missing = [name for name in ("chunk_iter", "read_direct_chunk") if not hasattr(self.ds.id, name)]
        if missing:                                                                          # the wheels of h5py before 3.10 have no chunk_iter (their HDF5 is 1.12.2)
            raise NotRead(f"h5py {h5py.__version__} has no {missing}", Cause.OLD)
        chunks = -(-self.n // self.ds.chunks[0])
        budget.hold(8 * chunks, "the list of the chunks")
        self._steps, self._stored = steps, np.full(chunks, -1, dtype=np.int64)               # the stored bytes of each chunk; -1: never written
        self.ds.id.chunk_iter(self._see)
        return int(self.ds.chunks[0]), steps[::-1]

    def _see(self, info) -> None:
        k = info.chunk_offset[0] // self.ds.chunks[0]
        if k < self._stored.size:
            self._stored[k] = info.size

    def _fetch(self, k: int, lo: int, budget: Budget):
        if self._stored[k] < 0:
            return None, ()
        budget.hold(int(self._stored[k]), "a stored chunk")
        mask, data = self.ds.id.read_direct_chunk((lo,))
        return data, [step for i, step in enumerate(self._steps) if mask >> i & 1]           # the filters that were left out for this chunk

    def _slices(self, budget: Budget, width: int):
        step = max(min(PIECE_BYTES // width, PIECE_ROWS), 1)
        offset = self.ds.id.get_offset() if self.dtype is None else None
        for lo in range(0, self.n, step):
            valid = min(step, self.n - lo)
            with budget.frame():
                if width > PIECE_BYTES:
                    budget.hold(width, "a name")
                budget.make(valid * width)
                if self.dtype is not None:
                    yield self.ds[lo:lo + valid].view(np.uint8), valid, valid
                else:
                    yield None if offset is None else np.frombuffer(self._bytes(offset + lo * width, valid * width), dtype=np.uint8), valid, valid

    def _bytes(self, at: int, size: int) -> bytes:
        data = os.pread(self.ds.file.id.get_vfd_handle(), size, at)
        if len(data) != size:
            raise NotRead("the file ends before its names do")
        return data

    def pieces(self, budget: Budget) -> Iterator[List]:
        if self.dtype is not None:
            yield from super().pieces(budget)
            return
        for data, _, valid in self._chunks(budget, _REFERENCE.itemsize):
            if data is None:
                yield from _filled("", valid)
                continue
            references = data.view(_REFERENCE)[:valid]
            at = 0
            while at < valid:
                part = references[at:at + PIECE_ROWS]
                n = max(int(np.searchsorted(np.cumsum(part["length"], dtype=np.int64), PIECE_BYTES, side="right")), 1)         # the lengths, before a string is made
                with budget.frame():
                    if part["length"][0] > PIECE_BYTES:
                        budget.hold(6 * int(part["length"][0]), "a name")            # its bytes twice, and a character may take four
                    yield self._strings(part[:n], budget)
                at += n

    def _strings(self, references: np.ndarray, budget: Budget) -> List[str]:
        """The strings of some references. A collection holds its objects one after the other, numbered from 1 as they were added: the references of a collection,
        sorted by that number, say where each of its objects must begin, and every beginning is compared with what stands there. A collection of which that
        is not so (a part of its strings is asked for) is walked from its first object."""
        length = references["length"].astype(np.int64)
        starts = np.zeros(len(references), dtype=np.int64)                                   # where each string begins in ``pool``
        pool = [np.zeros(1, dtype=np.uint8)]
        order = np.lexsort((references["index"], references["address"]))
        order = order[(length[order] > 0) | (references["address"][order] > 0)]              # an empty string may have its object too
        if order.size:
            address, index, size = references["address"][order], references["index"][order], length[order]
            if int(address[-1]) >= 1 << 62:
                raise NotRead("a name has no place in the file")
            address = address.astype(np.int64) + self.ds.file.userblock_size
            first = np.flatnonzero(np.append(True, address[1:] != address[:-1]))
            count = np.diff(np.append(first, order.size))
            group = np.repeat(np.arange(first.size), count)
            step = 16 + (size + 7 & ~7)
            before = np.cumsum(step) - step
            begin = address + 16 + before - before[first][group]
            low, high = int(address[0]), int((begin + step).max())
            walk = np.ones(first.size, dtype=bool)
            if high - low <= 2 * int(step.sum()) + 2 * PIECE_BYTES:                          # one block of the file holds them all
                span = np.frombuffer(os.pread(self.ds.file.id.get_vfd_handle(), high - low, low), dtype=np.uint8)
                budget.make(span.size)
                words, at, head = span[:span.size & ~7].view("<u8"), begin - low, address - low
                there = (begin + step <= low + span.size) & (head & 7 == 0)
                at, head = np.where(there, at >> 3, 0), np.where(there, head >> 3, 0)
                if there.any():
                    right = there & (words[at] & 0xFFFF == index) & (words[at + 1] == size.astype(np.uint64))
                    right &= (index == np.arange(order.size) - first[group] + 1) & (words[head] & 0xFFFFFFFF == int.from_bytes(b"GCOL", "little"))
                    right &= words[head + 1] >= (begin + step - address).astype(np.uint64)
                    walk = np.bincount(group, weights=~right, minlength=first.size) > 0
                    starts[order] = begin + 16 - low
                    pool = [span]
            held = pool[0].size
            for g in np.flatnonzero(walk).tolist():
                mine = order[first[g]:first[g] + count[g]]
                block, at = self._walk(int(address[first[g]]), references["index"][mine], length[mine], budget)
                starts[mine] = np.add(at, held)
                held += len(block)
                pool.append(np.frombuffer(block, dtype=np.uint8))
        pool = pool[0] if len(pool) == 1 else np.concatenate(pool)
        if len(references) == 1:
            joined = pool[starts[0]:starts[0] + length[0]].tobytes()
        else:                                                                                # every string and a newline after it, gathered at once
            ends = np.cumsum(length + 1)
            take = np.arange(ends[-1], dtype=np.int32)
            take += np.repeat((starts - ends + length + 1).astype(np.int32), length + 1)
            gathered = pool.take(take, mode="clip")
            gathered[ends - 1] = 10
            joined = gathered[:-1].tobytes()
        names = _split(joined, length)
        return [n.split("\0", 1)[0] for n in names] if b"\0" in joined else names           # HDF5 ends a string at its first NUL

    def _walk(self, address: int, wanted: np.ndarray, lengths: np.ndarray, budget: Budget):
        """The bytes asked for out of the collection at ``address`` (one block) and where each begins in it. Its size is in its header; it is held while it is
        walked."""
        head = np.frombuffer(self._bytes(address, 16), dtype=_COLLECTION)[0]
        size = int(head["size"])
        if head["signature"] != b"GCOL" or size < 16:
            raise NotRead("a name points at no string")
        with budget.frame():
            budget.hold(size, "a heap collection")
            budget.make(8 * size)                                                            # an object at a time: slow for its bytes
            block, at, places = self._bytes(address, size), 16, {}
            for _ in range(1 << 16):                                                         # an object's number has 16 bits
                if at + 16 > size:
                    break
                index, _, _, held = struct.unpack_from("<HHIQ", block, at)
                if index == 0:                                                               # the free space at its end
                    break
                places[index] = (at + 16, held)
                at += 16 + (held + 7 & ~7)
            out, starts, taken = [], {}, 0
            for index, length in zip(wanted.tolist(), lengths.tolist()):
                start, held = places.get(index, (0, -1))
                if held != length or start + length > size:
                    raise NotRead("a name points at no string")
                if index not in starts:
                    starts[index] = taken
                    out.append(block[start:start + length])
                    taken += length
            return b"".join(out), [starts[i] for i in wanted.tolist()]


# ------------------------------------------------------------------------------------------------ the index of an axis

class Index:
    """The names of one axis: a plain array of ``values``, the ``values`` (categories) that ``codes`` point at, ``values`` some of which a ``mask`` hides, or,
    with none of them, the numbers of its ``rows``."""

    def __init__(self, values: Optional[_Array] = None, codes: Optional[_Array] = None, mask: Optional[_Array] = None, rows: int = 0):
        self.values, self.codes, self.mask, self.rows = values, codes, mask, rows

        if (codes is not None and (codes.dtype is None or codes.dtype.kind not in "iu")) or (mask is not None and (mask.dtype is None or mask.dtype.kind not in "biu" or mask.n != values.n)):
            raise NotRead("the codes or the mask of the names are not what they should be")

    @property
    def count(self) -> int:
        return self.rows if self.values is None else (self.codes or self.values).n

    def names(self, budget: Budget) -> Iterator[List[str]]:
        """Every name as text, a piece at a time: each name once for a categorical, no piece for a row without a name."""
        budget.hold(WORKSPACE, "the pieces")
        if self.values is None:
            for a in range(0, self.rows, PIECE_ROWS):
                budget.on_time()
                yield [str(i) for i in range(a, min(a + PIECE_ROWS, self.rows))]
            return
        keep = None
        if self.codes is not None:
            budget.hold(self.values.n, "the categories in use")
            keep = np.zeros(self.values.n, dtype=bool)
            for codes in budget.timed(self.codes.arrays(budget)):
                keep[codes[(codes >= 0) & (codes < keep.size)]] = True
        elif self.mask is not None:
            budget.hold(self.values.n, "the mask")
            keep, at = np.zeros(self.values.n, dtype=bool), 0
            for hidden in budget.timed(self.mask.arrays(budget)):
                keep[at:at + hidden.size] = hidden == 0
                at += hidden.size
        at = 0
        for piece in budget.timed(self.values.pieces(budget)):
            flags = None if keep is None else keep[at:at + len(piece)]
            at += len(piece)
            if flags is not None and not flags.all():
                piece = [v for v, k in zip(piece, flags.tolist()) if k]
            if piece and type(piece[0]) is not str:
                piece = [str(v) for v in piece if v is not None]
            if piece:
                yield piece

    def listed(self, rows=None, limit: Optional[int] = None) -> np.ndarray:
        """The values at ``rows`` (None: every row) in that order, None where a row has no name: what the readers list, as an array of objects."""
        with turn():
            budget = Budget(READ_LIMIT if limit is None else limit)
            budget.hold(WORKSPACE, "the pieces")
            wanted, back = (None, None) if rows is None else np.unique(np.asarray(rows, dtype=np.int64), return_inverse=True)
            if wanted is not None and wanted.size and not 0 <= wanted[0] <= wanted[-1] < self.count:
                raise IndexError("a row outside the axis")
            if self.values is None:
                budget.hold(80 * (self.rows if wanted is None else wanted.size), "the names")          # a number as text, and its place in the list and in the array
                out = np.array([str(i) for i in (range(self.rows) if wanted is None else wanted.tolist())], dtype=object)
            elif self.codes is not None:
                codes = _picked(self.codes, wanted, budget, np.int64)
                known = (codes >= 0) & (codes < self.values.n)
                used = np.unique(codes[known])
                budget.hold(8 * codes.size, "the names")
                out = np.full(codes.size, None, dtype=object)
                out[known] = _picked(self.values, used, budget, object)[np.searchsorted(used, codes[known])]
            else:
                out = _picked(self.values, wanted, budget, object)
                if self.mask is not None:
                    out[_picked(self.mask, wanted, budget, bool)] = None
            return out if back is None else out[back]


def _picked(source: _Array, wanted: Optional[np.ndarray], budget: Budget, kind) -> np.ndarray:
    """The rows ``wanted`` (sorted, each once; None: every row) of ``source``; the read ends with the last of them."""
    total = source.n if wanted is None else wanted.size
    budget.hold(8 * total, "the names")
    out, at, done = np.full(total, None if kind is object else 0, dtype=kind), 0, 0
    for piece in budget.timed(source.pieces(budget) if kind is object else source.arrays(budget)) if total else ():
        size = len(piece)
        if wanted is None:
            out[at:at + size] = piece
            done += size
        else:
            here = wanted[done:done + int(np.searchsorted(wanted[done:], at + size))] - at
            piece = [piece[i] for i in here.tolist()] if kind is object else piece[here]
            out[done:done + here.size] = piece
            done += here.size
        if kind is object:
            budget.hold(sum(map(sys.getsizeof, piece)), "the names")
        at += size
        if done == total:
            break
    return out


class Stream:
    """An :class:`Index` that is opened for the time of a read: ``opened()`` is a context manager that gives it. ``count``: how many rows the axis has."""

    def __init__(self, count: int, opened):
        self.count, self._opened = int(count), opened

    def pieces(self, budget: Budget) -> Iterator[List[str]]:
        with self._index() as index, budget.frame():
            yield from index.names(budget)

    def listed(self, rows=None) -> np.ndarray:
        with self._index() as index:
            return index.listed(rows)

    @contextmanager
    def _index(self):
        try:
            with self._opened() as index:
                yield index
        except UnicodeDecodeError as exc:
            raise NotRead(f"a name is not UTF-8 text: {exc.reason}") from exc
