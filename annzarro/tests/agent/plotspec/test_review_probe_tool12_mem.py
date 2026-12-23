"""Review probes, tool round 12, area M (memory, ruling R1): the names read is bounded BY CONSTRUCTION on every layout.

Bound (as the lane's cost tests): one cold plot_spec without Values adds < 600 MB peak RSS (names read included) and redacts in < 2 s; a fallback must not leak.
Each store is built in a subprocess (the round-10/11 harness: ``t10._build10`` with this file's names and codecs) and measured in a fresh child (``nine._measure``).
Every case prints a ``COSTROW`` line. Synthetic names only.

The layouts aim at what the running ``Budget`` does not see:

* ``strings_sink_one_chunk_900``: the budget is checked BEFORE a chunk is decoded, against what the sink holds then; the strings the sink gains while that chunk
  is parsed (49 + characters a name, held in the pending pieces until COMMIT, beside the decoded chunk) are not counted. One raw chunk of 499,999 compressible
  900-character names (a string-set sink: under ``CHUNKED_FROM``) is approved at about 477 MiB and then holds the decoded chunk and every string.
* ``gzip_two_members_1p5m_300``: the decoded size of a gzip chunk is counted by inflating its FIRST member (``_inflated_size`` stops at ``inflater.eof``);
  numcodecs' ``GZip.decode`` (``gzip.GzipFile.read``) inflates every member. The chunk file is rewritten as a 1 KiB member and the rest.
* ``zstd_two_frames_2p9m_300``: the size of a zstd chunk is the first frame's content size; numcodecs 0.17 (zarr 3 venv) decodes every frame (numcodecs 0.15
  in the zarr 2 venv refuses: "Destination buffer is too small"), so zarr 2 is the control.
* ``consolidated_zarray_lie_1p5m_300``: ``Layout`` reads the array's own ``.zarray``; zarr reads the consolidated ``.zmetadata``. The ``.zarray`` on disk is
  rewritten to a fixed-width ``<U2`` with no compressor (8 bytes a row), while the consolidated metadata keeps the gzip ``vlen-utf8`` the chunk really is.
* ``h5ad_first_slice_80k``: an ``.h5ad`` index slice of 8,192 rows is READ, then measured (``h5ad_reader._h5_pieces``); 8,192 names of 80,000 characters
  are 655 MB before the check can refuse them.
* ``short_b62_2p9m_gzip_chunks_1m`` (control, off the fitting points of ``THROUGH_FACTOR``): 2,900,000 names of 1 to 4 characters, through zarr.
"""
import gzip
import json
import os
import random
import struct
import warnings

import pytest

from annzarro.tests.agent.plotspec import test_review_probe_tool10_cost as t10
from annzarro.tests.agent.plotspec import test_review_probe_tool9_cost as nine

