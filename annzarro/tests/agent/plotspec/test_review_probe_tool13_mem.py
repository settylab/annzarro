"""Review probes, tool round 13, rule A: the names read holds at most the stated bound on layouts the lane did not list. Each store is written by hand
(format 2 metadata and chunk files, or h5py) in a child process and read by ``names_cache.read_set`` in a fresh one; the peak is VmHWM less the RSS after
small reads. Synthetic names only. ``BOUND`` is the stated 600 MB; a fallback (None) or a raised read is a correct outcome, a peak over the bound is not."""
import json
import os
import struct
import subprocess
import sys
import threading
import time
import zlib

import pytest

BOUND = 600
BIG = 1_500_000_000          # chosen: bytes a small file decodes to


def _w(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, (bytes, bytearray, memoryview)) else "w") as fh:
        fh.write(data if isinstance(data, (bytes, bytearray, memoryview)) else json.dumps(data))


def _arr(folder, n, chunk, dtype, data, compressor=None, filters=None, attrs=None, fill=None):
    _w(folder + "/.zarray", {"zarr_format": 2, "shape": [n], "chunks": [chunk], "dtype": dtype, "compressor": compressor, "fill_value": fill, "order": "C",
                             "filters": filters})
    _w(folder + "/.zattrs", attrs or {"encoding-type": "string-array", "encoding-version": "0.2.0"})
    for i, block in enumerate(data):
        _w(f"{folder}/{i}", block)


