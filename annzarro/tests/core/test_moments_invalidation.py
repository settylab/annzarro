"""The moments file never serves a stale number (package G1c), each test on a temp store *while a session holds the cache*
(the file is built, the totals are in the process): a user writes to a store while viewing it.

A chunk overwritten in place (same name, same size, different values) is one block read again and the totals equal a fresh
build bit for bit; a chunk written within the racy window is never trusted; cells appended to a CSR matrix reuse the unchanged
blocks; a replaced layer or changed chunking is a new key; a truncated chunk is ``StoreChanging`` with nothing persisted; a
chunk that moves between the listing before a group read and the listing after is one rerun, twice is ``store_changing``; a
stale consolidated copy does not change what is signed; the freshness token moves; the canary (S1 against the file) catches the
one rewrite a listing cannot see.
"""
import functools
import os
import time

import numpy as np
import pytest

from annzarro.core import freshness
from annzarro.core import gene_moments as gm
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import moments_cache as mc
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import (age_recent, append_csr_rows, assess, build, chunk_file, dense_of,
                                                 overwrite_a_chunk, overwrite_chunk, settle, truth)
from annzarro.tests.core.test_gene_moments import masks
from annzarro.tests.core.test_gene_moments_zscore import reference as z_reference
from annzarro.tests.core.test_gene_moments_zscore_cached import run

pytestmark = pytest.mark.skipif(zarr_compat.SHARDED, reason="a sharded array of this size is one file, so one block: there "
                                                            "is no single chunk to change")
LAYOUTS = ("csr", "csc", "dense")
FIELDS = ("n", "mean", "sd", "lo", "hi")


@pytest.fixture(scope="module")
def x():
    return store.make_matrix()


@pytest.fixture
def reads(monkeypatch):
    seen = []
    monkeypatch.setattr(mc, "_on_block_read", seen.append)
    return seen


def make(tmp_path, x, layout="csr", name="s"):
    return settle(store.make_store(tmp_path / f"{name}.zarr", x, layout, "zarr"))


def same(a, b):
    for f in FIELDS:
        np.testing.assert_array_equal(getattr(a, f), getattr(b, f), err_msg=f)


def agrees_with_disk(ref, path, layout):
    n, mean, sd, lo, hi, usable = truth(dense_of(path, layout))
    np.testing.assert_array_equal(ref.n, n)
    np.testing.assert_allclose(ref.mean, mean, rtol=1e-12, atol=1e-13)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)
    np.testing.assert_array_equal(ref.usable, usable)


# (1) -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_one_chunk_overwritten_in_place_is_one_block_read_again(tmp_path, x, layout, reads):
    path = make(tmp_path, x, layout)
    first, _ = build(path)
    reads.clear()
    token = freshness.token(path)
    k, _, _ = overwrite_a_chunk(path, layout, 2)                  # same name, same size, other values
    age_recent(path, 300)
    if layout != "dense":                                          # (a dense array's chunks sit in the directory the token stats)
        assert freshness.token(path) == token, "the known gap: nothing the token stats moved"
    again, _ = build(path)
    assert reads == [k], "exactly the one block"
    assert (again.built, again.changed) == (1, 1)
    assert not np.array_equal(again.mean, first.mean), "the new values are in"
    agrees_with_disk(again, path, layout)
    assert freshness.token(path) != token, "validation told every cache the store changed"
    mc.clear(path)
    same(again, build(path)[0])                                  # a full rebuild: bit for bit


def test_with_several_chunks_to_a_block_a_changed_chunk_sums_its_block(tmp_path, x, reads, monkeypatch):
    path = make(tmp_path, x, "csr")
    monkeypatch.setattr(mc, "file_cap_bytes", lambda: mc.FILE_BYTES + 4 * (mc.ROW_BYTES * x.shape[1] + mc.BLOCK_BYTES))
    first, _ = build(path)
    assert first.cpb > 1
    reads.clear()
    overwrite_chunk(path, "csr", first.cpb + 1)                  # a chunk of the second block
    age_recent(path, 300)
    again, _ = build(path)
    assert reads == [1] and again.built == 1
    agrees_with_disk(again, path, "csr")


# (2) -----------------------------------------------------------------------------------------------------------------

