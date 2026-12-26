"""The moments file: each gene's mean, SD and range over ALL cells of a layer, kept on disk beside the server's other
caches so the z-score mean of a group (``core/gene_moments.py``) on a CSR or dense layer does not read the whole layer
again for every group (design aggregation-unify-080 section 9).

**What is kept.** Per layer, per *block*, per gene: ``n`` (finite stored entries), ``bad`` (non-finite stored entries),
``mean`` and ``M2`` (over the finite ones, centred), ``lo`` and ``hi``, and the two counts the detection rate needs,
``nz`` (stored entries that are not NaN and not zero: an infinity is detected) and ``nan`` (stored NaN entries). The one pass
that sums the moments counts them too, so a store's values are read once for both (``detection``). A block is a run of
whole storage chunks:

======  =====================================================  ==============================================
layout  block                                                  rows kept
======  =====================================================  ==============================================
CSC     one chunk of ``data``                                  the genes that have an entry in it
CSR     ``cpb`` neighbouring chunks of ``data`` / ``indices``  the genes that have an entry in it, at most n_var
dense   ``cpb`` whole bands of chunk rows                      n_var
h5ad    as the above, one signature for the whole file
======  =====================================================  ==============================================

``cpb`` (chunks per block) is fixed by the first build so that a file stays under ``limits.moments_cache_mb``:
``blocks * n_var * 68 B``. Totals are Chan's pairwise merge of the blocks in ascending order, plus one synthetic
partial for the implicit zeros (``n0 = n_obs - sum(n + bad)``, value 0), so a shifted gene (mean 1e6, SD 1) keeps its
precision and a recomputed block gives the same bits as a full rebuild.

**Never inside the dataset.** The file is ``cache_dir()/moments/<sha1(dataset)>/<sha1(layer, array signature)>.npz``;
AnnZarro writes nothing into a store.

**What invalidates it** (the part that must never serve a wrong number). Every block carries a *chunk signature*, a digest
of ``(chunk coordinates, size, mtime_ns)`` of the chunk files it holds (``(key, size, ETag)`` from a listing on a remote
store), read from a directory listing, never from the consolidated metadata, which may be stale. A request validates
before it reads: the blocks whose signature moved are summed again and the file replaced. A block is persisted only when
its newest chunk is at least ``RACY_S`` seconds older than the moment the sum began (git's racy-timestamp rule): a chunk
written after that has a newer mtime than any this block was signed with, however coarse the file system's clock, and a
chunk still being written is answered ``StoreChanging`` rather than summed. The layer signature (``Snapshot.layer_sig``)
travels with the reference; the caller lists again after its group read and compares (``gene_moments``).
"""
from __future__ import annotations

import bisect
import contextlib
import dataclasses
import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import numpy as np

from . import cost_limits, store_confine
from . import gene_score as gs
from .user_error import client_text
from .remote import is_remote_path
from annzarro.utils import private_files

logger = logging.getLogger(__name__)

ALGORITHM_VERSION = 2
#: Bytes of one row of a file (gene as int32, then eight float64).
ROW_BYTES = 68
#: Bytes of one block's entry in the file's JSON header (signature, bounds, offsets).
BLOCK_BYTES = 160
#: What a file holds besides its blocks: the archive's member headers and the header's fixed fields.
FILE_BYTES = 4096
#: A chunk this close to the moment a sum began is not trusted (and a block holding one is not persisted).
RACY_S = 2.0
#: A build lock whose heartbeat is older than this is stale; the holder touches it every ``HEARTBEAT_S``.
LOCK_STALE_S = 60.0
HEARTBEAT_S = 5.0
#: The builder replaces the file every this many blocks, so a killed build's blocks are reused.
CHECKPOINT_BLOCKS = 64
#: A remote store is listed again after this many seconds, not on every request.
REMOTE_LISTING_S = 60.0
#: A waiter looks at the lock and the file this often.
POLL_S = 0.25
#: Seconds the browser is told to wait before asking again when the store is changing.
RETRY_AFTER_S = 5
#: A chunk stamped this far ahead of this clock was written by a clock that is ahead: not "just now".
FUTURE_SKEW_S = 5.0
#: A temporary file of a save that failed is removed once it is this old.
TMP_STALE_S = 3600.0
#: Reader threads of a build (each holds one chunk's temporaries, about 100 MB at the usual 2M entries).
MOMENT_THREADS = 4
#: Matrix elements summed per second by a build, by layout. Unmeasured: the sparse rate is the design's planning figure
#: (section 9.4: both arrays read, 30M entries/s) and a dense array is taken at a quarter of its decode rate.
RATES = {"csc": 30e6, "csr": 30e6, "dense": 50e6}

_META_NAMES = frozenset((".zarray", ".zattrs", ".zgroup", "zarr.json", ".zmetadata"))


def _now() -> float:
    """The clock the racy rule uses (tests replace it)."""
    return time.time()


class StoreChanging(Exception):
    """A chunk is being written, or fails to decode: nothing is persisted from it; the caller answers
    ``store_changing`` and the browser asks again."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotCacheable(gs.ScoreError):
    """The layer cannot have a moments file (too many genes for the size limit, a store that cannot be listed, not a
    canonical sparse matrix)."""

    def __init__(self, message: str, reason: str = "zscore_not_cacheable"):
        super().__init__(422, reason, message)


# --------------------------------------------------------------------------------------------------------------
# Limits and places
# --------------------------------------------------------------------------------------------------------------


def file_cap_bytes() -> int:
    return int(cost_limits.get("moments_cache_mb")) << 20


def total_cap_bytes() -> int:
    return int(cost_limits.get("moments_cache_total_mb")) << 20


def root_dir() -> str:
    from ..utils.paths import cache_dir
    return os.path.join(str(cache_dir()), "moments")


def _dataset_key(dataset_path: str) -> str:
    name = str(dataset_path)
    if not is_remote_path(name):
        name = os.path.realpath(name)
    return hashlib.sha1(name.encode("utf-8", "surrogateescape")).hexdigest()


def dataset_dir(dataset_path: str) -> str:
    return os.path.join(root_dir(), _dataset_key(dataset_path))


def clear(dataset_path: Optional[str] = None) -> None:
    """Remove the moments files of ``dataset_path`` (None: of every dataset), the admin's cache reset."""
    target = root_dir() if dataset_path is None else dataset_dir(dataset_path)
    shutil.rmtree(target, ignore_errors=True)
    with _totals_lock:
        _TOTALS.clear()


# --------------------------------------------------------------------------------------------------------------
# Chunk listings
# --------------------------------------------------------------------------------------------------------------

Listing = Dict[Tuple[int, ...], Tuple]       # chunk coordinates -> (size, mtime_ns, ctime_ns, inode) local; (size, ETag) remote


def _coords(parts: Tuple[str, ...]) -> Optional[Tuple[int, ...]]:
    """The chunk coordinates a path below an array's directory names (``0``, ``0.1``, ``0/1``, ``c/0/1``), or None
    for a file that is not a finished chunk (a writer's temporary file)."""
    tokens: List[str] = []
    for p in parts:
        tokens.extend(p.split("."))
    if tokens and tokens[0] == "c":
        tokens = tokens[1:]
    if not tokens or not all(t.isdigit() for t in tokens):
        return None
    return tuple(int(t) for t in tokens)


def list_local_chunks(array_dir: str) -> Listing:
    """The finished chunks of the array at ``array_dir``: ``stat`` of each file, no read. A missing directory lists
    nothing (every chunk holds the fill value)."""
    out: Listing = {}
    if not store_confine.permitted(array_dir):
        return out
    stack: List[Tuple[str, Tuple[str, ...]]] = [(array_dir, ())]
    while stack:
        folder, prefix = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    name = entry.name
                    if name in _META_NAMES or name.startswith("."):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append((entry.path, prefix + (name,)))
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    key = _coords(prefix + (name,))
                    if key is not None:
                        out[key] = (int(st.st_size), int(st.st_mtime_ns), int(st.st_ctime_ns), int(st.st_ino))
        except OSError:
            continue
    return out


def _find(fs, path: str) -> Dict[str, Any]:
    """``fs.find(path, detail=True)`` for a sync or an async fsspec instance. zarr's own instance is async (bound to its
    event loop thread): the sync method fails there with "Loop is not running", so its coroutine is run on zarr's loop."""
    if getattr(fs, "asynchronous", False) and hasattr(fs, "_find"):
        try:
            from zarr.core.sync import sync
        except ImportError:                    # pragma: no cover
            from fsspec.asyn import sync as _fsspec_sync
            return _fsspec_sync(fs.loop, fs._find, path, detail=True)
        return sync(fs._find(path, detail=True))
    return fs.find(path, detail=True)


