"""F2, F4, F7 of the cache verifier: the remote chunk LRU, a listing with no stamps, a clock ahead, leftover temporary files."""
import os
import time
import types

import numpy as np
import pytest

from annzarro.core import get_reader
from annzarro.core import moments_cache as mc
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import age_recent, build, overwrite_a_chunk, settle, truth

pytestmark = pytest.mark.skipif(zarr_compat.SHARDED, reason="one shard is one block")


@pytest.fixture(scope="module")
def x():
    return store.make_matrix()


def test_a_build_forgets_the_remote_chunk_cache_before_it_sums_and_a_valid_file_does_not(tmp_path, x):
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))
    calls = []
    with mc.open_layer(get_reader(path), path, "X") as view:
        view.drop_cache = lambda: calls.append(1)
        mc.drain(mc.ensure(view))
        assert calls == [1]
        mc.drain(mc.ensure(view))
        assert calls == [1], "nothing was summed, nothing to forget"
    overwrite_a_chunk(path, "csr", 2)
    age_recent(path, 300)
    with mc.open_layer(get_reader(path), path, "X") as view:
        view.drop_cache = lambda: calls.append(2)
        mc.drain(mc.ensure(view))
    assert calls == [1, 2]


def test_the_lru_of_a_remote_store_is_emptied():
    held = {("0", None): b"old"}
    store_ = types.SimpleNamespace(__dict__={})
    store_.__dict__["_lru_data"] = held
    store_._lru_bytes = 3
    mc.drop_remote_chunk_cache(types.SimpleNamespace(store=store_))
    assert held == {} and store_._lru_bytes == 0
    mc.drop_remote_chunk_cache(types.SimpleNamespace(store=types.SimpleNamespace()))       # no LRU: nothing to do


def test_a_remote_listing_without_any_stamp_is_summed_in_the_request_and_nothing_is_kept(tmp_path, x, monkeypatch):
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))
    with mc.open_layer(get_reader(path), path, "X") as view:
        view.remote = True
        bare = {n: {k: (0, "") for k in mc.list_local_chunks(os.path.join(path, "X", n))} for n in ("data", "indices")}
        view.lister = lambda: {**bare, "indptr": {}}
        view._last = None
        assert view.volatile() is True
        found = mc.assess(view)
        assert found.state == "build" and found.stale == found.blocks
        events, ref = mc.drain(mc.ensure(view))
        again = mc.drain(mc.ensure(view))[1]
    n, mean, sd, *_ = truth(x)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)
    np.testing.assert_array_equal(again.mean, ref.mean)
    assert not os.path.exists(mc.dataset_dir(path)) or not [f for f in os.listdir(mc.dataset_dir(path)) if f.endswith(".npz")]


def test_a_chunk_stamped_in_the_future_is_summed_now_not_held_back(tmp_path, x):
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))
    ahead = time.time() + 3600
    for name in os.listdir(os.path.join(path, "X", "data")):
        if name.isdigit():
            os.utime(os.path.join(path, "X", "data", name), (ahead, ahead))
    ref, _ = build(path)                               # was StoreChanging until the clock caught up
    n, mean, sd, *_ = truth(x)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)


def test_a_failed_save_leaves_no_temporary_file_and_old_ones_are_swept(tmp_path, x, monkeypatch):
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))
    build(path)
    folder = mc.dataset_dir(path)
    real = np.savez

    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(np, "savez", broken)
    with mc.open_layer(get_reader(path), path, "X") as view:
        snap = view.snapshot(1)
        with pytest.raises(OSError):
            mc._save(mc.file_path(view), view, snap, [None] * len(snap.blocks), {})
    monkeypatch.setattr(np, "savez", real)
    assert not [f for f in os.listdir(folder) if f.endswith(".tmp")]
    old = os.path.join(folder, "x.1.2.tmp")
    open(old, "w").close()
    t = time.time() - 2 * mc.TMP_STALE_S
    os.utime(old, (t, t))
    build_again = mc.file_path(_view(path))
    mc._evict(mc.root_dir(), keep=build_again)
    assert not os.path.exists(old)


def _view(path):
    cm = mc.open_layer(get_reader(path), path, "X")
    return cm.__enter__()


def _dead_pid():
    import subprocess
    import sys
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    p.kill()
    p.wait()
    return p.pid