def test_a_chunk_written_within_the_racy_window_is_never_trusted(tmp_path, x, monkeypatch):
    path = make(tmp_path, x, "csr")
    then = time.time() - 600                                      # every file's mtime is this
    monkeypatch.setattr(mc, "_now", lambda: then + 0.5)           # the sum begins half a second after the chunk was written
    overwrite_chunk(path, "csr", 2, seed=1)
    settle(path, 600)                                            # (the rewrite has the same mtime as the rest: one tick)
    with pytest.raises(mc.StoreChanging):
        build(path)
    state = mc._load(mc.file_path(_view(path)))
    assert state is None or not any(b["done"] for b in state.meta["blocks"]), "nothing within the window is persisted"
    overwrite_chunk(path, "csr", 2, seed=2)                       # the same size again, in the same tick
    settle(path, 600)
    monkeypatch.setattr(mc, "_now", lambda: then + 10)
    ref, _ = build(path)
    agrees_with_disk(ref, path, "csr")


def test_a_store_written_just_now_answers_store_changing_until_it_settles(tmp_path, x):
    path = store.make_store(tmp_path / "fresh.zarr", x, "csr", "zarr")          # not settled: written this second
    with pytest.raises(mc.StoreChanging):
        build(path)
    settle(path)
    ref, _ = build(path)
    agrees_with_disk(ref, path, "csr")


def test_a_rewrite_that_restores_name_size_and_mtime_is_seen_by_the_change_time(tmp_path, x, reads):
    """cp -p, rsync -t and utime restores keep name, size and mtime, but not the change time (nor the inode of a swap)."""
    path = make(tmp_path, x, "csr")
    build(path)
    folder = os.path.join(path, "X", "data")
    stamp = os.stat(chunk_file(folder, 2)).st_mtime_ns
    k, _, _ = overwrite_a_chunk(path, "csr", 2)
    os.utime(chunk_file(folder, k), ns=(stamp, stamp))           # same name, same size, same mtime
    assert assess(path).state == "update", "the listing sees it"
    reads.clear()
    again, _ = build(path)
    assert reads == [k]
    agrees_with_disk(again, path, "csr")


def test_a_swapped_in_chunk_with_the_old_size_and_mtime_is_seen_by_its_inode(tmp_path, x, reads):
    path = make(tmp_path, x, "csr")
    build(path)
    folder = os.path.join(path, "X", "data")
    f = chunk_file(folder, 2)
    st = os.stat(f)
    with open(f, "rb") as fh:
        body = fh.read()
    tmp = f + ".swap"
    with open(tmp, "wb") as fh:
        fh.write(body[:-1] + bytes([body[-1] ^ 1]))               # one bit, same size
    os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(tmp, f)
    assert assess(path).state == "update"


def test_the_canary_catches_what_no_listing_can_see(tmp_path, x):
    """A listing with every stamp restored is out of reach (a remote store that gives no stamp): the canary still compares."""
    path = make(tmp_path, x, "csr")
    first, _ = build(path)
    with mc.open_layer(get_reader(path), path, "X") as view:
        heard = view.lister()
    overwrite_a_chunk(path, "csr", 2)
    age_recent(path, 300)
    new = dense_of(path, "csr")
    n, mean, sd, *_ = truth(new)
    gene = int(np.flatnonzero(np.abs(mean - first.mean) > 1e-6)[0])
    s1 = gsc.gene_reference(new[:, gene].astype(np.float64), new.shape[0])
    with mc.open_layer(get_reader(path), path, "X") as view:
        view.lister = lambda: heard                                                  # a listing that says nothing moved
        original = mc.assess
        mc.assess = lambda *a, **k: original(view)                                    # (the canary's validity look)
        try:
            token = freshness.token(path)
            file = mc.file_path(view)
            assert mc.canary(path, "X", gene, s1) is False
        finally:
            mc.assess = original
    assert not os.path.exists(file) and freshness.token(path) != token


def test_the_canary_leaves_a_file_that_agrees_alone(tmp_path, x):
    path = make(tmp_path, x, "csr")
    build(path)
    s1 = gsc.gene_reference(x[:, 0].astype(np.float64), x.shape[0])
    token = freshness.token(path)
    assert mc.canary(path, "X", 0, s1) is True
    assert os.path.exists(mc.file_path(_view(path))) and freshness.token(path) == token


# (3) -----------------------------------------------------------------------------------------------------------------

