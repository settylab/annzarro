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
UNKNOWN_ITEM_CHARS = 104  # chosen: characters of a name when the decoded size of a chunk cannot be told (the longest name the scale tests use)
THROUGH_ROW_FIXED = 40    # chosen (fit to measured peaks, zarr 3: 2,000,000 names of 82 and 104 characters in one gzip chunk read through zarr, 311 and 383 bytes a row
THROUGH_ROW_PER_CHAR = 3.3  #   with the file, its decoded bytes, the string objects and the list): bytes a row takes while zarr decodes a chunk = FIXED + PER_CHAR x characters
THROUGH_ZARR_ROW = int(THROUGH_ROW_FIXED + THROUGH_ROW_PER_CHAR * UNKNOWN_ITEM_CHARS)    # the row of a name of unknown length
THROUGH_U_ROW = 200       # chosen (measured: 146 bytes a row in the whole-chunk raw parse, more through zarr's list): bytes a row of a fixed-width ``<U`` array takes besides its item size four times over
MAX_CHUNK_FILES = 4096    # chosen: an array of more chunk files than this is not walked to tell its names' length (unknown)
GZIP_COPIES = 2           # chosen (measured: a 3,000,000-name gzip chunk of 312 MB decoded peaks at 643 MB): copies of the decoded bytes numcodecs' gzip holds
MAX_WINDOW_BYTES = 2 * WINDOW_BYTES   # chosen: a window grows at most to this (its masks hold 4 times it: the 8 windows the footprint counts)
MAX_ITEM_BYTES = 4 * WINDOW_BYTES     # chosen: the largest single item the parse takes (a copy of it is yielded: within the footprint's 8 windows); a larger one is read through zarr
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


_DATA_FILE_SKIP = (".zarray", ".zattrs", ".zgroup", ".zmetadata", "zarr.json")


def _chunk_files(directory: Optional[str]) -> Optional[List[Tuple[str, int]]]:
    """``(path, size)`` of the chunk files of a local array directory (zarr format 2 and 3), or None when there is no directory, it cannot be walked
    or holds more than :data:`MAX_CHUNK_FILES` files."""
    if not directory or not os.path.isdir(directory):
        return None
    found: List[Tuple[str, int]] = []
    try:
        for folder, _, files in os.walk(directory):
            for name in files:
                if name in _DATA_FILE_SKIP:
                    continue
                path = os.path.join(folder, name)
                found.append((path, os.stat(path).st_size))
                if len(found) > MAX_CHUNK_FILES:
                    return None
    except OSError:
        return None
    return found


def _outer_crc32c(directory: Optional[str]) -> bool:
    """Whether a zarr format 3 array's chunk file ends in a crc32c checksum (its last codec): the gzip trailer then lies 4 bytes earlier."""
    try:
        with open(os.path.join(directory, "zarr.json"), "r") as fh:
            codecs = json.load(fh).get("codecs") or []
        return bool(codecs) and codecs[-1].get("name") == "crc32c"
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def _decoded_by_magic(header: bytes, tail: bytes, outer_crc: bool = False) -> Optional[int]:
    """The decompressed size a gzip member (its ISIZE trailer, modulo 2**32: one member) or a zstd frame (its content size) states, or None."""
    if header[:2] == b"\x1f\x8b" and len(tail) >= 4:
        trailer = tail[-8:-4] if outer_crc and len(tail) >= 8 else tail[-4:]
        return int.from_bytes(trailer, "little")
    if header[:4] == b"\x28\xb5\x2f\xfd" and len(header) > 5:
        descriptor = header[4]
        single, flag, dictionary = (descriptor >> 5) & 1, descriptor >> 6, (0, 1, 2, 4)[descriptor & 3]
        at = 5 + (0 if single else 1) + dictionary
        width = (1 if single else 0, 2, 4, 8)[flag]
        if width:
            return int.from_bytes(header[at:at + width], "little") + (256 if flag == 1 else 0)
    return None


def _read_ends(path: str, stored: int) -> Tuple[bytes, bytes]:
    with open(path, "rb") as fh:
        header = fh.read(32)
        fh.seek(max(0, stored - 8))
        return header, fh.read(8)


def _item_chars(array, directory: Optional[str], raw: Optional["_LocalVlenArray"] = None) -> Optional[float]:
    """The characters of a name of a string array's longest-named chunk, as far as its chunk files say (the decoded size over the rows, less the
    4-byte header of an item), or None when a chunk's decoded size cannot be told (a codec with no size in its header: Blosc is read by ``raw``)."""
    files = _chunk_files(directory)
    if not files:
        return None
    rows = max(1, min(int(array.chunks[0]) or 1, int(array.shape[0])))
    outer = _outer_crc32c(directory)
    best = 0.0
    for path, stored in files:
        try:
            header, tail = _read_ends(path, stored)
        except OSError:
            return None
        decoded = _decoded_size(raw, header, stored, rows, tail) if raw is not None else _decoded_by_magic(header, tail, outer)
        if decoded is None:
            return None
        best = max(best, decoded / rows - 4)
    return max(best, 0.0)


