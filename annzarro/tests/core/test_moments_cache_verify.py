"""Adversarial checks of the moments file's invalidation (w75 verify of the 0.8.2 bundle). Each test changes a store the way
a user or a tool does while the server holds the cache, then compares what the cache serves with NumPy computed fresh from
the files on disk. A test that fails names a way the cache serves a statistic of data that is no longer on disk, or stops
working, without saying so.

1. A CSR layer whose ``indices`` are chunked differently from ``data`` (zarr's auto chunking does this whenever the two
   item sizes differ, e.g. float32 data with int64 indices on a large layer): a rewritten ``indices`` chunk is signed
   into the wrong block, or into none.
2. An ``.h5ad`` replaced (written elsewhere, renamed over) while a z-score request runs: the second attempt sums the old
   file through the handle it opened and saves it under the new file's stamp.
3. A truncated or CRC-bad moments file raises ``BadZipFile`` from every request and from Refresh's ``inspect``, instead
   of being treated as absent.
4. The canary deletes a whole file whose change the listing already sees, so one rewritten chunk costs a full pass.
5. An HTTP store lists every chunk as ``(0, '')``: its signature ignores the content, so the file never invalidates.
"""
import os
import shutil
import time
import zipfile

import numpy as np
import pytest
import scipy.sparse as sp
import zarr

from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import moments_cache as mc
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import build, settle
from annzarro.tests.core.test_gene_moments_zscore import reference as z_reference
from annzarro.tests.core.test_gene_moments_zscore_cached import run

pytestmark = pytest.mark.skipif(not zarr_compat.ZARR_V3, reason="the stores here are written with zarr 3's API")


@pytest.fixture(scope="module")
def x():
    return np.nan_to_num(store.make_matrix(), nan=0.0, posinf=0.0)


