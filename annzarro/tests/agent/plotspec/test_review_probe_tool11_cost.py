"""Review probes, tool round 11, area C (cost): do the round-11 FITTED constants (names_cache.whole_read_bytes 320 + 1.8 x chars, string_chunks
through_zarr_row 40 + 3.3 x chars, UNKNOWN_NAME_CHARS 104, gzip ISIZE, GZIP_COPIES 2) hold on layouts that were NOT used to fit them?

Bound: one cold plot_spec without Values adds < 600 MB peak RSS (names read included) and redacts in < 2 s, on every layout; a fallback must not leak.
Each layout is built in a subprocess and measured by the round-10 harness (``test_review_probe_tool10_cost``: ``_build10`` with this file's names and
codecs, ``nine._measure``). Counts are CHOSEN so that the guard's own estimate lands just under ``NAMES_READ_LIMIT`` (500 MiB): the layouts the guard
approves at its edge, where an under-estimate shows. The expected mode there is "kept" (a precondition: a layout the guard turns away tests nothing).
Synthetic names only. A ``test_defect_*`` case asserts the bound and fails on 4578ddc24; ``test_layout11_control`` cases hold it."""
import json
import os
import random
import types
import warnings
import zlib

import numpy as np
import pytest

from annzarro.tests.agent.plotspec import test_review_probe_tool10_cost as t10
from annzarro.tests.agent.plotspec import test_review_probe_tool9_cost as nine

MB_BOUND = 600
SECONDS_BOUND = 2.0
ALPHABET = nine.ALPHABET


# ------------------------------------------------------------------------------------------------ names