def through_zarr_row(array, directory: Optional[str] = None, raw: Optional["_LocalVlenArray"] = None) -> int:
    """About how many bytes a row takes while zarr decodes a chunk of ``array`` and its entries are handed over: for a fixed-width ``<U`` array its item
    size four times over and :data:`THROUGH_U_ROW`; for any other the longest name's characters (:func:`_item_chars`; :data:`UNKNOWN_ITEM_CHARS`
    when they cannot be told) times :data:`THROUGH_ROW_PER_CHAR`, and :data:`THROUGH_ROW_FIXED`."""
    dtype = getattr(array, "dtype", None)
    if getattr(dtype, "kind", "O") == "U":
        return THROUGH_U_ROW + 4 * int(getattr(dtype, "itemsize", 0) or 0)
    chars = _item_chars(array, directory, raw)
    return int(THROUGH_ROW_FIXED + THROUGH_ROW_PER_CHAR * (UNKNOWN_ITEM_CHARS if chars is None else chars))


def pieces_footprint(array, local_dir: Optional[str] = None, root: Optional[str] = None) -> int:
    """About how many bytes :func:`iter_pieces` holds while it reads the largest chunk of ``array`` (before it reads anything): a raw chunk, the file
    and its decompressed bytes (the size is in a Blosc header, a zstd frame header or a gzip trailer, which numcodecs holds :data:`GZIP_COPIES` times
    over; else the larger of 4 times the file and the rows at :data:`UNKNOWN_ITEM_CHARS`) and a few windows; any other chunk, :func:`through_zarr_row`
    bytes a row."""
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    rows = min(chunk, size)
    raw = _LocalVlenArray.open(local_dir, root, v3=True)
    if raw is not None and raw.chunk == chunk:
        largest, header, tail = 0, b"", b""
        try:
            for index in range(0, (size + chunk - 1) // chunk):
                try:
                    path = raw.chunk_file(index)
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_size > largest:
                    largest = st.st_size
                    header, tail = _read_ends(path, st.st_size)
        except OSError:
            largest = 0
        if largest:
            copies = GZIP_COPIES if any(getattr(c, "codec_id", "") == "gzip" for c in ([raw.codec] if raw.codec is not None else []) + list(raw.decoders)) else 1
            return largest + copies * _decoded_size(raw, header, largest, rows, tail) + 8 * WINDOW_BYTES
    return rows * through_zarr_row(array, local_dir, None)


def _decoded_size(raw: "_LocalVlenArray", header: bytes, stored: int, rows: Optional[int] = None, tail: Optional[bytes] = None) -> int:
    """The bytes a chunk file decompresses to: read off its Blosc header, its zstd frame header or its gzip trailer (``tail``: the file's last bytes) when it
    has one, none more than the file when it is not compressed; else (a size that cannot be told) the larger of 4 times the file and ``rows`` items of
    :data:`UNKNOWN_ITEM_CHARS` characters (names that share a prefix compress far better than 4 times)."""
    codecs = ([raw.codec] if raw.codec is not None else []) + [d for d in raw.decoders if d != "crc32c"]
    if not codecs:
        return stored
    first = codecs[0]                                            # the codec whose input is the file's bytes (the first one undone)
    ident = getattr(first, "codec_id", "")
    try:
        if ident == "blosc" and len(header) >= 16:
            return int.from_bytes(header[4:8], "little")
        if ident == "zstd":
            size = _decoded_by_magic(header, b"")
            if size is not None:
                return size
        if ident == "gzip" and tail is not None:
            size = _decoded_by_magic(header, tail, bool(raw.decoders) and raw.decoders[0] == "crc32c")
            if size is not None:
                return size
    except Exception:
        pass
    return max(stored * 4, (raw.chunk if rows is None else rows) * (4 + UNKNOWN_ITEM_CHARS))


def iter_pieces(array, local_dir: Optional[str] = None, root: Optional[str] = None, limit: Optional[int] = None):
    """Every entry of a 1-D string array as pieces, one chunk after another, for a reader that keeps only a summary of the names. Yields pieces
    (a ``(joined, lengths)`` pair, or a list of strings), then :data:`COMMIT` when a chunk is complete; :data:`RESTART` says the pieces since the
    last COMMIT are void (a raw parse that failed halfway: the chunk is read through zarr and its pieces follow). A raw chunk is parsed a window
    at a time (:func:`vlen_pieces`), a zarr format 3 ``vlen-utf8`` chunk too. ``limit``: bytes a chunk read through zarr may take
    (:func:`through_zarr_row` a row); a larger one raises :class:`TooLarge` before it is read."""
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    raw = _LocalVlenArray.open(local_dir, root, v3=True)
    if raw is not None and raw.chunk != chunk:
        raw = None
    row = None
    for lo in range(0, size, chunk):
        valid = min(chunk, size - lo)
        if raw is not None:
            try:
                with store_confine.open_checked(raw.chunk_file(lo // chunk), "rb") as fh:
                    data = fh.read()
                data = raw.decode(data)
                for piece in vlen_pieces(data, valid):
                    yield piece
                data = None
                yield COMMIT
                continue
            except Exception as exc:
                data = None
                logger.debug("Raw piece-wise read of chunk %s of %s failed (%s); reading it through zarr", lo // chunk, raw.directory, exc)
                yield RESTART
        if limit is not None:
            if row is None:
                row = through_zarr_row(array, local_dir, raw)
            if valid * row > limit:
                raise TooLarge(f"a chunk of {valid} rows would take about {valid * row:,} bytes through zarr")
        values = np.asarray(array[lo:lo + valid])
        for a in range(0, valid, PIECE_ROWS):
            part = values[a:a + PIECE_ROWS].tolist()                 # a fixed-width ``<U`` array gives str already
            yield part if values.dtype.kind == "U" else [_text(v) for v in part]
        values = None
        yield COMMIT
