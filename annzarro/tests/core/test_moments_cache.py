"""The moments file (package G1b, ``annzarro/core/moments_cache.py``): each gene's mean, SD and range over all cells,
from per-block partials merged with Chan's formula, kept on disk. Totals equal a one-shot centred computation in every
layout and backend; a shifted gene keeps its precision where raw sums fail; the file obeys the size limit; the directory
the total limit (least recently used out); a build killed part way resumes from its checkpoint; two builders at once make
one pass.
"""
import itertools
import os
import threading
import time

import numpy as np
import pytest

from annzarro.core import get_reader
from annzarro.core import gene_score as gsc
from annzarro.core import moments_cache as mc
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import assess, build, settle, truth

LAYOUT_BACKEND = list(itertools.product(store.LAYOUTS, store.BACKENDS))


@pytest.fixture(scope="module")
def x():
    return store.make_matrix()


@pytest.fixture(scope="module")
def stores(tmp_path_factory, x):
    base = tmp_path_factory.mktemp("mc")
    return {(lay, be): settle(store.make_store(base / f"{lay}_{be}.{'zarr' if be == 'zarr' else 'h5ad'}", x, lay, be))
            for lay, be in LAYOUT_BACKEND}


def make(tmp_path, x, layout="csr", backend="zarr", name="s"):
    return settle(store.make_store(tmp_path / f"{name}.{'zarr' if backend == 'zarr' else 'h5ad'}", x, layout, backend))


@pytest.mark.parametrize("layout,backend", LAYOUT_BACKEND)
def test_totals_equal_a_one_shot_centred_computation(stores, x, layout, backend):
    ref, _ = build(stores[layout, backend])
    n, mean, sd, lo, hi, usable = truth(x)
    np.testing.assert_array_equal(ref.n, n)
    np.testing.assert_allclose(ref.mean, mean, rtol=1e-12, atol=1e-13)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)
    np.testing.assert_array_equal(ref.lo[n > 0], lo[n > 0])
    np.testing.assert_array_equal(ref.hi[n > 0], hi[n > 0])
    np.testing.assert_array_equal(ref.usable, usable)
    assert ref.n_obs == x.shape[0]


def test_a_shifted_gene_keeps_its_precision_where_raw_sums_fail(tmp_path):
    rng = np.random.default_rng(1)
    x = rng.standard_normal((200, 20)).astype(np.float64)
    x[:, 3] += 1.0e6                                    # mean 1e6, SD 1
    x = x.astype(np.float32)
    n, mean, sd, lo, hi, usable = truth(x)
    # raw sums (what a naive file would keep): sd = sqrt(E[x^2] - E[x]^2)
    v = x[:, 3].astype(np.float64)
    raw_sd = np.sqrt(max((v * v).mean() - v.mean() ** 2, 0.0))
    assert abs(raw_sd - sd[3]) / sd[3] > 1e-9, "the case is one raw sums get wrong"
    for layout in store.LAYOUTS:
        ref, _ = build(make(tmp_path, x, layout, name=layout))
        assert abs(ref.sd[3] - sd[3]) / sd[3] < 1e-9, layout
        np.testing.assert_allclose(ref.mean[3], mean[3], rtol=1e-13)


def test_the_file_obeys_the_size_limit_and_the_block_count_follows_it(tmp_path, x, monkeypatch):
    path = make(tmp_path, x, "csr")
    n_var = x.shape[1]
    monkeypatch.setattr(mc, "file_cap_bytes", lambda: mc.FILE_BYTES + 4 * (mc.ROW_BYTES * n_var + mc.BLOCK_BYTES))
    ref, _ = build(path)
    assert ref.blocks <= 4 and ref.cpb > 1
    files = [f for f in os.listdir(mc.dataset_dir(path)) if f.endswith(".npz")]
    assert len(files) == 1
    assert os.path.getsize(os.path.join(mc.dataset_dir(path), files[0])) <= mc.file_cap_bytes()
    n, mean, sd, *_ = truth(x)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)


def test_a_layer_whose_genes_alone_exceed_the_limit_is_refused_with_the_reason(tmp_path, x, monkeypatch):
    path = make(tmp_path, x, "csr")
    monkeypatch.setattr(mc, "file_cap_bytes", lambda: 100)
    with pytest.raises(gsc.ScoreError) as e:
        assess(path)
    assert e.value.reason == "zscore_not_cacheable" and e.value.status == 422


def test_the_directory_obeys_the_total_limit_least_recently_used_first(tmp_path, x, monkeypatch):
    first, second, third = (make(tmp_path, x, "csr", name=n) for n in "abc")
    build(first)
    time.sleep(0.02)
    build(second)
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(mc.root_dir()) for f in fs if f.endswith(".npz"))
    monkeypatch.setattr(mc, "total_cap_bytes", lambda: size + 200)     # room for two (their sizes differ by a few bytes), not three
    time.sleep(0.02)
    build(first)                                                        # first is now the most recently used
    time.sleep(0.02)
    build(third)
    left = {os.path.basename(d) for d, _, fs in os.walk(mc.root_dir()) for f in fs if f.endswith(".npz")}
    assert left == {mc._dataset_key(first), mc._dataset_key(third)}