@pytest.mark.skipif(os.name != "posix", reason="a process is looked up with kill 0 on posix only")
def test_a_lock_of_a_dead_process_on_this_host_is_stale_at_once_and_other_locks_are_not(tmp_path):
    import json
    lock = mc._BuildLock(str(tmp_path / "f.npz"))

    def make(pid, host):
        with open(lock.path, "w") as fh:
            json.dump({"pid": pid, "host": host, "started": time.time()}, fh)
    make(_dead_pid(), mc._host())
    assert lock.stale() is True, "its builder was killed: no 57 s wait for the heartbeat to run out"
    make(os.getppid(), mc._host())
    assert lock.stale() is False, "a live builder (it exists) holds it"
    make(_dead_pid(), "some-other-host")
    assert lock.stale() is False, "on another host only the heartbeat can tell"
    with open(lock.path, "w") as fh:
        fh.write("{}")
    assert lock.stale() is False, "a lock with no holder written (an old version's) waits for its heartbeat"


def test_a_build_takes_over_a_dead_builders_lock_at_once(tmp_path, x):
    import json
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))
    with mc.open_layer(get_reader(path), path, "X") as view:
        lock = mc._BuildLock(mc.file_path(view))
    os.makedirs(os.path.dirname(lock.path), exist_ok=True)
    with open(lock.path, "w") as fh:
        json.dump({"pid": _dead_pid(), "host": mc._host(), "started": time.time()}, fh)
    began = time.time()
    ref, _ = build(path)
    assert time.time() - began < 5 and ref.built > 0


# --- N1: a remote stamp with a one-second resolution has the racy rule too ----------------------------------------------

def _remote_listing(path, stamp_of):
    """The chunk listing of a local CSR store as a remote one gives it: (size, stamp string), no mtimes."""
    out = {}
    for name in ("data", "indices"):
        out[name] = {k: (v[0], stamp_of(k)) for k, v in mc.list_local_chunks(os.path.join(path, "X", name)).items()}
    out["indptr"] = {}
    return out


def _http_date(t):
    from email.utils import formatdate
    return formatdate(t, usegmt=True)


@pytest.mark.parametrize("kind", ["last-modified", "nginx-etag"])
def test_a_remote_chunk_stamped_within_the_racy_window_is_not_summed_and_an_old_one_is(tmp_path, x, kind):
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))

    def stamp(age):
        t = int(time.time() - age)                             # whole seconds, as http.server and nginx give
        return _http_date(t) if kind == "last-modified" else f'"{t:x}-{1000:x}"'
    with mc.open_layer(get_reader(path), path, "X") as view:
        view.remote = True
        young = _remote_listing(path, lambda k: stamp(0.5))
        view.lister = lambda: young
        view._last = None
        with pytest.raises(mc.StoreChanging):
            mc.drain(mc.ensure(view))                          # a same-size rewrite in this second would be invisible
        assert mc._load(mc.file_path(view)) is None or not any(b["done"] for b in mc._load(mc.file_path(view)).meta["blocks"])
        old = _remote_listing(path, lambda k: stamp(600))
        view.lister = lambda: old
        view._last = None
        ref = mc.drain(mc.ensure(view))[1]
    n, mean, sd, *_ = truth(x)
    np.testing.assert_allclose(ref.sd, sd, rtol=1e-12, atol=1e-13)


def test_a_stamp_that_is_not_a_time_gives_no_age_and_a_content_hash_is_not_taken_for_one():
    assert mc._stamp_time("Sat, 29 Nov 2026 10:00:00 GMT") is not None
    then = int(time.time()) - 100
    assert mc._stamp_time('"%x-%x"' % (then, 4096)) == then
    assert mc._stamp_time('W/"%x-%x"' % (then, 4096)) == then
    assert mc._stamp_time('"d41d8cd98f00b204e9800998ecf8427e"') is None            # an MD5 (S3's ETag)
    assert mc._stamp_time('"d41d8cd98f00b204e9800998ecf8427e-12"') is None         # a multipart S3 ETag
    assert mc._stamp_time("") is None and mc._stamp_time("etag-a") is None
    assert mc._stamp_time('"%x-%x"' % (5, 4096)) is None                            # not a plausible time
