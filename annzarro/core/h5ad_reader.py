"""Read AnnData ``.h5ad`` files lazily with h5py.

Every read opens the file, takes the slice it needs and closes it again: no
h5py handle outlives a call, so none is shared across a gunicorn fork or
between threads, and a rewritten file is seen on the next request. Opening
is cheap next to any read (well under a millisecond for the 5.6 GB demo
file); repeat requests are answered from the result cache instead.

Selections follow the zarr reader's contract (same shapes, any index order,
repeats allowed) so the routes cannot tell the two formats apart. What h5ad
cannot match is its layout: a dense matrix written by anndata is usually
contiguous (not chunked), and sparse matrices are compressed along one axis
only, so the cost of a gene column depends on how the file was written --
see ``_sparse`` and the h5ad notes in the documentation.
"""

import h5py
import logging
from typing import Literal, Tuple, Dict, Any, List, Optional
import numpy as np
import scipy.sparse as sp
from .caching import CacheSettings, DatasetCache, cached_method
from . import categories as category_rules
from . import nested_columns
from . import read_guard
from . import string_chunks
from .user_error import UserFacingError
from .zarr_reader import MissingKeyError, StoreReadError, UnsupportedEncodingError, densify

logger = logging.getLogger(__name__)

#: Entries of a sparse matrix's ``indices`` read per block when a selection
#: runs along its minor axis (a gene column of a CSR X): 4M int32, 16 MB.
_SCAN_BLOCK = 1 << 22

#: A sorted selection whose rows (or columns) span at most this many bytes is
#: read as one block and picked in memory; h5py point selection costs one
#: hyperslab per index, which loses to a contiguous read well before this.
_SPAN_BYTES = 8 << 20

#: Selected rows of a sparse matrix whose stored entries lie closer together
#: than this are fetched with one read.
_COALESCE_GAP = 1 << 16


def _open(path):
    """Open ``path`` read-only, holding the dataset's reader gate until the handle is closed.

    The gate (``core/h5ad_gate.py``) is what lets this server save panel sets into an .h5ad file: the writer takes it
    exclusive, so none of our own handles is open while it changes the file, and our reads wait the few
    milliseconds it takes. A read that cannot get the gate in time raises ``atomic_store.LockTimeout``.

    HDF5 locks files by default, and that fails on file systems without flock (some Lustre and NFS mounts:
    "unable to lock file, errno = 38"). Reading does not need the lock, so a read retries without it rather than
    refusing the file; a write never does (``dataset_panel_sets``).
    """
    from . import h5ad_gate, store_confine
    store_confine.check_h5_path(path)               # with server.follow_symlinks_outside off: the file lies in the data folders
    hold = h5ad_gate.shared(path)

    def refuse_flagged(exc):
        # a file a program has open for writing (or a killed one left marked): HDF5 says "already open for write"
        if "already open for write" in str(exc).lower():
            from . import h5ad_write_flag
            if h5ad_write_flag.write_flag_set(path):
                raise h5ad_write_flag.StaleWriteFlagError(h5ad_write_flag.STALE_MESSAGE.format(file=path)) from exc

    try:
        try:
            handle = h5py.File(path, "r", driver="sec2")
        except OSError as exc:
            refuse_flagged(exc)
            if "lock" not in str(exc).lower():
                raise
            try:
                handle = h5py.File(path, "r", locking=False, driver="sec2")
            except TypeError:  # h5py < 3.5 has no locking argument
                raise exc
            except OSError as again:
                refuse_flagged(again)               # a live writer holds the lock; the retry without it meets the mark
                raise
        try:
            store_confine.verify_h5(handle, path)    # the handle is the file judged, and links no file outside the folders
        except BaseException:
            handle.close()
            raise
    except BaseException:
        if hold is not None:
            hold.release()
        raise
    if hold is not None:
        close = handle.close

        def close_and_release():
            try:
                close()
            finally:
                hold.release()
        handle.close = close_and_release            # ``with`` and ``.close()`` both end up here
        h5ad_gate.attach(handle, hold)               # and a handle that is only dropped gives the gate back too
    return handle


def _attr_str(obj, name, default=None):
    value = obj.attrs.get(name, default)
    return value.decode("utf-8") if isinstance(value, bytes) else value


def _encoding(obj):
    return _attr_str(obj, "encoding-type")


def _index_name(group) -> str:
    """The obs/var member holding the index (anndata's ``_index`` attribute)."""
    return _attr_str(group, "_index", "_index") or "_index"


def _sparse_group_shape(group: h5py.Group):
    """(n_rows, n_cols) of a sparse-matrix group, or None.

    Standard AnnData (>=0.7) stores the shape as an attribute on the group;
    much older stores wrote it as a child dataset. Handle both.
    """
    if "shape" in group.attrs:
        return tuple(int(v) for v in group.attrs["shape"][...])
    if "shape" in group.keys():
        return tuple(int(v) for v in group["shape"][...])
    return None


def _length(obj) -> int:
    """Length of an array-like member: a dataset's first dimension, or for an encoded group (a nullable array that anndata
    writes as ``values`` + ``mask``, or a categorical's ``codes``) the length of its ``values``."""
    if isinstance(obj, h5py.Group):
        for child in ("values", "codes"):
            if child in obj:
                return int(obj[child].shape[0])
        raise ValueError("cannot take the length of the %r group (no values or codes)" % obj.name)
    return int(obj.shape[0])


def _table_length(obj) -> Optional[int]:
    """Rows of the obs/var table a column belongs to (the length of its index), or None."""
    parent = obj.parent
    index = parent.get(_index_name(parent)) if isinstance(parent, h5py.Group) else None
    if isinstance(index, h5py.Dataset):
        return int(index.shape[0])
    if isinstance(index, h5py.Group):
        for child in ("codes", "values"):
            if child in index:
                return int(index[child].shape[0])
    return None


def _check_range(indices: np.ndarray, size: int, axis_name: str):
    if indices.size and (indices[0] < 0 or indices[-1] >= size):
        bad = indices[0] if indices[0] < 0 else indices[-1]
        raise IndexError(f"{axis_name} index {bad} is out of range for size {size}")


