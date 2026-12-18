"""Read some entries of a 1-D string array without decoding all of it.

A cell subset of a large store needs the names of its cells, and only those:
100,000 of 95.6 million for Tahoe-100M. The names (``obs/_index``) are a
zarr string array in chunks of about a million entries, and a random subset
touches every chunk, so reading by index still reads every chunk. Reading
them was the cost of opening the store: zarr decodes every entry of every
chunk into a Python string (1.1 s per 10 million names, plus the memory of
all of them at once) to hand back 100,000.

:func:`take` reads one chunk at a time, so memory stays bounded by one
chunk. For a local zarr-format-2 chunk encoded ``vlen-utf8`` (what anndata
writes for a string index) it decompresses the chunk and finds the wanted
entries in the encoded bytes directly, making a Python string only for
those. Everything else (other encodings, zarr format 3, remote stores, a
chunk the parser cannot vouch for) is read through zarr, one chunk at a
time.

The raw path is taken only for a 1-D zarr-format-2 array in a local
directory with exactly the ``vlen-utf8`` filter and no compressor, Blosc
(lz4 or zstd) or Zstd: the combinations the equivalence test reads.

The ``vlen-utf8`` chunk layout (numcodecs): a little-endian uint32 count n,
then n items, each a uint32 byte length followed by that many UTF-8 bytes.
Finding item k needs the lengths of items 0..k-1, which is a sequential
scan; it is done with numpy in one of two ways, and the result is accepted
only if the item boundaries it found chain exactly from the first item to
the end of the chunk:

* fixed width: every item has the length of the first (barcodes usually
  do). The boundaries are then arithmetic.
* zero runs: UTF-8 text without NUL characters contains no zero byte, and
  the length header of an item shorter than 16 MiB ends in a zero byte that
  the item's first text byte follows. So each header ends where a run of
  zero bytes ends. An empty item, or a length that is a multiple of 256,
  can join two runs; the chain check then fails and the chunk is read
  through zarr instead.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Iterator, List, Optional, Sequence, Tuple, Union

import numpy as np

from . import store_confine

logger = logging.getLogger(__name__)


def _vlen_bounds(buf: np.ndarray, valid: Optional[int] = None):
    """(starts, lengths) of the items of a decompressed vlen-utf8 chunk, or
    None when neither parse can be verified. ``valid``: items of the chunk
    inside the array; the last chunk of an array is padded with empty items
    (the fill value), which the fixed-width parse allows for."""
    if buf.size < 4:
        return None
    n = int(buf[:4].view("<u4")[0])
    body = buf[4:]
    if n == 0:
        return (np.empty(0, np.int64), np.empty(0, np.int64)) if body.size == 0 else None
    if body.size < 4 * n:
        return None

    # Fixed width: m records of (4 + width) bytes, each header equal to width,
    # then n - m empty items (zero headers) when the chunk is padded.
    width = int(body[:4].view("<u4")[0])
    for m in dict.fromkeys((n, n if valid is None else min(valid, n))):
        head = m * (4 + width)
        if m and (width or m == n) and body.size == head + 4 * (n - m) and not body[head:].any():
            records = body[:head].reshape(m, 4 + width)
            if np.all(np.ascontiguousarray(records[:, :4]).view("<u4").ravel() == width):
                starts = np.arange(m, dtype=np.int64) * (4 + width) + 8
                return starts, np.full(m, width, dtype=np.int64)

    # Zero runs: header k ends at the last zero byte of a run. Padding items
    # (empty, all-zero headers) at the end of the last chunk are cut first.
    pad = 0 if valid is None or valid >= n else 4 * (n - valid)
    if pad and body.size > pad and not body[-pad:].any():
        body, n = body[:-pad], valid
    zero = body == 0
    ends = np.flatnonzero(zero & np.append(~zero[1:], True))
    heads = ends - 3
    if heads.size != n or heads[0] != 0:
        return None
    lengths = np.frombuffer(np.ascontiguousarray(
        body[heads[:, None] + np.arange(4)]).tobytes(), dtype="<u4").astype(np.int64)
    after = heads + 4 + lengths
    if after[-1] != body.size or not np.array_equal(after[:-1], heads[1:]):
        return None
    return heads + 8, lengths


def decode_vlen_items(chunk_bytes, positions: np.ndarray,
                      valid: Optional[int] = None) -> Optional[List[str]]:
    """Items ``positions`` of a decompressed vlen-utf8 chunk, or None when the
    chunk cannot be parsed without decoding all of it."""
    buf = np.frombuffer(chunk_bytes, dtype=np.uint8)
    bounds = _vlen_bounds(buf, valid)
    if bounds is None:
        return None
    starts, lengths = bounds
    if positions.size and positions[-1] >= starts.size:
        return None
    view = memoryview(buf)
    s, ln = starts[positions].tolist(), lengths[positions].tolist()
    return [str(view[a:a + b], "utf-8") for a, b in zip(s, ln)]


def _tested_compressor(config) -> bool:
    """Compressors the raw path is tested with (test_subset_names.py); any
    other chunk is read through zarr."""
    if config is None:
        return True
    if config.get("id") == "blosc":
        return config.get("cname") in ("lz4", "zstd")
    return config.get("id") == "zstd"


class _LocalVlenArray:
    """Raw chunk access to a local, 1-D ``vlen-utf8`` array: zarr format 2 (``take`` and ``iter_chunks``), and with ``v3=True`` also format 3
    (``iter_pieces``: ``vlen-utf8`` followed by any of ``zstd``, ``blosc``, ``gzip``, ``crc32c``; the chunk layout of the ``vlen-utf8`` codec is
    the one numcodecs writes)."""

    def __init__(self, directory: str, meta: dict, decoders=None, key=None):
        import numcodecs
        self.directory = directory
        self.chunk = int(meta["chunks"][0]) if "chunks" in meta else int(meta["chunk_grid"]["configuration"]["chunk_shape"][0])
        compressor = meta.get("compressor")
        self.codec = numcodecs.get_codec(compressor) if compressor else None
        self.decoders = decoders or []                       # format 3: the bytes-to-bytes steps, in the order they are undone
        self.key = key or str                                # chunk index -> the file's path under the array's directory

    def chunk_file(self, chunk_index: int) -> str:
        return os.path.join(self.directory, self.key(chunk_index))

    def decode(self, data):
        """The decompressed bytes of a chunk file's content."""
        if self.codec is not None:
            data = self.codec.decode(data)
        for step in self.decoders:
            data = bytes(data[:-4]) if step == "crc32c" else step.decode(data)
        return data

    @classmethod
    def open(cls, directory: Optional[str], root: Optional[str] = None, v3: bool = False):
        if not directory:
            return None
        try:
            with store_confine.open_checked(os.path.join(directory, ".zarray"), "r") as fh:
                meta = json.load(fh)
        except (OSError, ValueError):
            return cls._open_v3(directory) if v3 else None
        filters = meta.get("filters") or []
        if (meta.get("zarr_format") != 2 or meta.get("dtype") != "|O" or len(meta.get("shape") or ()) != 1
                or meta.get("order", "C") != "C" or [f.get("id") for f in filters] != ["vlen-utf8"]
                or not _tested_compressor(meta.get("compressor"))):
            return None
        try:
            return cls(directory, meta)
        except Exception as exc:  # an unknown compressor id
            logger.debug("No raw chunk access for %s: %s", directory, exc)
            return None

    @classmethod
    def _open_v3(cls, directory: str):
        """A zarr format 3 array of one dimension, regular chunks, ``vlen-utf8`` then plain bytes-to-bytes codecs; None for anything else (sharding too)."""
        import numcodecs
        try:
            with store_confine.open_checked(os.path.join(directory, "zarr.json"), "r") as fh:
                meta = json.load(fh)
            grid = meta["chunk_grid"]
            codecs = meta["codecs"]
            if (meta.get("zarr_format") != 3 or meta.get("node_type") != "array" or meta.get("data_type") not in ("string", "variable_length_utf8")
                    or len(meta.get("shape") or ()) != 1 or grid.get("name") != "regular" or not codecs or codecs[0].get("name") != "vlen-utf8"):
                return None
            decoders: list = []
            for c in reversed(codecs[1:]):                   # the last step of writing is the first of reading
                name = c.get("name")
                if name == "zstd":
                    decoders.append(numcodecs.Zstd())
                elif name == "blosc":
                    decoders.append(numcodecs.Blosc())
                elif name == "gzip":
                    decoders.append(numcodecs.GZip())
                elif name == "crc32c":
                    decoders.append("crc32c")
                else:
                    return None
            enc = meta.get("chunk_key_encoding") or {}
            sep = (enc.get("configuration") or {}).get("separator", "/" if enc.get("name") == "default" else ".")
            if enc.get("name") == "default":
                key = (lambda i: "c" + sep + str(i))
            elif enc.get("name") == "v2":
                key = str
            else:
                return None
            return cls(directory, {"chunk_grid": grid}, decoders, key)
        except Exception as exc:                             # no zarr.json, malformed, an unknown codec
            logger.debug("No raw chunk access for %s: %s", directory, exc)
            return None

    def items(self, chunk_index: int, positions: np.ndarray,
              valid: Optional[int] = None) -> Optional[List[str]]:
        try:
            with store_confine.open_checked(self.chunk_file(chunk_index), "rb") as fh:
                data = fh.read()
            data = self.decode(data)
            return decode_vlen_items(data, positions, valid)
        except Exception as exc:
            logger.debug("Raw read of chunk %s of %s failed (%s); reading it through zarr",
                         chunk_index, self.directory, exc)
            return None