def _root(path, index_attrs=None):
    _w(path + "/.zgroup", {"zarr_format": 2})
    _w(path + "/.zattrs", {"encoding-type": "anndata", "encoding-version": "0.1.0"})
    for g in ("obs", "var"):
        _w(f"{path}/{g}/.zgroup", {"zarr_format": 2})
        _w(f"{path}/{g}/.zattrs", {"_index": "_index", "column-order": [], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    _arr(path + "/var/_index", 2, 2, "|O", [_vlen([b"g1", b"g2"])], None, [{"id": "vlen-utf8"}])


def _vlen(items, pad=0):
    return struct.pack("<I", len(items) + pad) + b"".join(struct.pack("<I", len(i)) + i for i in items) + bytes(4 * pad)


def _group(path, kind):
    _w(path + "/.zgroup", {"zarr_format": 2})
    _w(path + "/.zattrs", {"encoding-type": kind, "encoding-version": "0.2.0" if kind == "categorical" else "0.1.0", "ordered": False})


def _names(n, w=12):
    return [b"CELL%0*d" % (w - 4, i) for i in range(n)]


def _h5(path, make):
    import h5py
    with h5py.File(path, "w") as f:
        f.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
        for g in ("obs", "var"):
            f.create_group(g).attrs.update({"_index": "_index", "encoding-type": "dataframe", "encoding-version": "0.2.0"})
        f["var"].create_dataset("_index", data=[b"g1", b"g2"], dtype=h5py.string_dtype("utf-8"))
        make(f["obs"])


def build(case, folder):
    import numcodecs
    import numpy as np
    z, h = os.path.join(folder, case + ".zarr"), os.path.join(folder, case + ".h5ad")
    vl = [{"id": "vlen-utf8"}]
    blosc = {"id": "blosc", "cname": "lz4", "clevel": 5, "shuffle": 1, "blocksize": 0}
    if case.startswith("fixed_lie_"):                   # metadata says 1000 rows of |S20 (20 kB); the chunk decodes to 1.5 GB
        codec = {"gzip": {"id": "gzip", "level": 1}, "zstd": {"id": "zstd", "level": 1}, "blosc": blosc}[case[10:]]
        _root(z)
        _arr(z + "/obs/_index", 1000, 1000, "|S20", [bytes(numcodecs.get_codec(codec).encode(np.zeros(BIG, dtype="u1")))], codec)
        return z
    if case == "codes_chunk_longer_than_the_axis":     # an honest store: 1000 codes in a chunk of 400,000,000 rows (chunks may be longer than the array)
        _root(z)
        _group(z + "/obs/_index", "categorical")
        _arr(z + "/obs/_index/codes", 1000, 400_000_000, "<i4", [bytes(numcodecs.get_codec(blosc).encode(np.zeros(400_000_000, dtype="<i4")))], blosc, attrs={}, fill=0)
        _arr(z + "/obs/_index/categories", 3, 3, "|O", [_vlen([b"a", b"b", b"c"])], None, vl)
        return z
    if case == "mask_chunk_longer_than_the_axis":
        _root(z)
        _group(z + "/obs/_index", "nullable-string-array")
        _arr(z + "/obs/_index/values", 1000, 1000, "|O", [_vlen(_names(1000))], None, vl)
        _arr(z + "/obs/_index/mask", 1000, BIG, "|b1", [bytes(numcodecs.get_codec(blosc).encode(np.zeros(BIG, dtype="u1")))], blosc, attrs={}, fill=False)
        return z
    if case == "vlen_padded_chunk_zlib":                # 1000 names in a vlen chunk of 21,000,000 rows, through zarr
        _root(z)
        n = 21_000_000
        _arr(z + "/obs/_index", 1000, n, "|O", [zlib.compress(_vlen(_names(1000), n - 1000), 1)], {"id": "zlib", "level": 1}, vl)
        return z
    if case.startswith("h5_one_chunk_"):                # an honest |S900 index of one gzip chunk of N MB
        mb = int(case.rsplit("_", 1)[1])
        n = mb * 1_000_000 // 900

        def make(obs):
            a = np.zeros(n, dtype="S900")
            for lo in range(0, n, 100_000):
                a[lo:lo + 100_000] = [b"CELL%08d" % i for i in range(lo, min(lo + 100_000, n))]
            obs.create_dataset("_index", data=a, chunks=(n,), compression="gzip", compression_opts=1)
        _h5(h, make)
        return h
    if case == "h5_deflate_lie":                        # the chunk is 1000 rows of |S20; its deflate stream holds 1.5 GB
        def make(obs):
            ds = obs.create_dataset("_index", shape=(1000,), dtype="S20", chunks=(1000,), compression="gzip")
            ds.id.write_direct_chunk((0,), zlib.compress(bytes(BIG), 1))
        _h5(h, make)
        return h
    if case in ("h5_codes_chunk", "h5_mask_chunk", "h5_fixed_chunk"):      # honest: 1000 rows, a chunk far longer than the axis (a resizable dataset)
        def make(obs):
            vlen = h5py.string_dtype("utf-8")
            if case == "h5_fixed_chunk":
                obs.create_dataset("_index", data=np.array(_names(1000), dtype="S20"), chunks=(BIG // 20,), maxshape=(None,), compression="gzip", compression_opts=1)
                return
            g = obs.create_group("_index")
            if case == "h5_codes_chunk":
                g.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
                g.create_dataset("codes", data=np.zeros(1000, dtype="<i4"), chunks=(BIG // 4,), maxshape=(None,), compression="gzip", compression_opts=1)
                g.create_dataset("categories", data=[b"a", b"b"], dtype=vlen)
            else:
                g.attrs.update({"encoding-type": "nullable-string-array", "encoding-version": "0.1.0"})
                g.create_dataset("values", data=_names(1000), dtype=vlen)
                g.create_dataset("mask", data=np.zeros(1000, dtype=bool), chunks=(BIG,), maxshape=(None,), compression="gzip", compression_opts=1)
        import h5py
        _h5(h, make)
        return h
    if case == "h5_vlen_shared_heap":                   # 8192 rows that all point at ONE 200 kB string: a small file, 1.6 GB of names in one slice
        import h5py

        def make(obs):
            n, c = 5 * 8192, 8192
            names = _names(n)
            names[3 * c] = b"L" * 200_000
            ds = obs.create_dataset("_index", data=names, dtype=h5py.string_dtype("utf-8"), chunks=(c,))
            _, raw = ds.id.read_direct_chunk((3 * c,))
            ds.id.write_direct_chunk((3 * c,), raw[:16] * c)
        _h5(h, make)
        return h
    if case.startswith("honest_450_"):                  # one raw vlen chunk of about 450 MB, under the bound alone
        _root(z)
        n, w = 1_500_000, 290
        rec = np.zeros((n, 4 + w), dtype="u1")
        rec[:, :4] = np.frombuffer(struct.pack("<I", w), dtype="u1")
        rec[:, 4:] = 65
        for k in range(8):
            rec[:, 4 + k] = 48 + (np.arange(n) // 10 ** k) % 10
        raw = np.concatenate([np.frombuffer(struct.pack("<I", n), dtype="u1"), rec.ravel()])
        _arr(z + "/obs/_index", n, n, "|O", [bytes(numcodecs.get_codec(blosc).encode(raw))], blosc, vl)
        return z
    if case == "small.zarr":
        _root(z)
        _arr(z + "/obs/_index", 1000, 1000, "|O", [_vlen(_names(1000))], None, vl)
        return z
    if case == "small.h5ad":
        _h5(h, lambda obs: obs.create_dataset("_index", data=np.array(_names(1000), dtype="S20"), chunks=(1000,), compression="gzip"))
        return h
    raise ValueError(case)


def _status(key):
    with open("/proc/self/status") as fh:
        return next(int(line.split()[1]) / 1024 for line in fh if line.startswith(key))


def measure(paths, small):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (14 << 30, 14 << 30))          # chosen: a runaway read fails instead of filling the node
    import gc
    from annzarro.agent import names_cache
    from annzarro.core import names_gateway
    warm = [names_cache.read_set(s, "cells") for s in small]
    assert all(w is not None and len(w) == 1000 for w in warm), [type(w) for w in warm]
    gc.collect()
    reset = True
    try:
        with open("/proc/self/clear_refs", "w") as fh:
            fh.write("5")
    except OSError:
        reset = False
    base, t0, out = _status("VmRSS"), time.perf_counter(), {}

    def one(p):
        t = time.perf_counter()
        try:
            got = names_cache.read_set(p, "cells")
            out[p] = f"kept {len(got)}"
        except names_gateway.NotRead:
            out[p] = "fallback"
        except BaseException as exc:                                      # noqa: BLE001  reported, not hidden
            out[p] = f"raised {type(exc).__name__}: {str(exc)[:120]}"
        out[p] += f" in {time.perf_counter() - t:.1f} s"
    threads = [threading.Thread(target=one, args=(p,)) for p in paths]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return {"peak_added_mb": round(_status("VmHWM") - base), "base_mb": round(base), "reset_hwm": reset, "s": round(time.perf_counter() - t0, 1),
            "outcome": list(out.values()), "file_mb": [round(_size(p) / 1e6, 1) for p in paths]}


def _read_or_refused(path):
    """The names of the cells, or None when the read is refused."""
    from annzarro.agent import names_cache
    from annzarro.core import names_gateway
    try:
        return names_cache.read_set(path, "cells")
    except names_gateway.NotRead:
        return None


def _size(p):
    return os.path.getsize(p) if os.path.isfile(p) else sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(p) for f in fs)


def _child(call, timeout=1500):
    code = f"import json; from annzarro.tests.agent.plotspec import test_review_probe_tool13_mem as m; print('RESULT ' + json.dumps({call}))"
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=dict(os.environ))
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, f"child rc={p.returncode}\n{p.stdout[-1500:]}\n{p.stderr[-4000:]}"
    return json.loads(line[7:])


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    folder = str(tmp_path_factory.mktemp("small13"))
    return [_child(f"m.build({c!r}, {folder!r})") for c in ("small.zarr", "small.h5ad")]


def _case(cases, small, tmp_path):
    paths = [_child(f"m.build({c!r}, {str(tmp_path)!r})") for c in cases]
    got = _child(f"m.measure({paths!r}, {small!r})")
    print(f"\nMEM13 {'+'.join(cases)} | {json.dumps(got)}")
    assert got["peak_added_mb"] < BOUND, f"MEM13 {'+'.join(cases)} peak added {got['peak_added_mb']} MB over {BOUND} | {json.dumps(got)}"


@pytest.mark.parametrize("case", ["fixed_lie_gzip", "fixed_lie_zstd", "fixed_lie_blosc", "codes_chunk_longer_than_the_axis", "mask_chunk_longer_than_the_axis",
                                  "vlen_padded_chunk_zlib", "h5_one_chunk_450", "h5_one_chunk_1000", "h5_deflate_lie", "h5_codes_chunk", "h5_mask_chunk",
                                  "h5_fixed_chunk", "h5_vlen_shared_heap"])
def test_probe13_one_read_holds_the_bound(case, small, tmp_path):
    _case([case], small, tmp_path)


def test_probe13_control_one_honest_read_alone(small, tmp_path):
    _case(["honest_450_a"], small, tmp_path)


def test_probe13_two_honest_reads_of_two_stores_at_once(small, tmp_path):
    _case(["honest_450_a", "honest_450_b"], small, tmp_path)


# ---- the names themselves: other dtypes and layouts give the right names or a refusal, never wrong names -------------------------------------------

@pytest.mark.parametrize("dtype", ["<U20", ">U20", "|S20"])
@pytest.mark.parametrize("compressor", [None, "gzip", "lz4"])
def test_probe13_fixed_width_names_are_right(dtype, compressor, tmp_path):
    import numcodecs
    import numpy as np
    from annzarro.agent import names_cache
    path = str(tmp_path / "f.zarr")
    _root(path)
    codec = {None: None, "gzip": numcodecs.GZip(), "lz4": numcodecs.LZ4()}[compressor]
    names = [n.decode() for n in _names(250)]
    blocks = []
    for lo in range(0, 250, 100):
        raw = np.array((names[lo:lo + 100] + [""] * 100)[:100], dtype=dtype).tobytes()
        blocks.append(raw if codec is None else bytes(codec.encode(raw)))
    _arr(path + "/obs/_index", 250, 100, dtype, blocks, codec.get_config() if codec else None)
    assert names_cache.read_set(path, "cells") == set(names)


def test_probe13_vlen_bytes_is_right_or_refused(tmp_path):
    from annzarro.agent import names_cache
    path = str(tmp_path / "b.zarr")
    _root(path)
    _arr(path + "/obs/_index", 50, 50, "|O", [_vlen(_names(50))], None, [{"id": "vlen-bytes"}])
    got = _read_or_refused(path)
    assert got is None or got == {n.decode() for n in _names(50)}


@pytest.mark.parametrize("kind", ["sharded_vlen", "sharded_fixed", "fixed_gzip"])
def test_probe13_format_3_is_right_or_refused(kind, tmp_path):
    from annzarro.tests import zarr_compat
    if not zarr_compat.ZARR_V3:
        pytest.skip("format 3 needs zarr 3")
    import numpy as np
    import zarr
    from annzarro.agent import names_cache
    path = str(tmp_path / "s.zarr")
    root = zarr.open_group(path, mode="w", zarr_format=3)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    names = [n.decode() for n in _names(400)]
    for g, values in (("obs", names), ("var", ["g1", "g2"])):
        group = root.create_group(g)
        group.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
        fixed = g == "obs" and kind != "sharded_vlen"
        more = {"shards": (200,), "chunks": (50,)} if g == "obs" and kind.startswith("sharded") else {"chunks": (len(values),)}
        a = group.create_array("_index", shape=(len(values),), dtype="U20" if fixed else str, **more)
        a[...] = np.array(values, dtype="U20") if fixed else np.array(values, dtype=object)
        a.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    got = _read_or_refused(path)
    print(f"\nMEM13 {kind}: {'refused' if got is None else len(got)}")
    assert got is None or got == set(names)