def _take(ds, indices, axis: int = 0) -> np.ndarray:
    """``ds`` selected at ``indices`` along ``axis``, in the order given.

    h5py point selection needs strictly increasing, unique indices and
    raises otherwise; zarr takes any order and repeats, and so do the routes
    (a lasso, a client's column order). So the sorted unique set is read and
    put back in the requested order in memory. A narrow span is read as one
    contiguous block, which beats one hyperslab per index.
    """
    uniq, inverse = np.unique(np.asarray(indices, dtype=np.int64), return_inverse=True)
    _check_range(uniq, ds.shape[axis], "row" if axis == 0 else "column")
    where = [slice(None)] * len(ds.shape)
    if uniq.size == 0:
        where[axis] = slice(0, 0)
        return ds[tuple(where)]
    lo, hi = int(uniq[0]), int(uniq[-1]) + 1
    per_index = ds.dtype.itemsize * int(np.prod(ds.shape)) // max(ds.shape[axis], 1)
    if (hi - lo) * per_index <= max(_SPAN_BYTES, 2 * uniq.size * per_index):
        where[axis] = slice(lo, hi)
        positions = (uniq - lo)[inverse]
    else:
        where[axis] = uniq
        positions = inverse
    return np.take(ds[tuple(where)], positions, axis=axis)


def _dense(ds: h5py.Dataset, rows=None, cols=None) -> np.ndarray:
    """A dense dataset selected like ``zarr_array[rows, :][:, cols]``.

    A single column comes back n x 1 and a single row 1 x n, as from zarr.
    A 1-D dataset ignores ``cols``, as the zarr reader does.
    """
    if len(ds.shape) < 2 or cols is None:
        return ds[()] if rows is None else _take(ds, rows, 0)
    if rows is None:
        return _take(ds, cols, 1)
    # Read the smaller of the two rectangles from disk, cut the other in memory.
    if len(rows) * ds.shape[1] <= ds.shape[0] * len(cols):
        block = _take(ds, rows, 0)
        _check_range(np.unique(cols), ds.shape[1], "column")
        return block[:, np.asarray(cols, dtype=np.int64)]
    block = _take(ds, cols, 1)
    _check_range(np.unique(rows), ds.shape[0], "row")
    return block[np.asarray(rows, dtype=np.int64), :]


def _major_slices(group, indptr, selection, n_minor) -> sp.csr_matrix:
    """Selected rows of a CSR group (columns of a CSC one), in major space.

    Major slice k is stored contiguously at ``[indptr[k], indptr[k+1])``, so
    only those ranges are read; neighbouring ranges share one read.
    """
    uniq, inverse = np.unique(np.asarray(selection, dtype=np.int64), return_inverse=True)
    _check_range(uniq, len(indptr) - 1, "major-axis")
    starts, ends = indptr[uniq], indptr[uniq + 1]
    data_ds, idx_ds = group["data"], group["indices"]
    data_parts, idx_parts = [], []
    i = 0
    while i < uniq.size:
        j = i
        while j + 1 < uniq.size and starts[j + 1] - ends[j] <= _COALESCE_GAP:
            j += 1
        s, e = int(starts[i]), int(ends[j])
        data, idx = data_ds[s:e], idx_ds[s:e]
        for k in range(i, j + 1):
            data_parts.append(data[starts[k] - s:ends[k] - s])
            idx_parts.append(idx[starts[k] - s:ends[k] - s])
        i = j + 1
    new_indptr = np.concatenate(([0], np.cumsum(ends - starts)))
    data = np.concatenate(data_parts) if data_parts else np.empty(0, dtype=data_ds.dtype)
    idx = np.concatenate(idx_parts) if idx_parts else np.empty(0, dtype=np.int64)
    m = sp.csr_matrix((data, idx, new_indptr), shape=(uniq.size, n_minor))
    return m if np.array_equal(inverse, np.arange(uniq.size)) else m[inverse]


def _minor_scan(group, indptr, selection, n_major, n_minor) -> sp.csr_matrix:
    """Selected columns of a CSR group (rows of a CSC one), in major space.

    A minor-axis entry can sit anywhere, so every stored index has to be
    looked at. That is done ``_SCAN_BLOCK`` entries at a time, and only the
    data between the first and last hit of a block is read: memory stays
    bounded however large the matrix is, where loading the whole matrix to
    slice one column needed all of it at once (1.5 GB for the demo X).
    """
    uniq, inverse = np.unique(np.asarray(selection, dtype=np.int64), return_inverse=True)
    _check_range(uniq, n_minor, "minor-axis")
    if uniq.size == 0:
        return sp.csr_matrix((n_major, 0), dtype=group["data"].dtype)
    nnz = int(indptr[-1])
    data_ds, idx_ds = group["data"], group["indices"]
    pos_parts, col_parts, val_parts = [], [], []
    for s in range(0, nnz, _SCAN_BLOCK):
        block = idx_ds[s:min(s + _SCAN_BLOCK, nnz)]
        if uniq.size == 1:
            hit = np.flatnonzero(block == uniq[0])
            col = np.zeros(hit.size, dtype=np.int64)
        else:
            col = np.minimum(np.searchsorted(uniq, block), uniq.size - 1)
            hit = np.flatnonzero(uniq[col] == block)
            col = col[hit]
        if hit.size == 0:
            continue
        first = int(hit[0])
        values = data_ds[s + first:s + int(hit[-1]) + 1]
        pos_parts.append(hit + s)
        col_parts.append(col)
        val_parts.append(values[hit - first])
    if pos_parts:
        pos, col, values = (np.concatenate(p) for p in (pos_parts, col_parts, val_parts))
    else:
        pos = col = np.empty(0, dtype=np.int64)
        values = np.empty(0, dtype=data_ds.dtype)
    major = np.searchsorted(indptr, pos, side="right") - 1
    m = sp.csr_matrix((values, (major, col)), shape=(n_major, uniq.size))
    return m if np.array_equal(inverse, np.arange(uniq.size)) else m[:, inverse]


