"""Review probes, tool round 8 (local only): the cost and the cache of the redaction without Values (ruling J4b-r2, major 3).

``test_cold_cost_*``: the whole cold path, names READ from a real zarr store of 3,000,000 cells (not injected), measured in a fresh child process
(peak RSS = VmHWM after a reset through /proc/self/clear_refs, minus VmRSS before the call; tracemalloc in a second child). Synthetic names only."""
import gc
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

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

N = int(os.environ.get("TOOL8_N", "3000000"))     # the env override is for a quick local try only
SECONDS_BOUND = 2.0
MEGABYTES_BOUND = 600
ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _doc(planted):
    doc = cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), "title": [planted[0]]}})
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": [planted[1]]}]}
    return doc


def _replace_index(store, names, compressor="default"):
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    root = zarr_compat.open_group(str(store), mode="r+")
    del root["obs"]["_index"]
    kw = {} if compressor == "default" else {"compressor": compressor}
    _enc(zarr_compat.write_strings(root["obs"], "_index", list(names), **kw), "string-array", "0.2.0")
    zarr_compat.consolidate(str(store))


def _names(scenario):
    if scenario == "sixty_lengths":
        from annzarro.tests.agent.plotspec.test_redact_scale import _barcode, synthetic_names
        names = synthetic_names(N)
        return names, (_barcode(min(1_234_567, N // 2)), next(n for n in sorted(names, key=len) if len(n) == 40))
    rng = random.Random(20261217)                       # chosen
    names = set()
    while len(names) < N:                               # 100 lengths (5..104), random heads: the head index is built, ~2.7M distinct heads
        names.add("".join(rng.choices(ALPHABET, k=5 + len(names) % 100)))
    ordered = sorted(names)
    return names, (ordered[N // 3], ordered[2 * N // 3])


# ------------------------------------------------------------------------------------------------ the child that measures

def _status():
    out = {}
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith(("VmRSS", "VmHWM")):
                k, v = line.split(":")
                out[k] = int(v.split()[0]) / 1024.0          # MB
    return out


def _reset_hwm():
    try:
        with open("/proc/self/clear_refs", "w") as f:
            f.write("5")
        return True
    except OSError:
        return False


def _child(arg):
    import logging
    import tracemalloc
    logging.disable(logging.CRITICAL)
    a = json.loads(arg)
    from annzarro.agent import names_cache as NC
    from annzarro.agent.plotspec import redact as R
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.core import names_gateway
    names_gateway.clock = time.process_time          # memory and the redaction are measured here: a busy machine must not end the read (test_names_read_ends.py has its limit)
    t = {"names_of": 0.0, "signature": 0.0, "read": 0.0, "stored_table": 0.0, "redactor": 0.0, "index": 0.0}

    def timed(key, f):
        def run(*x, **k):
            s = time.perf_counter()
            try:
                return f(*x, **k)
            finally:
                t[key] += time.perf_counter() - s
        return run
    names_of, sig, idx = NC.names_of, NC.signature, NC.index
    NC.signature = timed("signature", sig)
    NC.index = timed("index", idx)
    NC.names_of = lambda p, e, read: timed("names_of", names_of)(p, e, timed("read", read))
    R.stored_table = timed("stored_table", R.stored_table)
    make = R.redactor
    R.redactor = lambda *x, **k: timed("redactor", make(*x, **k))
    plot_spec(a["small"], "dataset:stored", values=False)
    plot_spec(a["small"], "dataset:stored", values=False)
    gc.collect()
    for k in t:
        t[k] = 0.0
    r = {"reset_hwm": _reset_hwm()}
    base = _status()["VmRSS"]
    r["base_rss_mb"] = base
    if a["mode"] == "trace":
        tracemalloc.start()
    s = time.perf_counter()
    answer = plot_spec(a["big"][0], "dataset:stored", values=False)
    r["cold_s"] = time.perf_counter() - s
    if a["mode"] == "trace":
        r["trace_peak_mb"] = tracemalloc.get_traced_memory()[1] / 2 ** 20
        tracemalloc.stop()
    r["cold_parts_s"] = dict(t)
    r["cold_redaction_s"] = t["stored_table"] + t["redactor"]
    text = json.dumps(answer, ensure_ascii=False)
    r["leaked"] = [p for p in a["planted"] if p in text]
    r["free_text_mode"] = "free text" in text                     # the answer says its free text is withheld (the names were unreadable)
    r["peak_added_mb"] = _status()["VmHWM"] - base
    del answer, text
    gc.collect()
    r["retained_after_1_mb"] = _status()["VmRSS"] - base
    if a["mode"] == "rss":
        for k in t:
            t[k] = 0.0
        s = time.perf_counter()
        plot_spec(a["big"][0], "dataset:stored", values=False)
        r["warm_s"] = time.perf_counter() - s
        r["warm_parts_s"] = dict(t)
        for i, path in enumerate(a["big"][1:], start=2):
            _reset_hwm()
            before = _status()["VmRSS"]
            s = time.perf_counter()
            plot_spec(path, "dataset:stored", values=False)
            r[f"cold_dataset_{i}_s"] = time.perf_counter() - s
            r[f"peak_added_dataset_{i}_mb"] = _status()["VmHWM"] - before
            gc.collect()
            r[f"retained_after_{i}_mb"] = _status()["VmRSS"] - base
        r["cache_entries"] = len(NC._entries)
        r["cached_set_sizes"] = [len(e[1]) for e in NC._entries.values()]
        heads = [e[2].heads for e in NC._entries.values() if e[2] is not None]
        r["heads_per_entry"] = [None if h is None else len(h) for h in heads]
        r["heads_bytes_per_entry_mb"] = [None if h is None else (sys.getsizeof(h) + sum(sys.getsizeof(x) for x in h)) / 2 ** 20 for h in heads]
        r["names_set_bytes_mb"] = [(e[1].nbytes() if hasattr(e[1], "nbytes") else sys.getsizeof(e[1]) + sum(sys.getsizeof(x) for x in e[1])) / 2 ** 20
                                   for e in NC._entries.values()]          # a NameSet (hashes) knows its size; a set of strings is summed
        r["set_kinds"] = [type(e[1]).__name__ for e in NC._entries.values()]
        r["name_index_slot_holds_a_set"] = R._NAME_INDEX is not None
    print("RESULT " + json.dumps(r), flush=True)


def _run_child(args, timeout=1500):
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool8_cost import _child; _child(sys.argv[1])"
    p = subprocess.run([sys.executable, "-c", code, json.dumps(args)], capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env)
    line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
    assert line is not None, f"child rc={p.returncode}\n{p.stdout[-3000:]}\n{p.stderr[-6000:]}"
    return json.loads(line[len("RESULT "):])


@pytest.mark.parametrize("scenario", ["sixty_lengths", "many_heads"])
def test_cold_cost_at_three_million_names_read_from_the_store(scenario, tmp_path_factory):
    base = tmp_path_factory.mktemp("tool8_cost_" + scenario)
    small = store_module.make_store(base / "small" / "plot.zarr")
    store_module.store_set(small, _doc(("cell_0042", "group_a")))
    names, planted = _names(scenario)
    assert len(names) == N
    lengths = len({len(n) for n in names})
    s = time.perf_counter()
    big = [str(base / f"big{i}" / "plot.zarr") for i in (1, 2, 3)]
    os.makedirs(os.path.dirname(big[0]))
    shutil.copytree(small, big[0])
    _replace_index(big[0], sorted(names))
    store_module.store_set(big[0], _doc(planted))
    for path in big[1:]:
        os.makedirs(os.path.dirname(path))
        shutil.copytree(big[0], path)
    build_s = time.perf_counter() - s
    obs_files = sum(len(fs) for _, _, fs in os.walk(os.path.join(big[0], "obs")))
    del names
    gc.collect()
    rss = _run_child({"mode": "rss", "small": str(small), "big": big, "planted": list(planted)})
    trace = _run_child({"mode": "trace", "small": str(small), "big": big[:1], "planted": list(planted)})
    report = {"scenario": scenario, "lengths": lengths, "store_build_s": round(build_s, 1), "obs_files": obs_files, "tmp": str(base), "rss": rss,
              "trace": trace}
    message = "tool8-cost: " + json.dumps(report)
    print("\n" + message)
    warnings.warn(message, stacklevel=1)
    bad = []
    # round 9: the cache is bounded by the name-index budget (bytes), not by two entries, so as many of the three sets as the budget holds are kept
    assert rss["cached_set_sizes"].count(N) >= 1, f"precondition: the cell names were read from the store and cached | {message}"
    assert rss["cold_parts_s"]["stored_table"] > 0, f"precondition: the stored-set path ran | {message}"
    if rss["leaked"] or trace["leaked"]:
        bad.append(f"leaked {rss['leaked']}")
    if rss["cold_redaction_s"] >= SECONDS_BOUND:
        bad.append(f"cold redaction {rss['cold_redaction_s']:.2f} s")
    if rss["peak_added_mb"] >= MEGABYTES_BOUND:
        bad.append(f"cold peak RSS added {rss['peak_added_mb']:.0f} MB")
    if trace["trace_peak_mb"] >= MEGABYTES_BOUND:
        bad.append(f"cold tracemalloc peak {trace['trace_peak_mb']:.0f} MB")
    assert not bad, f"{scenario}: " + "; ".join(bad) + " | " + message


# ------------------------------------------------------------------------------------------------ the cache (5b)

@pytest.fixture
def reads(monkeypatch):
    import annzarro.core as core_module
    from annzarro.agent import names_cache
    names_cache.clear()
    seen = []
    real = core_module.get_reader

    class Spy:
        def __init__(self, reader):
            self._reader = reader

        def __getattr__(self, name):
            return getattr(self._reader, name)

        def name_stream(self, path, entity):
            stream = self._reader.name_stream(path, entity)
            real_pieces = stream.pieces

            def pieces(budget=None):                                  # a read of the names begins when its pieces are asked for (the count alone is not one)
                seen.append(entity)
                return real_pieces(budget)
            stream.pieces = pieces
            return stream
    monkeypatch.setattr(core_module, "get_reader", lambda *a, **k: Spy(real(*a, **k)))
    yield seen
    names_cache.clear()


NEW = "cell_9999"                                   # same length as cell_0042, not a name of the fixture


def _uncompressed_store(path):
    store = store_module.make_store(path)
    names = [f"cell_{i:04d}" for i in range(store_module.N_OBS)]
    _replace_index(store, names, compressor=None)
    store_module.store_set(store, _doc((NEW, "group_a")))
    return str(store)


def _stats(root):
    out = {}
    for d, dirs, fs in os.walk(root):
        for x in [d] + [os.path.join(d, f) for f in fs]:
            st = os.stat(x)
            out[x] = (st.st_atime_ns, st.st_mtime_ns, st.st_size)
    return out


def _rename_cell_42(store):
    from annzarro.tests import zarr_compat
    root = zarr_compat.open_group(store, mode="r+")
    root["obs"]["_index"][42] = NEW


@pytest.mark.parametrize("how", ["no_refresh", "no_refresh_mtimes_restored", "refresh", "refresh_mtimes_restored"])
def test_a_name_written_in_place_is_seen(how, tmp_path, reads):
    """obs/_index rewritten in place (one name renamed, same length, uncompressed: same size). Without a refresh (freshness.bump) the reader's
    own cache keeps the old names whatever names_cache's file walk sees; mtimes put back with os.utime (cp -p / rsync -t) hide it from the walk too."""
    from annzarro.agent.check import check_panel_set
    from annzarro.core import freshness
    store = _uncompressed_store(tmp_path / "plot.zarr")
    first = json.dumps(check_panel_set(store, "dataset:stored", values=False).as_dict())
    assert NEW in first, "before: cell_9999 is not a cell name, so it stays"
    before = _stats(store)
    _rename_cell_42(store)
    after = _stats(store)
    changed = [p for p in after if p in before and before[p][2] != after[p][2]]
    assert not changed, f"precondition: same sizes, changed {changed}"
    if how.endswith("mtimes_restored"):
        for p, (at, mt, _) in sorted(before.items(), key=lambda kv: -len(kv[0])):
            if os.path.exists(p):
                os.utime(p, ns=(at, mt))
    if how.startswith("refresh"):
        freshness.bump(store)
    text = json.dumps(check_panel_set(store, "dataset:stored", values=False).as_dict())
    assert NEW not in text, f"{how}: stale names: {NEW} (now a cell name) stands in the answer; reads={reads}"


def test_a_symlink_swapped_to_another_store_reads_the_new_names(tmp_path, reads):
    from annzarro.agent.check import check_panel_set
    a = _uncompressed_store(tmp_path / "a" / "plot.zarr")
    b = _uncompressed_store(tmp_path / "b" / "plot.zarr")
    _rename_cell_42(b)
    link = str(tmp_path / "link.zarr")
    os.symlink(a, link)
    assert NEW in json.dumps(check_panel_set(link, "dataset:stored", values=False).as_dict())
    os.unlink(link)
    os.symlink(b, link)
    assert NEW not in json.dumps(check_panel_set(link, "dataset:stored", values=False).as_dict()), reads


def test_an_index_renamed_to_another_column_is_read_again(tmp_path, reads):
    """obs.attrs['_index'] switched to a new string column: obs/.zattrs (or obs/zarr.json) is under the walked axis."""
    from annzarro.agent.check import check_panel_set
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    store = _uncompressed_store(tmp_path / "plot.zarr")
    assert NEW in json.dumps(check_panel_set(store, "dataset:stored", values=False).as_dict())
    root = zarr_compat.open_group(store, mode="r+")
    other = [f"cell_{i:04d}" for i in range(store_module.N_OBS)]
    other[42] = NEW
    _enc(zarr_compat.write_strings(root["obs"], "barcode", other), "string-array", "0.2.0")
    root = zarr_compat.open_group(store, mode="r+")
    root["obs"].attrs["_index"] = "barcode"
    zarr_compat.consolidate(store)
    assert NEW not in json.dumps(check_panel_set(store, "dataset:stored", values=False).as_dict()), reads


def _pad(store, n):
    junk = os.path.join(store, "obs", "zz_unlisted")
    os.makedirs(junk, exist_ok=True)
    have = len(os.listdir(junk))
    for i in range(have, n):
        open(os.path.join(junk, f"f{i}"), "w").close()


def test_signature_walk_cost_and_the_fallback_past_max_files(tmp_path, reads):
    """The signature walks obs on EVERY call. Timed at ~MAX_FILES files; past it the names are read every call (the fallback, correct but
    uncached)."""
    from annzarro.agent import names_cache
    from annzarro.agent.check import check_panel_set
    store = _uncompressed_store(tmp_path / "plot.zarr")
    base = sum(len(fs) for _, _, fs in os.walk(os.path.join(store, "obs")))
    _pad(store, names_cache.MAX_FILES - base)
    times = []
    for _ in range(5):
        s = time.perf_counter()
        sig = names_cache.signature(store, "cells")
        times.append(time.perf_counter() - s)
    assert sig is not None and len(sig[1]) == names_cache.MAX_FILES
    check_panel_set(store, "dataset:stored", values=False)
    s = time.perf_counter()
    check_panel_set(store, "dataset:stored", values=False)
    warm_check = time.perf_counter() - s
    cached_reads = reads.count("cells")
    _pad(store, names_cache.MAX_FILES - base + 1)
    assert names_cache.signature(store, "cells") is None
    for _ in range(3):
        check_panel_set(store, "dataset:stored", values=False)
    message = (f"tool8-sig: {names_cache.MAX_FILES} files under obs ({tmp_path}): signature {min(times)*1e3:.0f}-{max(times)*1e3:.0f} ms per call; "
               f"warm check_panel_set {warm_check*1e3:.0f} ms; reads with cache {cached_reads} of 2 calls; past MAX_FILES {reads.count('cells') - cached_reads} of 3")
    print("\n" + message)
    warnings.warn(message, stacklevel=1)
    assert cached_reads == 1
    assert reads.count("cells") - cached_reads == 3


def test_concurrent_cold_checks_read_the_names_once(tmp_path, reads):
    """No single flight: K threads missing at once each read the whole axis (K x the names in memory at 3M)."""
    from annzarro.agent import names_cache
    from annzarro.agent.check import check_panel_set
    store = store_module.make_store(tmp_path / "plot.zarr")
    store_module.store_set(store, _doc(("cell_0042", "group_a")))
    names_cache.clear()
    barrier = threading.Barrier(4)
    errors = []

    def one():
        try:
            barrier.wait()
            check_panel_set(str(store), "dataset:stored", values=False).as_dict()
        except Exception as e:                       # pragma: no cover
            errors.append(e)
    threads = [threading.Thread(target=one) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors, errors
    warnings.warn(f"tool8-threads: 4 concurrent cold checks read the cell names {reads.count('cells')} times", stacklevel=1)
    assert reads.count("cells") == 1, f"4 concurrent cold checks read the names {reads.count('cells')} times"


# ------------------------------------------------------------------------------------------------ work per call (5c)

def test_work_per_plot_spec_and_per_check(tmp_path, reads, monkeypatch):
    from annzarro.agent import names_cache as NC
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.plotspec import redact as R
    from annzarro.agent.plotspec.answer import plot_spec
    store = store_module.make_store(tmp_path / "plot.zarr")
    store_module.store_set(store, _doc(("cell_0042", "group_a")))
    calls = {"names_of": 0, "signature": 0, "stored_table": 0, "redactor": 0, "_table": 0, "LengthIndex_big": 0, "facts_read": 0}

    def count(mod, name, key, pred=None):
        f = getattr(mod, name)

        def run(*a, **k):
            if pred is None or pred(*a, **k):
                calls[key] += 1
            return f(*a, **k)
        monkeypatch.setattr(mod, name, run)
    count(NC, "names_of", "names_of")
    count(NC, "signature", "signature")
    count(R, "stored_table", "stored_table")
    count(R, "redactor", "redactor")
    count(R, "_table", "_table")
    from annzarro.agent import check as C
    real_read = C.DatasetFacts.read.__func__
    monkeypatch.setattr(C.DatasetFacts, "read", classmethod(lambda cls, p: (calls.__setitem__("facts_read", calls["facts_read"] + 1), real_read(cls, p))[1]))
    init = R.LengthIndex.__init__

    def li(self, names):
        if len(names) >= 1000:
            calls["LengthIndex_big"] += 1
        init(self, names)
    monkeypatch.setattr(R.LengthIndex, "__init__", li)
    out = {}
    for label, run in (("plot_spec_cold", lambda: plot_spec(store, "dataset:stored", values=False)),
                       ("plot_spec_warm", lambda: plot_spec(store, "dataset:stored", values=False)),
                       ("check_and_3_as_dict", lambda: (lambda r: [r.as_dict() for _ in range(3)])(check_panel_set(store, "dataset:stored", values=False)))):
        for k in calls:
            calls[k] = 0
        n0 = len(reads)
        run()
        out[label] = dict(calls, names_reads=len(reads) - n0)
    message = "tool8-calls: " + json.dumps(out)
    print("\n" + message)
    warnings.warn(message, stacklevel=1)
    for label, c in out.items():
        assert c["stored_table"] == 1 and c["_table"] <= 1, (label, c)
        assert c["names_reads"] <= 1 and c["LengthIndex_big"] <= 1, (label, c)
