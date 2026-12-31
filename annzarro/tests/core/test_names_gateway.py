"""The names an agent's call reads (``core.names_gateway``): the same names the readers list, or none; every byte made by a decoder that stops where the
room does; and one read at a time. Synthetic names only."""
import os
import struct
import threading
import time
import tracemalloc

import numcodecs
import numpy as np
import pytest

from annzarro.core import get_reader
from annzarro.core import names_gateway as ng
from annzarro.tests import zarr_compat

VLEN = {
    "barcodes": [f"AAAC{i:06d}-1" for i in range(2500)],
    "lengths": [f"cell_{i}_" + "x" * (i % 37) for i in range(2500)],
    "text": ["é", "漢字", "naïve", "😀x", "", "a\nb", "q" * 256, "r" * 512, "s" * 255, "two  spaces"] * 250,
    "empty": [""] * 2500,
    "long": ["n" * (70_000 + i) if i % 500 == 0 else f"c{i}" for i in range(2500)],
}
NUL = ["a\0b", "\0", "c\0\0d", "plain", "\0\0\0\0", "e"] * 400          # zarr keeps these; HDF5 cannot store them


# ------------------------------------------------------------------------------------------------ the stores

def _frame(path, fmt=2):
    import zarr
    root = zarr.open_group(path, mode="w", zarr_format=fmt) if zarr_compat.ZARR_V3 else zarr_compat.open_group(path, mode="w")
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    for name in ("obs", "var"):
        group = root.create_group(name)
        group.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    _array(root["var"], "_index", ["g1", "g2"], 2, None, fmt)
    return root


def _array(group, name, values, chunk, codec=None, fmt=2, **kw):
    """A 1-D array: strings as ``vlen-utf8``, anything else with its dtype; ``codec`` is a numcodecs compressor or, in format 3, zarr's codecs."""
    values, vlen = np.asarray(values), kw.pop("vlen", True)
    text = values.dtype.kind in "OU" and vlen
    if zarr_compat.ZARR_V3:
        out = group.create_array(name, shape=values.shape, chunks=(chunk,), dtype=str if text else values.dtype, compressors=codec, **kw)
        out[...] = values.astype(object if text else values.dtype)
    else:
        out = group.create_dataset(name, shape=values.shape, chunks=(chunk,), dtype=object if text else values.dtype, compressor=codec,
                                   object_codec=numcodecs.VLenUTF8() if text else None, **kw)
        out[...] = values.astype(object) if text else values
    return out


def _group(parent, kind):
    group = parent.create_group("_index")
    group.attrs.update({"encoding-type": kind, "encoding-version": "0.2.0" if kind == "categorical" else "0.1.0", "ordered": False})
    return group


def _h5(path, make):
    import h5py
    with h5py.File(path, "w") as f:
        f.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
        for name in ("obs", "var"):
            f.create_group(name).attrs.update({"_index": "_index", "encoding-type": "dataframe", "encoding-version": "0.2.0"})
        f["var"].create_dataset("_index", data=[b"g1", b"g2"], dtype=h5py.string_dtype("utf-8"))
        make(f["obs"])
    return path


def _read(path, entity="cells", limit=ng.READ_LIMIT):
    """Every name the gateway gives, in order."""
    return [n for piece in get_reader(path).name_stream(path, entity).pieces(ng.Budget(limit)) for n in piece]