def list_fs_chunks(fs, array_path: str) -> Listing:
    """The same for an fsspec file system (a remote store): ``(size, ETag)`` from one recursive listing, no request
    per object."""
    out: Listing = {}
    bare: Dict[Tuple[int, ...], str] = {}
    base = array_path.rstrip("/") + "/"
    for path, info in _find(fs, array_path).items():
        rel = str(path)
        rel = rel[len(base):] if rel.startswith(base) else rel.rsplit("/", 1)[-1]
        parts = tuple(p for p in rel.split("/") if p)
        if not parts or parts[-1] in _META_NAMES or parts[-1].startswith("."):
            continue
        key = _coords(parts)
        if key is None:
            continue
        out[key] = _stamped(info)
        if out[key] == (0, ""):
            bare[key] = str(path)
    if bare and len(bare) <= MAX_INFO_CALLS:
        # a store that cannot list sizes or stamps (plain HTTP): one HEAD per chunk, in parallel, still no read of a byte
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=16) as pool:
            for key, info in zip(bare, pool.map(lambda p: _info(fs, p), bare.values())):
                if info:
                    out[key] = _stamped(info)
    return out


#: Most chunks of one array a listing without sizes or stamps looks up one by one; above it the listing says nothing and the
#: layer is summed in the request (``LayerView.volatile``).
MAX_INFO_CALLS = 3000


def _stamped(info: Dict[str, Any]) -> Tuple[int, str]:
    """``(size, stamp)``: the ETag and the modification time together when a store gives both (the ETag of one store is its
    mtime and size, of another a hash of the content; the time is what the racy rule reads)."""
    parts = []
    for names in (("ETag", "etag"), ("LastModified", "last_modified", "Last-Modified", "mtime")):
        value = next((info[n] for n in names if info.get(n)), None)
        if value is not None:
            parts.append(str(value))
    return int(info.get("size") or 0), "|".join(parts)


_NGINX_ETAG = re.compile(r'^(?:W/)?"?([0-9a-f]{1,12})-([0-9a-f]{1,12})"?$')