def _sparse(group: h5py.Group, rows=None, cols=None):
    """A csr/csc group selected as ``M[rows, :][:, cols]``, as scipy.sparse.

    Reads only what the selection needs: along the compressed (major) axis
    that is the selected ranges, along the other axis a bounded scan of the
    indices. Returns None for an encoding it cannot read.
    """
    fmt = _encoding(group)
    shape = _sparse_group_shape(group)
    if (fmt not in ("csr_matrix", "csc_matrix") or shape is None
            or not all(k in group for k in ("data", "indices", "indptr"))):
        return None
    if fmt == "csr_matrix":
        major, minor, (n_major, n_minor) = rows, cols, shape
    else:
        major, minor, (n_minor, n_major) = cols, rows, shape
    indptr = group["indptr"][()].astype(np.int64)
    if major is not None:
        m = _major_slices(group, indptr, major, n_minor)
        if minor is not None:
            minor = np.asarray(minor, dtype=np.int64)
            _check_range(np.unique(minor), n_minor, "minor-axis")
            m = m[:, minor]
    elif minor is not None:
        m = _minor_scan(group, indptr, minor, n_major, n_minor)
    else:
        m = sp.csr_matrix((group["data"][()], group["indices"][()], indptr),
                          shape=(n_major, n_minor))
    return m if fmt == "csr_matrix" else m.T


def _matrix(obj, rows=None, cols=None) -> np.ndarray:
    """X, a layer, or an obsp/varp member, selected and dense."""
    if isinstance(obj, h5py.Dataset):
        return _dense(obj, rows, cols)
    if isinstance(obj, h5py.Group):
        m = _sparse(obj, rows, cols)
        if m is not None:
            return densify(m)
        logger.warning(f"Unsupported matrix encoding '{_encoding(obj)}' at {obj.name}")
    return np.array([])


def _is_string(ds: h5py.Dataset) -> bool:
    return h5py.check_string_dtype(ds.dtype) is not None or ds.dtype.kind in ("S", "O")


def _values(ds, indices=None) -> np.ndarray:
    """A 1-D dataset (or a selection of it), strings decoded to str. A nullable group (``values`` + ``mask``, as anndata
    writes a nullable string, integer or boolean array, and as the zarr reader reads it) is read through its children,
    the masked entries becoming None."""
    if isinstance(ds, h5py.Group):
        if "values" not in ds:
            raise ValueError("cannot read the %r group as values (no 'values')" % ds.name)
        data = _values(ds["values"], indices)
        if "mask" in ds:
            mask = np.asarray(ds["mask"][()] if indices is None else _take(ds["mask"], indices), dtype=bool)
            if mask.any():
                data = np.asarray(data, dtype=object)
                data[mask] = None
        return data
    data = ds[()] if indices is None else _take(ds, indices)
    if _is_string(ds):
        data = np.array([v.decode("utf-8") if isinstance(v, bytes) else v
                         for v in data.tolist()], dtype=object)
    return data


def _categorical(codes: np.ndarray, categories: np.ndarray) -> np.ndarray:
    """Codes mapped to their categories; -1 (missing) becomes None."""
    codes = np.asarray(codes, dtype=np.int64)
    values = np.full(codes.shape, None, dtype=object)
    valid = (codes >= 0) & (codes < len(categories))
    values[valid] = np.asarray(categories, dtype=object)[codes[valid]]
    return values


def _coded(codes_ds, categories_ds, indices=None, used_only=False):
    """``(codes, categories)`` of a categorical column; with ``used_only`` or
    past READ_ALL_MAX categories, only the categories the codes use, the
    codes renumbered into them (core/categories.py)."""
    codes = np.asarray(_values(codes_ds, None if indices is None else np.asarray(indices, dtype=np.int64)))
    if used_only or _length(categories_ds) > category_rules.READ_ALL_MAX:
        return category_rules.compact(codes, lambda positions: _values(categories_ds, positions))
    return codes, _values(categories_ds).tolist()


def _category_total(f: h5py.File, obj) -> Optional[int]:
    """Number of categories of a categorical column, from its shape; or None."""
    if isinstance(obj, h5py.Group):
        if "codes" in obj and "categories" in obj:
            return _length(obj["categories"])
        return None
    ref = obj.attrs.get("categories")
    return _length(f[ref]) if isinstance(ref, h5py.Reference) else None


def _column(f: h5py.File, obj, indices=None) -> Tuple[np.ndarray, Optional[list]]:
    """One obs/var (or dataframe) column: (values, categories or None).

    Handles every column encoding anndata writes to h5ad: plain and string
    arrays, categoricals (as a group, and anndata 0.7's codes dataset with a
    reference to its categories), and the nullable integer, boolean and
    string encodings (values + mask, masked entries None).
    """
    enc = _encoding(obj)
    if isinstance(obj, h5py.Group):
        if enc == "categorical" or ("codes" in obj and "categories" in obj):
            codes, categories = _coded(obj["codes"], obj["categories"], indices)
            return _categorical(codes, categories), categories
        if (enc or "").startswith("nullable") or ("values" in obj and "mask" in obj):
            values = _values(obj["values"], indices)
            mask = np.asarray(_values(obj["mask"], indices), dtype=bool)
            if mask.any():
                values = values.astype(object)
                values[mask] = None
            return values, None
        if "0" in obj:  # an array wrapped in a group (pre-0.7 obsm dataframes)
            return _values(obj["0"], indices), None
        why = ""
        length = _table_length(obj) if nested_columns.is_unencoded_group(obj) else None
        if length is not None:
            why = ": " + (nested_columns.unreadable_reason(obj, length) or nested_columns.children_hint(obj.name.split("/")[-1], obj))
        raise UnsupportedEncodingError(f"Unsupported AnnData encoding '{enc}' at {obj.name} "
                                       f"(children: {list(obj.keys())}){why}")
    ref = obj.attrs.get("categories")
    if isinstance(ref, h5py.Reference):
        codes, categories = _coded(obj, f[ref], indices)
        return _categorical(codes, categories), categories
    return _values(obj, indices), None


def _column_position(column_name, width, obj, key) -> int:
    """The column index ``column_name`` names in a matrix ``width`` wide,
    or MissingKeyError (404 key_not_found), as ZarrReader._column_position."""
    try:
        position = int(column_name)
    except (TypeError, ValueError):
        raise MissingKeyError(f"{obj} '{key}' has no column '{column_name}'") from None
    if not 0 <= position < width:
        raise MissingKeyError(f"{obj} '{key}' has no column {position} (it has {width})")
    return position