class Killed(BaseException):
    """What a killed process looks like to the code: nothing after it runs."""


def test_a_killed_build_resumes_from_its_checkpoint(tmp_path, x, monkeypatch):
    if zarr_compat.SHARDED:
        pytest.skip("a sharded array of this size is one file, so one block: there is nothing to resume part way")
    path = make(tmp_path, x, "csc")
    monkeypatch.setattr(mc, "CHECKPOINT_BLOCKS", 3)
    reads = []
    monkeypatch.setattr(mc, "_on_block_read", lambda i: reads.append(i))
    total = assess(path).blocks
    assert total > 8
    real = mc._save
    saves = []

    def dying(*a, **kw):
        real(*a, **kw)
        saves.append(sum(p is not None for p in a[3]))
        if len(saves) == 2:
            raise Killed()
    monkeypatch.setattr(mc, "_save", dying)
    with pytest.raises(Killed):
        build(path)
    monkeypatch.setattr(mc, "_save", real)
    kept = saves[-1]
    assert 0 < kept < total
    reads.clear()
    # the dead builder's lock is stale (a kill leaves it; the heartbeat stops)
    lock = mc._BuildLock(mc.file_path(_view(path)))
    if os.path.exists(lock.path):
        os.utime(lock.path, (time.time() - 3600, time.time() - 3600))
    ref, _ = build(path)
    assert sorted(reads) == list(range(kept, total)), (kept, total, sorted(reads))
    n, mean, sd, *_ = truth(x)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)


def _view(path, layer="X"):
    return _Opened(path, layer).__enter__()


class _Opened:
    def __init__(self, path, layer):
        self.cm = mc.open_layer(get_reader(path), path, layer)

    def __enter__(self):
        self.view = self.cm.__enter__()
        return self.view


def test_two_builders_at_once_make_one_pass(tmp_path, x, monkeypatch):
    path = make(tmp_path, x, "csr")
    monkeypatch.setattr(mc, "POLL_S", 0.01)
    reads = []
    gate = threading.Event()
    monkeypatch.setattr(mc, "_on_block_read", lambda i: (reads.append(i), gate.wait(2.0)))
    out, errors = [], []

    def ask():
        try:
            out.append(build(path))
        except BaseException as exc:                      # noqa: BLE001
            errors.append(exc)
    a = threading.Thread(target=ask)
    b = threading.Thread(target=ask)
    a.start()
    deadline = time.time() + 5
    while not reads and time.time() < deadline:
        time.sleep(0.005)
    b.start()
    time.sleep(0.1)                                        # b is waiting on a's lock
    gate.set()
    a.join(20)
    b.join(20)
    assert not errors, errors
    total = len(out[0][0].n) and out[0][0].blocks
    assert len(reads) == total, (len(reads), total)         # every block read once, by one process
    waited = [events for _, events in out if any(e.get("waiting") for e in events)]
    assert len(waited) == 1, "the second builder waited, relaying the first's progress"
    np.testing.assert_array_equal(out[0][0].sd, out[1][0].sd)


def test_a_stale_lock_is_taken_over(tmp_path, x):
    path = make(tmp_path, x, "csr")
    view = _view(path)
    lock = mc._BuildLock(mc.file_path(view))
    os.makedirs(os.path.dirname(lock.path), exist_ok=True)
    with open(lock.path, "w") as f:
        f.write("{}")
    old = time.time() - 3 * mc.LOCK_STALE_S
    os.utime(lock.path, (old, old))
    ref, _ = build(path)
    assert ref.built > 0
    assert not os.path.exists(lock.path)


def test_recomputing_a_block_gives_the_totals_of_a_full_rebuild_bit_for_bit(tmp_path, x):
    path = make(tmp_path, x, "csc")
    first, _ = build(path)
    # throw one block's partial away from the file and sum it again
    view = _view(path)
    file = mc.file_path(view)
    state = mc._load(file)
    snap = view.snapshot(state.meta["cpb"])
    state.parts[3] = None
    mc._save(file, view, snap, state.parts, {})
    again, events = build(path)
    assert again.built == 1
    for field in ("n", "mean", "sd", "lo", "hi"):
        np.testing.assert_array_equal(getattr(again, field), getattr(first, field))


def test_nothing_is_written_inside_the_dataset(tmp_path, x):
    path = make(tmp_path, x, "csr")
    before = sorted(os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs)
    build(path)
    after = sorted(os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs)
    assert before == after
    assert os.path.realpath(mc.root_dir()).startswith(os.path.realpath(os.environ["ANNZARRO_HOME"]))


# --- what a store that is not a canonical sparse matrix, and a store that cannot be listed, answer --------------------

def _rewrite_array(path, member, edit):
    import zarr
    arr = zarr.open_array(os.path.join(path, "X", member), mode="r+")
    values = np.asarray(arr[:]).copy()
    edit(values)
    arr[:] = values


