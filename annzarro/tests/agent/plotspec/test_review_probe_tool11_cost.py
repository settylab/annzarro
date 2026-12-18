"""Review probes, tool round 11, area C (cost), and the round-12 cost table: the names read holds under the bound on every layout, on both zarr majors.

Bound: one cold plot_spec without Values adds < 600 MB peak RSS (names read included) and redacts in < 2 s, on every layout; a fallback must not leak.
Each layout is built in a subprocess and measured by the round-10 harness (``test_review_probe_tool10_cost``: ``_build10`` with this file's names and
codecs, ``nine._measure``). Round 12 removed the estimate that the round-11 counts were chosen to sit under (the guard is a running measure now: the decoded
size of each chunk is told from its file and checked against what is left of ``NAMES_READ_LIMIT`` after what the sink holds), so the counts are the old edge
counts, kept as hard layouts, and the mode (kept or fallback) is what the construction decides: asserted where a layout is chosen to be read, or to be turned
away. Every case prints a ``COSTROW`` line: names read, redaction, peak added, mode, on the zarr of the run. Synthetic names only.
A ``test_defect_*`` case asserts the bound and failed on 4578ddc24; ``test_layout11_control`` cases held it there.
"""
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


# case: (names, count (chosen: the counts the round-11 estimate approved at its edge), index kind, chunks, codec, zarr format, mode expected or None, X)
# X: None = the rows of the index (a group index's X in a real store), "none" = no X, a number = an X of that many rows (round 10's 9,000 rows)
CASES = {
    "cat_40_edge": ("rand40", 1_300_000, "categorical", None, "default", 2, "kept"),
    "cat_150_edge": ("rand150", 870_000, "categorical", None, "default", 2, "kept"),
    "nullable_250_edge": ("rand250", 665_000, "nullable", None, "default", 2, "kept"),
    "v3_cat_250_edge": ("rand250", 665_000, "categorical", None, "default", 3, "kept"),
    "h5ad_40_edge": ("rand40", 1_300_000, "h5ad", None, "default", 2, "kept"),
    "h5ad_150_edge": ("rand150", 830_000, "h5ad", None, "default", 2, "kept"),
    "h5ad_250_edge": ("rand250", 630_000, "h5ad", None, "default", 2, "kept"),
    # mixed lengths: the long names sit off the rows the round-11 .h5ad sampling read (true mean 43 / 135, sampled 20)
    "h5ad_mix10_off_edge": ("mix10_20_250_off", 1_430_000, "h5ad", None, "default", 2, "kept"),
    "cat_mix10_edge": ("mix10_20_250_on", 1_300_000, "categorical", None, "default", 2, "kept"),
    # through zarr (gzip in format 2 is not read raw): the decoded size is counted by inflating the file
    "plain_gzip_one_chunk_40_edge": ("rand40", 2_300_000, "plain", 2_300_000, "gzip", 2, "fallback"),
    "plain_gzip_one_chunk_150_edge": ("rand150", 840_000, "plain", 840_000, "gzip", 2, "fallback"),
    "plain_gzip_one_chunk_250_edge": ("rand250", 530_000, "plain", 530_000, "gzip", 2, "fallback"),
    # raw parse
    "plain_blosc_lz4_2p5m_250": ("rand250", 2_500_000, "plain", 650_000, "blosc_lz4", 2, "kept"),
    "plain_default_2p5m_150": ("rand150", 2_500_000, "plain", None, "default", 2, "kept"),
    "v3_plain_default_2p5m_150": ("rand150", 2_500_000, "plain", None, "default", 3, "kept"),
    "v3_zstd_one_chunk_250_edge": ("rand250", 900_000, "plain", 900_000, "zstd", 3, "kept"),
    "v3_sharded_2p5m_150": ("rand150", 2_500_000, "plain", None, "sharded", 3, "fallback"),
    "cat_batch16_1p2m": ("batch16_20_250", 1_200_000, "categorical", None, "default", 2, "kept"),
}
DEFECTS = {                 # failed on 4578ddc24 in jobs 14305601/14305603/14305604 (z3), 14305609/14305610 (z2); see REPORT11-COST.md
    "cat_250_edge": ("rand250", 665_000, "categorical", None, "default", 2, "kept"),
    # adversarial: half the names 250 characters, none at a row the round-11 sampling read (true mean 135, sampled 20)
    "h5ad_mix2_off_edge": ("mix2_20_250_off", 1_430_000, "h5ad", None, "default", 2, "kept"),
    # zlib and LZ4 state no size a header-reading guard knew (the round-11 guard took 104 characters a name): one chunk of 250-character names
    "cat_zlib_250_edge": ("rand250", 1_000_000, "categorical", None, "zlib", 2, {2: "kept", 3: "fallback"}),
    # the mode per zarr major (zarr 2 and zarr 3 chunk it differently), as it holds at ce2b5e71c; the memory lane's round 13 may move it (the bound it reads)
    "plain_zlib_one_chunk_250_edge": ("rand250", 1_150_000, "plain", 1_150_000, "zlib", 2, "fallback"),
    "plain_lz4_one_chunk_250_edge": ("rand250", 1_150_000, "plain", 1_150_000, "lz4", 2, "fallback"),
    # under CHUNKED_FROM (500,000) the whole read had no guard at all (adversarial length, chosen)
    "cat_below_chunked_from_400": ("rand400", 499_999, "categorical", None, "default", 2, "kept"),
    # a group index counted by X: no X (n_obs None -> 0), a 9,000-row X (round 10's case, hidden in round 11 by an X of the index's length) and a short X
    "cat_1p5m_104_no_x": ("rand104", 1_500_000, "categorical", None, "default", 2, "kept", "none"),
    "cat_1p5m_104_x9000": ("rand104", 1_500_000, "categorical", None, "default", 2, "kept", 9000),
    "cat_1p5m_104_x1000": ("rand104", 1_500_000, "categorical", None, "default", 2, "kept", 1000),
    "nullable_1p5m_104_no_x": ("rand104", 1_500_000, "nullable", None, "default", 2, "kept", "none"),
    "nullable_1p5m_104_x9000": ("rand104", 1_500_000, "nullable", None, "default", 2, "kept", 9000),
    "nullable_1p5m_104_x1000": ("rand104", 1_500_000, "nullable", None, "default", 2, "kept", 1000),
    # 16 contiguous batches alternately 20 / 250 characters: the round-11 .h5ad sampling read only short batches (603 MB at an estimate of 412)
    "h5ad_batch16_1p2m": ("batch16_20_250", 1_200_000, "h5ad", None, "default", 2, "kept"),
}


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
           f"index {built['meta']}; hashed peak {est['hashed_peak_mb']:.0f} MB, limit {est['limit_mb']:.0f} MB, "
           f"the index's own count {est['index_count']}; X {x}; n_obs {info}; mode {mode}; names read {run['cold_parts_s']['read']:.2f} s, "
           f"redaction {run['cold_redaction_s']:.2f} s, cold {run['cold_s']:.2f} s, peak added {run['peak_added_mb']:.0f} MB, base {run['base_rss_mb']:.0f} MB, "
           f"kept {run['cached_set_sizes']} {run.get('set_kinds')}")
    import zarr
    row = (f"COSTROW {case} | zarr {zarr.__version__} | {count:,} names | names read {run['cold_parts_s']['read']:.2f} s | redaction {run['cold_redaction_s']:.2f} s | "
           f"peak added {run['peak_added_mb']:.0f} MB | mode {mode}")
    print("\n" + msg + "\n" + row)
    warnings.warn(row, stacklevel=1)
    assert not run["leaked"], f"a planted name stands in the answer | {msg}"
    if isinstance(expected, dict):                                     # a mode that depends on the zarr major
        from annzarro.tests import zarr_compat
        expected = expected[3 if zarr_compat.ZARR_V3 else 2]
    if expected is not None:
        assert mode == expected, f"expected the mode {expected} | {msg}"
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


