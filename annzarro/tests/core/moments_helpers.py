"""Shared by the moments-cache tests: stores whose chunks are old enough to be summed, and the one-shot reference."""
import os
import time

import numpy as np

from annzarro.core import get_reader
from annzarro.core import moments_cache as mc


def settle(path, age_s=600.0):
    """Give every file of the store an mtime ``age_s`` seconds ago: a store written long ago (a block is summed only
    once its newest chunk is older than ``mc.RACY_S``)."""
    then = time.time() - age_s
    if os.path.isdir(path):
        for folder, _, names in os.walk(path):
            for name in names:
                os.utime(os.path.join(folder, name), (then, then))
    else:
        os.utime(path, (then, then))
    return path


def build(path, layer="X", **kw):
    """The reference of ``layer``, the cache made or brought up to date: ``(Reference, progress events)``."""
    with mc.open_layer(get_reader(path), path, layer) as view:
        events, ref = mc.drain(mc.ensure(view, **kw))
    return ref, events


def assess(path, layer="X"):
    with mc.open_layer(get_reader(path), path, layer) as view:
        return mc.assess(view)


def truth(x):
    """Per gene, from the definition on the dense matrix in float64: ``n, mean, sd, lo, hi, usable``."""
    v = np.asarray(x, dtype=np.float64)
    n_var = v.shape[1]
    n, mean, sd, lo, hi = (np.zeros(n_var) for _ in range(5))
    usable = np.zeros(n_var, dtype=bool)
    for g in range(n_var):
        col = v[:, g][np.isfinite(v[:, g])]
        n[g] = col.size
        if col.size:
            mean[g] = col.mean()
            sd[g] = np.sqrt(((col - mean[g]) ** 2).mean())
            lo[g], hi[g] = col.min(), col.max()
            usable[g] = lo[g] < hi[g] and sd[g] > 0
    return n, mean, sd, lo, hi, usable


# --- changing a store the way a user does while it is being viewed ----------------------------------------------

def _array_dir(path, layout, name="data", layer="X"):
    node = os.path.join(path, "X") if layer == "X" else os.path.join(path, "layers", layer)
    return node if layout == "dense" else os.path.join(node, name)


def dense_of(path, layout):
    """The matrix as it is on disk now, read through zarr (not through the cache's code)."""
    import scipy.sparse as sp
    import zarr
    from annzarro.core import moments_cache as moments
    if layout == "dense":
        return np.asarray(zarr.open_array(os.path.join(path, "X"), mode="r")[:])
    part = {n: np.asarray(zarr.open_array(os.path.join(path, "X", n), mode="r")[:]) for n in ("data", "indices", "indptr")}
    shape = tuple(moments._node_docs(os.path.join(path, "X"))["attrs"]["shape"])
    make = sp.csr_matrix if layout == "csr" else sp.csc_matrix
    return make((part["data"], part["indices"], part["indptr"]), shape=shape).toarray()


def _candidates(block, seed):
    out = [-block] + [block * np.asarray(2.0 ** e, dtype=block.dtype) for e in (1, -1, 2, -2, 3)]
    out += [np.random.default_rng(seed + i).permutation(block.reshape(-1)).reshape(block.shape) for i in range(40)]
    return [c for c in out if not np.array_equal(c, block, equal_nan=True)]


def overwrite_chunk(path, layout, k, seed=0, same_size=True, layer="X"):
    """Rewrite chunk ``k`` of the matrix's values in place with other values: the same file name and, with ``same_size``, the
    same number of bytes on disk, as a rewrite by another tool of the same shape of data would be. The values are the old
    ones negated, or scaled by a power of two, which keep what a codec sees (the same zeros and repeats) and change every
    non-zero value; a permutation is the fallback. Which candidate keeps the size is found on a scratch copy of the array, so
    the store itself is written once (a put-back would change the file's change time and inode, which a listing sees).
    Returns ``(array dir, size before, size after)`` of the chunk file; when no candidate has the old size nothing is written
    and the sizes returned differ (the caller looks at another chunk: ``overwrite_a_chunk``)."""
    import shutil
    import tempfile
    import zarr
    from annzarro.core import moments_cache as moments
    folder = _array_dir(path, layout, layer=layer)
    key = (k, 0) if layout == "dense" else (k,)
    before = moments.list_local_chunks(folder)[key][0]
    arr = zarr.open_array(folder, mode="r+")
    h = arr.chunks[0]
    sl = slice(k * h, (k + 1) * h)
    block = np.asarray(arr[sl])
    chosen = None
    scratch = tempfile.mkdtemp(prefix="w61-scout-")
    try:
        copy = os.path.join(scratch, "a")
        shutil.copytree(folder, copy)
        trial = zarr.open_array(copy, mode="r+")
        for new in _candidates(block, seed):
            trial[sl] = new
            if not same_size or moments.list_local_chunks(copy)[key][0] == before:
                chosen = new
                break
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if chosen is None:
        return folder, before, -1
    arr[sl] = chosen
    return folder, before, moments.list_local_chunks(folder)[key][0]


def overwrite_a_chunk(path, layout, start=2, **kw):
    """The first chunk from ``start`` on that can be rewritten at its old size: ``(k, array dir, size)``."""
    k = start
    while True:
        folder, before, after = overwrite_chunk(path, layout, k, **kw)
        if before == after:
            return k, folder, after
        k += 1
        assert k < start + 40, "no chunk could be rewritten at its old size"


def age_recent(path, age_s, within_s=60.0):
    """Give the files written in the last ``within_s`` seconds an mtime ``age_s`` ago (a write that was not just now)."""
    now = time.time()
    then = now - age_s
    for folder, _, names in os.walk(path):
        for name in names:
            f = os.path.join(folder, name)
            if now - os.stat(f).st_mtime < within_s:
                os.utime(f, (then, then))


def chunk_file(array_dir, k, layout="csr"):
    from annzarro.core import moments_cache as moments
    for folder, _, names in os.walk(array_dir):
        for name in names:
            rel = os.path.relpath(os.path.join(folder, name), array_dir).split(os.sep)
            if moments._coords(tuple(rel)) == ((k, 0) if layout == "dense" else (k,)):
                return os.path.join(folder, name)
    raise AssertionError(f"no chunk {k} in {array_dir}")


def append_csr_rows(path, rows):
    """Append cells (a dense block) to a CSR matrix in place, as a user growing the store would."""
    import scipy.sparse as sp
    import zarr
    folder = os.path.join(path, "X")
    data, idx, ptr = (zarr.open_array(os.path.join(folder, n), mode="r+") for n in ("data", "indices", "indptr"))
    m = sp.csr_matrix(rows)
    nnz = int(ptr[-1])
    data.append(m.data.astype(data.dtype))
    idx.append(m.indices.astype(idx.dtype))
    ptr.append((m.indptr[1:] + nnz).astype(ptr.dtype))
    group = zarr.open_group(folder, mode="r+")
    shape = list(group.attrs["shape"])
    group.attrs["shape"] = [shape[0] + rows.shape[0], shape[1]]
