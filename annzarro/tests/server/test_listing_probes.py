"""
The prober behind the dataset listings (server/listing_probes.py): a folder's stores are opened in
parallel, h5ad files do not take the zarr pool, two requests for one store share one open, and the
answers keep the order of the names. The slow file system is a probe that waits on a barrier or an
event; nothing in production code knows about the tests.
"""
import os
import shutil
import threading
import time

import pytest

from annzarro import core
from annzarro.core import zarr_reader
from annzarro.core.zarr_reader import ZarrFormatError
from annzarro.server.core import create_app
from annzarro.server.routes import data_routes

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")


def _app(tmp_path, **extra):
    config = {"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
              "log_file": str(tmp_path / "test.log"), "user_file": str(tmp_path / "users.json"),
              "secret_key": "test-only-secret"}
    config.update(extra)
    return create_app(config)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(data_routes, "_LISTING_RETRY_DELAY_S", 0, raising=False)
    data_routes._LISTING_PROBE_CACHE.clear()
    data_routes._LISTING_PROBE_FAILURES.clear()
    yield
    data_routes._LISTING_PROBE_CACHE.clear()
    data_routes._LISTING_PROBE_FAILURES.clear()


def _stores(tmp_path, n, prefix="s"):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    for i in range(n):
        shutil.copytree(FIXTURE, data / f"{prefix}{i:02d}.zarr")
    return data


def _until(condition, seconds=10):
    """Wait on a condition, never on a fixed time."""
    deadline = time.monotonic() + seconds
    gate = threading.Event()
    while time.monotonic() < deadline:
        if condition():
            return True
        gate.wait(0.01)
    return condition()


def _listing(client, **args):
    return client.get("/api/v1/datasets/folder", query_string=args)


def test_probes_run_in_parallel(tmp_path, monkeypatch):
    _stores(tmp_path, 8)
    barrier = threading.Barrier(4, timeout=5)
    real = zarr_reader.get_basic_counts

    def waits_for_three_others(path):
        barrier.wait()          # passed only when 4 probes are inside at once
        return real(path)

    monkeypatch.setattr(zarr_reader, "get_basic_counts", waits_for_three_others)
    body = _listing(_app(tmp_path).test_client()).get_json()
    assert [e["cells"] for e in body["entries"]] == [200] * 8


def test_one_thread_reads_one_after_another(tmp_path, monkeypatch):
    _stores(tmp_path, 3)
    running, peak, lock = [0], [0], threading.Lock()
    real = zarr_reader.get_basic_counts

    def counted(path):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        try:
            return real(path)
        finally:
            with lock:
                running[0] -= 1

    monkeypatch.setattr(zarr_reader, "get_basic_counts", counted)
    body = _listing(_app(tmp_path, listing_probe_threads=1).test_client()).get_json()
    assert [e["cells"] for e in body["entries"]] == [200] * 3 and peak[0] == 1


def test_h5ad_probes_do_not_take_the_pool(tmp_path, monkeypatch):
    data = _stores(tmp_path, 4, prefix="z")
    for i in range(8):
        (data / f"h{i}.h5ad").write_bytes(b"x")
    release = threading.Event()

    class Reader:
        def get_metadata(self, path):
            release.wait(10)
            return {"shape": (5, 6)}

    monkeypatch.setattr(core, "get_reader", lambda path: Reader())
    zarr_paths = [str(data / f"z{i:02d}.zarr") for i in range(4)]
    answer = {}
    app = _app(tmp_path)
    worker = threading.Thread(target=lambda: answer.update(body=_listing(app.test_client()).get_json()))
    worker.start()
    try:
        # the zarr stores are counted while every h5ad probe is still waiting
        assert _until(lambda: all(p in data_routes._LISTING_PROBE_CACHE for p in zarr_paths))
    finally:
        release.set()
        worker.join(10)
    cells = {e["name"]: e["cells"] for e in answer["body"]["entries"]}
    assert cells["z00.zarr"] == 200 and cells["h0.h5ad"] == 5


def test_single_flight(tmp_path):
    entry = str(_stores(tmp_path, 1) / "s00.zarr")
    calls, release = [], threading.Event()

    def probe(path):
        calls.append(path)
        release.wait(10)
        return (7, 8)

    results = []
    threads = [threading.Thread(target=lambda: results.append(data_routes._probe_dataset_counts(entry, probe)))
               for _ in range(2)]
    for t in threads:
        t.start()
    assert _until(lambda: len(calls) >= 1)
    threading.Event().wait(0.1)         # the second caller has had every chance to start its own open
    release.set()
    for t in threads:
        t.join(10)
    assert results == [(7, 8), (7, 8)] and len(calls) == 1