def _uns_value(node, budget=None) -> Any:
    """A uns member as plain JSON-able Python, as ZarrReader._uns_value.

    Groups become dicts of their members (to any depth; the encoding
    attributes are not members), arrays become (nested) lists, scalars
    Python scalars and strings str.
    """
    if isinstance(node, h5py.Group):
        return {name: _uns_value(node[name], budget) for name in node.keys()}
    value = read_guard.read_uns_array(node, budget)
    if isinstance(value, np.ndarray):
        if value.dtype.kind in ("S", "O", "U"):
            flat = [v.decode("utf-8") if isinstance(v, bytes) else
                    (v if v is None or isinstance(v, (int, float, bool, str)) else str(v))
                    for v in value.ravel().tolist()]
            if value.ndim == 0:
                return flat[0]
            return np.array(flat, dtype=object).reshape(value.shape).tolist()
        return value.tolist()
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if isinstance(value, np.generic):
        return value.item()
    return value



def _cached(ds, budget):
    """``ds`` opened with a chunk cache that holds one of its chunks (HDF5's default holds 1 MB, so a larger chunk would be inflated again for every slice read
    out of it); the cache's bytes are counted in ``budget``. ``ds`` itself when it has no chunks or one that size."""
    try:
        if ds.chunks is None:
            return ds
        nbytes = int(np.prod(ds.chunks)) * max(int(ds.id.get_type().get_size()), 8)
        if nbytes <= 1 << 20 or (budget is not None and nbytes > budget.room()):
            return ds
        from . import store_confine
        wide = store_confine.open_with_chunk_cache(ds, nbytes + (1 << 16))
        if budget is not None:
            budget.fixed += nbytes
        return wide
    except Exception:
        return ds