def test_defect_gzip_chunk_decoding_past_4_gib_is_not_approved_from_its_wrapped_isize(tmp_path):
    """One real gzip chunk of 3,000,000 names whose decoded size passes 2**32 (its trailer says 1 MB: the size modulo 2**32): format 3 (raw) and format 2
    (through zarr) must refuse it under the budget; the size is counted by inflating, never read from the trailer. (Round 11 approved it: 175 / 246 MiB.)"""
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
    msg = f"tool11-gzip-isize: {ROWS:,} items of {ITEM} chars, true decoded {true:,} B, file {stored:,} B, ISIZE {isize:,} B"
    print("\n" + msg)
    assert true > 2 ** 32 and isize == true % 2 ** 32, f"precondition: the trailer wraps | {msg}"
    for fmt, directory in ((3, v3), (2, v2)):
        layout = sc.Layout(str(directory))
        assert layout.ok
        assert layout.sizes(0, ROWS, room=NC.NAMES_READ_LIMIT) is None, f"format {fmt}: the chunk is counted past the room, not read from its trailer | {msg}"
        with pytest.raises(sc.TooLarge):
            list(sc.iter_pieces(_fake_array(), str(directory), str(tmp_path / f"v{fmt}"), budget=sc.Budget(NC.NAMES_READ_LIMIT)))


