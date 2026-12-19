"""The names an agent's call reads (``core.names_gateway``): the same names the readers list, or none; every byte made by a decoder that stops where the
room does; and one read at a time. Synthetic names only."""
import gzip
import os
import struct
import threading
import time
import tracemalloc
import zlib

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
