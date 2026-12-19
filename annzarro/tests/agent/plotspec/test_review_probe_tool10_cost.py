"""Review probes, tool round 10, area C (cost, read guard and fallback). Ruling J4b-r2 cost reading: one cold check of a stored set without Values on
a 3,000,000-cell store redacts in < 2 s (names read excluded) and adds < 600 MB peak RSS INCLUDING the names read, on EVERY store layout.

The layouts here are the ones the lane did not measure: a categorical or nullable-string index (no pieces: the whole-list read, allowed up to
the names' length: ``names_cache.whole_read_bytes`` under ``NAMES_READ_LIMIT``), zarr format 3 with gzip / crc32c codecs and highly compressible names (the footprint estimates
an unknown decompressed size as 4 x the file), zarr format 2 with a compressor the raw parser does not take (the through-zarr estimate of
the bytes a row of the old through-zarr path), and an .h5ad file. Each store is BUILT in a subprocess and measured in a fresh child by the round 8 harness
(``test_review_probe_tool8_cost._child``: VmHWM after clear_refs less VmRSS before the cold call). Synthetic names only.

A ``test_defect_*`` case asserts the bound and fails on 52d43c29c; ``test_layout_control`` cases hold it."""
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import warnings

import pytest

from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec import test_review_probe_tool8_cost as probe8
from annzarro.tests.agent.plotspec import test_review_probe_tool9_cost as nine

MB_BOUND = 600
SECONDS_BOUND = 2.0
ALPHABET = nine.ALPHABET


# ------------------------------------------------------------------------------------------------ names