def test_cells_appended_to_a_csr_matrix_reuse_the_unchanged_blocks(tmp_path, x, reads):
    path = make(tmp_path, x, "csr")
    first, _ = build(path)
    old_nnz = int(np.count_nonzero(x))
    chunk = 64
    rng = np.random.default_rng(9)
    extra = (rng.gamma(2.0, 1.0, (100, x.shape[1])) * (rng.random((100, x.shape[1])) < 0.3)).astype(np.float32)
    append_csr_rows(path, extra)
    age_recent(path, 300)
    reads.clear()
    again, _ = build(path)
    new_nnz = int(np.count_nonzero(np.vstack([x, extra])))
    first_changed = old_nnz // chunk                              # the last old chunk, rewritten, if it was part full
    assert sorted(reads) == list(range(first_changed, -(-new_nnz // chunk))), (sorted(reads), first_changed)
    assert again.n_obs == x.shape[0] + 100
    agrees_with_disk(again, path, "csr")
    fresh = settle(store.make_store(tmp_path / "fresh.zarr", np.vstack([x, extra]), "csr", "zarr"))
    same(again, build(fresh)[0])


def test_genes_appended_to_a_dense_matrix_are_a_new_key_and_a_full_sum(tmp_path, x, reads):
    import zarr
    path = make(tmp_path, x, "dense")
    build(path)
    old_file = mc.file_path(_view(path))
    arr = zarr.open_array(os.path.join(path, "X"), mode="r+")
    extra = np.random.default_rng(2).gamma(2.0, 1.0, (x.shape[0], 3)).astype(np.float32)
    arr.resize((x.shape[0], x.shape[1] + 3))
    arr[:, x.shape[1]:] = extra
    age_recent(path, 300)
    reads.clear()
    again, _ = build(path)
    new_file = mc.file_path(_view(path))
    assert new_file != old_file and os.path.exists(old_file), "a different key; the old file leaves by LRU"
    assert sorted(reads) == list(range(again.blocks))
    assert again.n.size == x.shape[1] + 3
    agrees_with_disk(again, path, "dense")


# (4) -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_replaced_layer_is_summed_again_under_the_same_key(tmp_path, x, layout, reads):
    path = make(tmp_path, x, layout)
    build(path)
    file = mc.file_path(_view(path))
    other = store.make_matrix(seed=11)
    store.make_store(path, other, layout, "zarr")
    age_recent(path, 300)
    reads.clear()
    again, _ = build(path)
    assert mc.file_path(_view(path)) == file
    assert sorted(reads) == list(range(again.blocks)), "every block"
    agrees_with_disk(again, path, layout)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_changed_chunking_or_dtype_is_a_new_key(tmp_path, x, layout, monkeypatch):
    path = make(tmp_path, x, layout)
    build(path)
    keys = {mc.file_path(_view(path))}
    monkeypatch.setattr(store, "_write_matrix", functools.partial(store._write_matrix, chunks=32))
    store.make_store(path, x, layout, "zarr")
    age_recent(path, 300)
    keys.add(mc.file_path(_view(path)))
    build(path)
    monkeypatch.undo()
    store.make_store(path, x.astype(np.float64), layout, "zarr")
    age_recent(path, 200)
    keys.add(mc.file_path(_view(path)))
    ref, _ = build(path)
    assert len(keys) == 3
    agrees_with_disk(ref, path, layout)


# (5) -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_a_truncated_chunk_is_store_changing_and_nothing_of_it_is_persisted(tmp_path, x, layout, reads):
    path = make(tmp_path, x, layout)
    build(path)
    folder = os.path.join(path, "X") if layout == "dense" else os.path.join(path, "X", "data")
    f = chunk_file(folder, 1, layout)
    with open(f, "r+b") as fh:
        fh.truncate(4)                                           # a chunk cut short of its codec's header
    age_recent(path, 300)
    with pytest.raises(mc.StoreChanging):
        build(path)
    state = mc._load(mc.file_path(_view(path)))
    done = [b["done"] for b in state.meta["blocks"]]
    assert done[1] is False and all(d for i, d in enumerate(done) if i != 1), "only the block that cannot be read is out"
    # the request answers store_changing, with no z-scores, and does not raise
    _, result, _ = run(path, masks(x.shape[0])["contiguous"])
    assert result.reference["status"] == "store_changing" and result.reference["retry_after_s"] == mc.RETRY_AFTER_S
    assert (result.moments == 0).all()
    # written whole again, it is summed and answered
    overwrite_chunk_whole(path, layout, 1)
    age_recent(path, 100)
    reads.clear()
    ref, _ = build(path)
    assert reads == [1]
    agrees_with_disk(ref, path, layout)


def overwrite_chunk_whole(path, layout, k):
    """Chunk ``k`` written whole again with valid values (what a finished writer leaves)."""
    import zarr
    folder = os.path.join(path, "X") if layout == "dense" else os.path.join(path, "X", "data")
    arr = zarr.open_array(folder, mode="r+")
    h = arr.chunks[0]
    rows = min(h, arr.shape[0] - k * h)
    arr[k * h:k * h + rows] = np.ones((rows,) + arr.shape[1:], dtype=arr.dtype)


# (6) -----------------------------------------------------------------------------------------------------------------

def hook_on_group_read(monkeypatch, fire_in, rewrite):
    """Run ``rewrite(pass number)`` at the first entry of each of the first ``fire_in`` group reads."""
    calls = {"n": 0}

    def wrap(original):
        def wrapper(self, *args):
            if not getattr(self, "_fired", False):
                self._fired = True
                calls["n"] += 1
                if calls["n"] <= fire_in:
                    rewrite(calls["n"])
            return original(self, *args)
        return wrapper
    monkeypatch.setattr(gsc._ZSums, "add_sparse", wrap(gsc._ZSums.add_sparse))
    monkeypatch.setattr(gsc._ZSums, "add_dense", wrap(gsc._ZSums.add_dense))
    return calls


@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_a_chunk_that_moves_during_the_group_read_is_one_rerun_then_correct(tmp_path, x, layout, monkeypatch):
    path = make(tmp_path, x, layout)
    mask = masks(x.shape[0])["all"]
    run(path, mask)                                               # a session holds the cache

    def rewrite(n):
        overwrite_a_chunk(path, layout, 1, seed=n)
        age_recent(path, 100 + n)
    calls = hook_on_group_read(monkeypatch, 1, rewrite)
    _, result, _ = run(path, mask)
    assert calls["n"] == 2, "the group was read twice"
    assert result.reference["state"] == "updated" and "status" not in result.reference
    np.testing.assert_allclose(result.moments[:, 0, :3], z_reference(dense_of(path, layout), mask, 10.0)[:, :3],
                               rtol=1e-9, atol=1e-10)


@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_a_chunk_that_moves_during_both_group_reads_is_store_changing(tmp_path, x, layout, monkeypatch):
    path = make(tmp_path, x, layout)
    mask = masks(x.shape[0])["all"]
    run(path, mask)

    def rewrite(n):
        overwrite_a_chunk(path, layout, 1, seed=n)
        age_recent(path, 100 + n)
    calls = hook_on_group_read(monkeypatch, 2, rewrite)
    _, result, _ = run(path, mask)
    assert calls["n"] == 2
    assert result.reference["status"] == "store_changing" and result.reference["retry_after_s"] == mc.RETRY_AFTER_S
    assert (result.moments == 0).all(), "no z-score from a reference that disagrees with the entries read"


# (7) -----------------------------------------------------------------------------------------------------------------

def test_the_signature_is_the_one_on_disk_when_the_consolidated_copy_is_stale(tmp_path, x):
    path = make(tmp_path, x, "csr")
    first, _ = build(path)
    old_key = mc.file_path(_view(path))
    group = zarr_compat.open_group(os.path.join(path, "X"), mode="r+")
    arrays = {n: np.asarray(group[n][:]) for n in ("data", "indices")}
    for name, values in arrays.items():                           # re-chunked in place; .zmetadata not rewritten
        del group[name]
        zarr_compat.write_array(group, name, values, chunks=(16,))
    age_recent(path, 300)
    view = _view(path)
    assert mc._chunk_shape(mc._node_docs(os.path.join(path, "X", "data"))["doc"]) == [16]
    assert mc.file_path(view) != old_key, "the key follows the on-disk chunking"
    again, _ = build(path)
    assert again.blocks > first.blocks
    agrees_with_disk(again, path, "csr")


# (8) -----------------------------------------------------------------------------------------------------------------

def test_inspect_lists_the_layers_whose_chunks_moved_and_nothing_else(tmp_path, x):
    path = make(tmp_path, x, "csr")
    assert mc.inspect(path) == {"moments_stale": None}, "no file, nothing to say"
    build(path)
    token = freshness.token(path)
    assert mc.inspect(path) == {"moments_stale": None}
    overwrite_chunk(path, "csr", 2)
    age_recent(path, 300)
    moved = mc.inspect(path)["moments_stale"]
    assert list(moved) == ["X"] and moved["X"]["blocks"] == 1 and moved["X"]["of"] > 1
    assert freshness.token(path) == token, "a listing reads nothing and bumps nothing; the Refresh that asked does"
    build(path)
    assert mc.inspect(path) == {"moments_stale": None}


def test_clear_removes_the_files_of_one_dataset_or_all(tmp_path, x):
    a, b = make(tmp_path, x, "csr", "a"), make(tmp_path, x, "csr", "b")
    build(a)
    build(b)
    mc.clear(a)
    assert not os.path.exists(mc.dataset_dir(a)) and os.path.exists(mc.dataset_dir(b))
    mc.clear()
    assert not os.path.exists(mc.root_dir())
    assert mc.remembered(_view(b)) is None


def _view(path, layer="X"):
    cm = mc.open_layer(get_reader(path), path, layer)
    view = cm.__enter__()
    _VIEWS.append(cm)
    return view


_VIEWS = []