def _whole_rows(ptr, chunk):
    """The last indices chunk ``k`` that holds whole rows, and those rows (each starts and ends inside chunk ``k``)."""
    ptr = np.asarray(ptr, dtype=np.int64)
    for k in range(int(ptr[-1] - 1) // chunk, -1, -1):
        rows = np.flatnonzero((ptr[:-1] >= k * chunk) & (ptr[1:] <= (k + 1) * chunk) & (ptr[1:] > ptr[:-1]))
        if rows.size:
            return k, rows
    raise AssertionError("no indices chunk holds a whole row")


def csr_store(path, x, data_chunks=64, indices_chunks=64, compressor=None):
    """The fixture store with X a CSR matrix of ``x`` (zarr format 2), ``data`` and ``indices`` chunked independently."""
    path = str(path)
    shutil.rmtree(path, ignore_errors=True)
    shutil.copytree(store.FIXTURE, path)
    root = zarr.open_group(path, mode="r+", zarr_format=2)
    del root["X"]
    m = sp.csr_matrix(x)
    g = root.create_group("X")
    g.attrs.update({"encoding-type": "csr_matrix", "encoding-version": "0.1.0", "shape": list(x.shape)})
    for part, ch in (("data", data_chunks), ("indices", indices_chunks), ("indptr", 64)):
        arr = np.asarray(getattr(m, part))
        a = g.create_array(part, shape=arr.shape, dtype=arr.dtype, chunks=(min(ch, len(arr)),), compressors=compressor)
        a[...] = arr
    zarr.consolidate_metadata(path, zarr_format=2)
    return settle(path)


def on_disk(path):
    folder = os.path.join(path, "X")
    part = {n: np.asarray(zarr.open_array(os.path.join(folder, n), mode="r")[:]) for n in ("data", "indices", "indptr")}
    shape = tuple(zarr.open_group(folder, mode="r").attrs["shape"])
    return sp.csr_matrix((part["data"], part["indices"], part["indptr"]), shape=shape).toarray()


def assert_matches_disk(ref, x_disk, what):
    v = x_disk.astype(np.float64)
    mean, sd = v.mean(axis=0), v.std(axis=0)
    ok = sd > 0
    off = ~np.isclose(ref.mean[ok], mean[ok], rtol=1e-9, atol=1e-12) | ~np.isclose(ref.sd[ok], sd[ok], rtol=1e-9, atol=1e-12)
    assert not off.any(), (f"{what}: the moments file serves the mean/SD of data no longer on disk for {int(off.sum())} of "
                           f"{int(ok.sum())} genes (worst |mean diff| {np.abs(ref.mean[ok] - mean[ok]).max():.3g})")


def file_of(path):
    with mc.open_layer(get_reader(path), path, "X") as view:
        return mc.file_path(view)


# 1 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("data_chunks,indices_chunks", [(64, 192), (128, 64)], ids=["indices-3x-data", "indices-half-data"])
def test_an_indices_chunk_rewritten_is_seen_when_indices_and_data_are_chunked_differently(tmp_path, x, data_chunks,
                                                                                          indices_chunks):
    path = csr_store(tmp_path / "s.zarr", x, data_chunks, indices_chunks)
    assert_matches_disk(build(path)[0], on_disk(path), "first build")
    ia = zarr.open_array(os.path.join(path, "X", "indices"), mode="r+")
    k = (ia.shape[0] - 1) // indices_chunks                       # the last indices chunk
    # whole rows only (each inside one indices chunk k): gene j -> n_var-1-j is a bijection within a
    # row, so no (cell, gene) pair is stored twice; same bytes (uncompressed), entries moved to other genes
    ptr = np.asarray(zarr.open_array(os.path.join(path, "X", "indptr"), mode="r")[:])
    k, rows = _whole_rows(ptr, indices_chunks)
    sl = slice(int(ptr[rows[0]]), int(ptr[rows[-1] + 1]))
    ia[sl] = (x.shape[1] - 1 - np.asarray(ia[sl])).astype(ia.dtype)
    then = time.time() - 30
    os.utime(os.path.join(path, "X", "indices", str(k)), (then, then))  # an ordinary write 30 s ago: its mtime moved
    assert_matches_disk(build(path)[0], on_disk(path),
                        f"indices chunk {k} of {indices_chunks} entries rewritten, data chunked by {data_chunks}")


# 2 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("keep_mtime", [True, False], ids=["cp-p-then-mv", "cp-then-mv-long-read"])
def test_an_h5ad_replaced_during_a_z_score_request_is_not_saved_under_the_new_stamp(tmp_path, keep_mtime, monkeypatch):
    xa = store.make_matrix(seed=3)
    xb = (xa * 2.0 + np.where(xa != 0, np.arange(xa.shape[0])[:, None] % 7, 0)).astype(np.float32)   # same sparsity
    live = store.make_store(tmp_path / "live.h5ad", xa, "csr", "h5ad")
    nxt = store.make_store(tmp_path / "next.h5ad", xb, "csr", "h5ad")
    for p in (live, nxt):
        then = time.time() - 600
        os.utime(p, (then, then))
    mask = np.zeros(xa.shape[0], dtype=bool)
    mask[20:70] = True
    run(live, mask)                                                # a session holds the cache
    fired = {"n": 0}
    original = gsc._ZSums.add_sparse

    def replace_during_first_read(self, *args):
        if not getattr(self, "_fired", False):
            self._fired = True
            fired["n"] += 1
            if fired["n"] == 1:
                tmp = live + ".tmp"
                (shutil.copy2 if keep_mtime else shutil.copyfile)(nxt, tmp)
                os.replace(tmp, live)
                if not keep_mtime:
                    time.sleep(mc.RACY_S + 0.5)                    # the rest of a long group read
        return original(self, *args)
    monkeypatch.setattr(gsc._ZSums, "add_sparse", replace_during_first_read)
    run(live, mask)
    monkeypatch.setattr(gsc._ZSums, "add_sparse", original)
    _, later, _ = run(live, mask)                                  # an ordinary request after the replace
    want = z_reference(xb, mask, 10.0)[:, :3]
    diff = float(np.abs(later.moments[:, 0, :3] - want).max())
    assert diff < 1e-8, (f"a later request (reference state {later.reference.get('state')!r}) gives z-score moments of the "
                         f"replaced file, max |diff| {diff:.3g} against NumPy of the file on disk")


# 3 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("damage", ["truncated", "bad-crc"])
def test_a_damaged_moments_file_is_rebuilt_not_raised(tmp_path, x, damage):
    path = csr_store(tmp_path / "s.zarr", x)
    build(path)
    target = file_of(path)
    raw = bytearray(open(target, "rb").read())
    if damage == "truncated":
        raw = raw[: len(raw) // 2]
    else:
        with zipfile.ZipFile(target) as z:
            info = z.getinfo("mean.npy")
        raw[info.header_offset + 30 + len(info.filename) + len(info.extra) + 200] ^= 0x01
    with open(target, "wb") as f:
        f.write(bytes(raw))
    mc._TOTALS.clear()                                             # as another process, or a restarted one, sees it
    try:
        ref, _ = build(path)
    except Exception as exc:                                       # noqa: BLE001
        pytest.fail(f"a {damage} moments file makes every z-score request fail: {type(exc).__name__}: {exc}")
    assert_matches_disk(ref, on_disk(path), f"after a {damage} file")


def test_refresh_inspect_survives_a_damaged_moments_file(tmp_path, x):
    path = csr_store(tmp_path / "s.zarr", x)
    build(path)
    target = file_of(path)
    raw = open(target, "rb").read()
    with open(target, "wb") as f:
        f.write(raw[: len(raw) // 2])
    try:
        mc.inspect(path)
    except Exception as exc:                                       # noqa: BLE001
        pytest.fail(f"Refresh's inspect() raises on a truncated moments file ({type(exc).__name__}: {exc}): the refresh "
                    "fails before its freshness bump, so no cache of the dataset is dropped")


# 4 ------------------------------------------------------------------------------------------------------------------

def test_the_canary_does_not_throw_away_a_file_the_listing_already_knows_is_out_of_date(tmp_path, x, monkeypatch):
    path = csr_store(tmp_path / "s.zarr", x)
    build(path)
    da = zarr.open_array(os.path.join(path, "X", "data"), mode="r+")
    da[5 * 64:6 * 64] = np.asarray(da[5 * 64:6 * 64]) * 2           # one chunk, ordinary write
    then = time.time() - 30                                       # only the rewritten chunk moves (an ordinary write)
    os.utime(os.path.join(path, "X", "data", "5"), (then, then))
    col = on_disk(path)[:, 0].astype(np.float64)
    mc.canary(path, "X", 0, gsc.gene_reference(col[col != 0], x.shape[0]))   # a Cell-Gene read of gene 0 with z-score
    reads = []
    monkeypatch.setattr(mc, "_on_block_read", reads.append)
    ref, _ = build(path)
    assert_matches_disk(ref, on_disk(path), "after the canary")
    assert len(reads) == 1, (f"one chunk changed, which the listing sees, but the canary deleted the file: the next request "
                             f"summed {len(reads)} blocks instead of 1")


# 5 ------------------------------------------------------------------------------------------------------------------

def serve_directory(directory):
    """A static HTTP server of ``directory`` in this process on a port the OS picks (port 0): ``(server, port)``. The tests
    used fixed ports 8927-8929 with a free-check before the bind, so two runs at once (two gates, xdist workers) chose the
    same port and one read the other's directory: the listing came back empty or unchanged (reproduced with three copies
    started together, 2026-12-03). The caller shuts it down with ``server.shutdown(); server.server_close()``."""
    import functools
    import http.server
    import threading
    handler = type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(directory)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


@pytest.fixture
def http_store(tmp_path, x):
    path = csr_store(tmp_path / "s.zarr", x)
    server, port = serve_directory(tmp_path)
    try:
        yield path, f"http://127.0.0.1:{port}/s.zarr/X/data"
    finally:
        server.shutdown()
        server.server_close()


def test_two_servers_started_together_each_serve_their_own_directory(tmp_path):
    """The fixed-port version failed this: both took the first free port and one answered for the other."""
    import urllib.request
    servers = []
    try:
        for name in ("one", "two", "three"):
            (tmp_path / name).mkdir()
            (tmp_path / name / "who").write_text(name)
            servers.append((name,) + serve_directory(tmp_path / name))
        assert len({port for _, _, port in servers}) == 3
        for name, _, port in servers:
            assert urllib.request.urlopen("http://127.0.0.1:%d/who" % port, timeout=30).read().decode() == name
    finally:
        for _, server, _ in servers:
            server.shutdown()
            server.server_close()


def test_an_http_store_listing_moves_when_a_chunk_changes(http_store):
    fsspec = pytest.importorskip("fsspec")
    path, url = http_store
    fs = fsspec.filesystem("http")
    before = mc.list_fs_chunks(fs, url)
    assert before, "the static server lists the chunks"
    with open(os.path.join(path, "X", "data", "0"), "ab") as f:
        f.write(b"\0" * 8)                                         # another size even
    fs.invalidate_cache()
    after = mc.list_fs_chunks(fs, url)
    assert after != before, (f"an HTTP store lists every chunk as {before[(0,)]!r} (size, stamp): the block signatures do "
                             "not depend on the content, so its moments file never invalidates")


# 6 ------------------------------------------------------------------------------------------------------------------

def test_a_remote_chunk_rewritten_is_summed_from_the_store_not_from_the_chunk_cache(tmp_path, x, monkeypatch):
    """An HTTP-served store through the real route, with an S3-like listing (ETag = MD5 of the object, as S3 gives for a
    single-part upload) in place of fsspec's HTTP one, which has no stamp at all (test 5) and cannot be called on zarr's
    async file system. A chunk rewritten on the server moves its ETag; the block must be summed from the new bytes."""
    import hashlib
    import json
    pytest.importorskip("aiohttp")
    from annzarro.core import remote
    from annzarro.core import zarr_reader
    from annzarro.server.core import create_app
    from annzarro.tests.core.test_gene_moments_zscore_cached import bitset
    from annzarro.tests.server.test_cell_groups_route import parse
    path = csr_store(tmp_path / "s.zarr", x)
    server, port = serve_directory(tmp_path)

    def s3_listing(fs, array_path):
        folder = os.path.join(str(tmp_path), array_path.split(f":{port}/", 1)[1])
        out = {}
        for name in os.listdir(folder):
            if name.isdigit():
                raw = open(os.path.join(folder, name), "rb").read()
                out[(int(name),)] = (len(raw), '"' + hashlib.md5(raw).hexdigest() + '"')
        return out
    monkeypatch.setattr(mc, "list_fs_chunks", s3_listing)
    for var in (remote.ENV_MODE, remote.ENV_ALLOWLIST, remote.ENV_CREDENTIALS, remote.ENV_CHUNK_CACHE):
        monkeypatch.delenv(var, raising=False)
    saved = remote.get_remote_policy()
    url = f"http://127.0.0.1:{port}/s.zarr"
    mask = np.zeros(x.shape[0], dtype=bool)
    mask[20:70] = True
    try:
        zarr_reader.clear_cache()
        client = create_app({"TESTING": True, "host": "127.0.0.1", "log_file": str(tmp_path / "t.log")}).test_client()

        def ask():
            body = {"shape": "genes", "member": "t", "sets": {"t": bitset(mask)}, "layer": "X", "transform": "zscore"}
            resp = client.post("/api/v1/data/cell_groups", query_string={"dataset_path": url}, data=json.dumps(body),
                               content_type="application/json")
            assert resp.status_code == 200, resp.get_data(as_text=True)[:300]
            frames, blocks = parse(resp.get_data())
            return frames[-1], blocks["moments"].reshape(x.shape[1], -1)[:, :3]
        ask()
        da = zarr.open_array(os.path.join(path, "X", "data"), mode="r+")
        da[128:192] = (np.asarray(da[128:192]) * 2.0).astype(da.dtype)           # chunk 2, rewritten on the server
        ask()                                                                     # sees the new ETag, sums the block again
        zarr_reader.clear_cache()                                                 # the chunk cache is gone (a restart)
        head, got = ask()
        diff = float(np.abs(got - z_reference(on_disk(path), mask, 10.0)[:, :3]).max())
        assert diff < 1e-8, (f"the block was summed again from the remote chunk cache's old bytes and saved under the new "
                             f"ETag: after a restart the reference ({head.get('reference')}) still disagrees with the store, "
                             f"max |z diff| {diff:.3g}")
    finally:
        remote._policy = saved
        zarr_reader.clear_cache()
        server.shutdown()
        server.server_close()
