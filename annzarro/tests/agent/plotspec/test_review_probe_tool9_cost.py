"""Review probes, tool round 9, area C (local only): cost, cache and freshness of the names a check reads (ruling J4b-r2, bound: one cold
plot_spec without Values on a stored set at 3,000,000 names adds < 600 MB peak RSS, names read included, and redacts in < 2 s).

``test_cold_rss_*``: a store is BUILT in a subprocess (so a zarr format 3 store can be written under ANNZARRO_TEST_ZARR_FORMAT=3) and measured in
a fresh child by the round 8 probe's ``_child`` (peak RSS = VmHWM after /proc/self/clear_refs, less VmRSS before the cold call). Synthetic names."""
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import warnings

import pytest

from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec import test_review_probe_tool8_cost as probe8
from annzarro.tests.agent.plotspec.test_review_probe_tool8_cost import NEW, _doc, _rename_cell_42, _stats, _uncompressed_store, reads  # noqa: F401

N = probe8.N
MB_BOUND = 600
S_BOUND = 2.0
ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))


# ------------------------------------------------------------------------------------------------ store builder (subprocess)

def _gen(kind):
    if kind == "many_heads":
        return probe8._names("many_heads")
    rng = random.Random(20261217)                       # chosen
    names = set()
    while len(names) < N:
        i = len(names)
        if kind == "len20_40":
            names.add("".join(rng.choices(ALPHABET, k=20 + i % 21)))
        elif kind == "len60_104":
            names.add("".join(rng.choices(ALPHABET, k=60 + i % 45)))
        elif kind == "unique10":
            names.add("".join(rng.choices(ALPHABET, k=10)))
        elif kind == "sample_barcode":
            names.add(f"SAMPLE{rng.randrange(100):02d}_PATIENT{rng.randrange(100):02d}_" + "".join(rng.choices("ACGT", k=16)) + "-1")
        else:
            raise ValueError(kind)
    ordered = sorted(names)
    return names, (ordered[N // 3], ordered[2 * N // 3])


def _build(arg):
    import logging
    import numpy as np
    logging.disable(logging.CRITICAL)
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    a = json.loads(arg)
    base = a["dir"]
    names, planted = _gen(a["names"])
    lengths = sorted({len(n) for n in names})
    avg = sum(map(len, names)) / len(names)
    small = os.path.join(base, "small", "plot.zarr")
    if zarr_compat.NEW_FORMAT == 3:                  # the fixture is format 2: convert it (what the suite's conftest does for the session)
        from annzarro.tests.utils.make_fixture_zarr_v3 import convert
        v2 = store_module.make_store(os.path.join(base, "small_v2", "plot.zarr"))
        os.makedirs(os.path.dirname(small))
        convert(v2, small)
    else:
        store_module.make_store(small)
    store_module.store_set(small, _doc(("cell_0042", "group_a")))
    big = os.path.join(base, "big", "plot.zarr")
    os.makedirs(os.path.dirname(big))
    shutil.copytree(small, big)
    root = zarr_compat.open_group(big, mode="r+")
    del root["obs"]["_index"]
    ordered = sorted(names)
    del names
    chunks = (a["chunks"],) if a["chunks"] else None
    if a["dtype"] == "U":
        arr = np.array(ordered, dtype="U")
        kw = {} if chunks is None else {"chunks": chunks}
        node = zarr_compat.new_array(root["obs"], "_index", data=arr, **kw) if not zarr_compat.ZARR_V3 else root["obs"].create_array("_index", data=arr, **kw)
        del arr
    else:
        kw = {} if a["compressor"] == "default" else {"compressor": None}
        node = zarr_compat.write_strings(root["obs"], "_index", ordered, chunks=chunks, **kw)
    _enc(node, "string-array", "0.2.0")
    zarr_compat.consolidate(big)
    store_module.store_set(big, _doc(planted))
    idx = os.path.join(big, "obs", "_index")
    meta = {}
    for f in (".zarray", "zarr.json"):
        if os.path.exists(os.path.join(idx, f)):
            m = json.load(open(os.path.join(idx, f)))
            meta = {"format": m.get("zarr_format"), "chunks": m.get("chunks") or m.get("chunk_grid"), "dtype": m.get("dtype") or m.get("data_type"),
                    "compressor": m.get("compressor") or m.get("codecs"), "filters": m.get("filters")}
    files = sum(len(fs) for _, _, fs in os.walk(idx))
    print("RESULT " + json.dumps({"small": small, "big": big, "planted": list(planted), "lengths": len(lengths), "min_len": lengths[0],
                                  "max_len": lengths[-1], "avg_len": round(avg, 1), "meta": meta, "index_files": files}), flush=True)


def _run(code, args, env_extra=None, timeout=2400):
    env = dict(os.environ)
    env["PYTHONPATH"] = _root() + os.pathsep + env.get("PYTHONPATH", "")
    env.pop("ANNZARRO_STORE_CACHE", None)
    env.update(env_extra or {})
    p = subprocess.run([sys.executable, "-c", code, json.dumps(args)], capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env)
    line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
    assert line is not None, f"subprocess rc={p.returncode}\n{p.stdout[-3000:]}\n{p.stderr[-6000:]}"
    return json.loads(line[len("RESULT "):])


def _build_store(tmp, names, chunks=None, compressor="default", dtype="vlen", fmt=2):
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool9_cost import _build; _build(sys.argv[1])"
    env = {"ANNZARRO_TEST_ZARR_FORMAT": "3"} if fmt == 3 else {"ANNZARRO_TEST_ZARR_FORMAT": "2"}
    return _run(code, {"dir": str(tmp), "names": names, "chunks": chunks, "compressor": compressor, "dtype": dtype}, env)


def _measure(built):
    return probe8._run_child({"mode": "rss", "small": built["small"], "big": [built["big"]], "planted": built["planted"]})


def _line(case, built, run):
    return (f"tool9-cost {case}: names {built['lengths']} lengths {built['min_len']}-{built['max_len']} avg {built['avg_len']}; index {built['meta']} "
            f"files {built['index_files']}; read {run['cold_parts_s']['read']:.2f} s, redaction {run['cold_redaction_s']:.2f} s, cold {run['cold_s']:.2f} s, "
            f"peak added {run['peak_added_mb']:.0f} MB (margin {MB_BOUND - run['peak_added_mb']:.0f}), base {run['base_rss_mb']:.0f} MB, "
            f"retained {run['retained_after_1_mb']:.0f} MB, reset_hwm {run['reset_hwm']}, heads {run['heads_per_entry']}, kept {run['cached_set_sizes']}, "
            f"names_set_mb {[round(x) for x in run['names_set_bytes_mb']]}, parts {json.dumps({k: round(v, 2) for k, v in run['cold_parts_s'].items()})}")


CASES = {                                       # names, chunks, compressor, dtype, zarr format
    "many_heads_default": ("many_heads", None, "default", "vlen", 2),
    "many_heads_one_chunk": ("many_heads", 3_000_000, "default", "vlen", 2),
    "many_heads_chunk_1m": ("many_heads", 1_000_000, "default", "vlen", 2),
    "many_heads_chunk_65536": ("many_heads", 65_536, "default", "vlen", 2),
    "many_heads_chunk_10000": ("many_heads", 10_000, "default", "vlen", 2),
    "many_heads_65536_uncompressed": ("many_heads", 65_536, "none", "vlen", 2),
    "many_heads_v3_default": ("many_heads", None, "default", "vlen", 3),
    "many_heads_v3_chunk_1m": ("many_heads", 1_000_000, "default", "vlen", 3),
    "many_heads_fixed_width_U_65536": ("many_heads", 65_536, "default", "U", 2),
    "len20_40_default": ("len20_40", None, "default", "vlen", 2),
    "len60_104_default": ("len60_104", None, "default", "vlen", 2),
    "unique10_default": ("unique10", None, "default", "vlen", 2),
    "sample_barcode_default": ("sample_barcode", None, "default", "vlen", 2),
    "sample_barcode_chunk_1m": ("sample_barcode", 1_000_000, "default", "vlen", 2),
}


@pytest.mark.parametrize("case", list(CASES))
def test_cold_rss_case(case, tmp_path_factory):
    names, chunks, comp, dtype, fmt = CASES[case]
    if fmt == 3:
        from annzarro.tests import zarr_compat
        if not zarr_compat.ZARR_V3:
            pytest.skip("a format 3 store needs zarr 3 to be written")
    built = _build_store(tmp_path_factory.mktemp("t9_" + case), names, chunks, comp, dtype, fmt)
    run = _measure(built)
    msg = _line(case, built, run)
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert run["cached_set_sizes"].count(N) >= 1 or run["cold_parts_s"]["read"] > 0, f"precondition: names read | {msg}"
    assert not run["leaked"], f"a planted name stands in the answer | {msg}"
    assert run["cold_redaction_s"] < S_BOUND, f"redaction {run['cold_redaction_s']:.2f} s | {msg}"
    assert run["peak_added_mb"] < MB_BOUND, f"peak added {run['peak_added_mb']:.0f} MB over {MB_BOUND} | {msg}"


def test_cold_rss_many_heads_repeated_five_times(tmp_path_factory):
    built = _build_store(tmp_path_factory.mktemp("t9_rep"), "many_heads")
    runs = [_measure(built) for _ in range(5)]
    peaks = [round(r["peak_added_mb"]) for r in runs]
    reds = [round(r["cold_redaction_s"], 2) for r in runs]
    msg = f"tool9-cost repeat5 many_heads default: peaks {peaks} MB, redaction {reds} s, read {[round(r['cold_parts_s']['read'], 2) for r in runs]} s | " + _line("rep0", built, runs[0])
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert max(peaks) < MB_BOUND and max(reds) < S_BOUND, msg


# ------------------------------------------------------------------------------------------------ the budget shared with the search indices

@pytest.fixture
def clean():
    from annzarro.agent import names_cache
    from annzarro.core import name_index
    names_cache.clear()
    name_index.clear()
    name_index.configure(None, None)
    yield
    names_cache.clear()
    name_index.clear()
    name_index.configure(None, None)


def _stored(tmp_path, k):
    s = store_module.make_store(tmp_path / f"s{k}" / "plot.zarr")
    store_module.store_set(s, _doc(("cell_0042", "group_a")))
    return str(s)


def test_a_search_index_built_after_the_names_fill_the_budget_keeps_the_total_within_it(tmp_path, clean):
    from annzarro.agent import names_cache
    from annzarro.agent.check import check_panel_set
    from annzarro.core import name_index
    from annzarro.core.name_index import NameIndex
    from annzarro.tests.core.test_name_index_budget import _source
    budget_mb = 3.0                                  # chosen: two 9,000-name sets fit, three do not
    name_index.configure(budget_mb=budget_mb)
    for k in range(3):
        check_panel_set(_stored(tmp_path, k), "dataset:stored", values=False)
    names_b = names_cache.nbytes()
    one = NameIndex([f"cell_{i:06d}" for i in range(20_000)]).nbytes()
    count = int(20_000 * 0.7 * name_index.budget_bytes() / one)     # an index of ~70% of the budget
    names = [f"cell_{i:07d}" for i in range(count)]
    other = tmp_path / "other.zarr"
    other.mkdir()
    name_index.get_index(str(other), "cells", lambda: _source(names, size=5000, raw=True))
    total, budget = name_index.cached_bytes(), name_index.budget_bytes()
    msg = (f"tool9-budget: budget {budget / 2**20:.2f} MB; names kept {names_b / 2**20:.2f} MB ({len(names_cache._entries)} sets) before; "
           f"after the index: indices {name_index.indices_bytes() / 2**20:.2f} MB + names {names_cache.nbytes() / 2**20:.2f} MB = {total / 2**20:.2f} MB")
    warnings.warn(msg, stacklevel=1)
    assert names_b > 0.5 * budget, f"precondition: the names fill the budget | {msg}"
    assert total <= budget, f"cached_bytes over the budget by {(total - budget) / 2**20:.2f} MB | {msg}"


def test_a_set_over_the_budget_is_read_for_each_call_not_kept_and_still_redacted(tmp_path, clean, reads):
    from annzarro.agent import names_cache
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.core import name_index
    name_index.configure(budget_mb=0.5)
    s = _stored(tmp_path, 0)
    texts = [json.dumps(plot_spec(s, "dataset:stored", values=False), ensure_ascii=False) for _ in range(2)]
    warnings.warn(f"tool9-over-budget: reads {reads.count('cells')} of 2 calls, kept {names_cache.nbytes()} bytes", stacklevel=1)
    assert reads.count("cells") == 2 and names_cache.nbytes() == 0
    assert all("cell_0042" not in t for t in texts)


def test_reset_all_clears_the_names_and_the_health_bytes_count_them(tmp_path, clean):
    from annzarro.agent import names_cache
    from annzarro.agent.check import check_panel_set
    from annzarro.core import name_index
    from annzarro.server import cache_reset
    check_panel_set(_stored(tmp_path, 0), "dataset:stored", values=False)
    held = names_cache.nbytes()
    assert held > 0 and name_index.cached_bytes() >= held
    cache_reset.reset_all()
    assert names_cache.nbytes() == 0 and not names_cache._entries


# ------------------------------------------------------------------------------------------------ single flight

def _threads(target, k):
    ts = [threading.Thread(target=target, daemon=True) for _ in range(k)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    return [t for t in ts if t.is_alive()]


def test_k_concurrent_misses_on_one_store_read_once(tmp_path, clean):
    from annzarro.agent import names_cache
    s = _stored(tmp_path, 0)
    calls, got, gate = [], [], threading.Event()
    barrier = threading.Barrier(8)

    def read():
        calls.append(1)
        gate.wait(2)
        return {"a_name_1", "a_name_2"}
    read.expected = 2

    def one():
        barrier.wait()
        got.append(names_cache.names_of(s, "cells", read))
    threading.Timer(0.5, gate.set).start()
    alive = _threads(one, 8)
    assert not alive
    assert len(calls) == 1, f"8 concurrent misses read {len(calls)} times"
    assert len({id(g) for g in got}) == 1


def test_concurrent_misses_on_two_stores_hold_no_more_than_the_budget(tmp_path, clean):
    """Budget for one set; two cold reads of two stores at once: each makes room against the kept sets only, so both run and both sets are in
    memory together (in flight) beside the budget."""
    from annzarro.agent import names_cache
    from annzarro.core import name_index
    size = 20_000
    name_index.configure(budget_mb=1.5 * size * names_cache.PER_NAME / 2 ** 20)
    a, b = _stored(tmp_path, 0), _stored(tmp_path, 1)
    lock, state = threading.Lock(), {"now": 0, "max": 0}
    both = threading.Barrier(2, timeout=3)

    def reader(tag):
        def read():
            with lock:
                state["now"] += 1
                state["max"] = max(state["max"], state["now"])
            try:
                both.wait()
            except threading.BrokenBarrierError:
                pass
            with lock:
                state["now"] -= 1
            return {f"{tag}_{i:06d}" for i in range(size)}
        read.expected = size
        return read
    out = {}
    ts = [threading.Thread(target=lambda p=p, t=t: out.__setitem__(t, names_cache.names_of(p, "cells", reader(t)))) for p, t in ((a, "a"), (b, "b"))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    msg = (f"tool9-two-stores: reads at once {state['max']}, kept {len(names_cache._entries)} sets {names_cache.nbytes() / 2**20:.2f} MB, "
           f"budget {name_index.budget_bytes() / 2**20:.2f} MB")
    warnings.warn(msg, stacklevel=1)
    assert len(out) == 2
    assert names_cache.nbytes() <= name_index.budget_bytes(), msg
    assert state["max"] == 1, f"two sets read at once while the budget holds one | {msg}"


def test_a_failing_read_is_not_rerun_by_each_waiter(tmp_path, clean):
    from annzarro.agent import names_cache
    s = _stored(tmp_path, 0)
    calls, errors = [], []
    barrier = threading.Barrier(4)

    def read():
        calls.append(time.perf_counter())
        time.sleep(0.3)
        raise RuntimeError("cannot read")
    read.expected = 2

    def one():
        barrier.wait()
        try:
            names_cache.names_of(s, "cells", read)
        except RuntimeError as e:
            errors.append(e)
    start = time.perf_counter()
    alive = _threads(one, 4)
    took = time.perf_counter() - start
    msg = f"tool9-fail: 4 waiters, reads {len(calls)}, errors {len(errors)}, {took:.2f} s"
    warnings.warn(msg, stacklevel=1)
    assert not alive, f"a waiter hangs | {msg}"
    assert len(errors) == 4, msg
    assert len(calls) == 1, f"each waiter ran the failing read again, one after another | {msg}"


# ------------------------------------------------------------------------------------------------ freshness variants

def _check_text(store):
    from annzarro.agent.check import check_panel_set
    return json.dumps(check_panel_set(store, "dataset:stored", values=False).as_dict(), ensure_ascii=False)


def _new_chunk_bytes(store, tmp_path):
    """The obs/_index files of ``store`` after cell 42 is renamed NEW, from a renamed copy."""
    copy = str(tmp_path / "copy.zarr")
    shutil.copytree(store, copy)
    _rename_cell_42(copy)
    idx = os.path.join(copy, "obs", "_index")
    return {f: open(os.path.join(idx, f), "rb").read() for f in os.listdir(idx) if not f.startswith(".")}


def test_a_chunk_renamed_over_the_old_one_with_times_restored_is_seen(tmp_path, reads):
    store = _uncompressed_store(tmp_path / "plot.zarr")
    assert NEW in _check_text(store)
    new = _new_chunk_bytes(store, tmp_path)
    before = _stats(store)
    idx = os.path.join(store, "obs", "_index")
    for f, data in new.items():
        tmp = os.path.join(idx, f + ".new")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, os.path.join(idx, f))
    for p, (at, mt, _) in before.items():
        if os.path.exists(p):
            os.utime(p, ns=(at, mt))
    assert NEW not in _check_text(store), f"rename-over: stale names; reads={reads}"


def _linked_store(tmp_path):
    """obs/_index's chunk files as symlinks to files elsewhere in the store (a deduplicating layout)."""
    store = _uncompressed_store(tmp_path / "plot.zarr")
    idx = os.path.join(store, "obs", "_index")
    blobs = os.path.join(store, "blobs")
    os.makedirs(blobs)
    for f in os.listdir(idx):
        if not f.startswith("."):
            os.replace(os.path.join(idx, f), os.path.join(blobs, f))
            os.symlink(os.path.join("..", "..", "blobs", f), os.path.join(idx, f))
    return store, blobs


def test_a_symlinked_chunk_rewritten_in_place_is_seen(tmp_path, reads):
    """The chunk file is a link; its target is rewritten in place (no times restored, no refresh). The signature stats the link, not the file."""
    from annzarro.agent import names_cache
    store, blobs = _linked_store(tmp_path)
    first = _check_text(store)
    assert any(len(e[1]) == store_module.N_OBS for e in names_cache._entries.values()), "precondition: the names were read through the links"
    assert NEW in first
    new = _new_chunk_bytes(store, tmp_path)
    for f, data in new.items():
        with open(os.path.join(blobs, f), "r+b") as fh:
            fh.write(data)
            fh.truncate()
    assert NEW not in _check_text(store), f"in-place write behind a link: stale names; reads={reads}"


def test_a_symlinked_chunk_retargeted_is_seen(tmp_path, reads):
    store, blobs = _linked_store(tmp_path)
    assert NEW in _check_text(store)
    new = _new_chunk_bytes(store, tmp_path)
    idx = os.path.join(store, "obs", "_index")
    for f, data in new.items():
        with open(os.path.join(blobs, f + ".v2"), "wb") as fh:
            fh.write(data)
        tmp = os.path.join(idx, f + ".tmp")
        os.symlink(os.path.join("..", "..", "blobs", f + ".v2"), tmp)
        os.replace(tmp, os.path.join(idx, f))
    assert NEW not in _check_text(store), f"retargeted link: stale names; reads={reads}"


@pytest.mark.xfail(reason="review item 9: a malformed store (index grown under stale consolidated metadata); the whole server sees the old length too, "
                          "so this is informational, not an acceptance test", strict=False)
@pytest.mark.parametrize("chunked", [False, True])
def test_an_index_grown_in_place_with_stale_consolidated_metadata(chunked, tmp_path, reads, monkeypatch):
    """obs/_index grown by one name (NEW) through zarr, the consolidated metadata not rewritten: the reader opens the store consolidated."""
    from annzarro.agent import names_cache
    from annzarro.tests import zarr_compat
    if chunked:
        monkeypatch.setattr(names_cache, "CHUNKED_FROM", 0)
    store = _uncompressed_store(tmp_path / "plot.zarr")
    assert NEW in _check_text(store)
    import zarr
    arr = zarr.open_array(os.path.join(store, "obs", "_index"), mode="r+", **({"zarr_format": 2} if zarr_compat.ZARR_V3 else {}))
    arr.resize((store_module.N_OBS + 1,))
    arr[store_module.N_OBS] = NEW
    kept = [len(e[1]) for e in names_cache._entries.values()]
    text = _check_text(store)
    kept2 = [len(e[1]) for e in names_cache._entries.values()]
    warnings.warn(f"tool9-grown chunked={chunked}: kept sizes before {kept} after {kept2}; NEW in answer: {NEW in text}", stacklevel=1)
    assert NEW not in text, f"grown index (stale consolidated): NEW stands in the answer; kept {kept2}; reads={reads}"


def test_signature_walk_on_fh_fast_at_max_files(reads):
    """The per-call signature walk at MAX_FILES files on the shared file system (the shipped number: 120 to 309 ms)."""
    from annzarro.agent import names_cache
    base_dir = os.environ.get("TOOL9_FAST_DIR", "/fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100/wt-rev-tool9-c/.probe-sig")
    if not os.path.isdir(os.path.dirname(base_dir)):
        pytest.skip("no shared folder")
    where = os.path.join(base_dir, f"j{os.environ.get('SLURM_JOB_ID', 'x')}")
    shutil.rmtree(where, ignore_errors=True)
    try:
        os.makedirs(where)
        store = _uncompressed_store(os.path.join(where, "plot.zarr"))
        count = sum(len(fs) for _, _, fs in os.walk(os.path.join(store, "obs")))
        probe8._pad(store, names_cache.MAX_FILES - count)
        times = []
        for _ in range(8):
            s = time.perf_counter()
            sig = names_cache.signature(store, "cells")
            times.append(time.perf_counter() - s)
        assert sig is not None
        msg = f"tool9-sig /fh/fast: {names_cache.MAX_FILES} files: per call {sorted(round(t * 1e3) for t in times)} ms"
        print("\n" + msg)
        warnings.warn(msg, stacklevel=1)
    finally:
        shutil.rmtree(where, ignore_errors=True)