def test_lookup_keeps_the_order_of_the_paths(tmp_path, monkeypatch):
    data = _stores(tmp_path, 3)
    paths = [str(data / f"s{i:02d}.zarr") for i in (2, 0, 1)]
    real = zarr_reader.get_basic_counts

    def slower_for_the_first(path):
        if path == paths[0]:
            threading.Event().wait(0.3)
        return real(path)

    monkeypatch.setattr(zarr_reader, "get_basic_counts", slower_for_the_first)
    body = _app(tmp_path).test_client().post("/api/v1/datasets/lookup", json={"paths": paths}).get_json()
    assert [r["path"] for r in body["results"]] == paths


# --- the probe results shared across worker processes (one small file per store) ---------------

def _probe_files():
    from annzarro.server import listing_probes
    return sorted(listing_probes.CACHE.folder().glob("*.json"))


def _count_opens(monkeypatch):
    calls = []
    real = zarr_reader.get_basic_counts

    def counted(path):
        calls.append(path)
        return real(path)

    monkeypatch.setattr(zarr_reader, "get_basic_counts", counted)
    return calls


def test_second_worker_reads_the_file(tmp_path, monkeypatch):
    from annzarro.server import listing_probes
    _stores(tmp_path, 8)
    client = _app(tmp_path).test_client()
    calls = _count_opens(monkeypatch)
    first = _listing(client).get_json()
    assert len(calls) == 8 and len(_probe_files()) == 8
    listing_probes.CACHE.forget_memory()         # another worker process: it shares the files, not the memory
    del calls[:]
    assert _listing(client).get_json()["entries"] == first["entries"]
    assert calls == []


def test_files_are_private(tmp_path):
    _stores(tmp_path, 1)
    old = os.umask(0o022)
    try:
        _listing(_app(tmp_path).test_client())
    finally:
        os.umask(old)
    files = _probe_files()
    assert len(files) == 1
    assert os.stat(files[0]).st_mode & 0o777 == 0o600
    assert os.stat(files[0].parent).st_mode & 0o777 == 0o700


def test_unwritable_cache_dir_still_lists(tmp_path, monkeypatch):
    from annzarro.server import listing_probes
    from annzarro.utils import paths
    _stores(tmp_path, 3)
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    monkeypatch.setattr(paths, "cache_dir", lambda: blocker / "cache")
    warnings = []      # create_app takes the annzarro loggers off the root handler caplog listens on
    monkeypatch.setattr(listing_probes.logger, "warning", lambda msg, *a: warnings.append(msg % a))
    listing_probes.CACHE._warned = False
    body = _listing(_app(tmp_path).test_client()).get_json()
    assert [e["cells"] for e in body["entries"]] == [200] * 3
    assert len([w for w in warnings if "kept in memory only" in w]) == 1


def test_failure_is_not_persisted(tmp_path, monkeypatch):
    from annzarro.server import listing_probes
    _stores(tmp_path, 1)
    real = zarr_reader.get_basic_counts
    state = {"fail": True}

    def flaky(path):
        if state["fail"]:
            raise OSError("stale file handle")
        return real(path)

    monkeypatch.setattr(zarr_reader, "get_basic_counts", flaky)
    client = _app(tmp_path).test_client()
    assert _listing(client).get_json()["entries"][0]["cells"] is None and _probe_files() == []
    state["fail"] = False
    listing_probes.CACHE.forget_memory()
    assert _listing(client).get_json()["entries"][0]["cells"] == 200


def test_rewritten_store_is_probed_again(tmp_path, monkeypatch):
    from annzarro.server import listing_probes
    data = _stores(tmp_path, 1)
    client = _app(tmp_path).test_client()
    _listing(client)
    listing_probes.CACHE.forget_memory()
    calls = _count_opens(monkeypatch)
    os.utime(data / "s00.zarr" / ".zattrs", ns=(1, 1))        # a writer touched the store
    _listing(client)
    assert len(calls) == 1


def test_a_store_in_an_unreadable_format_is_shared_too(tmp_path, monkeypatch):
    from annzarro.server import listing_probes
    _stores(tmp_path, 1)

    def too_new(path):
        raise ZarrFormatError("zarr format 9 is not readable here")

    monkeypatch.setattr(zarr_reader, "get_basic_counts", too_new)
    client = _app(tmp_path).test_client()
    first = _listing(client).get_json()["entries"][0]
    listing_probes.CACHE.forget_memory()
    calls = []
    monkeypatch.setattr(zarr_reader, "get_basic_counts", lambda p: calls.append(p))
    again = _listing(client).get_json()["entries"][0]
    assert first["error"] == again["error"] == "zarr format 9 is not readable here" and calls == []