# ------------------------------------------------------------------------------------------------ the hold through zarr is over what zarr peaks at

def _through_child(arg):
    """In a fresh process: build one chunk of ``rows`` names of ``length`` characters (gzip or zlib in format 2, or fixed-width ``<U`` with gzip), read it
    as ``iter_pieces`` reads a chunk through zarr, and report the peak RSS added next to ``string_chunks.through_hold`` for it."""
    import gc
    import logging
    logging.disable(logging.CRITICAL)
    a = json.loads(arg)
    import numcodecs
    from annzarro.core import string_chunks as sc
    from annzarro.tests import zarr_compat
    from annzarro.tests.agent.plotspec import test_review_probe_tool8_cost as probe8
    rng = np.random.default_rng(1)
    alphabet = np.frombuffer(ALPHABET.encode(), dtype=np.uint8)
    rows, length = a["rows"], a["length"]
    names = [bytes(r).decode() for r in alphabet[rng.integers(0, len(alphabet), size=(rows, length))]]
    root = zarr_compat.open_group(os.path.join(a["dir"], "t.zarr"), mode="w")
    compressor = {"gzip": numcodecs.GZip(5), "zlib": numcodecs.Zlib(5)}[a["codec"]]
    if a["kind"] == "vlen":
        zarr_compat.write_strings(root, "n", names, chunks=(rows,), compressor=compressor)
    else:
        arr = zarr_compat.new_array(root, "n", shape=(rows,), dtype=f"<U{length}", chunks=(rows,), compressor=compressor)
        arr[...] = np.array(names, dtype=f"<U{length}")
    del names
    gc.collect()
    directory = os.path.join(a["dir"], "t.zarr", "n")
    array = zarr_compat.open_group(os.path.join(a["dir"], "t.zarr"), mode="r")["n"]
    stored, decoded = sc.Layout(directory).sizes(0, rows)
    hold = sc.through_hold(stored, decoded, rows)
    gc.collect()
    probe8._reset_hwm()
    base = probe8._status()["VmRSS"]
    count = sum(len(sc.piece_names(p)) for p in sc.iter_pieces(array, directory, None) if p is not sc.COMMIT and p is not sc.RESTART)
    peak = (probe8._status()["VmHWM"] - base) * 2 ** 20
    print("RESULT " + json.dumps({"rows_read": count, "peak": peak, "hold": hold, "stored": stored, "decoded": decoded}), flush=True)


@pytest.mark.parametrize("length", [40, 150, 250])
@pytest.mark.parametrize("kind,codec", [("vlen", "gzip"), ("vlen", "zlib"), ("U", "gzip")])
def test_the_hold_of_a_chunk_through_zarr_is_over_the_peak_zarr_reaches(kind, codec, length, tmp_path):
    """The multiplier (``string_chunks.THROUGH_FACTOR``) is chosen over a MEASURED size: at 200,000 rows of three lengths, in both zarr majors, the peak added
    by reading a chunk through zarr stays under the hold the guard counts for it (measured ratio at most 2.32 of the unmultiplied size, factor 3)."""
    import zarr
    rows = 200_000
    run = nine._run("import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool11_cost import _through_child; _through_child(sys.argv[1])",
                    {"dir": str(tmp_path), "rows": rows, "length": length, "codec": codec, "kind": kind}, {"ANNZARRO_TEST_ZARR_FORMAT": "2"})
    msg = (f"through-zarr hold, zarr {zarr.__version__}, {kind} {codec} {rows:,} x {length}: peak {run['peak'] / 2 ** 20:.0f} MB, hold {run['hold'] / 2 ** 20:.0f} MB "
           f"(stored {run['stored'] / 2 ** 20:.0f}, decoded {run['decoded'] / 2 ** 20:.0f}), ratio peak / hold {run['peak'] / run['hold']:.2f}")
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert run["rows_read"] == rows
    assert run["peak"] < run["hold"], msg