def _h5_pieces(ds, budget):
    """The names of a 1-D dataset as lists of ``str`` (bytes decoded as UTF-8, anything else as its ``str``), at most :data:`string_chunks.H5_ROWS` rows at a time.

    **A slice is sized before it is read, as far as the file says.** A fixed-width dataset (``|S``): a row holds its item size (the array slice), the bytes
    objects and the strings (``3 x itemsize + 120``), known from the dtype: the slice has as many rows as that leaves room for (a dataset of ``|S65536`` is read
    a couple of thousand rows at a time, not 8,192). A variable-length one (plain vlen, categorical categories, nullable values): nothing says how long a name is
    until it is read, so the first slice is :data:`string_chunks.H5_START` rows, the next at most twice as many, and never more rows than the room holds of the
    largest row seen so far (``98 + 2 x characters``); every slice is also measured once read (and refused when it does not fit). **What stays unbounded, and
    is not hidden:** a variable-length slice is read before its names can be measured, so a single name larger than the room is read, then refused; and a slice
    whose names are all far longer than every name before it (say 4,000 rows of 100 characters after 4,000 of 10: the next slice doubles) overshoots once,
    by its rows times the difference. The fixed-width case has no such gap."""
    ds = _cached(ds, budget)
    string = _is_string(ds)
    n = int(ds.shape[0])
    fixed = ds.dtype.kind in "SU"
    row = 3 * int(ds.dtype.itemsize) + 120 if fixed else 0       # bytes a row of the next slice may hold: from the dtype, or the largest row seen so far
    rows = string_chunks.H5_ROWS if fixed or budget is None else string_chunks.H5_START
    lo = 0
    while lo < n:
        step = min(rows, n - lo)
        if budget is not None and row:
            step = min(step, budget.room() // row)
            if step < 1:
                raise string_chunks.TooLarge(f"a row of names would hold {row:,} bytes, {budget.room():,} are left")
            budget.hold(step * row, "a slice of names")
        part = ds[lo:lo + step].tolist()
        if budget is not None:
            chars = sum(map(len, part)) if string else 0
            if string and not fixed and part:
                row = max(row, 98 + 2 * max(map(len, part)))
            budget.check(len(part) * (98 if string else 120) + 2 * chars, "a slice of names")
        names = ["" if v is None else v.decode("utf-8") if isinstance(v, bytes) else str(v) for v in part]
        part = None
        if budget is not None:
            budget.release()
        lo += step
        if not fixed:
            rows = min(string_chunks.H5_ROWS, 2 * rows)
        yield names
        yield string_chunks.COMMIT


def _h5_array_stream(ds):
    return string_chunks.Stream(int(ds.shape[0]), lambda stream, budget: _h5_pieces(ds, budget))


def _names_tree(f, obj_name):
    """The ``string_chunks.Stream`` of the index of ``obj_name`` in the open file ``f`` (an empty one when there is no table or index)."""
    if obj_name not in f:
        logger.warning(f"Dataset has no '{obj_name}' data")
        return string_chunks.Stream(0)
    group = f[obj_name]
    index = _index_name(group)
    if index not in group:
        logger.warning(f"Index column '{index}' not found in {obj_name} group")
        return string_chunks.Stream(0)
    node = group[index]

    def coded(codes, categories):
        chunk = int(codes.chunks[0]) if codes.chunks else string_chunks.H5_ROWS
        return string_chunks.categorical_stream(lambda lo, hi: codes[lo:hi], int(codes.shape[0]), int(codes.dtype.itemsize), chunk, _h5_array_stream(categories))
    if isinstance(node, h5py.Group):
        enc = _encoding(node)
        if enc == "categorical" or ("codes" in node and "categories" in node):
            return coded(node["codes"], node["categories"])
        if (enc or "").startswith("nullable") or ("values" in node and "mask" in node):
            values = node["values"]
            return string_chunks.nullable_stream(_h5_array_stream(values), lambda: np.asarray(node["mask"][()], dtype=bool), int(values.shape[0]))
        raise UnsupportedEncodingError(f"Unsupported AnnData encoding '{enc}' at {node.name} (children: {list(node.keys())})")
    ref = node.attrs.get("categories")
    if isinstance(ref, h5py.Reference):
        return coded(node, f[ref])
    return _h5_array_stream(node)


class h5adReader(CacheSettings):

    def __init__(self, max_memory_mb=1000, enable_caching=True, cache_limit=10):
        """
        Initialize the h5adReader.

        Args:
            max_memory_mb: Maximum memory usage in MB for internal caching
            enable_caching: Whether to enable caching of data
            cache_limit: Maximum number of datasets to keep in memory
        """
        # Initialize the cache manager
        self.cache = DatasetCache(max_memory_mb=max_memory_mb,
                                 enable_caching=enable_caching,
                                 cache_limit=cache_limit)

    def get_cache_info(self):
        """
        Get information about the current cache state.

        Returns:
            dict: Information about the current cache
        """
        # Get cache info from cache manager
        cache_info = self.cache.get_cache_info()

        return cache_info

    def clear_cache(self, dataset_path=None):
        """
        Clear the internal data cache.

        Args:
            dataset_path: Optional dataset path to clear from cache.
                          If None, clears the entire cache.

        Returns:
            dict: Information about the cleared cache
        """
        logger.info(f"CLEAR_CACHE: Called with dataset_path={dataset_path}")

        # Use the cache manager to clear cache
        result = self.cache.clear_cache(dataset_path=dataset_path)

        logger.info(f"CLEAR_CACHE: Cache cleared with result: {result}")
        return result

    def _sparse_group_shape(self, group: h5py.Group):
        return _sparse_group_shape(group)

    def _index_length(self, file: h5py.File, group_name: str) -> int:
        if group_name not in file or not isinstance(file[group_name], h5py.Group):
            return 0
        member = file[group_name].get(_index_name(file[group_name]))
        if isinstance(member, h5py.Dataset):
            return int(member.shape[0])
        if isinstance(member, h5py.Group):
            for child in ("codes", "values"):
                if child in member:
                    return int(member[child].shape[0])
        return 0

    def _extract_h5ad_shape(self, file: h5py.File, has_fields: dict) -> Tuple[int, int]:
        #Check if we can extract the shape from X
        if has_fields['has_X']:
            #X is a dense array
            if isinstance(file['X'], h5py.Dataset):
                return file['X'].shape
            #X is a sparse array (shape in group attrs for standard AnnData)
            elif isinstance(file['X'], h5py.Group):
                shape = _sparse_group_shape(file['X'])
                if shape is not None:
                    return shape
        #See if we can extract shape from layers
        if has_fields['has_layers'] and len(file["layers"]):
            first_layer = list(file["layers"].keys())[0]
            layer = file["layers"][first_layer]
            if isinstance(layer, h5py.Dataset):
                return layer.shape
            elif isinstance(layer, h5py.Group):
                shape = _sparse_group_shape(layer)
                if shape is not None:
                    return shape
        #Fall back to the lengths of the obs/var indexes (n_obs, n_vars)
        return (self._index_length(file, "obs"), self._index_length(file, "var"))

    def _obs_var_columns(self, file: h5py.File, obj_name: str) -> List[str]:
        # anndata 0.7 kept categoricals' categories in a '__categories' group
        group = file[obj_name]
        names = [c for c in group.keys() if c != "__categories"]
        length = self._index_length(file, obj_name)
        # a group of 1-D arrays with no encoding is a nested table: its children are the columns (core/nested_columns.py)
        return nested_columns.expand(group, names, length, skip=(_index_name(group),)) if length else names

    def _get_obs_var_columns_metadata(self, file: h5py.File, obj_name: str) -> dict:
        """
        Returns a dictionary of columns in obs/var with their type:
        'categorical', a nullable encoding name, or the numpy dtype.
        """
        group = file[obj_name]
        index = _index_name(group)
        obj_columns_info = {}
        for col in self._obs_var_columns(file, obj_name):
            if col == index:
                continue
            obj = group[col]
            enc = _encoding(obj)
            n_categories = None
            if isinstance(obj, h5py.Group):
                if enc == "categorical" or "codes" in obj:
                    col_type = "categorical"
                    if "categories" in obj:
                        n_categories = _length(obj["categories"])
                elif enc:
                    col_type = enc
                else:
                    col_type = "other"
                    if nested_columns.is_unencoded_group(obj):
                        length = self._index_length(file, obj_name)
                        reason = nested_columns.unreadable_reason(obj, length)
                        if reason:
                            obj_columns_info[col] = {"type": col_type, "reason": "cannot be read: " + reason}
            elif isinstance(obj.attrs.get("categories"), h5py.Reference) or enc == "categorical":
                col_type = "categorical"
                ref = obj.attrs.get("categories")
                if isinstance(ref, h5py.Reference):
                    n_categories = int(file[ref].shape[0])
            else:
                col_type = str(obj.dtype)
            obj_columns_info.setdefault(col, {"type": col_type})
            if n_categories is not None:
                # from the dataset's shape, not its contents (core/categories.py)
                obj_columns_info[col]["n_categories"] = n_categories
        return obj_columns_info

    def _get_h5ad_layers_metadata(self, file: h5py.File) -> dict:
        layers_info = {}

        for layer_name in file["layers"].keys():
            layer = file["layers"][layer_name]
            layer_type = "unknown"
            layer_shape = None

            # Sparse matrix (group with CSR/CSC/COO structure)
            if isinstance(layer, h5py.Group):
                encoding_type = _encoding(layer)
                if encoding_type in ['csr_matrix', 'csc_matrix', 'coo_matrix']:
                    shape = _sparse_group_shape(layer)
                    if shape is not None:
                        layer_type = encoding_type
                        layer_shape = shape

            # Dense matrix
            elif isinstance(layer, h5py.Dataset):
                layer_type = str(layer.dtype)
                layer_shape = layer.shape

            layers_info[layer_name] = {"type": layer_type, "shape": layer_shape}

        return layers_info

    def _get_h5ad_obsm_varm_metadata(self, file: h5py.File, type: Literal["obsm", "varm"]) -> Tuple[dict, dict]:
        info = {}
        dataframes = {}

        for key in file[type].keys():
            obj = file[type][key]

            # A sparse matrix is a matrix, addressed by column position like
            # a dense one; listing its data/indices/indptr as the columns of a
            # "dataframe" offered them in the column picker (#42).
            if isinstance(obj, h5py.Group) and _encoding(obj) in ("csr_matrix", "csc_matrix"):
                shape = _sparse_group_shape(obj) or ()
                info[key] = {"type": _encoding(obj), "shape": shape}
                if len(shape) > 1:
                    dataframes[key] = {"columns": [str(i) for i in range(shape[1])],
                                       "is_array": True,
                                       "array_shape": shape,
                                       "array_dtype": str(obj["data"].dtype) if "data" in obj else _encoding(obj),
                                       "sparse": _encoding(obj)}

            # If group, check for dataframe-like structure
            elif isinstance(obj, h5py.Group):
                attrs = obj.attrs
                # a DataFrame's row index is not a column of values
                index = _index_name(obj)
                columns = [c for c in obj.keys() if c not in (index, "_index")]
                columns_info = {}
                for column in columns:
                    col_obj = obj[column]
                    if isinstance(col_obj, h5py.Group):
                        # Get the first dataset in the group (common pattern in dataframe-encoded obsm/varm)
                        ds_name = list(col_obj.keys())[0]
                        ds = col_obj[ds_name]
                        columns_info[column] = {"type": str(ds.dtype)}
                    elif isinstance(col_obj, h5py.Dataset):
                        columns_info[column] = {"type": str(col_obj.dtype)}

                info[key] = {"type": "dataframe", "columns": columns}
                dataframes[key] = {"columns": columns, "columns_info": columns_info}

                if "encoding-type" in attrs:
                    dataframes[key]["encoding_type"] = _attr_str(obj, "encoding-type")
                if "encoding-version" in attrs:
                    dataframes[key]["encoding_version"] = _attr_str(obj, "encoding-version")

            # If dataset, treat as numeric array
            elif isinstance(obj, h5py.Dataset):
                info[key] = {
                    "type": str(obj.dtype),
                    "shape": tuple(int(x) for x in obj.shape)
                }

                if len(obj.shape) > 1:
                    dataframes[key] = {"columns": [str(i) for i in range(obj.shape[1])],
                                "is_array": True,
                                "array_shape": obj.shape,
                                "array_dtype": str(obj.dtype)}

        return info, dataframes

    @cached_method
    def get_metadata(self, dataset_path: str) -> dict:
        """The file's structure (names, shapes, dtypes); no matrix is read.

        Raises on a file it cannot read instead of answering ``{}``: an empty
        answer was cached like a real one, and the dataset listing showed an
        unreadable file as a 0 x 0 dataset.
        """
        metadata = {}
        with _open(dataset_path) as file:
            if isinstance(file.get("obs"), h5py.Dataset) or isinstance(file.get("var"), h5py.Dataset):
                raise UserFacingError(
                    "This .h5ad was written by anndata older than 0.7 (obs/var as "
                    "compound datasets), which AnnZarro does not read. Re-save it with "
                    "a current anndata: anndata.read_h5ad(path).write_h5ad(new_path).")
            anndata_keys = ['X', 'obs', 'var', 'obsm', 'varm', 'obsp', 'varp', 'layers', 'uns']

            for key in anndata_keys:
                metadata[f"has_{key}"] = key in file.keys()

            metadata['shape'] = self._extract_h5ad_shape(file, metadata)

            for key in anndata_keys:
                if key == "X":
                    continue
                elif key == "obs" or key == "var":
                    metadata[f'{key}_columns'] = self._obs_var_columns(file, key) if key in file else []
                else:
                    metadata[key] = {'keys': list(file[key].keys()) if key in file else []}

            # every obsm key (not only X_*), as the axis menus offer
            metadata['embeddings'] = list(file['obsm'].keys()) if "obsm" in file else []
            metadata['obs_columns_info'] = self._get_obs_var_columns_metadata(file, "obs") if metadata['has_obs'] else {}
            metadata['var_columns_info'] = self._get_obs_var_columns_metadata(file, "var") if metadata['has_var'] else {}
            metadata['layers_info'] = self._get_h5ad_layers_metadata(file) if metadata['has_layers'] else {}
            metadata['obsm_info'], metadata['obsm_dataframes'] = self._get_h5ad_obsm_varm_metadata(file, "obsm") if metadata['has_obsm'] else ({}, {})
            metadata['varm_info'], metadata['varm_dataframes'] = self._get_h5ad_obsm_varm_metadata(file, "varm") if metadata['has_varm'] else ({}, {})

        return metadata

    @cached_method
    def get_cell_gene_names(self, dataset_path: str, entity: Literal["cells", "genes"], use_cache: bool = True) -> list[str]:
        obj_name = "obs" if entity == "cells" else "var"
        with _open(dataset_path) as f:
            if obj_name not in f:
                logger.warning(f"Dataset at {dataset_path} has no '{obj_name}' data")
                return []
            group = f[obj_name]
            index = _index_name(group)
            if index not in group:
                logger.warning(f"Index column '{index}' not found in {obj_name} group")
                return []
            names, _ = _column(f, group[index])
            return [None if n is None else str(n) for n in names.tolist()]

    def name_stream(self, dataset_path: str, entity: Literal["cells", "genes"]):
        """The names of the axis as a ``string_chunks.Stream``: its ``count`` (the length of the index itself) and its pieces, read ``H5_ROWS`` rows of the
        index dataset at a time (a categorical's codes and categories, a nullable's values and mask, an anndata 0.7 categorical's referenced categories
        too) and measured as they are read. The same names as ``get_cell_gene_names`` lists."""
        obj_name = "obs" if entity == "cells" else "var"
        with _open(dataset_path) as f:
            count = _names_tree(f, obj_name).count

        def make(stream, budget):
            with _open(dataset_path) as f:
                inner = _names_tree(f, obj_name)
                yield from inner.pieces(budget)
        return string_chunks.Stream(count, make)

    @cached_method
    def get_obs_var_codes(self, entity: Literal["cells", "genes"], dataset_path: Optional[str] = None,
                          column_name: Optional[str] = None, indices: Optional[List[int]] = None,
                          used_only: bool = False, ranked: bool = False):
        """``(codes, categories)`` of a categorical obs/var column, or None,
        as ZarrReader.get_obs_var_codes (``ranked``: ``(ranks, used)``)."""
        with _open(dataset_path) as f:
            layer = "obs" if entity == "cells" else "var"
            if layer not in f or column_name not in f[layer]:
                return None
            obj = f[layer][column_name]
            if isinstance(obj, h5py.Group):
                if not (_encoding(obj) == "categorical" or ("codes" in obj and "categories" in obj)):
                    return None
                codes_ds, categories_ds = obj["codes"], obj["categories"]
            else:
                ref = obj.attrs.get("categories")
                if not isinstance(ref, h5py.Reference):
                    return None
                codes_ds, categories_ds = obj, f[ref]
            if ranked:
                ranking = category_rules.column_ranking(dataset_path, entity, column_name,
                                                        int(_length(categories_ds)), lambda: codes_ds[()])
                codes = np.asarray(_values(codes_ds, None if indices is None else np.asarray(indices, dtype=np.int64)))
                return ranking.ranks(codes), ranking.used
            codes, categories = _coded(codes_ds, categories_ds, indices, used_only)
            return np.asarray(codes), categories

    def get_category_labels(self, entity: Literal["cells", "genes"], dataset_path: Optional[str] = None,
                            column_name: Optional[str] = None, ranks=(), with_ids: bool = False,
                            with_stats: bool = False):
        """Labels at ``ranks`` of a column's whole-column ranking, as
        ZarrReader.get_category_labels."""
        with _open(dataset_path) as f:
            layer = "obs" if entity == "cells" else "var"
            if layer not in f or column_name not in f[layer]:
                return None
            obj = f[layer][column_name]
            if isinstance(obj, h5py.Group):
                if not ("codes" in obj and "categories" in obj):
                    return None
                codes_ds, categories_ds = obj["codes"], obj["categories"]
            else:
                ref = obj.attrs.get("categories")
                if not isinstance(ref, h5py.Reference):
                    return None
                codes_ds, categories_ds = obj, f[ref]
            ranking = category_rules.column_ranking(dataset_path, entity, column_name,
                                                    int(_length(categories_ds)), lambda: codes_ds[()])
            return category_rules.labels_of_ranks(ranking, ranks, lambda positions: _values(categories_ds, positions),
                                                  with_ids, with_stats)

    @cached_method
    def get_obs_var_numeric(self, entity: Literal["cells", "genes"], dataset_path: Optional[str] = None,
                            column_name: Optional[str] = None,
                            indices: Optional[List[int]] = None) -> Optional[np.ndarray]:
        """One numeric obs/var column as an ndarray, or None, as
        ZarrReader.get_obs_var_numeric (no list round trip)."""
        with _open(dataset_path) as f:
            layer = "obs" if entity == "cells" else "var"
            if layer not in f or column_name not in f[layer]:
                return None
            values, cats = _column(f, f[layer][column_name], indices)
        if cats:
            return None
        values = np.asarray(values)
        if values.ndim != 1 or values.dtype.kind not in "iuf":
            return None
        return values

    @cached_method
    def get_cell_gene_names_at(self, dataset_path: str, entity: Literal["cells", "genes"], rows) -> list[str]:
        """Names at the sorted positions ``rows`` (a cell subset's names)."""
        obj_name = "obs" if entity == "cells" else "var"
        with _open(dataset_path) as f:
            if obj_name not in f:
                return []
            group = f[obj_name]
            index = _index_name(group)
            if index not in group:
                return []
            names, _ = _column(f, group[index], np.asarray(rows, dtype=np.int64))
            return [None if n is None else str(n) for n in names.tolist()]

    @cached_method
    def get_obs_var(self, entity: Literal["cells", "genes"], dataset_path: Optional[str] = None,
                    column_names: Optional[List[str]] = None, indices: Optional[List[int]] = None,
                    include_categories: bool = True) -> Dict[str, Any]:
        """obs (cells) or var (genes) columns, as ZarrReader.get_obs_var.

        Without ``column_names`` every column is returned, the index under
        ``_index``. A requested column that does not exist is left out. A
        column that cannot be decoded comes back empty and is logged.
        """
        with _open(dataset_path) as f:
            layer = "obs" if entity == "cells" else "var"
            if layer not in f:
                raise ValueError(f"The H5AD file does not contain '{layer}' group.")
            group = f[layer]
            index = _index_name(group)

            data = {}
            categories = {}
            n_categories = {}
            if column_names is not None:
                columns_to_get = [col for col in column_names if col in group]
            else:
                columns_to_get = [col for col in self._obs_var_columns(f, layer) if col != index]
                if index in group:
                    names, _ = _column(f, group[index], indices)
                    data['_index'] = names.tolist()

            # A column the caller named that cannot be read is an error with
            # its reason; listing every column, one bad column is reported
            # under 'errors' beside its [] instead of sinking the rest, as in
            # ZarrReader (#41).
            explicit = column_names is not None
            errors = {}
            for col_name in columns_to_get:
                try:
                    values, cats = _column(f, group[col_name], indices)
                except Exception as e:
                    if isinstance(e, UnsupportedEncodingError):
                        problem, reason = UnsupportedEncodingError(f"{layer} column '{col_name}': {e}"), "unsupported_type"
                    else:
                        problem, reason = StoreReadError(f"Reading {layer} column '{col_name}' failed: {e}"), "read_failed"
                    if explicit:
                        raise problem from e
                    logger.error(f"Error getting {layer} column {col_name}: {e}")
                    data[col_name] = []
                    errors[col_name] = {"reason": reason, "error": str(problem)}
                    continue
                data[col_name] = values.tolist()
                if cats:
                    categories[col_name] = cats
                total = _category_total(f, group[col_name])
                if total is not None and total > category_rules.READ_ALL_MAX:
                    # the list holds only the categories these rows use
                    n_categories[col_name] = total

            result = {'data': data}
            if n_categories:
                result['n_categories'] = n_categories
            if errors:
                result['errors'] = errors
            if include_categories and categories:
                result["categories"] = categories
        return result

    def _is_dataframe(self, obj: h5py.Group) -> bool:
        """Check if an h5py object is encoded as a dataframe."""
        if not isinstance(obj, h5py.Group):
            return False

        if _encoding(obj) == 'dataframe':
            return True

        # Alternative: check for dataframe structure markers
        if 'column-order' in obj.attrs or '_index' in obj:
            return True

        return False

    @cached_method
    def get_obsm_varm(self, entity: Literal["cells", "genes"], key: str, dataset_path: Optional[str] = None,
                    indices: Optional[List[int]] = None, col_indices: Optional[List[int]] = None,
                    column_name: Optional[str] = None) -> np.ndarray:
        """
        Get observation/variable multi-dimensional annotations from h5ad file.

        Args:
            entity: Either "cells" (for obsm) or "genes" (for varm)
            key: Key in obsm/varm to get (e.g., "X_pca", "X_umap")
            dataset_path: Path to the h5ad file
            indices: Optional list of row indices to select
            col_indices: Optional list of column indices to select
            column_name: Optional column name for dataframe-encoded obsm/varm,
                        or integer string for array column index

        Returns:
            numpy.ndarray: The obsm/varm data, or empty array if not found
        """
        with _open(dataset_path) as root:
            obj = "obsm" if entity == "cells" else "varm"

            # Check if the layer and key exist
            if obj not in root or key not in root[obj]:
                return np.array([])

            # Every listed member reads or raises, as in ZarrReader (#42): a
            # missing column is MissingKeyError (404), an encoding this
            # reader cannot read UnsupportedEncodingError (400), never [].
            member = root[obj][key]

            if self._is_dataframe(member):
                columns = self._dataframe_columns(member)
                if column_name is not None:
                    name = column_name if column_name in columns else \
                        columns[_column_position(column_name, len(columns), obj, key)]
                    return self._dataframe_column(root, member, name, indices, obj, key)
                names = [columns[i] for i in col_indices] if col_indices is not None else columns
                stacked = [np.asarray(self._dataframe_column(root, member, n, indices, obj, key))
                           for n in names]
                if not stacked:
                    return np.array([])
                if any(col.dtype.kind not in "biuf" for col in stacked):
                    return np.column_stack([col.astype(object) for col in stacked])
                return np.column_stack(stacked)

            if isinstance(member, h5py.Group):
                enc = _encoding(member)
                if enc in ("csr_matrix", "csc_matrix"):
                    width = (_sparse_group_shape(member) or (0, 0))[1]
                    if column_name is not None:
                        position = _column_position(column_name, width, obj, key)
                        return _matrix(member, indices, [position])[:, 0]
                    return _matrix(member, indices, col_indices)
                raise UnsupportedEncodingError(
                    f"{obj} '{key}' uses an encoding this reader cannot read "
                    f"('{enc or 'unknown'}', children: {list(member.keys())})")

            if column_name is not None:
                if len(member.shape) < 2:
                    _column_position(column_name, 1, obj, key)
                    return _dense(member, indices)
                position = _column_position(column_name, member.shape[1], obj, key)
                return _dense(member, indices, [position])[:, 0]

            return _dense(member, indices, col_indices)

    def _dataframe_columns(self, group: h5py.Group) -> List[str]:
        order = group.attrs.get("column-order")
        if order is not None:
            return [c.decode("utf-8") if isinstance(c, bytes) else str(c) for c in np.atleast_1d(order)]
        index = _index_name(group)
        return [c for c in group.keys() if c not in (index, "_index")]

    def _dataframe_column(self, f, group, name, indices, obj, key):
        if name not in group:
            raise MissingKeyError(f"DataFrame '{obj}/{key}' has no column '{name}'")
        try:
            values, _ = _column(f, group[name], indices)
        except UnsupportedEncodingError as e:
            raise UnsupportedEncodingError(f"{obj} '{key}' column '{name}': {e}") from e
        return values

    @cached_method
    def get_X(self, dataset_path: Optional[str] = None, row_indices: Optional[List[int]] = None, col_indices: Optional[List[int]] = None) -> np.ndarray:
        """
        Get the main expression matrix (X layer) from h5ad file.

        Args:
            dataset_path: Path to the h5ad file
            row_indices: Optional list of row indices to select (cells)
            col_indices: Optional list of column indices to select (genes)

        Returns:
            numpy.ndarray: The expression matrix data, or empty array if X doesn't exist
        """
        with _open(dataset_path) as root:
            if "X" not in root:
                return np.array([])
            return _matrix(root["X"], row_indices, col_indices)

    @cached_method
    def get_uns(self, key: str, dataset_path: Optional[str] = None):
        """uns[key] as plain Python; ``a/b`` reaches into nested dicts.

        Raises:
            KeyError: ``key`` is not in uns, as ZarrReader.get_uns.
        """
        with _open(dataset_path) as root:
            node = root['uns'] if 'uns' in root else None
            for part in key.strip('/').split('/'):
                if not isinstance(node, h5py.Group) or part not in node:
                    raise KeyError(f"No uns key '{key}' in this dataset.")
                node = node[part]
            need = read_guard.check_uns(key, node)
            with read_guard.admit(need):
                return _uns_value(node, read_guard.UnsBudget(key))

    @cached_method
    def get_layer(self, layer_name: str, dataset_path: Optional[str] = None,
              row_indices: Optional[List[int]] = None, col_indices: Optional[List[int]] = None) -> np.ndarray:
        """
        Get a specific layer from h5ad file.

        Args:
            layer_name: Name of the layer to retrieve (e.g., "counts", "normalized")
            dataset_path: Path to the h5ad file
            row_indices: Optional list of row indices to select (cells)
            col_indices: Optional list of column indices to select (genes)

        Returns:
            numpy.ndarray: The layer data, or empty array if layer doesn't exist
        """
        with _open(dataset_path) as root:
            layers = root["layers"] if "layers" in root else None
            # 'X' is offered as a layer; without a layer of that name it is X
            if layer_name == "X" and "X" in root and (layers is None or "X" not in layers):
                return _matrix(root["X"], row_indices, col_indices)
            if layers is None or layer_name not in layers:
                return np.array([])
            return _matrix(layers[layer_name], row_indices, col_indices)

    @cached_method
    def get_obsp_varp(self, key: str, entity: Literal["cells", "genes"], dataset_path: Optional[str] = None,
                  row_indices: Optional[List[int]] = None, col_indices: Optional[List[int]] = None) -> np.ndarray:
        """
        Get pairwise annotations (obsp for cells, varp for genes) from h5ad file.

        Args:
            key: Key in obsp/varp to get (e.g., "distances", "connectivities")
            entity: Either "cells" (for obsp) or "genes" (for varp)
            dataset_path: Path to the h5ad file
            row_indices: Optional list of row indices to select
            col_indices: Optional list of column indices to select

        Returns:
            numpy.ndarray: The obsp/varp data, or empty array if not found
        """
        with _open(dataset_path) as root:
            obj = "obsp" if entity == "cells" else "varp"
            if obj not in root or key not in root[obj]:
                return np.array([])
            node = root[obj][key]
            # Sized before any read, held against the read budget: the same guard as the zarr reader
            # (rows required, max_pairwise_response_elements counted on the columns returned,
            # server.max_read_mb). Before this an h5ad pairwise read relied on the route checks alone.
            need = read_guard.check(f"{obj}/{key}", node, isinstance(node, h5py.Group), row_indices, col_indices)
            with read_guard.admit(need):
                return _matrix(node, row_indices, col_indices)