def test_a_csc_matrix_that_lists_a_cell_twice_is_not_canonical_and_nothing_is_kept(tmp_path, x):
    path = make(tmp_path, x, "csc")

    def twice(indices):
        first = np.flatnonzero(indices[1:] > indices[:-1])[0]            # two neighbours of one gene
        indices[first + 1] = indices[first]
    _rewrite_array(path, "indices", twice)
    settle(path)
    with pytest.raises(gsc.ScoreError) as e:
        build(path)
    assert e.value.reason == "not_canonical_sparse" and e.value.status == 422
    state = mc._load(mc.file_path(_view(path)))
    assert state is None or not state.meta["complete"], "a store that fails is never answered from the cache"


@pytest.mark.parametrize("layout,member", [("csc", "indices"), ("csr", "indices")])
def test_an_index_outside_the_matrix_is_not_canonical(tmp_path, x, layout, member):
    path = make(tmp_path, x, layout)
    _rewrite_array(path, member, lambda indices: indices.__setitem__(3, 10_000))
    settle(path)
    with pytest.raises(gsc.ScoreError) as e:
        build(path)
    assert e.value.reason == "not_canonical_sparse"


def test_a_chunk_listing_of_a_file_system_names_the_chunks_by_their_coordinates_and_leaves_the_rest_out():
    import fsspec
    fs = fsspec.filesystem("memory")
    base = "/w61-listing/X/data"
    for name, size in (("0", 10), ("1", 20), (".zarray", 3), ("c/2", 5), ("3.partial.tmp", 1), ("zarr.json", 4)):
        fs.pipe(f"{base}/{name}", b"x" * size)
    try:
        listed = mc.list_fs_chunks(fs, base)
        assert {k: v[0] for k, v in listed.items()} == {(0,): 10, (1,): 20, (2,): 5}
        assert set(mc.list_fs_chunks(fs, "/w61-listing/X/nothing")) == set()
    finally:
        fs.rm("/w61-listing", recursive=True)


def test_dense_chunks_of_two_coordinates_are_listed_in_either_key_style(tmp_path):
    folder = tmp_path / "a"
    (folder / "0").mkdir(parents=True)
    (folder / "1.0").write_bytes(b"x")
    (folder / "0" / "1").write_bytes(b"xy")
    (folder / "c" / "2" ).mkdir(parents=True)
    (folder / "c" / "2" / "0").write_bytes(b"xyz")
    (folder / ".zarray").write_text("{}")
    assert {k: v[0] for k, v in mc.list_local_chunks(str(folder)).items()} == {(1, 0): 1, (0, 1): 2, (2, 0): 3}


def test_on_a_remote_listing_a_changed_etag_changes_the_block_signature_and_no_racy_rule_applies():
    listing = {"data": {(0,): (10, "etag-a"), (1,): (10, "etag-b")}, "indptr": {}}

    def view(listed):
        return mc.LayerView("s3://b/x.zarr", "X", "csr", 10, 4, True, "zarr", None, 4, 8, "sig", lambda: listed, ("data",))
    a = view(listing).snapshot(1)
    b = view({"data": {(0,): (10, "etag-a"), (1,): (10, "etag-c")}, "indptr": {}}).snapshot(1)
    assert a.blocks[0].sig == b.blocks[0].sig and a.blocks[1].sig != b.blocks[1].sig and a.layer_sig != b.layer_sig
    assert all(blk.newest is None for blk in a.blocks), "no mtime: nothing is held back as too young"


@pytest.mark.parametrize("how", ["close", "deadline"])
def test_a_build_ended_by_closing_the_stream_keeps_the_blocks_it_built(tmp_path, x, monkeypatch, how):
    """The Try-anyway deadline (and a client that goes away) ends the build by closing its generator, not by ScoreCancelled:
    the blocks summed so far, less than one checkpoint's worth, are kept and the next build resumes from them."""
    if zarr_compat.SHARDED:
        pytest.skip("one shard is one block")
    path = make(tmp_path, x, "csc")
    monkeypatch.setattr(mc, "CHECKPOINT_BLOCKS", 1000)          # nothing is checkpointed before the end
    total = assess(path).blocks
    assert total > 8
    view = _view(path)
    steps = mc.ensure(view)
    seen = 0
    while seen < 5:                                             # five blocks done, as progress events say
        event = next(steps)
        seen += 1 if event["done"] else 0
    if how == "close":
        steps.close()
    else:
        class Deadline(BaseException):
            """What a deadline that unwinds the worker looks like."""
        with pytest.raises(Deadline):
            steps.throw(Deadline())
    state = mc._load(mc.file_path(view))
    kept = [i for i, b in enumerate(state.meta["blocks"]) if b["done"]]
    assert len(kept) >= 5 and not os.path.exists(mc._BuildLock(mc.file_path(view)).path), (kept, "lock released too")
    reads = []
    monkeypatch.setattr(mc, "_on_block_read", reads.append)
    ref, _ = build(path)
    assert sorted(reads) == [i for i in range(total) if i not in kept]
    n, mean, sd, *_ = truth(x)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)