def _h5ad_sample_rows(n):
    """The rows ``h5adReader.name_item_chars`` reads (8 slices of 512 at n*k/8)."""
    rows = set()
    for k in range(8):
        lo = min(n - 1, (n * k) // 8)
        rows.update(range(lo, min(n, lo + 512)))
    return rows


def _gen11(kind, count):
    """``randL``: every name L random characters. ``mixP_S_L_off``: one name in P has L characters, the others S, and the long ones are never at a
    row ``h5adReader.name_item_chars`` samples (``_on``: placed regardless of the samples). Names are in row order (not sorted)."""
    rng = random.Random(20261218)                                    # chosen
    if kind.startswith("rand"):
        lens = [int(kind[4:])] * count
    elif kind.startswith("batch"):                                   # batchB_S_L: B equal contiguous batches, alternately S and L characters (first S)
        b, short, long_ = (int(x) for x in kind[5:].split("_"))
        lens = [long_ if (i * b // count) % 2 else short for i in range(count)]
    elif kind.startswith("mix"):
        p, short, long_, where = kind[3:].split("_")
        p, short, long_ = int(p), int(short), int(long_)
        skip = _h5ad_sample_rows(count) if where == "off" else set()
        lens = [long_ if (i % p == 0 and i not in skip) else short for i in range(count)]
    else:
        raise ValueError(kind)
    seen, names = set(), []
    for L in lens:
        while True:
            s = "".join(rng.choices(ALPHABET, k=L))
            if s not in seen:
                break
        seen.add(s)
        names.append(s)
    del seen
    return names, (names[count // 3], names[2 * count // 3])


_orig_strings = t10._strings


def _strings11(group, name, values, chunks, spec, fmt):
    from annzarro.tests import zarr_compat
    if spec == "blosc_lz4":
        import numcodecs
        return zarr_compat.write_strings(group, name, values, chunks=chunks, compressor=numcodecs.Blosc(cname="lz4", clevel=5))
    if spec == "lz4":                                                # numcodecs LZ4 (not Blosc): no size in a header the guard reads
        import numcodecs
        return zarr_compat.write_strings(group, name, values, chunks=chunks, compressor=numcodecs.LZ4())
    if spec == "sharded":                                            # zarr 3, format 3: shards of 1,000,000 rows, inner chunks of 100,000 (chosen)
        arr = np.asarray(values, dtype=object)
        out = group.create_array(name, shape=arr.shape, dtype=str, shards=(1_000_000,), chunks=(100_000,))
        out[...] = arr.astype(str)
        return out
    return _orig_strings(group, name, values, chunks, spec, fmt)


def _build11(arg):
    t10._gen10 = _gen11
    t10._strings = _strings11
    t10._build10(arg)                                                # prints RESULT; the X change below happens before the process exits
    x = json.loads(arg).get("x")
    if x is not None:
        from annzarro.tests import zarr_compat
        from annzarro.tests.core.grouping_store import _enc
        big = os.path.join(json.loads(arg)["dir"], "big", "plot.zarr")
        root = zarr_compat.open_group(big, mode="r+")
        del root["X"]
        if x != "none":
            _enc(zarr_compat.new_array(root, "X", shape=(int(x), 40), dtype="float32", chunks=(65536, 40)), "array", "0.2.0")
        zarr_compat.consolidate(big)


def _info(arg):
    """In a fresh process: n_obs as dataset_info and check.DatasetFacts see it (the guard's count)."""
    import logging
    logging.disable(logging.CRITICAL)
    a = json.loads(arg)
    out = {}
    try:
        from annzarro.core import dataset_info
        out["n_obs_info"] = dataset_info.read_info(a["big"], parts=("structure",))["structure"].get("n_obs")
    except Exception as exc:                                         # noqa: BLE001
        out["n_obs_info"] = f"error {type(exc).__name__}: {str(exc)[:200]}"
    try:
        from annzarro.agent.check import DatasetFacts
        out["facts_n_obs"] = DatasetFacts.read(a["big"]).n_obs
    except Exception as exc:                                         # noqa: BLE001
        out["facts_n_obs"] = f"error {type(exc).__name__}: {str(exc)[:200]}"
    print("RESULT " + json.dumps(out), flush=True)


def _build_store11(tmp, names, count, index, chunks, codec, fmt, x=None):
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool11_cost import _build11; _build11(sys.argv[1])"
    return nine._run(code, {"dir": str(tmp), "names": names, "count": count, "index": index, "chunks": chunks, "codec": codec, "x": x},
                     {"ANNZARRO_TEST_ZARR_FORMAT": str(fmt)})


# case: (names, count (chosen), index kind, chunks, codec, zarr format, mode expected)
CASES = {
    # whole read (categorical / nullable / .h5ad): 320 + 1.8 x chars a name, at lengths it was not fitted at (82 and 104)
    "cat_40_edge": ("rand40", 1_300_000, "categorical", None, "default", 2, "kept"),
    "cat_150_edge": ("rand150", 870_000, "categorical", None, "default", 2, "kept"),
    "nullable_250_edge": ("rand250", 665_000, "nullable", None, "default", 2, "kept"),
    "v3_cat_250_edge": ("rand250", 665_000, "categorical", None, "default", 3, "kept"),
    "h5ad_40_edge": ("rand40", 1_300_000, "h5ad", None, "default", 2, "kept"),
    "h5ad_150_edge": ("rand150", 830_000, "h5ad", None, "default", 2, "kept"),
    "h5ad_250_edge": ("rand250", 630_000, "h5ad", None, "default", 2, "kept"),
    # mixed lengths: .h5ad samples 8 slices; the long names sit off them (true mean 43 / 135, sampled 20)
    "h5ad_mix10_off_edge": ("mix10_20_250_off", 1_430_000, "h5ad", None, "default", 2, "kept"),
    "cat_mix10_edge": ("mix10_20_250_on", 1_300_000, "categorical", None, "default", 2, "kept"),
    # through zarr, length known from the gzip trailer: 40 + 3.3 x chars a row
    "plain_gzip_one_chunk_40_edge": ("rand40", 2_300_000, "plain", 2_300_000, "gzip", 2, "kept"),
    "plain_gzip_one_chunk_150_edge": ("rand150", 840_000, "plain", 840_000, "gzip", 2, "kept"),
    "plain_gzip_one_chunk_250_edge": ("rand250", 530_000, "plain", 530_000, "gzip", 2, "kept"),
    # raw parse
    "plain_blosc_lz4_2p5m_250": ("rand250", 2_500_000, "plain", 650_000, "blosc_lz4", 2, "kept"),
    "plain_default_2p5m_150": ("rand150", 2_500_000, "plain", None, "default", 2, "kept"),
    "v3_plain_default_2p5m_150": ("rand150", 2_500_000, "plain", None, "default", 3, "kept"),
    "v3_zstd_one_chunk_250_edge": ("rand250", 900_000, "plain", 900_000, "zstd", 3, "kept"),
    "v3_sharded_2p5m_150": ("rand150", 2_500_000, "plain", None, "sharded", 3, None),
    "cat_batch16_1p2m": ("batch16_20_250", 1_200_000, "categorical", None, "default", 2, None),
}
DEFECTS = {                 # failed on 4578ddc24 in jobs 14305601/14305603/14305604 (z3), 14305609/14305610 (z2); see REPORT11-COST.md
    "cat_250_edge": ("rand250", 665_000, "categorical", None, "default", 2, "kept"),
    # adversarial: half the names 250 characters, none at a sampled row (true mean 135, sampled 20)
    "h5ad_mix2_off_edge": ("mix2_20_250_off", 1_430_000, "h5ad", None, "default", 2, "kept"),
    # a length the store cannot tell (zlib: no size in its header): UNKNOWN_NAME_CHARS 104 is taken
    "cat_zlib_250_edge": ("rand250", 1_000_000, "categorical", None, "zlib", 2, "kept"),
    "plain_zlib_one_chunk_250_edge": ("rand250", 1_150_000, "plain", 1_150_000, "zlib", 2, "kept"),
    # under CHUNKED_FROM (500,000) the whole read is not guarded at all (adversarial length, chosen)
    "cat_below_chunked_from_400": ("rand400", 499_999, "categorical", None, "default", 2, "kept"),
    # the guard's count of a group index with no X (n_obs None -> 0) or a 9,000-row X: read_set takes it for a short axis and never guards; the guard's
    # own estimate for the true 1,500,000 names is 726 MiB, so the correct mode is the fallback (failed z3 14305755: 715 / 723 MB)
    "cat_1p5m_104_no_x": ("rand104", 1_500_000, "categorical", None, "default", 2, "fallback", "none"),
    "cat_1p5m_104_x9000": ("rand104", 1_500_000, "categorical", None, "default", 2, "fallback", 9000),
    "nullable_1p5m_104_no_x": ("rand104", 1_500_000, "nullable", None, "default", 2, "fallback", "none"),
    # 16 contiguous batches alternately 20 / 250 characters: .h5ad samples only short batches (603 MB at an estimate of 412, z3 14305756, z2 14305758)
    "h5ad_batch16_1p2m": ("batch16_20_250", 1_200_000, "h5ad", None, "default", 2, "kept"),
    # numcodecs LZ4 (not Blosc) is read through zarr at the unknown-length row of 383 B (1017 MB z3 14305756, 929 MB z2 14305758)
    "plain_lz4_one_chunk_250_edge": ("rand250", 1_150_000, "plain", 1_150_000, "lz4", 2, None),
}


def _guard_mb(est):
    if est["footprint_mb"] is not None:
        return est["footprint_mb"] + est["hashed_peak_mb"]
    return est["whole_mb"]


def _run11(case, spec, tmp_path_factory):
    names, count, index, chunks, codec, fmt, expected = spec[:7]
    x = spec[7] if len(spec) > 7 else None                           # None: X of the index's length; "none": no X; a number: X of that many rows
    if fmt == 3:
        from annzarro.tests import zarr_compat
        if not zarr_compat.ZARR_V3:
            pytest.skip("a format 3 store needs zarr 3 to be written")
    built = _build_store11(tmp_path_factory.mktemp("t11_" + case), names, count, index, chunks, codec, fmt, x)
    est = t10._estimate(built, count)
    info = nine._run("import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool11_cost import _info; _info(sys.argv[1])", {"big": built["big"]})
    run = nine._measure(built)
    mode = "fallback" if run["free_text_mode"] else "kept"
    msg = (f"tool11-cost {case}: {count:,} names, {built['lengths']} lengths {built['min_len']}-{built['max_len']} avg {built['avg_len']}; "
           f"index {built['meta']}; guard est {_guard_mb(est):.0f} MB (footprint {est['footprint_mb']} + hashed_peak {est['hashed_peak_mb']:.0f}; "
           f"whole {est['whole_mb']:.0f}) vs limit {est['limit_mb']:.0f}; X {x}; n_obs {info}; mode {mode}; names read {run['cold_parts_s']['read']:.2f} s, "
           f"redaction {run['cold_redaction_s']:.2f} s, cold {run['cold_s']:.2f} s, peak added {run['peak_added_mb']:.0f} MB, base {run['base_rss_mb']:.0f} MB, "
           f"kept {run['cached_set_sizes']} {run.get('set_kinds')}")
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert not run["leaked"], f"a planted name stands in the answer | {msg}"
    if expected is not None:
        assert mode == expected, f"precondition: the guard approves this edge layout (expected {expected}) | {msg}"
    assert run["cold_redaction_s"] < SECONDS_BOUND, f"redaction {run['cold_redaction_s']:.2f} s | {msg}"
    assert run["peak_added_mb"] < MB_BOUND, f"peak added {run['peak_added_mb']:.0f} MB over {MB_BOUND} | {msg}"


@pytest.mark.parametrize("case", list(DEFECTS) or [pytest.param("none", marks=pytest.mark.skip(reason="no defect case"))])
def test_defect_layout11_holds_the_bound(case, tmp_path_factory):
    _run11(case, DEFECTS[case], tmp_path_factory)


@pytest.mark.parametrize("case", list(CASES))
def test_layout11_control(case, tmp_path_factory):
    _run11(case, CASES[case], tmp_path_factory)


# ------------------------------------------------------------------------------------------------ gzip ISIZE past 4 GiB (unit level)

ROWS = 3_000_000          # the names cap (check.NAMES_CAP)
ITEM = 1428               # chosen: 3,000,000 items of 4 + 1428 bytes decode to 2**32 + 1,032,708 bytes: ISIZE (mod 2**32) says 1 MB


def _gzip_member_past_4gib(path):
    """A real single-member gzip stream (what numcodecs' GZip writes) of a vlen-utf8 chunk of ROWS items of ITEM characters, compressed
    streaming; returns the true decoded size. The names repeat (the estimate does not depend on that)."""
    co = zlib.compressobj(1, zlib.DEFLATED, 31)
    item = (ITEM).to_bytes(4, "little") + b"X" * ITEM
    block = item * 10_000
    total = 4
    with open(path, "wb") as fh:
        fh.write(co.compress(ROWS.to_bytes(4, "little")))
        for _ in range(ROWS // 10_000):
            fh.write(co.compress(block))
            total += len(block)
        fh.write(co.flush())
    return total


def _fake_array():
    return types.SimpleNamespace(chunks=(ROWS,), shape=(ROWS,), dtype=np.dtype(object))


def test_defect_gzip_chunk_decoding_past_4_gib_is_not_estimated_from_its_wrapped_isize(tmp_path):
    """Format 3 (raw path: pieces_footprint) and format 2 (through zarr: through_zarr_row) of one gzip chunk of 3,000,000 names whose decoded
    size passes 2**32: the estimate must be at least the decoded size (or the guard must refuse); the ISIZE trailer is the size mod 2**32."""
    from annzarro.agent import names_cache as NC
    from annzarro.core import string_chunks as sc
    v3 = tmp_path / "v3" / "obs" / "_index"
    (v3 / "c").mkdir(parents=True)
    true = _gzip_member_past_4gib(v3 / "c" / "0")
    (v3 / "zarr.json").write_text(json.dumps({"zarr_format": 3, "node_type": "array", "shape": [ROWS], "data_type": "string",
                                              "chunk_grid": {"name": "regular", "configuration": {"chunk_shape": [ROWS]}},
                                              "chunk_key_encoding": {"name": "default", "configuration": {"separator": "/"}},
                                              "codecs": [{"name": "vlen-utf8"}, {"name": "gzip", "configuration": {"level": 1}}],
                                              "fill_value": "", "attributes": {}}))
    v2 = tmp_path / "v2" / "obs" / "_index"
    v2.mkdir(parents=True)
    os.link(v3 / "c" / "0", v2 / "0")
    (v2 / ".zarray").write_text(json.dumps({"zarr_format": 2, "shape": [ROWS], "chunks": [ROWS], "dtype": "|O", "order": "C",
                                            "compressor": {"id": "gzip", "level": 1}, "filters": [{"id": "vlen-utf8"}], "fill_value": None}))
    stored = os.path.getsize(v3 / "c" / "0")
    isize = int.from_bytes(open(v3 / "c" / "0", "rb").read()[-4:], "little")
    fp3 = sc.pieces_footprint(_fake_array(), str(v3), str(tmp_path / "v3"))
    fp2 = sc.pieces_footprint(_fake_array(), str(v2), str(tmp_path / "v2"))
    chars3 = sc._item_chars(_fake_array(), str(v3), sc._LocalVlenArray.open(str(v3), str(tmp_path / "v3"), v3=True))
    guard3, guard2 = fp3 + NC.hashed_peak(ROWS), fp2 + NC.hashed_peak(ROWS)
    msg = (f"tool11-gzip-isize: {ROWS:,} items of {ITEM} chars, true decoded {true:,} B, file {stored:,} B, ISIZE {isize:,} B; "
           f"v3 footprint {fp3 / 2 ** 20:.0f} MiB (guard {guard3 / 2 ** 20:.0f} MiB, item chars {chars3}), v2 through-zarr footprint "
           f"{fp2 / 2 ** 20:.0f} MiB (guard {guard2 / 2 ** 20:.0f} MiB) vs limit {NC.NAMES_READ_LIMIT / 2 ** 20:.0f} MiB")
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert true > 2 ** 32 and isize == true % 2 ** 32, f"precondition: the trailer wraps | {msg}"
    assert fp3 >= true or guard3 > NC.NAMES_READ_LIMIT, f"format 3: the guard approves a chunk that decodes past 4 GiB | {msg}"
    assert fp2 >= true or guard2 > NC.NAMES_READ_LIMIT, f"format 2: the guard approves a chunk that decodes past 4 GiB | {msg}"
