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
            got = ["" if v is None else str(v) for v in np.asarray(array[lo:lo + valid]).tolist()]
        yield got


# ------------------------------------------------------------------------------------------------ piece-wise reading (the names a check reads)

PIECE_ROWS = 65536        # chosen: items of a through-zarr chunk handed over together (and of a fixed-width raw chunk)
WINDOW_BYTES = 4 << 20    # chosen: bytes of a raw chunk the zero-run parse looks at together (its masks and index arrays are a few times this, not the chunk's)
THROUGH_ZARR_ROW = 200    # chosen (measured: 146 bytes a row in the whole-chunk raw parse, more through zarr's object array and list): bytes a row takes while zarr decodes a chunk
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
        end = min(pos + window, size)
        w = body[pos:end]
        last = end == size
        zero = w == 0
        ends = np.flatnonzero(zero & np.append(~zero[1:], last))     # the last byte of a window ends a run only at the end of the chunk
        heads = ends - 3
        if heads.size == 0 and not last:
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
    fixed = _fixed_pieces(body, n, valid)
    yield from (fixed if fixed is not None else _zero_run_pieces(body, n, valid))


def pieces_footprint(array, local_dir: Optional[str] = None, root: Optional[str] = None) -> int:
    """About how many bytes :func:`iter_pieces` holds while it reads the largest chunk of ``array`` (before it reads anything): a raw chunk, the file
    and its decompressed bytes (the size is in a Blosc header or a zstd frame header; else the file's size times 4) and a few windows; any other
    chunk, :data:`THROUGH_ZARR_ROW` bytes a row (a fixed-width ``<U`` array takes its item size four times over and more)."""
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    rows = min(chunk, size)
    raw = _LocalVlenArray.open(local_dir, root, v3=True)
    if raw is not None and raw.chunk == chunk:
        largest, header = 0, b""
        try:
            for index in range(0, (size + chunk - 1) // chunk):
                try:
                    path = raw.chunk_file(index)
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_size > largest:
                    largest = st.st_size
                    with open(path, "rb") as fh:
                        header = fh.read(32)
        except OSError:
            largest = 0
        if largest:
            return largest + _decoded_size(raw, header, largest) + 8 * WINDOW_BYTES
    itemsize = int(getattr(getattr(array, "dtype", None), "itemsize", 0) or 0)
    kind = getattr(getattr(array, "dtype", None), "kind", "O")
    return rows * (THROUGH_ZARR_ROW + (4 * itemsize if kind == "U" else 0))


def _decoded_size(raw: "_LocalVlenArray", header: bytes, stored: int) -> int:
    """The bytes a chunk file decompresses to: read off its Blosc or zstd header when it has one, else the file's size times 4 (chosen), none
    when the file is not compressed."""
    codecs = ([raw.codec] if raw.codec is not None else []) + [d for d in raw.decoders if d != "crc32c"]
    if not codecs:
        return stored
    first = codecs[0]                                            # the codec whose input is the file's bytes (the first one undone)
    ident = getattr(first, "codec_id", "")
    try:
        if ident == "blosc" and len(header) >= 16:
            return int.from_bytes(header[4:8], "little")
        if ident == "zstd" and header[:4] == b"\x28\xb5\x2f\xfd":
            descriptor = header[4]
            single, flag, dictionary = (descriptor >> 5) & 1, descriptor >> 6, (0, 1, 2, 4)[descriptor & 3]
            at = 5 + (0 if single else 1) + dictionary
            width = (1 if single else 0, 2, 4, 8)[flag]
            if width:
                value = int.from_bytes(header[at:at + width], "little")
                return value + (256 if flag == 1 else 0)
    except Exception:
        pass
    return stored * 4


def iter_pieces(array, local_dir: Optional[str] = None, root: Optional[str] = None, limit: Optional[int] = None):
    """Every entry of a 1-D string array as pieces, one chunk after another, for a reader that keeps only a summary of the names. Yields pieces
    (a ``(joined, lengths)`` pair, or a list of strings), then :data:`COMMIT` when a chunk is complete; :data:`RESTART` says the pieces since the
    last COMMIT are void (a raw parse that failed halfway: the chunk is read through zarr and its pieces follow). A raw chunk is parsed a window
    at a time (:func:`vlen_pieces`), a zarr format 3 ``vlen-utf8`` chunk too. ``limit``: bytes a chunk read through zarr may take
    (:data:`THROUGH_ZARR_ROW` a row); a larger one raises :class:`TooLarge` before it is read."""
    chunk = int(array.chunks[0]) or 1
    size = int(array.shape[0])
    raw = _LocalVlenArray.open(local_dir, root, v3=True)
    if raw is not None and raw.chunk != chunk:
        raw = None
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
        if limit is not None and valid * THROUGH_ZARR_ROW > limit:
            raise TooLarge(f"a chunk of {valid} rows would take about {valid * THROUGH_ZARR_ROW:,} bytes through zarr")
        values = np.asarray(array[lo:lo + valid])
        for a in range(0, valid, PIECE_ROWS):
            part = values[a:a + PIECE_ROWS].tolist()                 # a fixed-width ``<U`` array gives str already
            yield part if values.dtype.kind == "U" else ["" if v is None else str(v) for v in part]
        values = None
        yield COMMIT