def _same_as_the_reader(path):
    """The gateway's names are the ones the reader lists: as a set (the check) and row by row (while a tool runs), all rows and some."""
    reader = get_reader(path)
    plain = [n.decode() if isinstance(n, bytes) else n for n in reader.get_cell_gene_names(path, "cells", disable_caching=True)]
    assert set(_read(path)) == {str(n) for n in plain if n is not None}
    rows = np.array([0, 3, 4, len(plain) // 2, len(plain) - 1])
    with ng.bounded():
        assert reader.get_cell_gene_names(path, "cells", disable_caching=True) == plain
        assert reader.get_cell_gene_names_at(path, "cells", rows, disable_caching=True) == [plain[i] for i in rows]
    return plain


ZARR2 = {"none": None, "gzip": numcodecs.GZip(5), "zlib": numcodecs.Zlib(5), "blosc": numcodecs.Blosc("lz4"), "blosc_bit": numcodecs.Blosc("zstd", 3, 2),
         "lz4": numcodecs.LZ4(), "zstd": numcodecs.Zstd(3)}


@pytest.mark.parametrize("chunk", [1000, 2500, 7000], ids=["chunks", "one_chunk", "longer_than_the_axis"])
@pytest.mark.parametrize("codec", list(ZARR2))
@pytest.mark.parametrize("names", list(VLEN) + ["nul"])
def test_zarr_strings(names, codec, chunk, tmp_path):
    path, values = str(tmp_path / "s.zarr"), VLEN.get(names, NUL)
    _array(_frame(path)["obs"], "_index", np.array(values, dtype=object), chunk, ZARR2[codec])
    assert _same_as_the_reader(path) == values


@pytest.mark.parametrize("codecs", ["default", "none", "gzip", "blosc", "crc32c", "zstd_crc32c"])
@pytest.mark.parametrize("names", list(VLEN) + ["nul"])
def test_zarr_format_3_strings(names, codecs, tmp_path):
    if not zarr_compat.ZARR_V3:
        pytest.skip("format 3 needs zarr 3")
    from zarr import codecs as zc
    path, values = str(tmp_path / "s.zarr"), VLEN.get(names, NUL)
    codec = {"default": "auto", "none": None, "gzip": zc.GzipCodec(), "blosc": zc.BloscCodec(), "crc32c": [zc.Crc32cCodec()],
             "zstd_crc32c": [zc.ZstdCodec(), zc.Crc32cCodec()]}[codecs]
    _array(_frame(path, 3)["obs"], "_index", np.array(values, dtype=object), 1000, codec, 3)
    assert _same_as_the_reader(path) == values


FIXED = {"U": np.array(VLEN["barcodes"], dtype="<U14"), "U_big": np.array(VLEN["barcodes"], dtype=">U14"), "U_text": np.array(["é", "漢字", "", "x\ny"] * 500),
         "S": np.array(VLEN["barcodes"], dtype="S20"), "int": np.arange(2000, dtype="<i8") - 5, "int_big": np.arange(2000, dtype=">i4"), "float": np.arange(2000) / 4}


@pytest.mark.parametrize("fmt", [2, 3])
@pytest.mark.parametrize("codec", ["none", "gzip", "blosc"])
@pytest.mark.parametrize("values", list(FIXED))
def test_zarr_fixed_width(values, codec, fmt, tmp_path):
    if fmt == 3 and not zarr_compat.ZARR_V3:
        pytest.skip("format 3 needs zarr 3")
    path, codecs = str(tmp_path / "s.zarr"), ZARR2[codec]
    if fmt == 3 and codecs is not None:
        from zarr import codecs as zc
        codecs = {"gzip": zc.GzipCodec(), "blosc": zc.BloscCodec()}[codec]
    _array(_frame(path, fmt)["obs"], "_index", FIXED[values], 700, codecs, fmt, vlen=False)
    _same_as_the_reader(path)


@pytest.mark.parametrize("fmt", [2, 3])
@pytest.mark.parametrize("codec", ["none", "blosc"])
@pytest.mark.parametrize("kind", ["categorical", "categorical_big_endian", "categorical_0_7", "nullable"])
def test_zarr_groups(kind, codec, fmt, tmp_path):
    if fmt == 3 and not zarr_compat.ZARR_V3:
        pytest.skip("format 3 needs zarr 3")
    path = str(tmp_path / "s.zarr")
    codecs = ZARR2[codec]
    if fmt == 3 and codecs is not None:
        from zarr import codecs as zc
        codecs = zc.BloscCodec()
    obs, names = _frame(path, fmt)["obs"], np.array(VLEN["lengths"][:50], dtype=object)
    codes = (np.arange(3000) * 7) % 45                                    # five categories no row uses
    codes[::11] = -1
    if kind == "nullable":
        group = _group(obs, "nullable-string-array")
        _array(group, "values", names[codes], 1000, codecs, fmt)
        _array(group, "mask", codes < 0, 900, codecs, fmt)
    elif kind == "categorical_0_7":
        _array(obs.create_group("__categories"), "_index", names, 20, codecs, fmt)
        _array(obs, "_index", codes.astype("i1"), 1000, codecs, fmt).attrs["categories"] = "__categories/_index"
    else:
        group = _group(obs, "categorical")
        _array(group, "codes", codes.astype(">i2" if kind.endswith("endian") else "<i4"), 1000, codecs, fmt)
        _array(group, "categories", names, 20, codecs, fmt)
    got = _same_as_the_reader(path)
    assert got[0] is None and len(got) == 3000


def test_zarr_chunks_that_were_never_written(tmp_path):
    """A missing chunk is the fill value for the rows of the axis: strings, codes (one category, all codes 0) and a fixed width."""
    for k, (values, fill) in enumerate([(np.array(VLEN["barcodes"], dtype=object), ""), (np.array(VLEN["barcodes"], dtype="<U14"), "")]):
        path = str(tmp_path / f"{k}.zarr")
        _array(_frame(path)["obs"], "_index", values, 1000, None, vlen=k == 0, fill_value=fill)
        os.remove(os.path.join(path, "obs", "_index", "1"))
        got = _same_as_the_reader(path)
        assert got[1000:2000] == [""] * 1000 and got[2000] == values[2000]
    path = str(tmp_path / "c.zarr")
    group = _group(_frame(path)["obs"], "categorical")
    _array(group, "codes", np.zeros(5000, dtype="i1"), 1000, None, fill_value=0)
    _array(group, "categories", np.array(["only", "unused"], dtype=object), 2)
    for name in os.listdir(os.path.join(path, "obs", "_index", "codes")):
        if name.isdigit():
            os.remove(os.path.join(path, "obs", "_index", "codes", name))
    assert _same_as_the_reader(path) == ["only"] * 5000 and _read(path) == ["only"]


def test_an_axis_without_an_index_is_named_by_position(tmp_path):
    path = str(tmp_path / "s.zarr")
    root = _frame(path)
    _array(root["obs"], "other", np.arange(70_000), 10_000)
    assert _same_as_the_reader(path) == [str(i) for i in range(70_000)]


# ------------------------------------------------------------------------------------------------ .h5ad

H5 = {"contiguous": {}, "gzip": {"chunks": (1000,), "compression": "gzip"}, "gzip_shuffle": {"chunks": (1000,), "compression": "gzip", "shuffle": True},
      "lzf": {"chunks": (1000,), "compression": "lzf"}, "chunked": {"chunks": (700,)}, "longer_than_the_axis": {"chunks": (9000,), "maxshape": (None,), "compression": "gzip"}}


@pytest.mark.parametrize("layout", list(H5))
@pytest.mark.parametrize("names", list(VLEN))
def test_h5ad_strings(names, layout, tmp_path):
    import h5py
    path = _h5(str(tmp_path / "s.h5ad"), lambda obs: obs.create_dataset("_index", data=np.array(VLEN[names], dtype=object), dtype=h5py.string_dtype("utf-8"), **H5[layout]))
    assert _same_as_the_reader(path) == VLEN[names]


@pytest.mark.parametrize("layout", list(H5) + ["fletcher32", "gzip_shuffle_fletcher32"])
@pytest.mark.parametrize("values", ["S", "int", "int_big", "float", "utf8"])
def test_h5ad_fixed_width(values, layout, tmp_path):
    import h5py
    how = H5.get(layout) or {"fletcher32": {"chunks": (1000,), "fletcher32": True}, "contiguous": {}}.get(
        layout, {"chunks": (1000,), "fletcher32": True, "shuffle": True, "compression": "gzip"})
    data, kw = (FIXED[values], {}) if values != "utf8" else (np.char.encode(FIXED["U_text"], "utf-8").astype(h5py.string_dtype("utf-8", 9)), {})
    path = _h5(str(tmp_path / "s.h5ad"), lambda obs: obs.create_dataset("_index", data=data, **kw, **how))
    _same_as_the_reader(path)


@pytest.mark.parametrize("layout", list(H5))
@pytest.mark.parametrize("kind", ["categorical", "categorical_0_7", "nullable"])
def test_h5ad_groups(kind, layout, tmp_path):
    import h5py
    names, codes, text = np.array(VLEN["text"][:50] + VLEN["lengths"][:30], dtype=object), (np.arange(3000) * 7) % 70, h5py.string_dtype("utf-8")
    codes[::11] = -1

    def make(obs):
        if kind == "nullable":
            group = _group(obs, "nullable-string-array")
            group.create_dataset("values", data=names[codes], dtype=text, **H5[layout])
            group.create_dataset("mask", data=codes < 0, **H5[layout])
        elif kind == "categorical":
            group = _group(obs, "categorical")
            group.create_dataset("codes", data=codes.astype("i2"), **H5[layout])
            group.create_dataset("categories", data=names, dtype=text)
        else:
            categories = obs.create_group("__categories").create_dataset("_index", data=names, dtype=text)
            obs.create_dataset("_index", data=codes.astype("i1"), **H5[layout]).attrs["categories"] = categories.ref
    got = _same_as_the_reader(_h5(str(tmp_path / "s.h5ad"), make))
    assert got[0] is None and len(got) == 3000


def test_h5ad_as_anndata_writes_it(tmp_path):
    import anndata
    import pandas as pd
    for k, compression in enumerate([None, "gzip", "lzf"]):
        path = str(tmp_path / f"{k}.h5ad")
        names = [f"SAMPLE_{i:07d}" + "x" * (i % 5) for i in range(40_000)]
        anndata.AnnData(X=np.zeros((40_000, 1), dtype="f4"), obs=pd.DataFrame(index=names), var=pd.DataFrame(index=["g"])).write_h5ad(path, compression=compression)
        assert _same_as_the_reader(path) == names


def test_h5ad_strings_whose_references_are_in_any_order(tmp_path):
    """References mixed over the collections, some twice: the collections are then walked, and the names are still the reader's."""
    import h5py
    names = [f"cell_{i}_" + "y" * (i % 90) for i in range(20_000)]
    order = np.random.default_rng(3).integers(0, 20_000, size=20_000)

    def make(obs):
        ds = obs.create_dataset("_index", data=names, dtype=h5py.string_dtype("utf-8"), chunks=(20_000,))
        _, raw = ds.id.read_direct_chunk((0,))
        ds.id.write_direct_chunk((0,), np.frombuffer(raw, dtype="V16")[order].tobytes())
    assert _same_as_the_reader(_h5(str(tmp_path / "s.h5ad"), make)) == [names[i] for i in order]


def test_h5ad_behind_a_user_block_and_with_chunks_left_out(tmp_path):
    import h5py
    path = str(tmp_path / "s.h5ad")
    with h5py.File(path, "w", userblock_size=1024) as f:
        for name, n in (("obs", 5000), ("var", 2)):
            group = f.create_group(name)
            group.attrs["_index"] = "_index"
            ds = group.create_dataset("_index", shape=(n,), dtype=h5py.string_dtype("utf-8"), chunks=(1000,) if n > 2 else None)
            if n > 2:
                ds[:1000], ds[3000:] = VLEN["lengths"][:1000], VLEN["text"][:2000]
    assert _same_as_the_reader(path) == VLEN["lengths"][:1000] + [""] * 2000 + VLEN["text"][:2000]


def test_h5ad_filters_left_out_for_one_chunk(tmp_path):
    """``filter_mask``: a chunk HDF5 could not make smaller is stored without gzip."""
    import h5py
    names = FIXED["S"][:2000]

    def make(obs):
        ds = obs.create_dataset("_index", data=names, chunks=(1000,), compression="gzip", shuffle=True)
        planes = np.frombuffer(names[1000:].tobytes(), dtype="u1").reshape(1000, 20).T.tobytes()
        ds.id.write_direct_chunk((1000,), planes, filter_mask=2)
    assert _same_as_the_reader(_h5(str(tmp_path / "a.h5ad"), make)) == [n.decode() for n in names.tolist()]


# ------------------------------------------------------------------------------------------------ refused, and before it is made

LARGE = 400 << 20


def _peak(path):
    """``(what reading the names gave or why not, the most bytes it held)``."""
    tracemalloc.start()
    try:
        try:
            got = sum(map(len, get_reader(path).name_stream(path, "cells").pieces(ng.Budget(ng.READ_LIMIT))))
        except ng.NotRead as exc:
            got = str(exc)
        return got, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _refused(path, most=40 << 20):
    got, peak = _peak(path)
    assert isinstance(got, str), f"read {got} names"
    assert peak < most, f"{got}: {peak / 2**20:.0f} MB were held"
    return got


def _swap_chunk(path, data, array="_index", chunk="0"):
    with open(os.path.join(path, "obs", *array.split("/"), chunk), "wb") as fh:
        fh.write(data)


def test_a_blosc_chunk_of_one_block_of_400_mb(tmp_path):
    """Its size is in the room; what blosc's threads work in beside it is three blocks."""
    path = str(tmp_path / "s.zarr")
    _array(_frame(path)["obs"], "_index", np.array(["a", "b"], dtype=object), 2, numcodecs.Blosc("lz4"))
    _swap_chunk(path, numcodecs.Blosc("zstd", clevel=9, shuffle=0, blocksize=LARGE).encode(np.zeros(LARGE, dtype="u1")))
    assert "would hold" in _refused(path)


def test_a_zstd_chunk_that_states_no_size(tmp_path):
    path = str(tmp_path / "s.zarr")
    _array(_frame(path)["obs"], "_index", np.array(["a", "b"], dtype=object), 2, numcodecs.Zstd())
    raw = numcodecs.VLenUTF8().encode(np.array(["a", "b"], dtype=object))
    _swap_chunk(path, b"\x28\xb5\x2f\xfd\x00\x58" + (len(raw) << 3 | 1).to_bytes(3, "little") + bytes(raw))          # one raw block, no content size
    if zarr_compat.ZARR_V3:                                                     # the older numcodecs does not read such a frame at all
        assert numcodecs.Zstd().decode(open(os.path.join(path, "obs", "_index", "0"), "rb").read()) == bytes(raw), "control: it is a zstd frame"
    assert "states None" in _refused(path)


@pytest.mark.parametrize("what", ["codes", "mask"])
def test_a_chunk_of_codes_or_flags_far_longer_than_its_axis(what, tmp_path):
    """An axis of 1,000 rows in a chunk of 600 million: refused by rows times item size, whether or not the file is there."""
    path, rows = str(tmp_path / "s.zarr"), 600_000_000
    group = _group(_frame(path)["obs"], "categorical" if what == "codes" else "nullable-string-array")
    names = np.array([f"c{i}" for i in range(1000)], dtype=object)
    _array(group, "categories" if what == "codes" else "values", names, 1000)
    kw = {"shape": (1000,), "chunks": (rows,), "dtype": "i1" if what == "codes" else bool, "fill_value": 0}
    zarr_compat.new_array(group, what, **kw)
    assert f"{rows:,} bytes" in _refused(path)
    with open(os.path.join(path, "obs", "_index", what, "0"), "wb") as fh:
        fh.write(numcodecs.Blosc("lz4").encode(b"\0" * 1000))
    assert f"{rows:,} bytes" in _refused(path)


def test_an_axis_of_chunks_that_were_never_written_ends(tmp_path, monkeypatch):
    """Ten billion rows, no file: the work of a read is bounded too, for every other request waits for it."""
    monkeypatch.setattr(ng, "MADE_LIMIT", 1 << 30)          # chosen: an eighth, or a slow machine meets the bound of the time first
    path = str(tmp_path / "s.zarr")
    zarr_compat.new_array(_frame(path)["obs"], "_index", shape=(10_000_000_000,), chunks=(1000,), dtype="S4", fill_value=b"")
    start = time.monotonic()
    assert "decode to more than" in _refused(path)
    assert time.monotonic() - start < 30


def test_a_chunk_that_is_cut_short_or_changed_is_never_a_wrong_name(tmp_path):
    """Every codec, a byte changed or the end missing: the names, or none."""
    rng = np.random.default_rng(5)
    for label, codec in ZARR2.items():
        path = str(tmp_path / f"{label}.zarr")
        _array(_frame(path)["obs"], "_index", np.arange(5000, dtype="<i8"), 5000, codec)
        good = open(os.path.join(path, "obs", "_index", "0"), "rb").read()
        _swap_chunk(path, good[:len(good) // 2])
        _refused(path)
        _swap_chunk(path, b"")
        _refused(path)
        if label in ("gzip", "zlib"):                                          # the codecs that hold a checksum of what they decode to
            for at in rng.integers(0, len(good), size=40):
                _swap_chunk(path, good[:at] + bytes([good[at] ^ 64]) + good[at + 1:])
                try:
                    assert _read(path) == [str(i) for i in range(5000)]
                except ng.NotRead:
                    pass


def _h5_index(tmp_path, make, name="s.h5ad"):
    return _h5(str(tmp_path / name), make)


@pytest.mark.parametrize("layout", ["scaleoffset", "shuffle_only", "virtual", "external", "nbit", "szip_code"])
def test_an_h5ad_layout_with_no_bounded_decoder(layout, tmp_path):
    import h5py

    def make(obs):
        values = np.arange(1000, dtype="i4")
        if layout == "scaleoffset":
            obs.create_dataset("_index", data=values, chunks=(1000,), scaleoffset=0)
        elif layout == "shuffle_only":
            obs.create_dataset("_index", data=values, chunks=(1000,), shuffle=True)
        elif layout == "virtual":
            obs.create_dataset("other", data=values)
            source = h5py.VirtualLayout(shape=(1000,), dtype="i4")
            source[:] = h5py.VirtualSource(obs["other"])
            obs.create_virtual_dataset("_index", source)
        elif layout == "external":
            (tmp_path / "raw.bin").write_bytes(values.tobytes())
            obs.create_dataset("_index", shape=(1000,), dtype="i4", external=[(str(tmp_path / "raw.bin"), 0, 4000)])
        else:
            plist = h5py.h5p.create(h5py.h5p.DATASET_CREATE)
            plist.set_chunk((1000,))
            plist.set_filter(h5py.h5z.FILTER_NBIT if layout == "nbit" else 32015, h5py.h5z.FLAG_OPTIONAL, ())
            h5py.h5d.create(obs.id, b"_index", h5py.h5t.NATIVE_INT32, h5py.h5s.create_simple((1000,)), plist)
    path = _h5_index(tmp_path, make)
    if layout == "shuffle_only":
        assert _read(path) == [str(i) for i in range(1000)], "shuffle alone is undone by the gateway"
        return
    with pytest.raises(Exception) as caught:                                    # an external file is refused before, where the store is opened
        _read(path)
    assert layout == "external" or isinstance(caught.value, ng.NotRead), caught.value


def test_h5ad_references_that_lie(tmp_path):
    """A huge length, no address, an address outside the file, an index its collection does not hold, another length than the string's."""
    import h5py
    names = [f"cell_{i:04d}" for i in range(1000)]

    def lie(**change):
        def make(obs):
            ds = obs.create_dataset("_index", data=names, dtype=h5py.string_dtype("utf-8"), chunks=(1000,))
            _, raw = ds.id.read_direct_chunk((0,))
            references = np.frombuffer(raw, dtype=ng._REFERENCE).copy()
            for field, value in change.items():
                references[field][500] = value
            ds.id.write_direct_chunk((0,), references.tobytes())
        return _h5_index(tmp_path, make, "_".join(change) + str(len(os.listdir(tmp_path))) + ".h5ad")
    assert _read(lie(length=9)) == names, "control: nothing changed"
    for change in ({"length": 2**32 - 1}, {"length": 2**29}, {"length": 8}, {"length": 10}, {"address": 0}, {"address": 2**63}, {"address": 2**50},
                   {"address": 2**64 - 1}, {"index": 0}, {"index": 60_000}):
        _refused(lie(**change))


def test_an_h5ad_heap_collection_far_larger_than_the_names_in_it(tmp_path):
    """The header of a collection says 2 GB; the file is made that long without holding it."""
    import h5py
    path = _h5_index(tmp_path, lambda obs: obs.create_dataset("_index", data=["a", "b", "c"], dtype=h5py.string_dtype("utf-8"), chunks=(3,)))
    with h5py.File(path, "r") as f:
        address = int(np.frombuffer(f["obs/_index"].id.read_direct_chunk((0,))[1], dtype=ng._REFERENCE)["address"][0])
    with open(path, "r+b") as fh:
        fh.seek(address)
        assert fh.read(4) == b"GCOL"
        fh.seek(address + 8)
        fh.write(struct.pack("<Q", 2 << 30))
        fh.seek(address + 16)
        fh.write(struct.pack("<H", 9))                                         # the first object has another number: the collection has to be walked
    with h5py.File(path, "r") as f:
        with pytest.raises(ng.NotRead, match="heap collection would hold"):
            list(ng.H5Dataset(f["obs/_index"]).pieces(ng.Budget(ng.READ_LIMIT)))


def test_a_name_with_one_wide_character_counts_four_bytes_a_character(tmp_path):
    """Python keeps a string at the width of its widest character: 60 million letters and one emoji are 240 MB."""
    data = np.frombuffer(numcodecs.VLenUTF8().encode(np.array(["x" * 60_000_000 + "😀"], dtype=object)), dtype="u1")
    with pytest.raises(ng.NotRead):
        list(ng.vlen_names(data, 1, 1, ng.Budget(240_000_000)))


# ------------------------------------------------------------------------------------------------ what a read may hold beside the chunk

@pytest.mark.parametrize("names", ["one", "empty", "barcode", "nul", "wide", "mixed"])
def test_what_parsing_holds_is_inside_what_is_set_aside_for_it(names):
    made = {"one": ["a"] * 200_000, "empty": ["", "abc"] * 100_000, "barcode": VLEN["barcodes"] * 80, "nul": ["a\0", "b"] * 100_000,
            "wide": ["漢" * (i % 9 + 1) for i in range(200_000)], "mixed": ["x" * (i % 40) for i in range(200_000)]}[names]
    data = np.frombuffer(numcodecs.VLenUTF8().encode(np.array(made, dtype=object)), dtype="u1")
    tracemalloc.start()
    try:
        for _ in ng.vlen_names(data, len(made), len(made), ng.Budget(1 << 40)):
            pass
        assert tracemalloc.get_traced_memory()[1] < ng.WORKSPACE
    finally:
        tracemalloc.stop()


def test_what_parsing_an_h5ad_heap_holds_is_inside_what_is_set_aside_for_it(tmp_path):
    import h5py
    made = ["x" * (i % 40) for i in range(200_000)]
    path = _h5_index(tmp_path, lambda obs: obs.create_dataset("_index", data=made, dtype=h5py.string_dtype("utf-8")))
    with h5py.File(path, "r", driver="sec2") as f:
        tracemalloc.start()
        try:
            for _ in ng.H5Dataset(f["obs/_index"]).pieces(ng.Budget(1 << 40)):
                pass
            assert tracemalloc.get_traced_memory()[1] < ng.WORKSPACE
        finally:
            tracemalloc.stop()


# ------------------------------------------------------------------------------------------------ one read at a time

def _in_thread(work):
    out = []

    def run():
        try:
            out.append(work())
        except BaseException as exc:                                           # noqa: BLE001
            out.append(exc)
    thread = threading.Thread(target=run)
    thread.start()
    return thread, out


def test_the_turn_is_one_threads_may_be_asked_again_and_is_given_back_by_an_exception(monkeypatch):
    monkeypatch.setattr(ng, "WAIT_S", 0.2)

    def take():
        with ng.turn():
            return "taken"
    with pytest.raises(KeyError):
        with ng.turn(), ng.turn():                                             # a second axis, asked for by the thread that reads
            thread, out = _in_thread(take)
            thread.join()
            assert isinstance(out[0], ng.NotRead) and out[0].cause is ng.Cause.BUSY
            raise KeyError("a store that fails")
    thread, out = _in_thread(take)
    thread.join()
    assert out == ["taken"]


def test_the_readers_list_names_through_the_gateway_only_while_bounded(tmp_path):
    path = str(tmp_path / "s.zarr")
    _array(_frame(path)["obs"], "_index", np.array(["a", "b"], dtype=object), 2)
    assert not ng.active()
    with ng.bounded():
        assert ng.active()
        thread, out = _in_thread(ng.active)
        thread.join()
        assert out == [False], "the page's threads are not"
        with ng.bounded():
            pass
        assert ng.active()
    assert not ng.active()


def _old_categorical(tmp_path):
    """A store of anndata 0.7: the column ``old`` is codes, its categories stand in ``__categories/old``. Gives the reader and the column."""
    path = str(tmp_path / "old.zarr")
    obs = _frame(path)["obs"]
    _array(obs, "_index", np.array([f"cell_{i}" for i in range(4)], dtype=object), 4)
    _array(obs.create_group("__categories"), "old", np.array(["lo", "hi"], dtype=object), 2)
    _array(obs, "old", np.array([0, 1, 1, 0], dtype="i1"), 4).attrs["categories"] = "__categories/old"
    reader = get_reader(path)
    return reader, reader._get_root(dataset_path=path)["obs"]["old"]


def test_categories_of_an_old_column_that_cannot_be_read_are_named_and_a_stall_stays_a_stall(tmp_path, monkeypatch):
    from annzarro.core import string_chunks
    from annzarro.core.remote import RemoteTimeout
    reader, column = _old_categorical(tmp_path)
    assert reader._legacy_categories(column).tolist() == ["lo", "hi"], "the case: it reads"

    def failing(error):
        def as_text(values):
            raise error
        return as_text
    monkeypatch.setattr(string_chunks, "as_text", failing(OSError("a broken chunk")))
    with pytest.raises(KeyError, match="categories of column 'old'.*are not in the store"):
        reader._legacy_categories(column)
    monkeypatch.setattr(string_chunks, "as_text", failing(TimeoutError("quiet")))
    with pytest.raises(RemoteTimeout):
        reader._legacy_categories(column)


def test_a_store_that_does_not_open_is_said_in_our_own_words(tmp_path, monkeypatch):
    from annzarro.core.user_error import is_own
    reader, _ = _old_categorical(tmp_path)
    monkeypatch.setattr(reader, "_get_root", lambda dataset_path: None)
    with pytest.raises(ValueError, match="Unable to access dataset") as said:
        reader.name_stream(str(tmp_path / "old.zarr"), "cells")
    assert is_own(said.value)