def _stamp_time(stamp: Any) -> Optional[float]:
    """The time, in seconds since the epoch, a remote stamp says its object was last modified; None when it says none.

    A ``Last-Modified`` date (HTTP dates, S3's ``LastModified``), or an ETag of the form nginx and Apache give by default,
    ``"<mtime in hex>-<size in hex>"``. A hash of the content (S3's MD5, a multipart ``md5-N``) is no time: it is too large for
    one, and a time before 2001 or after tomorrow is not taken for one either. Both have a resolution of one second."""
    if not isinstance(stamp, str) or not stamp:
        return None
    now = time.time()
    for part in stamp.split("|"):
        part = part.strip()
        m = _NGINX_ETAG.match(part)
        if m:
            t = int(m.group(1), 16)
            if 1_000_000_000 < t < now + 86400:
                return float(t)
            continue
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(part).timestamp()
        except (TypeError, ValueError, IndexError):
            pass
        try:
            import datetime
            return datetime.datetime.fromisoformat(part.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return None


def _info(fs, path: str) -> Optional[Dict[str, Any]]:
    try:
        if getattr(fs, "asynchronous", False) and hasattr(fs, "_info"):
            from zarr.core.sync import sync
            return sync(fs._info(path))
        return fs.info(path)
    except Exception:
        return None


class _Sorted:
    """A listing sorted by coordinates, for the block signatures' range queries on the first coordinate."""

    def __init__(self, listing: Listing):
        self.items = sorted(listing.items())
        self.first = [k[0] for k, _ in self.items]

    def span(self, c0: int, c1: int):
        return self.items[bisect.bisect_left(self.first, c0):bisect.bisect_left(self.first, c1)]


# --------------------------------------------------------------------------------------------------------------
# A layer, as it is on disk now
# --------------------------------------------------------------------------------------------------------------


@dataclass
class BlockSpec:
    lo: int                     # entries (sparse) or rows (dense), half open
    hi: int
    sig: str = ""
    newest: Optional[int] = None    # the newest mtime_ns among the block's chunks (local stores)


@dataclass
class Snapshot:
    """What a listing of the layer says: the blocks and their signatures, and the layer signature."""
    blocks: List[BlockSpec]
    layer_sig: str
    indptr_sig: str
    cpb: int
    listed_at: float


@dataclass
class LayerView:
    """One matrix of one dataset opened for the cache: the source the sums read through, and how to sign its chunks."""
    dataset_path: str
    input_name: str
    layout: str                              # csc | csr | dense
    n_obs: int
    n_var: int
    remote: bool
    backend: str
    source: Any
    unit: int                                # entries (sparse) or rows (dense) of one storage chunk
    length: int                              # nnz (sparse) or n_obs (dense)
    array_sig: str
    lister: Callable[[], Dict[str, Listing]]
    signed: Tuple[str, ...]                  # the arrays whose chunks a block holds
    units: Dict[str, int] = field(default_factory=dict)   # entries of one storage chunk, per signed array (default: ``unit``)
    same_file: Optional[Callable[[], bool]] = None        # h5ad: the open handle is still the file at the path
    reopen: Optional[Callable[[], "LayerView"]] = None    # h5ad: a view of the file as it is now
    drop_cache: Optional[Callable[[], None]] = None       # remote: forget the store's cached raw chunk bytes
    plain_stamp: bool = False                # one signature for the whole file (h5ad): every block is the file's
    _closer: Optional[Callable[[], None]] = None
    _last: Optional[Tuple[float, Dict[str, Listing]]] = field(default=None, repr=False)

    @property
    def n_chunks(self) -> int:
        return -(-self.length // max(self.unit, 1))

    def rows_needed(self, cpb: int) -> int:
        """Rows a file of this layout holds at most (blocks x genes)."""
        blocks = -(-self.n_chunks // max(cpb, 1))
        return blocks * self.n_var if self.layout != "csc" else self.n_var + self.n_chunks

    def max_blocks(self) -> int:
        """The most blocks a file may have under ``limits.moments_cache_mb`` (0: none fits)."""
        cap = file_cap_bytes()
        if self.layout == "csc":
            need = FILE_BYTES + (self.n_var + self.n_chunks) * ROW_BYTES + self.n_chunks * BLOCK_BYTES
            return self.n_chunks if need <= cap else 0
        return int(max(cap - FILE_BYTES, 0) // (ROW_BYTES * max(self.n_var, 1) + BLOCK_BYTES))

    def initial_cpb(self) -> int:
        if self.layout == "csc":
            return 1
        most = self.max_blocks()
        if most < 1:
            raise NotCacheable(f"Z-score mean of a group needs a per-gene reference of {self.n_var:,} genes, more than "
                               f"limits.moments_cache_mb ({cost_limits.get('moments_cache_mb')} MB) keeps.")
        return max(1, -(-self.n_chunks // min(max(self.n_chunks, 1), most)))

    def listing(self, fresh: bool = True) -> Dict[str, Listing]:
        """The chunks of every array that matters. A remote store's last listing is reused for ``REMOTE_LISTING_S``
        unless ``fresh`` is asked for outright."""
        now = _now()
        if self._last is not None and self.remote and not fresh and now - self._last[0] < REMOTE_LISTING_S:
            return self._last[1]
        listed = self.lister()
        self._last = (now, listed)
        return listed

    def snapshot(self, cpb: int, fresh: bool = True) -> Snapshot:
        listing = self.listing(fresh)
        sorted_ = {name: _Sorted(chunks) for name, chunks in listing.items()}
        indptr_sig = _digest(sorted(listing.get("indptr", {}).items()))
        blocks: List[BlockSpec] = []
        per = max(cpb, 1)
        for first in range(0, self.n_chunks, per):
            lo = first * self.unit
            hi = min((first + per) * self.unit, self.length)
            h = hashlib.sha1(f"{lo},{hi}".encode())
            newest = None
            if self.layout == "csc":
                h.update(indptr_sig.encode())          # a gene's range moved: the block's rows moved
            for name in self.signed:
                found = sorted_.get(name, _Sorted({}))
                u = max(int(self.units.get(name, self.unit)), 1)
                # the chunks of THIS array that hold the block's entries [lo, hi): its own chunk length, not data's
                c0, c1 = (first, first + per) if self.layout == "dense" else (lo // u, -(-hi // u))
                for key, (size, stamp, *more) in (found.items if self.plain_stamp else found.span(c0, c1)):
                    # local: also the change time and the inode, which a restored mtime (cp -p, utime) or a swap cannot keep
                    h.update(f"|{name}{key}:{size}:{stamp}:{more}".encode())
                    if not isinstance(stamp, int):
                        seconds = _stamp_time(stamp)             # a remote stamp that is a time: the racy rule reads it too
                        stamp = None if seconds is None else int(seconds * 1e9)
                    if isinstance(stamp, int):
                        newest = stamp if newest is None else max(newest, stamp)
            blocks.append(BlockSpec(lo, hi, h.hexdigest(), newest))
        layer_sig = _digest([self.array_sig, indptr_sig, self.n_obs, [b.sig for b in blocks]])[:20]
        return Snapshot(blocks, layer_sig, indptr_sig, per, _now())

    def volatile(self) -> bool:
        """A remote listing that gives no stamp at all (no ETag, no mtime): nothing says a chunk changed, so no file is kept
        and the reference is summed in the request, as CSC's is."""
        if not self.remote:
            return False
        listing = self.listing(False)
        chunks = [v for name in self.signed for v in listing.get(name, {}).values()]
        return bool(chunks) and all(not v[1] for v in chunks)

    def refresh(self) -> None:
        """Open the file again (h5ad): a file replaced by temp-then-rename is a new inode, and the handle held is the old."""
        if self.reopen is None:
            return
        old = self._closer
        new = self.reopen()
        self.__dict__.update(new.__dict__)
        if old is not None:
            old()

    def signature(self, cpb: int, fresh: bool = True) -> str:
        return self.snapshot(cpb, fresh).layer_sig

    def close(self) -> None:
        if self._closer is not None:
            closer, self._closer = self._closer, None
            closer()


def _digest(obj: Any) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _read_json(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError):
        return None


def _node_dir(dataset_path: str, input_name: str) -> str:
    """The directory of the matrix ``input_name`` (``X`` or a layer), as ``gene_score.input_node`` picks it."""
    layer = os.path.join(dataset_path, "layers", input_name)
    plain = os.path.join(dataset_path, "X")
    if input_name == "X" and os.path.isdir(plain) and not os.path.isdir(layer):
        return plain
    if store_confine.below(os.path.join(dataset_path, "layers"), layer) and os.path.isdir(layer):
        return layer
    what = "X matrix" if input_name == "X" else f"layer '{input_name}'"
    raise gs.ScoreError(404, "key_not_found", f"This dataset has no {what}.")


def _node_docs(node_dir: str) -> Optional[dict]:
    """``{"kind": "array" | "group", "doc", "attrs"}`` of a node, read from its own metadata files."""
    zarray, zjson = _read_json(os.path.join(node_dir, ".zarray")), _read_json(os.path.join(node_dir, "zarr.json"))
    if zarray is not None:
        return {"kind": "array", "doc": zarray, "attrs": _read_json(os.path.join(node_dir, ".zattrs")) or {}}
    if zjson is not None:
        kind = "array" if zjson.get("node_type") == "array" else "group"
        return {"kind": kind, "doc": zjson, "attrs": zjson.get("attributes") or {}}
    if os.path.exists(os.path.join(node_dir, ".zgroup")):
        return {"kind": "group", "doc": {}, "attrs": _read_json(os.path.join(node_dir, ".zattrs")) or {}}
    return None


def _chunk_shape(doc: dict) -> List[int]:
    if "chunks" in doc:
        return [int(c) for c in doc["chunks"]]
    return [int(c) for c in doc["chunk_grid"]["configuration"]["chunk_shape"]]


#: What of an array's metadata decides how its bytes decode and which files hold them (zarr 2, then zarr 3). Not its shape,
#: which moves when cells are appended, and not what a writer adds that changes no byte (zarr 2 writes
#: ``dimension_separator: "."`` into ``.zarray`` the first time it resizes an array that had none).
_DECODING = ("zarr_format", "dtype", "chunks", "compressor", "filters", "order", "fill_value",
             "node_type", "data_type", "chunk_grid", "chunk_key_encoding", "codecs", "storage_transformers")


def _array_doc(doc: dict) -> dict:
    out = {k: v for k, v in doc.items() if k in _DECODING}
    if "chunks" in out and "chunk_grid" not in out:
        out["dimension_separator"] = doc.get("dimension_separator") or "."
    return out


def _unsupported(label: str, encoding) -> Exception:
    return gs._unsupported(label, encoding)


def _open_local_zarr(dataset_path: str, input_name: str) -> LayerView:
    """The layer opened from the files' own metadata (never ``.zmetadata``): reads and signatures agree on what is on disk
    now, whatever a stale consolidated copy says."""
    node_dir = _node_dir(dataset_path, input_name)
    label = "X" if input_name == "X" else f"layer '{input_name}'"
    confine = store_confine.Confinement(dataset_path)

    def node_docs(directory: str) -> Optional[dict]:
        for name in (".zarray", ".zgroup", ".zattrs", "zarr.json"):
            confine.check_path(os.path.join(directory, name))     # a metadata file linked out of the store is refused
        return _node_docs(directory)

    docs = node_docs(node_dir)
    if docs is None:
        raise gs.ScoreError(404, "key_not_found", f"This dataset has no {label}.")

    def array(parent: str, name: str):
        return store_confine.open_array(dataset_path, os.path.join(parent, name))

    if docs["kind"] == "group":
        encoding = docs["attrs"].get("encoding-type")
        shape = docs["attrs"].get("shape")
        if encoding not in ("csr_matrix", "csc_matrix") or not shape:
            raise _unsupported(label, encoding)
        n_obs, n_var = (int(v) for v in shape)
        parts = {n: array(node_dir, n) for n in ("data", "indices", "indptr")}
        data_doc = (node_docs(os.path.join(node_dir, "data")) or {"doc": {}})["doc"]
        idx_doc = (node_docs(os.path.join(node_dir, "indices")) or {"doc": {}})["doc"]
        unit = _chunk_shape(data_doc)[0]
        layout = "csc" if encoding == "csc_matrix" else "csr"
        if layout == "csc":
            source = gs._CscSource(parts, n_obs, n_var, False, "zarr")
            length = int(source.indptr[-1])
        else:
            source = gs._CsrSource(parts, n_obs, n_var, False, "zarr", None)
            length = int(source.nnz)
        sig = _digest({"encoding": encoding, "n_var": n_var, "data": _array_doc(data_doc), "indices": _array_doc(idx_doc),
                       "v": ALGORITHM_VERSION})
        dirs = {n: os.path.join(node_dir, n) for n in ("data", "indices", "indptr")}
        return LayerView(dataset_path, input_name, layout, n_obs, n_var, False, "zarr", source, unit, length, sig,
                         lambda: {n: list_local_chunks(d) for n, d in dirs.items()}, ("data", "indices"),
                         units={"data": unit, "indices": _chunk_shape(idx_doc)[0]})
    doc = docs["doc"]
    shape = doc.get("shape")
    if not shape or len(shape) != 2:
        raise _unsupported(label, docs["attrs"].get("encoding-type"))
    n_obs, n_var = int(shape[0]), int(shape[1])
    arr = store_confine.open_array(dataset_path, node_dir)
    source = gs._DenseSource(arr, n_obs, n_var, False, "zarr", None)
    height = _chunk_shape(doc)[0]
    sig = _digest({"encoding": "array", "n_var": n_var, "array": _array_doc(doc), "v": ALGORITHM_VERSION})
    return LayerView(dataset_path, input_name, "dense", n_obs, n_var, False, "zarr", source, height, n_obs, sig,
                     lambda: {"array": list_local_chunks(node_dir)}, ("array",))


def _open_h5(reader, dataset_path: str, input_name: str) -> LayerView:
    opened = gs.open_source(reader, dataset_path, input_name)
    source = opened.__enter__()
    try:
        data = source.data if source.layout == "csc" else source.group["data"] if source.layout == "csr" else source.array
        chunks = getattr(data, "chunks", None)
        unit = int(chunks[0]) if chunks else (gs.STAT_CHUNK if source.layout != "dense" else 1)
        if source.layout == "dense":
            length = source.n_obs
            unit = int(chunks[0]) if chunks and len(chunks) == 2 else max(1, gs.STAT_CHUNK // max(source.n_var, 1))
        elif source.layout == "csc":
            length = int(source.indptr[-1])
        else:
            length = int(source.nnz)
        sig = _digest({"h5ad": True, "n_var": source.n_var, "layout": source.layout, "dtype": str(data.dtype),
                       "chunks": None if not chunks else list(chunks), "v": ALGORITHM_VERSION})

        handle = getattr(source, "group", None) or getattr(source, "data", None) or getattr(source, "array", None)
        fd = handle.file.id.get_vfd_handle()

        def lister() -> Dict[str, Listing]:
            st = os.fstat(fd)                       # the file this view reads, not whatever is at the path now
            return {"file": {(0,): (int(st.st_size), int(st.st_mtime_ns))}}

        def same_file() -> bool:
            a, b = os.fstat(fd), os.stat(dataset_path)
            return (a.st_ino, a.st_dev) == (b.st_ino, b.st_dev)
        view = LayerView(dataset_path, input_name, source.layout, source.n_obs, source.n_var, False, "h5ad", source, unit,
                         length, sig, lister, ("file",), plain_stamp=True, same_file=same_file,
                         reopen=lambda: _open_h5(reader, dataset_path, input_name),
                         _closer=lambda: opened.__exit__(None, None, None))
        return view
    except BaseException:
        opened.__exit__(None, None, None)
        raise


def _open_remote(reader, dataset_path: str, input_name: str) -> LayerView:
    opened = gs.open_source(reader, dataset_path, input_name)
    source = opened.__enter__()
    try:
        root = reader._get_root(dataset_path=dataset_path)
        node, _ = gs.input_node(root, input_name)
        store = getattr(root, "store", None)
        fs, base = getattr(store, "fs", None), str(getattr(store, "path", "") or "")
        if fs is None:
            raise NotCacheable("This remote store cannot list its chunks, so Z-score mean of a group cannot be kept.")
        node_path = "/".join(p for p in (base.strip("/"), str(getattr(node, "path", "") or "").strip("/")) if p)
        if source.layout == "dense":
            arrays, signed, data, length = {"array": node_path}, ("array",), node, source.n_obs
            unit = int(node.chunks[0])
        else:
            arrays = {n: f"{node_path}/{n}" for n in ("data", "indices", "indptr")}
            signed = ("data", "indices")
            data = node["data"]
            unit = int(data.chunks[0])
            length = int(source.indptr[-1]) if source.layout == "csc" else int(source.nnz)
        sig = _digest({"layout": source.layout, "n_var": source.n_var, "dtype": str(data.dtype),
                       "chunks": list(data.chunks), "compressor": repr(getattr(data, "compressor", None)
                                                                      or getattr(data, "compressors", None)),
                       "v": ALGORITHM_VERSION})
        return LayerView(dataset_path, input_name, source.layout, source.n_obs, source.n_var, True, "zarr", source, unit,
                         length, sig, lambda: {n: list_fs_chunks(fs, p) for n, p in arrays.items()}, signed,
                         drop_cache=lambda: drop_remote_chunk_cache(root),
                         units={} if source.layout == "dense" else {"data": unit, "indices": int(node["indices"].chunks[0])},
                         _closer=lambda: opened.__exit__(None, None, None))
    except BaseException:
        opened.__exit__(None, None, None)
        raise


def drop_remote_chunk_cache(root) -> None:
    """Forget the raw chunk bytes a remote store holds (``remote_chunk_cache_mb``): a block summed again must be read from the
    store, not from bytes cached before the chunk changed, or the new signature would be saved over the old values."""
    store = getattr(root, "store", None)
    held = getattr(store, "__dict__", {}).get("_lru_data")
    if held is not None:
        held.clear()
        store._lru_bytes = 0


def drop_remote_cache_of(dataset_path: str) -> None:
    """``drop_remote_chunk_cache`` of the open root of a remote dataset, if this process has one (``freshness.bump``)."""
    try:
        from . import get_reader
        roots = getattr(get_reader(dataset_path), "_remote_roots", None)
        root = None if roots is None else roots.get(dataset_path)
        if root is not None:
            drop_remote_chunk_cache(root)
    except Exception as exc:                              # never let a cache drop break a bump
        logger.debug("remote chunk cache not dropped: %s", exc)


_REMOTE_VIEWS: Dict[Tuple[str, str], Tuple[float, Any]] = {}


@contextlib.contextmanager
def open_layer(reader, dataset_path: str, input_name: str) -> Iterator[LayerView]:
    """The layer ``input_name`` of ``dataset_path`` for the cache; closed on exit. ``ScoreError`` 404 when the store has
    no such matrix."""
    from .h5ad_reader import h5adReader
    if isinstance(reader, h5adReader):
        view = _open_h5(reader, dataset_path, input_name)
    elif is_remote_path(dataset_path):
        view = _open_remote(reader, dataset_path, input_name)
        previous = _REMOTE_VIEWS.get((dataset_path, input_name))
        if previous is not None:
            view._last = previous[1]
    else:
        view = _open_local_zarr(dataset_path, input_name)
    try:
        yield view
    finally:
        if view.remote and view._last is not None:
            _REMOTE_VIEWS[(dataset_path, input_name)] = (time.time(), view._last)
        view.close()


# --------------------------------------------------------------------------------------------------------------
# Summing one block
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Part:
    """The partial of one block: per gene present, in ascending gene order."""
    genes: np.ndarray        # int32
    n: np.ndarray            # float64: finite stored entries
    bad: np.ndarray
    mean: np.ndarray
    m2: np.ndarray
    lo: np.ndarray
    hi: np.ndarray
    nz: np.ndarray           # stored entries that are not NaN and not zero (an infinity is detected)
    nan: np.ndarray          # stored NaN entries

    @staticmethod
    def empty() -> "Part":
        z = np.empty(0, dtype=np.float64)
        return Part(np.empty(0, dtype=np.int32), z, z, z, z, z, z, z, z)

    @property
    def rows(self) -> int:
        return int(self.genes.size)


def _sparse_part(genes: np.ndarray, values: np.ndarray) -> Part:
    """Per-gene partial of one run of stored entries (``genes`` any order, ``values`` the entries)."""
    if genes.size == 0:
        return Part.empty()
    if genes.size > 1 and not bool(np.all(genes[1:] >= genes[:-1])):
        order = np.argsort(genes, kind="stable")
        genes, values = genes[order], values[order]
    v = values.astype(np.float64)
    finite = np.isfinite(v)
    at = np.flatnonzero(np.concatenate(([True], genes[1:] != genes[:-1])))
    seg = np.repeat(np.arange(at.size), np.diff(np.concatenate((at, [genes.size]))))
    w = finite.astype(np.float64)
    v0 = np.where(finite, v, 0.0)
    n = np.add.reduceat(w, at)
    s = np.add.reduceat(v0, at)
    bad = np.add.reduceat(1.0 - w, at)
    mean = np.where(n > 0, s / np.maximum(n, 1.0), 0.0)
    dev = (v0 - mean[seg]) * w
    m2 = np.add.reduceat(dev * dev, at)
    lo = np.minimum.reduceat(np.where(finite, v, np.inf), at)
    hi = np.maximum.reduceat(np.where(finite, v, -np.inf), at)
    isnan = np.isnan(v)
    nz = np.add.reduceat((~isnan & (v != 0)).astype(np.float64), at)
    nan = np.add.reduceat(isnan.astype(np.float64), at)
    return Part(genes[at].astype(np.int32), n, bad, mean, m2, lo, hi, nz, nan)


def _dense_part(block: np.ndarray) -> Part:
    v = block.astype(np.float64)
    finite = np.isfinite(v)
    n = finite.sum(axis=0).astype(np.float64)
    v0 = np.where(finite, v, 0.0)
    s = v0.sum(axis=0)
    mean = np.where(n > 0, s / np.maximum(n, 1.0), 0.0)
    dev = np.where(finite, v0 - mean, 0.0)
    m2 = (dev * dev).sum(axis=0)
    lo = np.where(finite, v, np.inf).min(axis=0)
    hi = np.where(finite, v, -np.inf).max(axis=0)
    bad = block.shape[0] - n
    isnan = np.isnan(v)
    nz = (~isnan & (v != 0)).sum(axis=0).astype(np.float64)
    return Part(np.arange(block.shape[1], dtype=np.int32), n, bad, mean, m2, lo, hi, nz, isnan.sum(axis=0).astype(np.float64))


class _Acc:
    """Dense per-gene accumulators the partials of one block's chunks are merged into, in order."""

    def __init__(self, n_var: int):
        z = lambda: np.zeros(n_var, dtype=np.float64)           # noqa: E731
        self.n, self.bad, self.mean, self.m2 = z(), z(), z(), z()
        self.lo, self.hi = np.full(n_var, np.inf), np.full(n_var, -np.inf)
        self.nz, self.nan = z(), z()

    def add(self, p: Part) -> None:
        g = p.genes.astype(np.int64)
        n, mean, m2 = gs._chan(self.n[g], self.mean[g], self.m2[g], p.n, p.mean, p.m2)
        self.n[g], self.mean[g], self.m2[g] = n, mean, m2
        self.bad[g] += p.bad
        self.lo[g] = np.minimum(self.lo[g], p.lo)
        self.hi[g] = np.maximum(self.hi[g], p.hi)
        self.nz[g] += p.nz
        self.nan[g] += p.nan

    def part(self) -> Part:
        present = np.flatnonzero((self.n + self.bad) > 0)
        return Part(present.astype(np.int32), self.n[present], self.bad[present], self.mean[present], self.m2[present],
                    self.lo[present], self.hi[present], self.nz[present], self.nan[present])


class NotCanonical(NotCacheable):
    def __init__(self, why: str):
        super().__init__(f"Not a canonical sparse matrix ({why}); Z-score mean of a group cannot be kept for it.",
                         "not_canonical_sparse")


#: Called with the block index each time a block is read (tests count passes through it).
_on_block_read: Optional[Callable[[int], None]] = None


def _sum_block(layer: LayerView, index: int, spec: BlockSpec, should_stop) -> Part:
    """The partial of one block, read unit by unit in ascending order (deterministic: the same bits however many
    threads or how often)."""
    if _on_block_read is not None:
        _on_block_read(index)
    src, unit = layer.source, layer.unit
    if layer.layout == "dense":
        step = max(1, gs.SEGMENT_ENTRIES // max(layer.n_var, 1))
        acc = _Acc(layer.n_var)
        for r in range(spec.lo, spec.hi, step):
            if should_stop is not None and should_stop():
                raise gs.ScoreCancelled()
            acc.add(_dense_part(np.asarray(src.array[r:min(r + step, spec.hi)])))
        return acc.part()
    data = src.data if layer.layout == "csc" else src.group["data"]
    indices = src.indices if layer.layout == "csc" else src.group["indices"]
    parts: List[Part] = []
    for a in range(spec.lo, spec.hi, unit):
        if should_stop is not None and should_stop():
            raise gs.ScoreCancelled()
        b = min(a + unit, spec.hi)
        idx = np.asarray(indices[a:b], dtype=np.int64)
        values = np.asarray(data[a:b])
        if layer.layout == "csc":
            ptr = src.indptr
            g0 = int(np.searchsorted(ptr, a, side="right")) - 1
            g1 = int(np.searchsorted(ptr, b - 1, side="right")) - 1
            gene_ids = np.arange(g0, g1 + 1, dtype=np.int64)
            counts = np.minimum(ptr[g0 + 1:g1 + 2], b) - np.maximum(ptr[g0:g1 + 1], a)
            genes = np.repeat(gene_ids, np.maximum(counts, 0))
            if genes.size != idx.size:
                raise NotCanonical("the row pointers do not match the entries")
            if idx.size and (idx.min() < 0 or idx.max() >= layer.n_obs):
                raise NotCanonical("a row index is outside the matrix")
            if idx.size > 1 and bool(np.any((genes[1:] == genes[:-1]) & (idx[1:] == idx[:-1]))):
                raise NotCanonical("a gene lists a cell twice")
        else:
            if idx.size and (idx.min() < 0 or idx.max() >= layer.n_var):
                raise NotCanonical("a gene index is outside the matrix")
            genes = idx
        parts.append(_sparse_part(genes, values))
    if not parts:
        return Part.empty()
    if len(parts) == 1:
        return parts[0]
    acc = _Acc(layer.n_var)
    for p in parts:
        acc.add(p)
    return acc.part()


# --------------------------------------------------------------------------------------------------------------
# The file
# --------------------------------------------------------------------------------------------------------------


@dataclass
class _State:
    """The file as read: its header and the partial of each block that is summed."""
    meta: Dict[str, Any]
    parts: List[Optional[Part]]
    ident: Tuple[int, int, int]               # (inode, mtime_ns, size)


def file_path(layer: LayerView) -> str:
    # the block layout in the key is what the size limit allows, not what this layer's length makes of it: appended cells
    # and a replaced layer of the same kind keep the file (a CSC layer's blocks are one per chunk whatever their number)
    layout = "csc" if layer.layout == "csc" else layer.max_blocks()
    return os.path.join(dataset_dir(layer.dataset_path), _digest([layer.input_name, layer.array_sig, layout])[:32] + ".npz")


def _load(path: str) -> Optional[_State]:
    try:
        st = os.stat(path)
        with np.load(path, allow_pickle=False) as z:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            if meta.get("v") != ALGORITHM_VERSION:
                return None
            off = z["off"]
            cols = {k: z[k] for k in ("gene", "n", "bad", "mean", "m2", "lo", "hi", "nz", "nan")}
    except FileNotFoundError:
        return None
    except Exception as exc:                  # truncated, CRC-bad, not a zip, wrong members: an unreadable file is an absent one
        logger.warning("moments: unreadable file %s removed (%s: %s)", path, type(exc).__name__, exc)
        with contextlib.suppress(OSError):
            os.remove(path)
        return None
    parts: List[Optional[Part]] = []
    for i, b in enumerate(meta["blocks"]):
        if not b["done"]:
            parts.append(None)
            continue
        s = slice(int(off[i]), int(off[i + 1]))
        parts.append(Part(cols["gene"][s], cols["n"][s], cols["bad"][s], cols["mean"][s], cols["m2"][s],
                          cols["lo"][s], cols["hi"][s], cols["nz"][s], cols["nan"][s]))
    return _State(meta, parts, (st.st_ino, st.st_mtime_ns, st.st_size))


def _save(path: str, layer: LayerView, snap: Snapshot, parts: List[Optional[Part]], at: Dict[int, float]) -> None:
    if layer.same_file is not None and not layer.same_file():
        raise StoreChanging(f"'{layer.input_name}' was replaced while it was read; nothing of the old file is kept.")
    private_files.private_dir(os.path.dirname(path))
    blocks, rows = [], []
    off = [0]
    for i, spec in enumerate(snap.blocks):
        p = parts[i]
        blocks.append({"lo": spec.lo, "hi": spec.hi, "sig": spec.sig, "done": p is not None,
                       "at": at.get(i)})
        if p is not None:
            rows.append(p)
        off.append(off[-1] + (0 if p is None else p.rows))
    meta = {"v": ALGORITHM_VERSION, "layer": layer.input_name, "layout": layer.layout, "n_obs": layer.n_obs,
            "n_var": layer.n_var, "array_sig": layer.array_sig, "indptr_sig": snap.indptr_sig, "cpb": snap.cpb,
            "layer_sig": snap.layer_sig, "complete": all(p is not None for p in parts), "blocks": blocks,
            "dataset": str(layer.dataset_path), "saved": time.time()}
    cat = (lambda f, dt: np.concatenate([getattr(p, f) for p in rows]) if rows else np.empty(0, dtype=dt))   # noqa: E731
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with private_files.open_private(tmp, "wb") as f:
            np.savez(f, meta=np.frombuffer(json.dumps(meta).encode("utf-8"), dtype=np.uint8),
                     off=np.asarray(off, dtype=np.int64), gene=cat("genes", np.int32), n=cat("n", np.float64),
                     bad=cat("bad", np.float64), mean=cat("mean", np.float64), m2=cat("m2", np.float64),
                     lo=cat("lo", np.float64), hi=cat("hi", np.float64), nz=cat("nz", np.float64),
                     nan=cat("nan", np.float64))
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    _evict(os.path.dirname(os.path.dirname(path)), keep=path)


def _evict(root: str, keep: Optional[str] = None) -> None:
    """Least recently used files leave first while the directory is over ``limits.moments_cache_total_mb``."""
    cap = total_cap_bytes()
    files = []
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".tmp"):                 # left by a process that died between writing and renaming
                with contextlib.suppress(OSError):
                    if time.time() - os.stat(os.path.join(folder, name)).st_mtime > TMP_STALE_S:
                        os.remove(os.path.join(folder, name))
            elif name.endswith(".npz"):
                p = os.path.join(folder, name)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                files.append((st.st_mtime_ns, st.st_size, p))
    total = sum(s for _, s, _ in files)
    for _, size, p in sorted(files):
        if total <= cap:
            break
        if p == keep:
            continue
        with contextlib.suppress(OSError):
            os.remove(p)
            total -= size


def _touch(path: str) -> None:
    with contextlib.suppress(OSError):
        os.utime(path)


# --------------------------------------------------------------------------------------------------------------
# Totals and the reference
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Reference:
    """What a z-score is taken against: each gene's mean and SD over ALL cells (``gene_reference``'s definition)."""
    signature: str
    n_obs: int
    n: np.ndarray            # cells with a finite value (implicit zeros in)
    mean: np.ndarray
    sd: np.ndarray
    lo: np.ndarray
    hi: np.ndarray
    usable: np.ndarray       # a gene with spread
    nz: np.ndarray           # cells whose value is stored, not NaN and not zero (an infinity is detected)
    nan: np.ndarray          # cells whose value is a stored NaN
    cpb: int = 0             # chunks per block of the file it came from
    built: int = 0           # blocks summed for this reference (0: the file held them all)
    changed: int = 0         # blocks of a complete file found changed (a partial write)
    blocks: int = 0


def totals(parts: List[Optional[Part]], n_obs: int, n_var: int) -> Tuple[np.ndarray, ...]:
    """Chan-merge the blocks in ascending order, then the implicit zeros: ``(n, mean, M2, lo, hi, nz, nan)`` per gene
    (the last two are sums: exact)."""
    acc = _Acc(n_var)
    for p in parts:
        if p is not None and p.rows:
            acc.add(p)
    n0 = n_obs - acc.n - acc.bad
    if bool(np.any(n0 < -0.5)):
        raise NotCanonical("a gene has more entries than the matrix has cells")
    n0 = np.maximum(n0, 0.0)
    n, mean, m2 = gs._chan(acc.n, acc.mean, acc.m2, n0, np.zeros(n_var), np.zeros(n_var))
    has0 = n0 > 0
    lo = np.where(has0, np.minimum(acc.lo, 0.0), acc.lo)
    hi = np.where(has0, np.maximum(acc.hi, 0.0), acc.hi)
    return n, mean, m2, lo, hi, acc.nz, acc.nan


def reference_of(parts: List[Optional[Part]], layer: LayerView, signature: str) -> Reference:
    n, mean, m2, lo, hi, nz, nan = totals(parts, layer.n_obs, layer.n_var)
    with np.errstate(invalid="ignore", divide="ignore"):
        sd = np.sqrt(m2 / np.maximum(n, 1.0))
        usable = (n > 0) & (sd > 0) & np.isfinite(sd) & (lo < hi)
    return Reference(signature, layer.n_obs, n, mean, sd, lo, hi, usable, nz, nan, blocks=len(parts))


_TOTALS: "OrderedDict[str, Tuple[Tuple[int, int, int], str, Reference, str, str]]" = OrderedDict()
_totals_lock = threading.Lock()
_TOTALS_MAX = 16


def _remember(path: str, ident, ref: Reference, layer: Optional[LayerView] = None) -> None:
    with _totals_lock:
        old = _TOTALS.get(path)
        who = (_dataset_key(layer.dataset_path), layer.input_name) if layer is not None else (old[3], old[4])
        _TOTALS[path] = (ident, ref.signature, ref, who[0], who[1])
        _TOTALS.move_to_end(path)
        while len(_TOTALS) > _TOTALS_MAX:
            _TOTALS.popitem(last=False)


def remembered(layer: LayerView) -> Optional[Reference]:
    """The totals this process holds of the layer's file, if the file is the one they were made from."""
    path = file_path(layer)
    with _totals_lock:
        hit = _TOTALS.get(path)
    if hit is None:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    return hit[2] if hit[0] == (st.st_ino, st.st_mtime_ns, st.st_size) else None


def drop(layer: LayerView) -> None:
    """Remove the layer's file (the canary found it disagreeing with a read)."""
    path = file_path(layer)
    with _totals_lock:
        _TOTALS.pop(path, None)
    with contextlib.suppress(OSError):
        os.remove(path)


# --------------------------------------------------------------------------------------------------------------
# The build lock
# --------------------------------------------------------------------------------------------------------------


def _host() -> str:
    import socket
    return socket.gethostname()


class _BuildLock:
    """One process builds a file: ``O_CREAT | O_EXCL`` on ``<file>.lock``, kept alive by a heartbeat (the lock's mtime).
    Works on Windows. A lock whose heartbeat is older than ``LOCK_STALE_S`` is the builder's death and is taken over."""

    def __init__(self, path: str):
        self.path = path + ".lock"
        self.progress = path + ".progress"
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_progress = 0.0

    def try_acquire(self) -> bool:
        private_files.private_dir(os.path.dirname(self.path))
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, private_files.FILE_MODE)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "host": _host(), "started": time.time()}, f)
        self._stop.clear()
        self._thread = threading.Thread(target=self._beat, name="moments-heartbeat", daemon=True)
        self._thread.start()
        return True

    def _beat(self) -> None:
        while not self._stop.wait(HEARTBEAT_S):
            _touch(self.path)

    def age(self) -> Optional[float]:
        try:
            return time.time() - os.stat(self.path).st_mtime
        except OSError:
            return None

    def stale(self) -> bool:
        age = self.age()
        if age is None:
            return False
        if age > LOCK_STALE_S:
            return True
        return self._holder_is_dead()

    def _holder_is_dead(self) -> bool:
        """A lock made on this host by a process that no longer exists is stale at once: a killed builder is not waited
        for until its heartbeat times out. On another host (a shared file system) only the heartbeat can say."""
        try:
            with open(self.path, encoding="utf-8") as f:
                who = json.load(f)
            pid, host = int(who["pid"]), who["host"]
        except (OSError, ValueError, KeyError, TypeError):
            return False
        if os.name != "posix" or host != _host() or pid == os.getpid():
            return False                         # (os.kill(pid, 0) would end a process on Windows)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except OSError:                          # EPERM: it exists, under another user
            return False
        return False

    def break_stale(self) -> None:
        """Take a dead builder's lock away. Renamed first, so of several waiters only one removes it."""
        away = f"{self.path}.{os.getpid()}.stale"
        try:
            os.replace(self.path, away)
        except OSError:
            return
        with contextlib.suppress(OSError):
            os.remove(away)

    def report(self, done: int, total: int, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_progress < 1.0:
            return
        self._last_progress = now
        with contextlib.suppress(OSError):
            tmp = f"{self.progress}.{os.getpid()}"
            with private_files.open_private(tmp, "w") as f:
                json.dump({"done": int(done), "total": int(total), "t": now}, f)
            os.replace(tmp, self.progress)

    def release(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        for p in (self.progress, self.path):
            with contextlib.suppress(OSError):
                os.remove(p)

    def waiting_progress(self) -> Optional[Dict[str, int]]:
        try:
            with open(self.progress, encoding="utf-8") as f:
                body = json.load(f)
            return {"done": int(body["done"]), "total": int(body["total"])}
        except (OSError, ValueError, KeyError):
            return None


# --------------------------------------------------------------------------------------------------------------
# Assessing and ensuring
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Assessment:
    """What the cache holds of a layer, before anything is read: the estimate's input."""
    state: str                    # "valid" | "update" (a complete file, some blocks changed) | "build"
    blocks: int
    stale: int
    entries: int                  # entries (matrix elements) to sum
    signature: str
    seconds: float = 0.0
    waiting: bool = False         # another process is building it now


def _elements(layer: LayerView, spec: BlockSpec) -> int:
    """Matrix elements a block reads: its stored entries, or its rows times the genes (dense)."""
    return (spec.hi - spec.lo) * (layer.n_var if layer.layout == "dense" else 1)


def _prior(layer: LayerView, path: str) -> Tuple[Optional[_State], int]:
    """The file if it is usable for this layer, and the chunks per block it was built with (0: choose fresh)."""
    state = _load(path)
    if state is None:
        return None, 0
    m = state.meta
    if m.get("array_sig") != layer.array_sig or m.get("layout") != layer.layout or m.get("n_var") != layer.n_var:
        return None, 0
    cpb = int(m.get("cpb", 0))
    if cpb < 1 or (layer.layout != "csc" and -(-layer.n_chunks // cpb) > max(layer.max_blocks(), 1)):
        return None, 0                   # appended past the size the file was laid out for: lay out again
    return state, cpb


def _compare(state: Optional[_State], snap: Snapshot) -> List[bool]:
    """True per block that the file holds, summed, with this signature."""
    ok = [False] * len(snap.blocks)
    if state is None:
        return ok
    for i, spec in enumerate(snap.blocks):
        if i < len(state.meta["blocks"]):
            b = state.meta["blocks"][i]
            ok[i] = bool(b["done"]) and b["sig"] == spec.sig and b["lo"] == spec.lo and b["hi"] == spec.hi \
                and state.parts[i] is not None
    return ok


def assess(layer: LayerView, fresh: bool = False) -> Assessment:
    """List the layer and compare with its file: no read of any entry."""
    path = file_path(layer)
    state, cpb = _prior(layer, path)
    cpb = cpb or layer.initial_cpb()
    snap = layer.snapshot(cpb, fresh=fresh)
    ok = _compare(state, snap)
    if layer.volatile():
        ok = [False] * len(snap.blocks)           # nothing is kept: every request sums the layer
        state = None
    stale = [i for i, good in enumerate(ok) if not good]
    entries = sum(_elements(layer, snap.blocks[i]) for i in stale)
    if not stale:
        kind = "valid"
    elif state is not None and state.meta.get("complete"):
        kind = "update"
    else:
        kind = "build"
    lock = _BuildLock(path)
    return Assessment(kind, len(snap.blocks), len(stale), int(entries), snap.layer_sig,
                      entries / (RATES[layer.layout] * (gs.REMOTE_RATE_FACTOR if layer.remote else 1.0)) if entries else 0.0,
                      waiting=lock.age() is not None and not lock.stale())


def _bump_changed(layer: LayerView, stale: int, total: int) -> None:
    """A complete file's blocks moved under it: tell every worker and every cache the dataset changed on disk."""
    from . import freshness
    logger.info("%s: %d of %d blocks of layer %s changed on disk", layer.dataset_path, stale, total, layer.input_name)
    freshness.bump(layer.dataset_path, reason="chunks", layer=layer.input_name)


def ensure(layer: LayerView, *, should_stop=None, pause=None, fresh: bool = True) -> Iterator[Dict[str, Any]]:
    """Make the layer's file current and return its :class:`Reference`.

    A generator: yields ``{"stage": "reference", "done", "total", "waiting"}`` (entries) as blocks are summed or while
    another process builds, and returns the reference. Raises :class:`StoreChanging` when a chunk is being written (or does
    not decode), :class:`NotCanonical`, ``ScoreCancelled``."""
    path = file_path(layer)
    first = True
    while True:
        if not first:
            layer.refresh()                          # every attempt reads the file as it is now (a rename gives a new inode)
        first = False
        if layer.volatile():
            return (yield from _in_request(layer, should_stop, pause))
        state, cpb = _prior(layer, path)
        cpb = cpb or layer.initial_cpb()
        snap = layer.snapshot(cpb, fresh=fresh)
        ok = _compare(state, snap)
        stale = [i for i, good in enumerate(ok) if not good]
        if not stale:
            ref = remembered(layer)
            if ref is None or ref.signature != snap.layer_sig:
                ref = reference_of(state.parts if state is not None else [], layer, snap.layer_sig)
                if state is not None:
                    _remember(path, state.ident, ref, layer)
            if state is not None:
                _touch(path)
            return dataclasses.replace(ref, blocks=len(snap.blocks), cpb=snap.cpb, built=0, changed=0)
        lock = _BuildLock(path)
        if not lock.try_acquire():
            if lock.stale():
                lock.break_stale()
                continue
            if should_stop is not None and should_stop():
                raise gs.ScoreCancelled()
            progress = lock.waiting_progress()
            yield {"stage": "reference", "waiting": True, **(progress or {"done": 0, "total": 0})}
            time.sleep(POLL_S)
            continue
        try:
            state2, cpb2 = _prior(layer, path)      # another builder may have finished while this one waited
            if state2 is not None and cpb2 == snap.cpb:
                ok2 = _compare(state2, snap)
                if all(ok2):
                    continue                        # the loop's first branch answers from the finished file
                state, ok = state2, ok2
                stale = [i for i, good in enumerate(ok) if not good]
            return (yield from _build(layer, path, lock, state, snap, ok, stale, should_stop, pause))
        finally:
            lock.release()


def _build(layer: LayerView, path: str, lock: _BuildLock, state: Optional[_State], snap: Snapshot, ok: List[bool],
           stale: List[int], should_stop, pause) -> Iterator[Dict[str, Any]]:
    """Sum the blocks in ``stale`` (the lock is held), checkpointing; return the reference."""
    if layer.drop_cache is not None:
        layer.drop_cache()
    changed_from_complete = state is not None and bool(state.meta.get("complete")) and snap.cpb == state.meta.get("cpb")
    parts: List[Optional[Part]] = [None] * len(snap.blocks)
    done_at: Dict[int, float] = {}
    prior_at: Dict[int, float] = {}
    if state is not None:
        for i, good in enumerate(ok):
            if good:
                parts[i] = state.parts[i]
                prior_at[i] = state.meta["blocks"][i].get("at") or 0.0
    began = _now()
    # a chunk is racy when it is younger than RACY_S; one stamped in the FUTURE (a writer's clock ahead of this one) is not
    # racy but changed now: it is summed and kept, since waiting would last until this clock catches up.
    # What is left (residual, documented in long-computations.md): with a writer's clock more than FUTURE_SKEW_S ahead the
    # racy rule is off for what that writer writes now; a file system whose mtime has a coarse tick (one or two seconds, FAT,
    # some network file systems) shows a same-size rewrite within the tick of the sum with the old stamp; a remote stamp has a
    # resolution of a second and is compared with this clock, not the server's Date. The change time and the inode narrow the
    # first two locally; Refresh or Clear cache is the way out of the rest.
    settled = [i for i in stale
               if snap.blocks[i].newest is None or began - snap.blocks[i].newest / 1e9 >= RACY_S
               or snap.blocks[i].newest / 1e9 - began > FUTURE_SKEW_S]
    unsettled = [i for i in stale if i not in settled]
    if changed_from_complete:
        _bump_changed(layer, len(stale), len(snap.blocks))
    total = sum(_elements(layer, snap.blocks[i]) for i in stale)
    done = 0
    lock.report(0, total, force=True)
    yield {"stage": "reference", "waiting": False, "done": 0, "total": total}
    tasks = [gs._Task([], min(max(layer.unit, 1), 1 << 22), (lambda i=i: _sum_block(layer, i, snap.blocks[i], should_stop)))
             for i in settled]
    since_save = 0
    failure: Optional[StoreChanging] = None
    try:
        for (task, result, _), i in zip(gs.pipeline(tasks, 1 if layer.backend == "h5ad" else MOMENT_THREADS, gs.READ_AHEAD_ENTRIES, pause), settled):
            if should_stop is not None and should_stop():
                raise gs.ScoreCancelled()
            parts[i] = result
            done_at[i] = time.time()
            done += _elements(layer, snap.blocks[i])
            since_save += 1
            lock.report(done, total)
            if since_save >= CHECKPOINT_BLOCKS:
                _save(path, layer, snap, parts, {**prior_at, **done_at})
                since_save = 0
            yield {"stage": "reference", "waiting": False, "done": done, "total": total}
    except (gs.ScoreCancelled, NotCacheable):
        if since_save:
            with contextlib.suppress(Exception):
                _save(path, layer, snap, parts, {**prior_at, **done_at})
        raise
    except StoreChanging as exc:
        failure = exc
    except Exception as exc:
        # a chunk that does not decode, or a file that went away under the read: a write is under way
        failure = StoreChanging(f"A chunk of '{layer.input_name}' could not be read ({type(exc).__name__}); the store "
                                f"is being written.")
        logger.info("moments: block read failed: %s", exc)
    except BaseException:
        # the stream was closed (Try anyway's deadline, a client that went away) or the worker is unwinding: the blocks
        # summed so far are kept, as a cancel keeps them. _save replaces the file whole, so it is never torn.
        if since_save:
            with contextlib.suppress(BaseException):
                _save(path, layer, snap, parts, {**prior_at, **done_at})
        raise
    if since_save or failure is not None or unsettled:
        with contextlib.suppress(Exception):
            _save(path, layer, snap, parts, {**prior_at, **done_at})
    if failure is not None:
        raise failure
    if unsettled:
        raise StoreChanging(f"'{layer.input_name}' was written within the last {RACY_S:g} seconds; "
                            f"{len(unsettled)} of {len(snap.blocks)} blocks are not summed until it settles.")
    _save(path, layer, snap, parts, {**prior_at, **done_at})
    ref = reference_of(parts, layer, snap.layer_sig)
    ref.built = len(settled)
    ref.changed = len(stale) if changed_from_complete else 0
    ref.blocks, ref.cpb = len(snap.blocks), snap.cpb
    st = os.stat(path)
    _remember(path, (st.st_ino, st.st_mtime_ns, st.st_size), ref, layer)
    return ref


def drain(steps: Iterator[Dict[str, Any]]):
    """Run a generator of :func:`ensure` to its end: ``(progress events, reference)``."""
    events = []
    while True:
        try:
            events.append(next(steps))
        except StopIteration as stop:
            return events, stop.value


# --------------------------------------------------------------------------------------------------------------
# Detection rates, from the same pass
# --------------------------------------------------------------------------------------------------------------


def detection_of(ref: Reference) -> np.ndarray:
    """Each gene's detection rate: the share of cells whose value is not NaN and not zero (an infinity is detected),
    over the cells that have a value (NaN is left out of the denominator; a value that is not stored is a zero). NaN for a
    gene that is NaN everywhere. Float64, length ``n_var``."""
    den = ref.n_obs - ref.nan
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, ref.nz / np.maximum(den, 1.0), np.nan)


def detection_kept(reader, dataset_path: str, input_name: str) -> Optional[np.ndarray]:
    """The detection rates of a sparse matrix whose moments file is current, else None. Lists the chunks, reads no value."""
    try:
        with open_layer(reader, dataset_path, input_name) as layer:
            if layer.layout == "dense" or layer.volatile() or assess(layer, fresh=True).state != "valid":
                return None
            _, ref = drain(ensure(layer, fresh=True))
            return detection_of(ref)
    except Exception as exc:
        logger.info("moments: no kept detection for %s (%s: %s)", dataset_path, type(exc).__name__, exc)
        return None


def detection_counted(reader, dataset_path: str, input_name: str, count: Callable[[], np.ndarray],
                      should_stop=None, pause=None) -> np.ndarray:
    """The detection rates of a sparse matrix from its moments file, made or brought up to date by the one pass that also
    sums the moments (a z-score of a group needs them: its pass is this one). A column-ordered matrix is counted by that
    pass (it is also the faster way there); a row-ordered one is counted by ``count()`` unless its file is current already.
    ``count()`` (a pass of its own) also when the matrix cannot have a file (too many genes for the size limit, not canonical, being written) or on any failure of the
    file: a problem of the cache is never a problem of the score. A stop is a stop."""
    try:
        with open_layer(reader, dataset_path, input_name) as layer:
            if layer.layout == "dense":
                return count()
            if layer.layout == "csr" and assess(layer, fresh=True).state != "valid":
                # A row-ordered matrix is counted in about a quarter of the time the moments pass takes (it reads
                # ``indices`` and ``data`` and keeps no sums): the moments pass is left to the paths that need moments.
                return count()
            steps = ensure(layer, should_stop=should_stop, pause=pause)
            while True:
                try:
                    next(steps)
                except StopIteration as stop:
                    return detection_of(stop.value)
    except gs.ScoreCancelled:
        raise
    except Exception as exc:
        logger.info("moments: detection of %s counted without the file (%s: %s)", dataset_path, type(exc).__name__, exc)
        return count()


# --------------------------------------------------------------------------------------------------------------
# What watches the file
# --------------------------------------------------------------------------------------------------------------


def inspect(dataset_path: str) -> Dict[str, Any]:
    """See ``_inspect``; whatever goes wrong here is logged and says nothing: a Refresh always reaches its bump."""
    try:
        return _inspect(dataset_path)
    except Exception as exc:
        logger.warning("moments: inspect of %s failed: %s: %s", dataset_path, type(exc).__name__, exc)
        return {"moments_stale": None}


def _inspect(dataset_path: str) -> Dict[str, Any]:
    """For ``freshness.revalidate``'s ``inspect()``: list every layer that has a moments file and say which of them moved
    on disk since it was summed. A listing only, no read of an entry; the sum is done by the next request that needs it.
    ``{"moments_stale": {layer: {"blocks", "of", "signature"}}}``, or ``{"moments_stale": None}`` (the key is always there
    so a later refresh that finds nothing records that)."""
    folder = dataset_dir(dataset_path)
    try:
        names = [n for n in os.listdir(folder) if n.endswith(".npz")]
    except OSError:
        return {"moments_stale": None}
    from . import get_reader
    moved: Dict[str, Any] = {}
    seen = set()
    for name in names:
        state = _load(os.path.join(folder, name))
        layer_name = None if state is None else state.meta.get("layer")
        if not layer_name or layer_name in seen:
            continue
        seen.add(layer_name)
        try:
            with open_layer(get_reader(dataset_path), dataset_path, layer_name) as view:
                found = assess(view, fresh=True)
        except Exception as exc:                       # the layer is gone or no longer readable: that is a change too
            moved[layer_name] = {"blocks": None, "of": None, "signature": None,
                                 "error": client_text(exc, "The layer cannot be read")}
            continue
        if found.state != "valid":
            moved[layer_name] = {"blocks": found.stale, "of": found.blocks, "signature": found.signature}
    return {"moments_stale": moved or None}


#: Relative difference between S1's reference of a gene and the file's that is a disagreement. Both are exact to about
#: 1e-12; a rewritten chunk changes a mean or an SD by far more.
CANARY_TOLERANCE = 1e-9


def canary(dataset_path: str, layer_name: str, column: int, ref: "gs.GeneReference") -> bool:
    """A free check on every Cell-Gene read of a z-scored gene: S1 has just read the gene's whole column and made its own
    mean and SD (``gene_reference``). Where this process holds a moments file's totals of the layer, they must agree with
    them. A disagreement means the file is out of date in a way its listing could not see (a chunk rewritten with the same
    size and mtime): the file is dropped, freshness is bumped, and it is logged. False then. Reads nothing."""
    if ref.constant:
        return True
    key = _dataset_key(dataset_path)
    with _totals_lock:
        held = [(path, entry) for path, entry in _TOTALS.items() if entry[3] == key and entry[4] == layer_name]
    for path, entry in held:
        file_ref = entry[2]
        if not 0 <= column < file_ref.mean.size:
            agree = False
        else:
            mu, sd = float(file_ref.mean[column]), float(file_ref.sd[column])
            agree = bool(file_ref.usable[column]) \
                and abs(mu - ref.mean) <= CANARY_TOLERANCE * (abs(ref.mean) + ref.sd) \
                and abs(sd - ref.sd) <= CANARY_TOLERANCE * ref.sd
        if agree:
            continue
        try:                                          # a file the listing already shows out of date is not the canary's: the
            from . import get_reader                  # next request sums only its changed blocks, not the whole layer
            with open_layer(get_reader(dataset_path), dataset_path, layer_name) as view:
                if assess(view, fresh=True).state != "valid":
                    return True
        except Exception:
            pass
        from . import freshness
        logger.warning("%s: layer %s, gene %d: a read gives mean %.12g, SD %.12g, the reference file %.12g, %.12g; the "
                       "file is dropped", dataset_path, layer_name, column, ref.mean, ref.sd,
                       float("nan") if not 0 <= column < file_ref.mean.size else file_ref.mean[column],
                       float("nan") if not 0 <= column < file_ref.mean.size else file_ref.sd[column])
        with _totals_lock:
            _TOTALS.pop(path, None)
        with contextlib.suppress(OSError):
            os.remove(path)
        freshness.bump(dataset_path, reason="canary", layer=layer_name)
        return False
    return True


def _in_request(layer: LayerView, should_stop, pause) -> Iterator[Dict[str, Any]]:
    """The reference of a layer whose listing gives no stamp, summed in this request and kept nowhere (as CSC's is): with
    nothing to say a chunk changed, a file could not be trusted. Returns the :class:`Reference`."""
    snap = layer.snapshot(layer.initial_cpb(), fresh=True)
    if layer.drop_cache is not None:
        layer.drop_cache()
    parts: List[Optional[Part]] = [None] * len(snap.blocks)
    total = sum(_elements(layer, b) for b in snap.blocks)
    done = 0
    yield {"stage": "reference", "waiting": False, "done": 0, "total": total}
    tasks = [gs._Task([], min(max(layer.unit, 1), 1 << 22), (lambda i=i: _sum_block(layer, i, snap.blocks[i], should_stop)))
             for i in range(len(snap.blocks))]
    for (task, result, _), i in zip(gs.pipeline(tasks, MOMENT_THREADS, gs.READ_AHEAD_ENTRIES, pause), range(len(tasks))):
        if should_stop is not None and should_stop():
            raise gs.ScoreCancelled()
        parts[i] = result
        done += _elements(layer, snap.blocks[i])
        yield {"stage": "reference", "waiting": False, "done": done, "total": total}
    ref = reference_of(parts, layer, snap.layer_sig)
    ref.built, ref.blocks, ref.cpb = len(parts), len(parts), snap.cpb
    return ref