def take(array, rows: Sequence[int], local_dir: Optional[str] = None, root: Optional[str] = None) -> List:
    """``array[rows]`` as a list, for sorted ``rows``, one chunk at a time.

    ``array`` is a 1-D zarr array; ``local_dir`` is its directory when the
    store is a local directory, which enables the raw path.
    """
    rows = np.asarray(rows, dtype=np.int64)
    if rows.size == 0:
        return []
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    raw = _LocalVlenArray.open(local_dir, root)
    if raw is not None and raw.chunk != chunk:
        raw = None
    out: List = []
    for part in np.split(rows, np.flatnonzero(np.diff(rows // chunk)) + 1):
        lo = int(part[0] // chunk) * chunk
        local = part - lo
        names = raw.items(lo // chunk, local, size - lo) if raw is not None else None
        if names is None:
            names = np.asarray(array[lo:min(lo + chunk, size)])[local].tolist()
        out.extend(names)
    return out


def joined_items(chunk_bytes, valid: Optional[int] = None) -> Optional[Tuple[bytes, np.ndarray]]:
    """Every item of a decompressed vlen-utf8 chunk as one ``b"\\n"``-joined
    bytes string plus each item's byte length, without a Python string per
    item; None when the chunk cannot be parsed (as for decode_vlen_items).
    An item that itself contains a newline is still one item: the lengths,
    not the separators, delimit them."""
    buf = np.frombuffer(chunk_bytes, dtype=np.uint8)
    bounds = _vlen_bounds(buf, valid)
    if bounds is None:
        return None
    starts, lengths = bounds
    if valid is not None and valid < starts.size:
        starts, lengths = starts[:valid], lengths[:valid]
    if starts.size == 0:
        return b"", lengths
    # The items lie back to back, each behind its 4-byte length header (the
    # chunk was parsed and its boundaries chained). Keep every item, and the
    # last byte of each later header as the separator: drop what precedes the
    # first item, the other three header bytes of each later item, and what
    # follows the last. A byte mask and a few index arrays, not a counter per
    # byte (that held ~500 bytes per item at its peak: 1 GB for 2M names).
    first, end = int(starts[0]), int(starts[-1] + lengths[-1])
    keep = np.ones(buf.size, dtype=bool)
    keep[:first] = False
    keep[end:] = False
    later = starts[1:]
    for back in (2, 3, 4):
        keep[later - back] = False
    out = buf.copy()
    out[later - 1] = 10
    return out[keep].tobytes(), lengths


def _text(value) -> str:
    """An entry of a string array read through zarr as a ``str``: None is empty, bytes (a ``|S`` array) are decoded as UTF-8 (``str(b"x")`` would
    give the repr ``"b'x'"``, which no name equals)."""
    if value is None:
        return ""
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def iter_chunks(array, local_dir: Optional[str] = None, root: Optional[str] = None) -> Iterator[Union[Tuple[bytes, np.ndarray], List[str]]]:
    """Every entry of a 1-D string array, one zarr chunk at a time: a
    ``(joined, lengths)`` pair (joined_items) for a chunk read raw, else the
    chunk's entries as a list of strings (read through zarr). Memory stays
    bounded by one chunk; nothing holds every entry at once."""
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    raw = _LocalVlenArray.open(local_dir, root)
    if raw is not None and raw.chunk != chunk:
        raw = None
    for lo in range(0, size, chunk):
        valid = min(chunk, size - lo)
        got = None
        if raw is not None:
            try:
                with store_confine.open_checked(raw.chunk_file(lo // chunk), "rb") as fh:
                    data = fh.read()
                data = raw.decode(data)
                got = joined_items(data, valid)
                if got is not None and got[1].size != valid:
                    got = None
            except Exception as exc:
                logger.debug("Raw read of chunk %s of %s failed (%s); reading it through zarr",
                             lo // chunk, raw.directory, exc)
                got = None
        if got is None:
            got = [_text(v) for v in np.asarray(array[lo:lo + valid]).tolist()]
        yield got


# ------------------------------------------------------------------------------------------------ piece-wise reading (the names a check reads)

PIECE_ROWS = 65536        # chosen: items of a through-zarr chunk handed over together (and of a fixed-width raw chunk)
WINDOW_BYTES = 4 << 20    # chosen: bytes of a raw chunk the zero-run parse looks at together (its masks and index arrays are a few times this, not the chunk's)
# chosen, as a multiplier of a MEASURED size, and only to err toward the fallback. Measured (200,000 rows of 40, 150 and 250 characters; zarr 2.18 and zarr 3, formats 2
# and 3; blosc, gzip, zlib, lz4, zstd and fixed-width ``<U``; one chunk read through zarr as ``iter_pieces`` reads it): the peak added by reading a chunk was at most 2.32
# times ``stored bytes + decoded bytes + rows x 57 + characters`` (zarr 3, gzip, 150 characters); 3 is that rounded up.
THROUGH_FACTOR = 3
CODES_ROWS = 1 << 20      # chosen: codes of a categorical index read together
H5_ROWS = 8192            # chosen: rows of an .h5ad index dataset read together (a slice's bytes are measured once it is read)
MAX_WINDOW_BYTES = 2 * WINDOW_BYTES   # chosen: a window grows at most to this (its masks hold 4 times it: the 8 windows the raw hold counts)
MAX_ITEM_BYTES = 4 * WINDOW_BYTES     # chosen: the largest single item the parse takes (a copy of it is yielded: within the hold's 8 windows); a larger one is read through zarr
RESTART = object()        # marker: the pieces since the last COMMIT are void; the chunk is read again another way
COMMIT = object()         # marker: the chunk is complete, its pieces stand
_FIXED_BLOCK = 1 << 20    # chosen: rows whose headers are compared together in the fixed-width check


class Unparsable(Exception):
    """A raw chunk whose items cannot be told apart safely: it is read through zarr."""


class TooLarge(Exception):
    """A chunk that would not be read within the memory limit that ``iter_pieces`` was given."""


def _fixed_pieces(body: np.ndarray, n: int, valid: Optional[int]):
    """The pieces of a chunk whose items all have the first item's length, or None when it is not one (nothing is yielded then). The headers are
    compared a block of rows at a time; the pieces are built a block of :data:`PIECE_ROWS` rows at a time."""
    if body.size < 4:
        return None
    width = int(body[:4].view("<u4")[0])
    for m in dict.fromkeys((n, n if valid is None else min(valid, n))):
        head = m * (4 + width)
        if m and (width or m == n) and body.size == head + 4 * (n - m) and not body[head:].any():
            break
    else:
        return None
    records = body[:head].reshape(m, 4 + width)
    for r0 in range(0, m, _FIXED_BLOCK):
        if not np.all(np.ascontiguousarray(records[r0:r0 + _FIXED_BLOCK, :4]).view("<u4").ravel() == width):
            return None
    emit = m if valid is None else min(m, valid)

    def pieces():
        for r0 in range(0, emit, PIECE_ROWS):
            r1 = min(r0 + PIECE_ROWS, emit)
            out = np.empty((r1 - r0, width + 1), dtype=np.uint8)
            out[:, :width] = records[r0:r1, 4:]
            out[:, width] = 10
            yield out.reshape(-1)[:-1].tobytes(), np.full(r1 - r0, width, dtype=np.int64)
    return pieces()


def _zero_run_pieces(body: np.ndarray, n: int, valid: Optional[int]):
    """The pieces of a chunk parsed by its zero runs (see the module text), a window of :data:`WINDOW_BYTES` bytes at a time, from a boundary that
    the previous window found. Raises :class:`Unparsable` when the boundaries do not chain from the first item to the end of the chunk (the
    pieces already yielded are then void)."""
    pad = 0 if valid is None or valid >= n else 4 * (n - valid)
    if pad and body.size > pad and not body[-pad:].any():
        body, n = body[:-pad], valid
    want = n if valid is None else min(valid, n)
    size, pos, done, window = body.size, 0, 0, WINDOW_BYTES
    offsets = np.arange(4)
    while done < n:
        if pos >= size:
            raise Unparsable("the chunk ends before its items do")
        if size - pos >= 4:
            item = int(body[pos:pos + 4].view("<u4")[0])
            if 4 + item > WINDOW_BYTES:                              # an item larger than a window is taken by its length, as numcodecs does, not by a window of masks
                if item > MAX_ITEM_BYTES:
                    raise Unparsable("an item larger than the parse takes")
                if pos + 4 + item > size:
                    raise Unparsable("an item runs past the end of the chunk")
                if done < want:
                    yield body[pos + 4:pos + 4 + item].tobytes(), np.array([item], dtype=np.int64)
                done += 1
                pos += 4 + item
                window = WINDOW_BYTES
                continue
        end = min(pos + window, size)
        w = body[pos:end]
        last = end == size
        zero = w == 0
        ends = np.flatnonzero(zero & np.append(~zero[1:], last))     # the last byte of a window ends a run only at the end of the chunk
        heads = ends - 3
        if heads.size == 0 and not last:
            if window >= MAX_WINDOW_BYTES:
                raise Unparsable("no item boundary within the largest window")
            window *= 2
            continue
        if heads.size == 0 or heads[0] != 0:
            raise Unparsable("an item does not start where the previous one ended")
        lengths = np.ascontiguousarray(w[heads[:, None] + offsets]).view("<u4").ravel().astype(np.int64)
        after = heads + 4 + lengths
        if heads.size > 1 and not np.array_equal(after[:-1], heads[1:]):
            raise Unparsable("the item boundaries do not chain")
        m = int(np.searchsorted(after, w.size, side="right"))        # the items that lie wholly inside the window
        if m == 0:
            if last:
                raise Unparsable("an item runs past the end of the chunk")
            if window >= MAX_WINDOW_BYTES:
                raise Unparsable("no item inside the largest window")
            window *= 2
            continue
        if done + m > n:
            raise Unparsable("more items than the chunk counts")
        take = min(m, want - done)
        if take > 0:
            stop = int(after[take - 1])
            keep = np.ones(stop, dtype=bool)
            keep[:4] = False
            later = heads[1:take]
            for back in (0, 1, 2):
                keep[later + back] = False
            out = w[:stop].copy()
            out[later + 3] = 10
            yield out[keep].tobytes(), lengths[:take]
        done += m
        pos += int(after[m - 1])
        window = WINDOW_BYTES
    if pos != size:
        raise Unparsable("bytes follow the last item")


def vlen_pieces(chunk_bytes, valid: Optional[int] = None):
    """The items of a decompressed vlen-utf8 chunk as pieces, ``(joined, lengths)`` as :func:`joined_items` gives them but for at most a window of the
    chunk at a time, so the transient memory is the chunk's bytes and a few windows, not about 146 bytes a row. Raises :class:`Unparsable` (also
    after some pieces were yielded: those are void)."""
    buf = np.frombuffer(chunk_bytes, dtype=np.uint8)
    if buf.size < 4:
        raise Unparsable("no count")
    n = int(buf[:4].view("<u4")[0])
    body = buf[4:]
    if n == 0:
        if body.size:
            raise Unparsable("items in an empty chunk")
        return
    if body.size < 4 * n:
        raise Unparsable("fewer bytes than headers")
    if valid is not None and n < valid:
        raise Unparsable("fewer items than the chunk's rows")
    fixed = _fixed_pieces(body, n, valid)
    yield from (fixed if fixed is not None else _zero_run_pieces(body, n, valid))


# ------------------------------------------------------------------------------------------------ what a chunk holds while it is read

class Budget:
    """The bytes a names read may hold: ``limit`` less what the sink holds now (``held()``) and ``fixed`` (what the read keeps besides: a categorical's flags,
    a mask). :meth:`check` is asked before a chunk is decoded, with the bytes that chunk holds at its peak."""

    def __init__(self, limit: int, held=None, fixed: int = 0):
        self.limit, self.held, self.fixed = limit, held or (lambda: 0), fixed

    def room(self) -> int:
        return self.limit - self.fixed - self.held()

    def check(self, hold: int, what: str = "a chunk") -> None:
        if hold > self.room():
            raise TooLarge(f"{what} would hold {hold:,} bytes, {self.room():,} are left")


def _zstd_content_size(header: bytes) -> Optional[int]:
    """The decompressed size a zstd frame states in its header, or None (no content size, or not a zstd frame)."""
    if header[:4] != b"\x28\xb5\x2f\xfd" or len(header) <= 5:
        return None
    descriptor = header[4]
    single, flag, dictionary = (descriptor >> 5) & 1, descriptor >> 6, (0, 1, 2, 4)[descriptor & 3]
    at = 5 + (0 if single else 1) + dictionary
    width = (1 if single else 0, 2, 4, 8)[flag]
    if not width:
        return None
    return int.from_bytes(header[at:at + width], "little") + (256 if flag == 1 else 0)


def _inflated_size(fh, end: int, wbits: int, room: Optional[int]) -> Optional[int]:
    """The bytes a gzip (``wbits`` 31) or zlib (15) stream of the first ``end`` bytes of ``fh`` inflates to, counted by inflating it a megabyte at a time and
    keeping nothing (a trailer states the size modulo 2**32 only, and a header can lie); None when it passes ``room``."""
    import zlib
    fh.seek(0)
    inflater = zlib.decompressobj(wbits)
    total, left, pending = 0, end, b""
    while True:
        if not pending:
            if left <= 0:
                break
            pending = fh.read(min(1 << 20, left))
            if not pending:
                break
            left -= len(pending)
        total += len(inflater.decompress(pending, 1 << 20))
        if room is not None and total > room:
            return None
        pending = inflater.unconsumed_tail
        if inflater.eof:
            break
    return total


def _stage_size(stage: str, path: str, end: int, room: Optional[int]) -> Optional[int]:
    """The bytes the one compression step ``stage`` of a chunk file (its first ``end`` bytes) decompresses to: read off the header of Blosc (``nbytes``), LZ4
    (the first four bytes) and zstd (the frame's content size), counted for gzip and zlib; None for anything else (the size cannot be told)."""
    with open(path, "rb") as fh:
        head = fh.read(32)
        if stage == "blosc":
            return int.from_bytes(head[4:8], "little") if len(head) >= 16 else None
        if stage == "lz4":
            return int.from_bytes(head[:4], "little") if len(head) >= 4 else None
        if stage == "zstd":
            return _zstd_content_size(head)
        if stage in ("gzip", "zlib"):
            return _inflated_size(fh, end, 31 if stage == "gzip" else 15, room)
    return None


class Layout:
    """How a local 1-D array (zarr format 2 or 3) stores its chunks, read from its metadata: the file of chunk ``i`` (:meth:`path`), the compression steps
    in the order they are undone (``stages``), and ``fixed`` (the bytes a row of a fixed-width array decodes to; None for ``vlen-utf8``). ``ok`` is False
    for an array of another layout (sharded, transposed, an unknown codec or filter): the size of its chunks cannot be told."""

    def __init__(self, directory: str):
        self.directory, self.ok, self.stages, self.fixed, self.key = directory, False, [], None, str
        try:
            try:
                with store_confine.open_checked(os.path.join(directory, ".zarray"), "r") as fh:
                    meta = json.load(fh)
            except (OSError, ValueError):
                meta = None
            if meta is not None:
                self._v2(meta)
            else:
                with store_confine.open_checked(os.path.join(directory, "zarr.json"), "r") as fh:
                    self._v3(json.load(fh))
        except Exception as exc:                       # no metadata, malformed, a dtype numpy does not know
            logger.debug("No chunk layout for %s: %s", directory, exc)
            self.ok = False

    def _v2(self, meta: dict) -> None:
        filters = [f.get("id") for f in (meta.get("filters") or [])]
        if meta.get("zarr_format") != 2 or len(meta.get("shape") or ()) != 1 or meta.get("order", "C") != "C":
            return
        if meta.get("dtype") == "|O":
            if filters != ["vlen-utf8"]:
                return
        elif filters:
            return
        else:
            self.fixed = int(np.dtype(meta["dtype"]).itemsize)
        compressor = meta.get("compressor")
        self.stages = [compressor["id"]] if compressor else []
        self.ok = True

    def _v3(self, meta: dict) -> None:
        if meta.get("zarr_format") != 3 or meta.get("node_type") != "array" or len(meta.get("shape") or ()) != 1:
            return
        codecs = meta["codecs"]
        first = codecs[0].get("name")
        if first == "bytes":
            self.fixed = int(np.dtype(meta["data_type"]).itemsize)
        elif first != "vlen-utf8":
            return
        names = [c.get("name") for c in codecs[1:]]
        if any(n not in ("zstd", "blosc", "gzip", "crc32c") for n in names):
            return                                      # sharding, transpose, an unknown codec
        self.stages = list(reversed(names))
        enc = meta.get("chunk_key_encoding") or {}
        sep = (enc.get("configuration") or {}).get("separator", "/" if enc.get("name") == "default" else ".")
        if enc.get("name") == "default":
            self.key = lambda i: "c" + sep + str(i)
        elif enc.get("name") != "v2":
            return
        self.ok = True

    def sizes(self, index: int, rows: int, room: Optional[int] = None) -> Optional[Tuple[int, int]]:
        """``(stored bytes, decoded bytes)`` of chunk ``index`` of ``rows`` rows (0, 0 for a chunk with no file: all fill value); None when the decoded size
        cannot be told (a step with no size in its header, more than one step) or a gzip or zlib stream inflates past ``room``."""
        path = os.path.join(self.directory, self.key(index))
        try:
            stored = os.stat(path).st_size
        except FileNotFoundError:
            return 0, 0
        if self.fixed is not None:
            return stored, rows * self.fixed
        stages, end = list(self.stages), stored
        if stages and stages[0] == "crc32c":
            stages.pop(0)
            end -= 4
        if "crc32c" in stages or len(stages) > 1:
            return None
        if not stages:
            return stored, end
        size = _stage_size(stages[0], path, end, room)
        return None if size is None else (stored, size)


def raw_hold(layout: Layout, stored: int, decoded: int) -> int:
    """The bytes :func:`iter_pieces` holds while it parses a raw chunk: the file (twice with a checksum, whose decoder copies it), its decoded bytes (twice for
    gzip and zlib, whose decoders keep a copy: chosen, measured 643 MB at 312 MB decoded) and eight windows of the parse."""
    copies = 2 if any(s in ("gzip", "zlib") for s in layout.stages) else 1
    return stored * (2 if "crc32c" in layout.stages else 1) + copies * decoded + 8 * WINDOW_BYTES


def through_hold(stored: int, decoded: int, rows: int) -> int:
    """The bytes zarr holds while it decodes a chunk of ``rows`` rows to Python strings: :data:`THROUGH_FACTOR` times the file, the decoded bytes, a slot and
    a string header a row (57) and the characters (the decoded bytes less a 4-byte length a row)."""
    return THROUGH_FACTOR * (stored + decoded + rows * 57 + max(decoded - 4 * rows, 0))


def _sizes(layout: Optional[Layout], array, index: int, chunk: int, room: Optional[int]) -> Optional[Tuple[int, int]]:
    """``(stored, decoded)`` bytes of a chunk, or None when they cannot be told (a remote store, another layout, a codec with no size)."""
    if layout is not None:
        try:
            got = layout.sizes(index, chunk, room)
        except Exception as exc:
            logger.debug("The size of chunk %s of %s cannot be told: %s", index, layout.directory, exc)
            got = None
        if got is not None:
            return got
    dtype = getattr(array, "dtype", None)
    if getattr(dtype, "kind", "O") in ("U", "S"):         # a fixed-width array decodes to its rows times its item size, whatever the codec
        decoded = chunk * int(dtype.itemsize)
        return decoded, decoded
    return None


def iter_pieces(array, local_dir: Optional[str] = None, root: Optional[str] = None, budget: Optional[Budget] = None):
    """Every entry of a 1-D string array as pieces, one chunk after another, for a reader that keeps only a summary of the names. Yields pieces
    (a ``(joined, lengths)`` pair, or a list of strings), then :data:`COMMIT` when a chunk is complete; :data:`RESTART` says the pieces since the
    last COMMIT are void (a raw parse that failed halfway: the chunk is read through zarr and its pieces follow). A raw chunk is parsed a window
    at a time (:func:`vlen_pieces`), a zarr format 3 ``vlen-utf8`` chunk too.

    ``budget``: before a chunk is decoded its decoded size is told (:class:`Layout`: from the file's header, or counted; a fixed-width array from its dtype)
    and the bytes it holds (:func:`raw_hold`, or :func:`through_hold` through zarr) are checked against what the read has room for; a chunk that does not
    fit, or whose size cannot be told, raises :class:`TooLarge` before it is read."""
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    raw = _LocalVlenArray.open(local_dir, root, v3=True)
    if raw is not None and raw.chunk != chunk:
        raw = None
    layout = Layout(local_dir) if local_dir else None
    if layout is not None and not layout.ok:
        layout = None
    for lo in range(0, size, chunk):
        valid = min(chunk, size - lo)
        sizes = None
        if budget is not None:
            sizes = _sizes(layout, array, lo // chunk, chunk, budget.room())
            if sizes is None:
                raise TooLarge(f"the decoded size of chunk {lo // chunk} cannot be told")
        if raw is not None:
            try:
                if budget is not None and layout is not None:
                    budget.check(raw_hold(layout, *sizes), f"chunk {lo // chunk} (raw)")
                with store_confine.open_checked(raw.chunk_file(lo // chunk), "rb") as fh:
                    data = fh.read()
                data = raw.decode(data)
                for piece in vlen_pieces(data, valid):
                    yield piece
                data = None
                yield COMMIT
                continue
            except TooLarge:
                raise
            except Exception as exc:
                data = None
                logger.debug("Raw piece-wise read of chunk %s of %s failed (%s); reading it through zarr", lo // chunk, raw.directory, exc)
                yield RESTART
        if budget is not None:
            budget.check(through_hold(sizes[0], sizes[1], valid), f"chunk {lo // chunk} through zarr")
        values = np.asarray(array[lo:lo + valid])
        for a in range(0, valid, PIECE_ROWS):
            part = values[a:a + PIECE_ROWS].tolist()                 # a fixed-width ``<U`` array gives str already
            yield part if values.dtype.kind == "U" else [_text(v) for v in part]
        values = None
        yield COMMIT


# ------------------------------------------------------------------------------------------------ the names of an axis: plain, categorical, nullable

def piece_names(piece) -> List[str]:
    """The names of a piece: a list as it is, a ``(joined, lengths)`` pair decoded (an item that holds a newline is cut by the lengths)."""
    if not isinstance(piece, tuple):
        return piece
    joined, byte_lengths = piece
    parts = joined.decode("utf-8").split("\n")
    if len(parts) != len(byte_lengths):
        parts, at = [], 0
        for size in np.asarray(byte_lengths).tolist():
            parts.append(joined[at:at + size].decode("utf-8"))
            at += size + 1
    return parts


def filtered(pieces, keep: Optional[np.ndarray]):
    """``pieces`` with the rows dropped whose flag in ``keep`` (a bool array by row) is False; ``keep`` None keeps every row. A COMMIT makes the position
    reached so far final, a RESTART takes it back to the last COMMIT."""
    if keep is None:
        yield from pieces
        return
    done = at = 0
    for piece in pieces:
        if piece is COMMIT:
            done = at
            yield piece
        elif piece is RESTART:
            at = done
            yield piece
        else:
            n = len(piece[1]) if isinstance(piece, tuple) else len(piece)
            flags = keep[at:at + n]
            at += n
            yield piece if flags.all() else [s for s, k in zip(piece_names(piece), flags.tolist()) if k]


class Stream:
    """The names of one axis as pieces. ``count``: its rows. :meth:`pieces` yields what :func:`iter_pieces` does (pieces, COMMIT, RESTART) and may raise
    :class:`TooLarge`. A row with no name (a code outside the categories, a masked value) has no piece: it is not a name."""

    def __init__(self, count: int, make=None):
        self.count, self._make = int(count), make

    def pieces(self, budget: Optional[Budget] = None):
        return iter(()) if self._make is None else self._make(self, budget)


def array_stream(array, local_dir: Optional[str] = None, root: Optional[str] = None) -> Stream:
    """The names of a plain 1-D string array."""
    return Stream(int(array.shape[0]), lambda stream, budget: iter_pieces(array, local_dir, root, budget))


def positional_stream(n: int) -> Stream:
    """The names of an axis with no index: its row numbers."""
    def make(stream, budget):
        for lo in range(0, n, PIECE_ROWS):
            yield [str(i) for i in range(lo, min(lo + PIECE_ROWS, n))]
            yield COMMIT
    return Stream(n, make)


def categorical_stream(codes_read, n: int, itemsize: int, chunk: int, categories: Stream) -> Stream:
    """The names of a categorical index: ``categories[codes]``. The codes are read ``codes_read(lo, hi)`` a slice at a time into a flag per category; then the
    categories are read through ``categories`` (any layout), keeping the ones a code uses. A code outside the categories is no name."""
    def make(stream, budget):
        k = categories.count
        if budget is not None:
            budget.fixed += k
        used = np.zeros(k, dtype=bool)
        held_rows = min(chunk, n)                        # the rows a codes chunk decodes to
        step = max(CODES_ROWS, held_rows)
        for lo in range(0, n, step):
            hi = min(lo + step, n)
            if budget is not None:
                budget.check((min(step, n) + 2 * held_rows) * (2 * itemsize + 9), "the codes")
            codes = np.asarray(codes_read(lo, hi)).astype(np.int64)
            ok = (codes >= 0) & (codes < k)
            used[codes[ok]] = True
            codes = None
        yield from filtered(categories.pieces(budget), None if used.all() else used)
    return Stream(n, make)


def nullable_stream(values: Stream, mask_read, n: int) -> Stream:
    """The names of a nullable index: ``values`` where ``mask_read()`` is False (a masked row is no name)."""
    def make(stream, budget):
        if budget is not None:
            budget.check(3 * n, "the mask")
        mask = np.asarray(mask_read(), dtype=bool)
        if budget is not None:
            budget.fixed += mask.nbytes
        yield from filtered(values.pieces(budget), ~mask if mask.any() else None)
    return Stream(n, make)