MB_BOUND = 600
SECONDS_BOUND = 2.0
ALPHABET = nine.ALPHABET
PLANTED = ("SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1", "SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-2")
B62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _gen12(kind, count):
    """``preP_R``: a shared synthetic prefix to P characters, then R random characters (compressible). ``h5firstN_L_S``: the first N rows L random characters,
    the rest S. ``b62``: the row number in base 62 (1 to 4 characters). Two short planted names at count/3 and 2*count/3 (rows the stores read)."""
    rng = random.Random(20261218)                                    # chosen
    names, seen = [], set()
    if kind == "b62":
        for i in range(count):
            s, j = "", i
            while True:
                s = B62[j % 62] + s
                j //= 62
                if not j:
                    break
            names.append(s)
        return names, (names[count // 3], names[2 * count // 3])
    for i in range(count):
        if kind.startswith("pre"):
            p, r = (int(x) for x in kind[3:].split("_"))
            head = ("SAMPLE03_PATIENT12_" + "X" * p)[:p]
            make = lambda: head + "".join(rng.choices(ALPHABET, k=r))  # noqa: E731
        elif kind.startswith("h5first"):
            n_long, long_, short = (int(x) for x in kind[7:].split("_"))
            k = long_ if i < n_long else short
            make = lambda: "".join(rng.choices(ALPHABET, k=k))         # noqa: E731
        else:
            raise ValueError(kind)
        while True:
            s = make()
            if s not in seen:
                break
        seen.add(s)
        names.append(s)
    del seen
    names[count // 3], names[2 * count // 3] = PLANTED
    return names, PLANTED


_orig_strings = t10._strings


def _strings12(group, name, values, chunks, spec, fmt):
    import numcodecs
    from annzarro.tests import zarr_compat
    codec, given = (numcodecs.Zstd(level=3), True) if spec == "zstd_v2" else t10._codec(spec, fmt)
    if not zarr_compat.ZARR_V3:
        return zarr_compat.write_strings(group, name, values, chunks=chunks, **({"compressor": codec} if given else {}))
    if fmt != 2 or chunks != len(values):
        return _orig_strings(group, name, values, chunks, spec, fmt)
    # One chunk of format 2, as zarr writes it, without zarr's copies of all names at once.
    out = group.create_array(name, shape=(len(values),), dtype=str, chunks=(chunks,), **({"compressors": codec} if given else {}))
    folder = os.path.join(str(group.store.root), out.path)
    raw = bytearray(struct.pack("<I", len(values)))
    for value in values:
        item = value.encode("utf-8")
        raw += struct.pack("<I", len(item)) + item
    if name == "_index":                                             # the caller needs the names of a group's member again
        values.clear()
    packer = json.load(open(os.path.join(folder, ".zarray")))["compressor"]
    with open(os.path.join(folder, "0"), "wb") as fh:
        fh.write(numcodecs.get_codec(packer).encode(raw) if packer else raw)
    return out


def _post(big, post):
    """Rewrite the index's one chunk file (format 2: ``obs/_index/0``) or its ``.zarray``, after the store is built and consolidated."""
    idx = os.path.join(big, "obs", "_index")
    chunk = os.path.join(idx, "0")
    if post == "gzip2":
        raw = gzip.decompress(open(chunk, "rb").read())
        with open(chunk, "wb") as fh:
            fh.write(gzip.compress(raw[:1024], 1))
            fh.write(gzip.compress(memoryview(raw)[1024:], 6))
        return {"members": 2, "decoded": len(raw), "stored": os.path.getsize(chunk)}
    if post == "zstd2":
        import numcodecs
        z = numcodecs.Zstd(level=3)
        raw = bytes(z.decode(open(chunk, "rb").read()))
        with open(chunk, "wb") as fh:
            fh.write(bytes(z.encode(raw[:1024])))
            fh.write(z.encode(memoryview(raw)[1024:]))
        return {"frames": 2, "decoded": len(raw), "stored": os.path.getsize(chunk)}
    if post == "zarray_lie":
        path = os.path.join(idx, ".zarray")
        meta = json.load(open(path))
        true = dict(meta)
        meta.update(dtype="<U2", compressor=None, filters=None, fill_value="")
        json.dump(meta, open(path, "w"))
        zmeta = json.load(open(os.path.join(big, ".zmetadata")))["metadata"].get("obs/_index/.zarray")
        return {"on_disk": {k: meta[k] for k in ("dtype", "compressor", "filters")}, "consolidated": {k: (zmeta or {}).get(k) for k in ("dtype", "compressor", "filters")},
                "true": {k: true.get(k) for k in ("dtype", "compressor", "filters")}, "stored": os.path.getsize(chunk)}
    raise ValueError(post)


def _h5_post(big, post):
    """Rewrite the .h5ad's ``obs/_index`` (the same names): ``h5_vlen``: a plain vlen string dataset; ``h5_fixedS``: a fixed-width ``|S65536`` dataset (gzip, chunks of 1,024 rows); ``h5_cat``: a
    categorical group (codes 0..n-1, the names as vlen categories); ``h5_nullable``: a nullable-string-array group (vlen values, no row masked)."""
    import h5py
    import numpy as np
    with h5py.File(big, "r+") as f:
        obs = f["obs"]
        old = obs["_index"]
        src = old["values"] if isinstance(old, h5py.Group) else old           # this anndata writes a str index as a nullable-string-array group
        names = [v.decode() if isinstance(v, bytes) else str(v) for v in src[()].tolist()]
        del obs["_index"]
        vlen = h5py.string_dtype("utf-8")
        if post == "h5_vlen":
            obs.create_dataset("_index", data=np.array(names, dtype=object), dtype=vlen).attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
        elif post == "h5_fixedS":
            ds = obs.create_dataset("_index", data=np.array([n.encode() for n in names], dtype="S65536"), chunks=(min(1024, len(names)),), compression="gzip")
            ds.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
        elif post == "h5_cat":
            g = obs.create_group("_index")
            g.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
            g.create_dataset("codes", data=np.arange(len(names), dtype=np.int32))
            g.create_dataset("categories", data=np.array(names, dtype=object), dtype=vlen)
        elif post == "h5_nullable":
            g = obs.create_group("_index")
            g.attrs.update({"encoding-type": "nullable-string-array", "encoding-version": "0.1.0"})
            g.create_dataset("values", data=np.array(names, dtype=object), dtype=vlen)
            g.create_dataset("mask", data=np.zeros(len(names), dtype=bool))
        else:
            raise ValueError(post)
    return {"h5": post, "rows": len(names), "max_len": max(map(len, names)), "file_mb": round(os.path.getsize(big) / 2 ** 20)}


def _build12(arg):
    t10._gen10 = _gen12
    t10._strings = _strings12
    t10._build10(arg)                                                # prints RESULT; the rewrite below happens before the process exits
    a = json.loads(arg)
    if a.get("post", "").startswith("h5_"):
        print("POST " + json.dumps(_h5_post(os.path.join(a["dir"], "big", "plot.h5ad"), a["post"])), flush=True)
    elif a.get("post"):
        out = _post(os.path.join(a["dir"], "big", "plot.zarr"), a["post"])
        print("POST " + json.dumps(out), flush=True)


def _build_store12(tmp, names, count, index, chunks, codec, fmt, post):
    code = "import sys; from annzarro.tests.agent.plotspec.test_review_probe_tool12_mem import _build12; _build12(sys.argv[1])"
    return nine._run(code, {"dir": str(tmp), "names": names, "count": count, "index": index, "chunks": chunks, "codec": codec, "post": post},
                     {"ANNZARRO_TEST_ZARR_FORMAT": str(fmt)})


# case: (names, count, index kind, chunks, codec, zarr format, post-build rewrite)
DEFECTS = {
    "strings_sink_one_chunk_900": ("pre880_20", 499_999, "plain", 499_999, "default", 2, None),
    "gzip_two_members_1p5m_300": ("pre280_20", 1_500_000, "plain", 1_500_000, "gzip", 2, "gzip2"),
    "zstd_two_frames_2p9m_300": ("pre280_20", 2_900_000, "plain", 2_900_000, "zstd_v2", 2, "zstd2"),
    "consolidated_zarray_lie_1p5m_300": ("pre280_20", 1_500_000, "plain", 1_500_000, "gzip", 2, "zarray_lie"),
    "h5ad_first_slice_80k": ("h5first8192_80000_20", 30_000, "h5ad", None, "default", 2, None),     # as anndata 0.12 writes it: a nullable-string-array group
    "h5ad_plain_vlen_first_slice_80k": ("h5first8192_80000_20", 30_000, "h5ad", None, "default", 2, "h5_vlen"),
    # the lead's cases: a fixed-width |S index (its size is known from the dtype before the read, and not checked), and the categorical categories and the
    # nullable values of an .h5ad, which go through the same _h5_pieces
    "h5ad_fixed_S65536_first_slice": ("h5first8192_65536_20", 30_000, "h5ad", None, "default", 2, "h5_fixedS"),
    "h5ad_categorical_categories_first_slice_80k": ("h5first8192_80000_20", 30_000, "h5ad", None, "default", 2, "h5_cat"),
    "h5ad_nullable_values_first_slice_80k": ("h5first8192_80000_20", 30_000, "h5ad", None, "default", 2, "h5_nullable"),
}
CONTROLS = {
    "short_b62_2p9m_gzip_chunks_1m": ("b62", 2_900_000, "plain", 1_000_000, "gzip", 2, None),
}


def _run12(case, spec, tmp_path_factory):
    names, count, index, chunks, codec, fmt, post = spec
    built = _build_store12(tmp_path_factory.mktemp("t12m_" + case), names, count, index, chunks, codec, fmt, post)
    run = nine._measure(built)
    mode = "fallback" if run["free_text_mode"] else "kept"
    msg = (f"tool12-mem {case}: {count:,} names, {built['lengths']} lengths {built['min_len']}-{built['max_len']} avg {built['avg_len']}; "
           f"index {built['meta']}; post {post}; mode {mode}; names read {run['cold_parts_s']['read']:.2f} s, "
           f"redaction {run['cold_redaction_s']:.2f} s, cold {run['cold_s']:.2f} s, peak added {run['peak_added_mb']:.0f} MB, base {run['base_rss_mb']:.0f} MB, "
           f"kept {run['cached_set_sizes']} {run.get('set_kinds')}")
    import zarr
    row = (f"COSTROW {case} | zarr {zarr.__version__} | {count:,} names | names read {run['cold_parts_s']['read']:.2f} s | redaction {run['cold_redaction_s']:.2f} s | "
           f"peak added {run['peak_added_mb']:.0f} MB | mode {mode}")
    print("\n" + msg + "\n" + row)
    warnings.warn(row, stacklevel=1)
    assert not run["leaked"], f"a planted name stands in the answer | {msg}"
    assert run["cold_redaction_s"] < SECONDS_BOUND, f"redaction {run['cold_redaction_s']:.2f} s | {msg}"
    assert run["peak_added_mb"] < MB_BOUND, f"peak added {run['peak_added_mb']:.0f} MB over {MB_BOUND} | {msg}"


@pytest.mark.parametrize("case", list(DEFECTS))
def test_defect_layout12_holds_the_bound(case, tmp_path_factory):
    _run12(case, DEFECTS[case], tmp_path_factory)


@pytest.mark.parametrize("case", list(CONTROLS))
def test_layout12_control(case, tmp_path_factory):
    _run12(case, CONTROLS[case], tmp_path_factory)


# ------------------------------------------------------------------------------------------------ unit level: the told size against what numcodecs decodes

def test_defect_a_gzip_chunk_of_two_members_is_told_by_all_of_them():
    """The first gzip member only was counted; numcodecs' GZip decodes every member. They are counted together: all are read, or none."""
    import numcodecs
    from annzarro.core import names_gateway as ng
    data = gzip.compress(b"B" * 1000) + gzip.compress(b"A" * (50 << 20))
    real = len(numcodecs.GZip().decode(data))
    assert len(ng._decompress("gzip", data, None, ng.Budget(real))) == real
    with pytest.raises(ng.NotRead):
        ng._decompress("gzip", data, None, ng.Budget(real - 1))


def test_defect_a_zstd_chunk_of_two_frames_is_told_by_all_of_them():
    """The header of the first frame was believed; numcodecs >= 0.16 decodes every frame. Such a chunk is not read."""
    import numcodecs
    from annzarro.core import names_gateway as ng
    z = numcodecs.Zstd()
    data = bytes(z.encode(b"B" * 1000)) + bytes(z.encode(b"A" * (50 << 20)))
    with pytest.raises(ng.NotRead):
        ng._decompress("zstd", data, None, ng.Budget(500 << 20))