def _gen10(kind, count):
    rng = random.Random(20261218)                       # chosen
    names = set()
    while len(names) < count:
        i = len(names)
        if kind == "rand82":                            # 60..104 characters, avg 82, random (incompressible but for the alphabet)
            names.add("".join(rng.choices(ALPHABET, k=60 + i % 45)))
        elif kind == "rand104":
            names.add("".join(rng.choices(ALPHABET, k=104)))
        elif kind == "comp82_var":                      # highly compressible: a sample prefix, a run, a counter; 72..92 characters, avg 82
            names.add(f"SAMPLE03_PATIENT12_{'X' * (45 + i % 21)}{i:08d}")
        elif kind == "comp104_fixed":
            names.add(f"SAMPLE03_PATIENT12_{'X' * 77}{i:08d}")
        elif kind == "comp82_fixed":
            names.add(f"SAMPLE03_PATIENT12_{'X' * 55}{i:08d}")
        else:
            raise ValueError(kind)
    ordered = sorted(names)
    return ordered, (ordered[count // 3], ordered[2 * count // 3])


def _codec(spec, fmt):
    import numcodecs
    if spec == "default":
        return None, False
    if spec == "none":
        return None, True
    if fmt == 2:
        return {"gzip": numcodecs.GZip(level=5), "zlib": numcodecs.Zlib(level=5)}[spec], True
    from zarr import codecs as zc
    return {"gzip": zc.GzipCodec(level=5), "crc32c_zstd": [zc.ZstdCodec(level=3), zc.Crc32cCodec()], "crc32c": [zc.Crc32cCodec()],
            "zstd": zc.ZstdCodec(level=3)}[spec], True


def _strings(group, name, values, chunks, spec, fmt):
    import numpy as np
    from annzarro.tests import zarr_compat
    codec, given = _codec(spec, fmt)
    if not given:
        return zarr_compat.write_strings(group, name, values, chunks=chunks)
    if not zarr_compat.ZARR_V3:                         # zarr 2: format 2 only, a numcodecs compressor
        return zarr_compat.write_strings(group, name, values, chunks=chunks, compressor=codec)
    arr = np.asarray(values, dtype=object)
    kw = {} if chunks is None else {"chunks": (chunks,)}
    out = group.create_array(name, shape=arr.shape, dtype=str, compressors=codec, **kw)
    out[...] = arr.astype(str)
    return out


def _build10(arg):
    import logging
    import numpy as np
    logging.disable(logging.CRITICAL)
    from annzarro.tests import zarr_compat
    from annzarro.tests.core.grouping_store import _enc
    a = json.loads(arg)
    base = a["dir"]
    names, planted = _gen10(a["names"], a["count"])
    lengths = sorted({len(n) for n in names})
    avg = sum(map(len, names)) / len(names)
    small = os.path.join(base, "small", "plot.zarr")
    if zarr_compat.NEW_FORMAT == 3:
        from annzarro.tests.utils.make_fixture_zarr_v3 import convert
        v2 = store_module.make_store(os.path.join(base, "small_v2", "plot.zarr"))
        os.makedirs(os.path.dirname(small))
        convert(v2, small)
    else:
        store_module.make_store(small)
    store_module.store_set(small, probe8._doc(("cell_0042", "group_a")))
    meta, files = {}, 0
    if a["index"] == "h5ad":
        import anndata
        import pandas as pd
        import scipy.sparse as sp
        big = os.path.join(base, "big", "plot.h5ad")
        os.makedirs(os.path.dirname(big))
        n = len(names)
        obs = pd.DataFrame({"population": pd.Categorical(["group_a", "group_b"] * (n // 2) + ["group_a"] * (n % 2))}, index=pd.Index(names))
        ad = anndata.AnnData(X=sp.csr_matrix((n, 40), dtype=np.float32), obs=obs,
                             var=pd.DataFrame(index=[f"gene_{i:02d}" for i in range(1, 41)]), obsm={"X_umap": np.zeros((n, 2), np.float32)})
        del obs
        ad.write_h5ad(big)
        del ad
        meta = {"format": "h5ad"}
    else:
        big = os.path.join(base, "big", "plot.zarr")
        os.makedirs(os.path.dirname(big))
        shutil.copytree(small, big)
        root = zarr_compat.open_group(big, mode="r+")
        del root["obs"]["_index"]
        fmt = zarr_compat.store_format(big)
        if a["index"] in ("categorical", "nullable"):
            # The counts of a store whose index is a group come from X (``store_details.counts_from_root``: a group has no shape), as in a real store: X has the
            # rows of the index. The copied fixture's X has 9,000, and the guard then takes the axis for a short one (the names are read whole, unguarded).
            del root["X"]
            x = zarr_compat.new_array(root, "X", shape=(len(names), 40), dtype="float32", chunks=(65536, 40))
            _enc(x, "array", "0.2.0")
        if a["index"] == "plain":
            node = _strings(root["obs"], "_index", names, a["chunks"], a["codec"], fmt)
            _enc(node, "string-array", "0.2.0")
        elif a["index"] == "categorical":
            g = _enc(root["obs"].create_group("_index"), "categorical", "0.2.0")
            g.attrs["ordered"] = False
            _enc(_strings(g, "categories", names, a["chunks"], a["codec"], fmt), "string-array", "0.2.0")
            _enc(zarr_compat.write_array(g, "codes", np.arange(len(names), dtype=np.int32)), "array", "0.2.0")
        elif a["index"] == "nullable":
            g = _enc(root["obs"].create_group("_index"), "nullable-string-array", "0.1.0")
            _strings(g, "values", names, a["chunks"], a["codec"], fmt)
            zarr_compat.write_array(g, "mask", np.zeros(len(names), dtype=bool))
        else:
            raise ValueError(a["index"])
        del names
        zarr_compat.consolidate(big)
        idx = os.path.join(big, "obs", "_index")
        for dirpath, _, fs in os.walk(idx):
            files += len(fs)
            for f in (".zarray", "zarr.json"):
                if f in fs and os.path.basename(dirpath) in ("_index", "categories", "values"):
                    m = json.load(open(os.path.join(dirpath, f)))
                    meta = {"format": m.get("zarr_format"), "chunks": m.get("chunks") or m.get("chunk_grid"),
                            "compressor": m.get("compressor") or m.get("codecs"), "filters": m.get("filters")}
        sizes = []
        for dirpath, _, fs in os.walk(idx):
            sizes += [os.path.getsize(os.path.join(dirpath, f)) for f in fs if not f.startswith(".") and f != "zarr.json"]
        meta["largest_file_mb"] = round(max(sizes) / 2 ** 20, 1) if sizes else 0
    store_module.store_set(big, probe8._doc(planted))
    print("RESULT " + json.dumps({"small": small, "big": big, "planted": list(planted), "lengths": len(lengths), "min_len": lengths[0],
                                  "max_len": lengths[-1], "avg_len": round(avg, 1), "meta": meta, "index_files": files}), flush=True)


def _footprint(arg):
    """In a fresh process: what the read of the store is up against (the length of its index itself, the hashes' peak, the limit). There is no estimate of the
    read any more: the guard is a running measure (``names_gateway.Budget``), so what it decided is the mode the run reports."""
    import logging
    logging.disable(logging.CRITICAL)
    a = json.loads(arg)
    from annzarro.agent import names_cache as NC
    from annzarro.core import get_reader
    reader = get_reader(a["big"])
    n = a["count"]
    print("RESULT " + json.dumps({"footprint_mb": None, "hashed_peak_mb": NC.hashed_peak(n) / 2 ** 20, "whole_mb": 0.0, "limit_mb": NC.NAMES_READ_LIMIT / 2 ** 20,
                                  "index_count": NC.axis_count(a["big"], "cells") if hasattr(NC, "axis_count") else None, "reader": type(reader).__name__}), flush=True)


def _build_store10(tmp, names, count, index="plain", chunks=None, codec="default", fmt=2):
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _build10; _build10(sys.argv[1])"
    env = {"ANNZARRO_TEST_ZARR_FORMAT": str(fmt)}
    return nine._run(code, {"dir": str(tmp), "names": names, "count": count, "index": index, "chunks": chunks, "codec": codec}, env)


def _estimate(built, count):
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _footprint; _footprint(sys.argv[1])"
    return nine._run(code, {"big": built["big"], "count": count})


# case: (names, count, index kind, chunks, codec, zarr format, the mode expected: "kept" = the names are read and redacted by name, "fallback" = free text withheld)
# The mode is what the running measure decides (names_cache.NAMES_READ_LIMIT 500 MB: the 600 MB bound less a margin), asserted so that a guard that turns
# every large store away, or one that lets a layout over the bound in, both fail. (Round 12: the modes follow the construction, not an estimate.)
DEFECTS = {
    "categorical_1p5m_82": ("rand82", 1_500_000, "categorical", None, "default", 2, "kept"),         # round 12: read slice by slice, 122 MB (it was refused by an estimate)
    "categorical_1p5m_104": ("rand104", 1_500_000, "categorical", None, "default", 2, "kept"),
    "h5ad_1p5m_104": ("rand104", 1_500_000, "h5ad", None, "default", 2, "kept"),
    "v2_gzip_one_chunk_2m_82": ("rand82", 2_000_000, "plain", 2_000_000, "gzip", 2, "fallback"),
    "v2_gzip_one_chunk_2m_104": ("rand104", 2_000_000, "plain", 2_000_000, "gzip", 2, "fallback"),
    "v3_gzip_one_chunk_comp104_fixed": ("comp104_fixed", 3_000_000, "plain", 3_000_000, "gzip", 3, "fallback"),
}
CONTROLS = {
    "nullable_1p5m_82": ("rand82", 1_500_000, "nullable", None, "default", 2, "kept"),
    "nullable_1p5m_104": ("rand104", 1_500_000, "nullable", None, "default", 2, "kept"),
    "h5ad_1p5m_82": ("rand82", 1_500_000, "h5ad", None, "default", 2, "kept"),
    "categorical_1m_82": ("rand82", 1_000_000, "categorical", None, "default", 2, "kept"),         # a read that fits the limit is made
    "nullable_1m_82": ("rand82", 1_000_000, "nullable", None, "default", 2, "kept"),
    "h5ad_1m_82": ("rand82", 1_000_000, "h5ad", None, "default", 2, "kept"),
    "v3_gzip_one_chunk_comp82_var": ("comp82_var", 3_000_000, "plain", 3_000_000, "gzip", 3, "fallback"),
    "v3_gzip_one_chunk_comp82_fixed": ("comp82_fixed", 3_000_000, "plain", 3_000_000, "gzip", 3, "fallback"),
    "v3_gzip_chunks_1m_comp82_var": ("comp82_var", 3_000_000, "plain", 1_000_000, "gzip", 3, "kept"),
    "v3_zstd_one_chunk_comp82_var": ("comp82_var", 3_000_000, "plain", 3_000_000, "zstd", 3, "kept"),
    "v3_crc32c_zstd_one_chunk_82": ("rand82", 3_000_000, "plain", 3_000_000, "crc32c_zstd", 3, "fallback"),
    "v3_crc32c_zstd_chunks_1m_82": ("rand82", 3_000_000, "plain", 1_000_000, "crc32c_zstd", 3, "kept"),
    "v3_crc32c_chunks_1m_82": ("rand82", 3_000_000, "plain", 1_000_000, "crc32c", 3, "kept"),
    "v3_crc32c_zstd_one_chunk_comp82_var": ("comp82_var", 3_000_000, "plain", 3_000_000, "crc32c_zstd", 3, "kept"),
    "v2_gzip_one_chunk_82": ("rand82", 3_000_000, "plain", 3_000_000, "gzip", 2, "fallback"),
    "v2_gzip_chunks_1m_82": ("rand82", 3_000_000, "plain", 1_000_000, "gzip", 2, "fallback"),        # round 12: a 1M-row chunk through zarr holds ~ 285 MB x 3 > what is left
    "v2_zlib_chunks_1m_104": ("rand104", 3_000_000, "plain", 1_000_000, "zlib", 2, "fallback"),
}


def _run_case(case, spec, tmp_path_factory):
    names, count, index, chunks, codec, fmt, expected = spec
    if fmt == 3:
        from annzarro.tests import zarr_compat
        if not zarr_compat.ZARR_V3:
            pytest.skip("a format 3 store needs zarr 3 to be written")
    built = _build_store10(tmp_path_factory.mktemp("t10_" + case), names, count, index, chunks, codec, fmt)
    est = _estimate(built, count)
    run = nine._measure(built)
    mode = "fallback" if run["free_text_mode"] else "kept"
    msg = (f"tool10-cost {case}: {count:,} names, {built['lengths']} lengths {built['min_len']}-{built['max_len']} avg {built['avg_len']}; "
           f"index {built['meta']}; hashed_peak {est['hashed_peak_mb']:.0f} MB, limit {est['limit_mb']:.0f} MB, index count {est['index_count']}; mode {mode}; names read {run['cold_parts_s']['read']:.2f} s, redaction {run['cold_redaction_s']:.2f} s, "
           f"cold {run['cold_s']:.2f} s, peak added {run['peak_added_mb']:.0f} MB, base {run['base_rss_mb']:.0f} MB, retained {run['retained_after_1_mb']:.0f} MB, "
           f"kept {run['cached_set_sizes']} {run.get('set_kinds')}")
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert not run["leaked"], f"a planted name stands in the answer | {msg}"
    assert mode == expected, f"expected {expected} | {msg}"
    assert run["cold_redaction_s"] < SECONDS_BOUND, f"redaction {run['cold_redaction_s']:.2f} s | {msg}"
    assert run["peak_added_mb"] < MB_BOUND, f"peak added {run['peak_added_mb']:.0f} MB over {MB_BOUND} | {msg}"


@pytest.mark.parametrize("case", list(DEFECTS) or [pytest.param("none", marks=pytest.mark.skip(reason="no defect case"))])
def test_defect_layout_holds_the_bound(case, tmp_path_factory):
    _run_case(case, DEFECTS[case], tmp_path_factory)


@pytest.mark.parametrize("case", list(CONTROLS))
def test_layout_control(case, tmp_path_factory):
    _run_case(case, CONTROLS[case], tmp_path_factory)


# ------------------------------------------------------------------------------------------------ two concurrent cold calls in one process

def _two(arg):
    """In a fresh process: one cold plot_spec of ``big[0]`` alone (peak), then (after the cache is cleared) cold calls of ``big[1]`` and ``big[2]``
    at once in two threads (peak of the process)."""
    import gc
    import logging
    logging.disable(logging.CRITICAL)
    a = json.loads(arg)
    from annzarro.agent import names_cache as NC
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.core import name_index
    plot_spec(a["small"], "dataset:stored", values=False)
    gc.collect()
    r = {"budget_mb": name_index.budget_bytes() / 2 ** 20}
    probe8._reset_hwm()
    base = probe8._status()["VmRSS"]
    out = plot_spec(a["big"][0], "dataset:stored", values=False)
    r["one_peak_mb"] = probe8._status()["VmHWM"] - base
    r["one_free_text"] = "free text" in json.dumps(out)
    del out
    NC.clear()
    gc.collect()
    probe8._reset_hwm()
    base = probe8._status()["VmRSS"]
    barrier = threading.Barrier(2)
    texts, reserved, reading = [], [], set()
    from annzarro.core import names_gateway as ng
    real_names = ng.Index.names

    def names(self, budget):                                     # who is reading names now
        reading.add(id(self))
        try:
            yield from real_names(self, budget)
        finally:
            reading.discard(id(self))
    ng.Index.names = names

    def one(p):
        barrier.wait()
        texts.append(json.dumps(plot_spec(p, "dataset:stored", values=False)))

    def watch():
        import time
        while len(texts) < 2:
            reserved.append(len(reading))
            time.sleep(0.01)
    ts = [threading.Thread(target=one, args=(p,)) for p in a["big"][1:3]]
    w = threading.Thread(target=watch, daemon=True)
    w.start()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    r["two_peak_mb"] = probe8._status()["VmHWM"] - base
    r["two_free_text"] = ["free text" in t for t in texts]
    r["leaked"] = [p for p in a["planted"] if any(p in t for t in texts)]
    r["max_reads_at_once"] = max(reserved) if reserved else None
    print("RESULT " + json.dumps(r), flush=True)


TWO = {
    "v2_one_chunk_54": ("many_heads", 3_000_000, "default", "vlen", 2),
    "v2_default_chunks_82": ("len60_104", None, "default", "vlen", 2),
}


@pytest.mark.parametrize("case", list(TWO))
def test_two_concurrent_cold_calls_on_two_stores(case, tmp_path_factory):
    names, chunks, comp, dtype, fmt = TWO[case]
    built = nine._build_store(tmp_path_factory.mktemp("t10two_" + case), names, chunks, comp, dtype, fmt)
    bigs = [built["big"]]
    for k in (2, 3):
        p = built["big"].replace(os.sep + "big" + os.sep, os.sep + f"big{k}" + os.sep)
        os.makedirs(os.path.dirname(p))
        shutil.copytree(built["big"], p)
        bigs.append(p)
    env = dict(os.environ)
    env["PYTHONPATH"] = nine._root() + os.pathsep + env.get("PYTHONPATH", "")
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _two; _two(sys.argv[1])"
    p = subprocess.run([sys.executable, "-c", code, json.dumps({"small": built["small"], "big": bigs, "planted": built["planted"]})],
                       capture_output=True, text=True, timeout=2400, env=env)
    line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
    assert line is not None, f"rc={p.returncode}\n{p.stdout[-3000:]}\n{p.stderr[-6000:]}"
    r = json.loads(line[len("RESULT "):])
    msg = f"tool10-two {case}: {json.dumps(r)}"
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert not r["leaked"], msg


# ------------------------------------------------------------------------------------------------ the free-text fallback: at least as strict as the names mode

from annzarro.tests.agent.plotspec import cases as cm  # noqa: E402
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import (REAL, _ctx, _drawn, _propose, _quiet, _render, store, world)  # noqa: E402,F401
from annzarro.tests.agent.plotspec.test_render_routes_shown import _propose_row, _told  # noqa: E402

OTHER = "cell_0043"                                   # a second name of the fixture store


def _rich_doc():
    """A stored set holding cell names of the dataset in a plot id, a title, a second title and the subset (typed to find), plus plain prose."""
    pid = f"cell-plot-{REAL}"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL} in the tumour margin"},
                             "cell-plot-b": {"id": "cell-plot-b", **cm.umap(), "title": f"{OTHER} neighbourhood (sample proj-x)"}},
                       subset={"where": [{"col": "_index", "op": "in", "values": [REAL, OTHER]}]})
    return doc, pid


def _leaves(obj, out):
    if isinstance(obj, str):
        out.add(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _leaves(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _leaves(v, out)
    return out


def _guard_cells(monkeypatch):
    """The real guard turns the cells away: an axis of 9,000 cells takes the chunked path (CHUNKED_FROM 5,000; the 40 genes stay below it and are
    read whole) and the limit (1 MB) is under any estimate. Stated: the 3M-name guarded store is replaced by this monkeypatch."""
    from annzarro.agent import names_cache
    names_cache.clear()
    monkeypatch.setattr(names_cache, "CHUNKED_FROM", 5000)
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 1 << 20)


def _world_routes(world, ref, pid):
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.server.agent import render_tools
    name = ref[len("dataset:"):]
    out = {"check_panel_set": json.dumps(check_panel_set(world.path, ref, values=False).as_dict(), ensure_ascii=False),
           "plot_spec": json.dumps(plot_spec(world.path, ref, values=False), ensure_ascii=False)}
    gid = world.agent()
    reply = _render(world, gid, name)
    out["render_reply"] = json.dumps(reply, ensure_ascii=False)
    out["get_render_queued"] = json.dumps(render_tools.get_render(world.app.config, world.user, world.grant(gid), reply["id"]), ensure_ascii=False)
    out["cancel_render"] = json.dumps(render_tools.cancel_render(world.app.config, world.user, world.grant(gid), reply["id"]), ensure_ascii=False)
    asked = {"where": [{"col": "_index", "op": "in", "values": [REAL, OTHER]}]}
    gid2, rid = _drawn(world, name, pid, subset={"requested": asked, "applied": asked})
    out["get_render_done"] = json.dumps(render_tools.get_render(world.app.config, world.user, world.grant(gid2), rid), ensure_ascii=False)
    out["wait_for_render"] = json.dumps(render_tools.wait_for_render(world.app.config, world.user, world.grant(gid2), rid, sleep=lambda s: None),
                                        ensure_ascii=False)
    return out


def _compare(doc, names_mode, fallback):
    """Strings of the document the names mode does not show (and the two cell names) that the fallback shows, per route."""
    leaves = {s for s in _leaves(doc, set()) if len(s) >= 6}
    worse = {}
    for route, text in fallback.items():
        hidden = {s for s in leaves | {REAL, OTHER} if s not in names_mode[route]}      # a route that is server state (the row's raw->shown map) holds raw ids in both
        shown = sorted(s for s in hidden if s in text)
        if shown:
            worse[route] = shown
    return worse


def test_fallback_is_at_least_as_strict_as_the_names_mode_on_every_render_route(world, monkeypatch):
    from annzarro.agent import names_cache
    doc, pid = _rich_doc()
    ref = store_module.store_set(world.path, doc)
    names_cache.clear()
    names_mode = _world_routes(world, ref, pid)
    _guard_cells(monkeypatch)
    fallback = _world_routes(world, ref, pid)
    notes = {r: ("free_text_withheld" in t or "free text" in t) for r, t in fallback.items()}
    msg = f"tool10-fallback routes: free-text note per route {notes}; names-mode note {[r for r, t in names_mode.items() if 'free_text_withheld' in t]}"
    warnings.warn(msg, stacklevel=1)
    assert "free_text_withheld" in fallback["check_panel_set"], f"precondition: the guard put the check in its free-text mode | {msg}"
    assert "free_text_withheld" not in names_mode["check_panel_set"], f"precondition: the names were read in the names mode | {msg}"
    worse = _compare(doc, names_mode, fallback)
    assert not worse, f"the fallback shows what the names mode withholds: {worse} | {msg}"


def test_fallback_is_at_least_as_strict_as_the_names_mode_on_propose_and_get_proposal(store, monkeypatch):
    from annzarro.agent import names_cache
    doc, pid = _rich_doc()
    asked = {"where": [{"col": "_index", "op": "in", "values": [REAL, OTHER]}]}

    def routes():
        store_module.store_set(store, doc)
        out = {"propose_view": json.dumps(_propose(store, monkeypatch, "stored"), ensure_ascii=False)}
        row = _propose_row(store, monkeypatch, doc)
        out["proposal_row_agent_view"] = json.dumps(row.get("agent_view"), ensure_ascii=False)
        out["get_proposal"] = json.dumps(_told(row, pid, {"requested": asked, "applied": asked, "n": 2, "n_total": 9000}), ensure_ascii=False)
        return out
    names_cache.clear()
    names_mode = routes()
    _guard_cells(monkeypatch)
    fallback = routes()
    msg = f"tool10-fallback proposals: fallback propose_view has the note: {'free_text_withheld' in fallback['propose_view']}"
    warnings.warn(msg, stacklevel=1)
    assert "free_text_withheld" in fallback["propose_view"], f"precondition: the guard put the check in its free-text mode | {msg}"
    worse = _compare(doc, names_mode, fallback)
    assert not worse, f"the fallback shows what the names mode withholds: {worse} | {msg}"


@pytest.mark.xfail(strict=False, reason="recorded, not fixed (round 11 minor 6): the note words the 3,000,000 cap for a store the guard turned away at fewer cells; nothing leaks")
def test_defect_values_on_check_of_a_guarded_store_says_why_the_names_were_not_read(store, monkeypatch):
    """A Values-on check of a store the guard turns away notes names_not_checked; its text gives the 3,000,000 cap as the reason although the
    store has 9,000 cells (the lane's open item)."""
    from annzarro.agent.check import check_panel_set
    doc, _ = _rich_doc()
    doc["view"]["constants"] = {"focusedCell": "cell_9999x"}          # not a cell of the store: a names-mode check warns focus_not_found
    ref = store_module.store_set(store, doc)
    from annzarro.agent import names_cache
    names_cache.clear()
    control = [f.get("code") for f in check_panel_set(store, ref, values=True).as_dict().get("findings", [])]
    assert "focus_not_found" in control, f"control: the names mode finds the focused cell missing | {control}"
    _guard_cells(monkeypatch)
    found = check_panel_set(store, ref, values=True).as_dict()
    notes = [f for f in found.get("findings", []) if f.get("code") == "names_not_checked"]
    msg = f"tool10-values-on guarded: {json.dumps(notes)}; dataset {found.get('dataset')}"
    warnings.warn(msg, stacklevel=1)
    assert notes, f"precondition: the guard skipped the names | {msg}"
    assert not any("3,000,000 names is the most" in f.get("message", "") for f in notes), f"the note gives the cap as the reason | {msg}"

