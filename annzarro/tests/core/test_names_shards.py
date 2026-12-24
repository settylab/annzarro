"""The names of a store whose arrays are sharded (zarr format 3, what ``adata.write_zarr(path)`` writes by default): the gateway gives the names anndata reads, and
of a shard whose index or chunks are not what they should be it gives none, whatever the index says, within the memory of any other read. Synthetic names only."""
import json
import os
import subprocess
import sys
import time

import numpy as np
import pytest

from annzarro.core import names_gateway as ng
from annzarro.tests import zarr_compat
from annzarro.tests.core.test_names_gateway import FIXED, NUL, VLEN, _array, _frame, _group, _peak, _read, _refused, _same_as_the_reader

pytestmark = pytest.mark.skipif(not zarr_compat.ZARR_V3, reason="shards need zarr 3")
ABSENT = 2 ** 64 - 1


def _codec(path, array="_index"):
    """The one codec of a sharded array of ``obs``, from its metadata."""
    codecs = json.load(open(os.path.join(path, "obs", *array.split("/"), "zarr.json")))["codecs"]
    assert [c["name"] for c in codecs] == ["sharding_indexed"], "control: the array is sharded"
    return codecs[0]["configuration"]


# ------------------------------------------------------------------------------------------------ as anndata writes it, no option set

def _index(kind, n):
    import pandas as pd
    names = [f"SAMPLE_A_{i:07d}" + "x" * (i % 5) for i in range(n)]
    if kind == "string":
        return pd.Index(names), ["_index/values", "_index/mask"]
    if kind == "text":
        return pd.Index([f"{i} é漢字 a\nb {'😀' * (i % 3)}" for i in range(n)]), ["_index/values"]
    if kind == "categorical":
        return pd.CategoricalIndex([names[i * 7 % 900] if i % 11 else None for i in range(n)]), ["_index/codes", "_index/categories"]
    if kind == "nullable":
        return pd.Index(pd.array([name if i % 13 else None for i, name in enumerate(names)], dtype="string")), ["_index/values", "_index/mask"]
    return pd.Index(np.arange(n) * 3 - 5), ["_index"]


@pytest.mark.skipif(not zarr_compat.anndata_shards(), reason="the installed anndata writes no shards by default")
@pytest.mark.parametrize("n", [1, 3000, 320_000])
@pytest.mark.parametrize("kind", ["string", "text", "categorical", "nullable", "integer"])
def test_the_names_of_a_store_as_anndata_writes_it(kind, n, tmp_path):
    import anndata
    import pandas as pd
    path = str(tmp_path / "s.zarr")
    index, arrays = _index(kind, n)
    adata = anndata.AnnData(X=np.zeros((n, 2), dtype="f4"), obs=pd.DataFrame(index=[str(i) for i in range(n)]), var=pd.DataFrame(index=["g1", "g2"]))
    adata.obs.index = index
    adata.write_zarr(path)
    per = [json.load(open(os.path.join(path, "obs", *a.split("/"), "zarr.json")))["chunk_grid"]["configuration"]["chunk_shape"][0] // _codec(path, a)["chunk_shape"][0] for a in arrays]
    assert n < 320_000 or per[0] > 1, "control: a shard of several chunks"
    own = [None if pd.isna(name) else str(name) for name in anndata.read_zarr(path).obs.index]
    assert own == [None if pd.isna(name) else str(name) for name in index], "control"
    assert set(_read(path)) == {name for name in own if name is not None}
    assert [None if name is None else str(name) for name in _same_as_the_reader(path)] == own if n > 4 else _read(path) == [x for x in own if x is not None]


# ------------------------------------------------------------------------------------------------ other layouts of shards

def _sharded(group, name, values, inner=200, shard=1000, codecs=None, vlen=True, fill=None, **kw):
    """An array in shards of ``shard`` rows with chunks of ``inner`` rows; ``codecs``: the compressors of a chunk; ``kw``: of the sharding codec."""
    from zarr import codecs as zc
    values = np.asarray(values)
    text = values.dtype.kind in "OU" and vlen
    first = zc.VLenUTF8Codec() if text else zc.BytesCodec(endian="big" if values.dtype.byteorder == ">" else "little")
    coding = zc.ShardingCodec(chunk_shape=(inner,), codecs=[first, *([zc.ZstdCodec()] if codecs is None else codecs)], **kw)
    more = {} if fill is None else {"fill_value": fill}
    out = group.create_array(name, shape=values.shape, chunks=(shard,), dtype=str if text else values.dtype, serializer=coding, compressors=None, **more)
    out[...] = values.astype(object) if text else values
    return out


@pytest.mark.parametrize("location", ["start", "end"])
@pytest.mark.parametrize("index", ["crc32c", "plain", "big_endian"])
@pytest.mark.parametrize("names", list(VLEN) + ["nul"])
def test_strings_wherever_the_index_is_and_however_it_is_written(names, index, location, tmp_path):
    from zarr import codecs as zc
    path, values = str(tmp_path / "s.zarr"), VLEN.get(names, NUL)
    coding = {"crc32c": [zc.BytesCodec(), zc.Crc32cCodec()], "plain": [zc.BytesCodec()], "big_endian": [zc.BytesCodec(endian="big"), zc.Crc32cCodec()]}[index]
    _sharded(_frame(path, 3)["obs"], "_index", np.array(values, dtype=object), index_codecs=coding, index_location=location)
    assert _codec(path)["index_location"] == location and len(_codec(path)["index_codecs"]) == len(coding), "control"
    assert _same_as_the_reader(path) == values


@pytest.mark.parametrize("codecs", ["none", "gzip", "blosc", "zstd_crc32c"])
@pytest.mark.parametrize("values", ["strings", *FIXED])
def test_the_chunks_of_a_shard_go_through_the_decoders_of_any_chunk(values, codecs, tmp_path):
    from zarr import codecs as zc
    path, data = str(tmp_path / "s.zarr"), np.array(VLEN["lengths"], dtype=object) if values == "strings" else FIXED[values]
    chosen = {"none": [], "gzip": [zc.GzipCodec()], "blosc": [zc.BloscCodec()], "zstd_crc32c": [zc.ZstdCodec(), zc.Crc32cCodec()]}[codecs]
    _sharded(_frame(path, 3)["obs"], "_index", data, codecs=chosen, vlen=values == "strings")
    _same_as_the_reader(path)


@pytest.mark.parametrize("inner,shard", [(1, 50), (7, 700), (1000, 1000), (3000, 9000)], ids=["one_row", "many", "one_chunk", "longer_than_the_axis"])
def test_shards_of_any_shape(inner, shard, tmp_path):
    path = str(tmp_path / "s.zarr")
    _sharded(_frame(path, 3)["obs"], "_index", np.array(VLEN["lengths"], dtype=object), inner, shard)
    assert _same_as_the_reader(path) == VLEN["lengths"]


def test_chunks_and_shards_that_were_never_written(tmp_path):
    """A chunk the index does not list and a shard with no file are the fill value for their rows; so are the codes of one category, all 0."""
    path, values = str(tmp_path / "s.zarr"), list(VLEN["barcodes"])
    values[200:600] = [""] * 400
    _sharded(_frame(path, 3)["obs"], "_index", np.array(values, dtype=object))
    index = np.frombuffer(_stored(path)[-84:-4], dtype="<u8").reshape(5, 2)
    assert (index == ABSENT).all(axis=1).tolist() == [False, True, True, False, False], "control: two chunks of the first shard are not there"
    os.remove(_shard(path, 1))
    assert _same_as_the_reader(path) == values[:1000] + [""] * 1000 + values[2000:]
    path = str(tmp_path / "c.zarr")
    group = _group(_frame(path, 3)["obs"], "categorical")
    _sharded(group, "codes", np.zeros(5000, dtype="i1"))
    _sharded(group, "categories", np.array(["only", "unused"], dtype=object), 2, 2)
    assert not os.path.exists(os.path.join(path, "obs", "_index", "codes", "c")), "control: no shard was written"
    assert _same_as_the_reader(path) == ["only"] * 5000 and _read(path) == ["only"]


# ------------------------------------------------------------------------------------------------ shards that lie

def _shard(path, k=0, array="_index"):
    return os.path.join(path, "obs", *array.split("/"), "c", str(k))


def _stored(path, k=0):
    with open(_shard(path, k), "rb") as fh:
        return fh.read()


def _crc(data):
    import google_crc32c
    return google_crc32c.value(bytes(data)).to_bytes(4, "little")


def _plain(tmp_path, name="s.zarr", **kw):
    """One shard of five chunks of 200 barcodes, its index at the end."""
    path = str(tmp_path / name)
    _sharded(_frame(path, 3)["obs"], "_index", np.array(VLEN["barcodes"][:1000], dtype=object), **kw)
    return path


def _entries(path):
    """``(the bytes of the chunks, the index)`` of the shard, the index as an array that can be changed."""
    data = _stored(path)
    return data[:-84], np.frombuffer(data[-84:-4], dtype="<u8").reshape(5, 2).copy()


def _write(path, chunks, index):
    index = np.asarray(index, dtype="<u8").tobytes()
    with open(_shard(path), "wb") as fh:
        fh.write(chunks + index + _crc(index))


def test_the_shard_the_tests_below_change_is_read(tmp_path):
    path = _plain(tmp_path)
    _write(path, *_entries(path))
    assert _same_as_the_reader(path) == VLEN["barcodes"][:1000]


OUTSIDE, OVERLAP = "outside its shard", "share bytes"


def _lie(what, chunks, index):
    size, first = len(chunks), int(np.argmin(index[:, 0]))
    if what == "offset_past_the_end":
        index[2, 0] = size + 84
    elif what == "offset_huge":
        index[2, 0] = 2 ** 63
    elif what == "sum_wraps_around":
        index[2] = 2 ** 64 - 10, 20
    elif what == "length_huge":
        index[2, 1] = 2 ** 63
    elif what == "length_one_past_the_chunks":
        last = int(np.argmax(index[:, 0]))
        index[last, 1] += 1
    elif what == "inside_the_index":
        index[2] = size, 16
    elif what == "only_the_offset_is_absent":
        index[2, 0] = ABSENT
    elif what == "only_the_length_is_absent":
        index[2, 1] = ABSENT
    elif what == "one_byte_shared":
        index[first, 1] += 1
    elif what == "all_the_same_chunk":
        index[:] = index[0]
    elif what == "one_holds_another":
        index[first] = 0, size
    return index


@pytest.mark.parametrize("what,why", [("offset_past_the_end", OUTSIDE), ("offset_huge", OUTSIDE), ("sum_wraps_around", OUTSIDE), ("length_huge", OUTSIDE),
                                      ("length_one_past_the_chunks", OUTSIDE), ("inside_the_index", OUTSIDE), ("only_the_offset_is_absent", OUTSIDE),
                                      ("only_the_length_is_absent", OUTSIDE), ("one_byte_shared", OVERLAP), ("all_the_same_chunk", OVERLAP), ("one_holds_another", OVERLAP)])
def test_an_index_that_lies(what, why, tmp_path):
    path = _plain(tmp_path)
    chunks, index = _entries(path)
    _write(path, chunks, _lie(what, chunks, index))
    assert why in _refused(path)


def test_an_index_at_the_start_is_not_a_chunk_either(tmp_path):
    path = _plain(tmp_path, index_location="start")
    data = _stored(path)
    index = np.frombuffer(data[:80], dtype="<u8").reshape(5, 2).copy()
    assert index[:, 0].min() == 84, "control: the chunks come after the index"
    index[int(np.argmin(index[:, 0]))] = 80, 4
    with open(_shard(path), "wb") as fh:
        fh.write(index.tobytes() + _crc(index.tobytes()) + data[84:])
    assert OUTSIDE in _refused(path)


def test_a_changed_index_does_not_match_its_checksum(tmp_path):
    path = _plain(tmp_path)
    data = bytearray(_stored(path))
    data[-84] ^= 1
    with open(_shard(path), "wb") as fh:
        fh.write(data)
    assert "checksum" in _refused(path)


@pytest.mark.parametrize("size", [0, 3, 83])
def test_a_shard_shorter_than_its_index(size, tmp_path):
    path = _plain(tmp_path)
    data = _stored(path)
    with open(_shard(path), "wb") as fh:
        fh.write(data[-size:] if size else b"")
    assert "shorter than its index" in _refused(path)


def test_two_chunks_that_changed_places_are_read_where_the_index_says(tmp_path):
    """The order of the chunks in the file is free: zarr reads the same."""
    path = _plain(tmp_path)
    chunks, index = _entries(path)
    _write(path, chunks, index[[1, 0, 2, 3, 4]])
    names = VLEN["barcodes"]
    assert _same_as_the_reader(path) == names[200:400] + names[:200] + names[400:1000]


def _meta(path, change, array="_index"):
    """Change the metadata of an array of ``obs`` (no consolidated copy is in these stores)."""
    at = os.path.join(path, "obs", *array.split("/"), "zarr.json")
    meta = json.load(open(at))
    change(meta)
    with open(at, "w") as fh:
        json.dump(meta, fh)


class _Told:
    """An array as zarr would give it, with metadata zarr itself may refuse to open."""

    def __init__(self, path, change):
        meta = json.load(open(os.path.join(path, "obs", "_index", "zarr.json")))
        change(meta, meta["codecs"][0]["configuration"])
        self.shape, self.dtype, self.fill_value, self.metadata = tuple(meta["shape"]), np.dtype(object), "", self
        self.chunks, self.to_dict = (200,), lambda: meta


def _told(path, change=lambda meta, config: None):
    """The names of the array, or why they are not read, with its metadata changed."""
    try:
        return [n for piece in ng.ZarrArray(_Told(path, change), os.path.join(path, "obs", "_index")).pieces(ng.Budget(ng.READ_LIMIT)) for n in piece]
    except ng.NotRead as exc:
        return str(exc)


def test_metadata_of_shards_that_is_not_understood(tmp_path):
    path = _plain(tmp_path)
    assert _told(path) == VLEN["barcodes"][:1000], "control: nothing changed"
    crc, plain = {"name": "crc32c"}, {"name": "bytes", "configuration": {"endian": "little"}}
    nested = {"name": "sharding_indexed", "configuration": {"chunk_shape": [100], "codecs": [{"name": "vlen-utf8"}], "index_codecs": [plain, crc], "index_location": "end"}}
    for shape in ([300], [2000], [0], [-200], [], [200, 1], None, [200.0], "200"):
        assert "are not understood" in _told(path, lambda meta, config: config.update(chunk_shape=shape)), shape
    for change in ({"index_codecs": []}, {"index_codecs": [plain, {"name": "gzip"}]}, {"index_codecs": [plain, crc, crc]}, {"index_codecs": [crc, plain]},
                   {"index_codecs": [{"name": "bytes", "configuration": {"endian": "odd"}}, crc]}, {"index_location": "middle"}):
        assert "the index of the shards" in _told(path, lambda meta, config: config.update(change)), change
    for codecs in ([nested], [], [{"name": "transpose"}, {"name": "vlen-utf8"}], [{"name": "vlen-utf8"}, {"name": "unknown"}]):
        assert isinstance(_told(path, lambda meta, config: config.update(codecs=codecs)), str), codecs
    assert isinstance(_told(path, lambda meta, config: meta["codecs"].append({"name": "gzip"})), str), "a shard that is compressed whole"
    assert isinstance(_told(path, lambda meta, config: meta["chunk_grid"].update(name="rectilinear")), str)


def test_shards_in_shards_are_not_read(tmp_path):
    """A store zarr itself writes and reads."""
    from zarr import codecs as zc
    path, names = str(tmp_path / "s.zarr"), np.array(VLEN["barcodes"][:1000], dtype=object)
    within = zc.ShardingCodec(chunk_shape=(100,), codecs=[zc.VLenUTF8Codec()])
    array = _frame(path, 3)["obs"].create_array("_index", shape=(1000,), chunks=(1000,), dtype=str, compressors=None, serializer=zc.ShardingCodec(chunk_shape=(200,), codecs=[within]))
    array[...] = names
    assert array[:].tolist() == names.tolist(), "control"
    assert "sharding_indexed" in _refused(path)


def test_a_shard_that_is_replaced_while_it_is_read(tmp_path):
    """The index of one file is not used on another."""
    path, other = _plain(tmp_path), _plain(tmp_path, "other.zarr")
    pieces = ng.ZarrArray(_Told(path, lambda meta, config: None), os.path.join(path, "obs", "_index")).pieces(ng.Budget(ng.READ_LIMIT))
    assert next(pieces) == VLEN["barcodes"][:200]
    os.replace(_shard(other), _shard(path))
    with pytest.raises(ng.NotRead, match="changed while"):
        next(pieces)


def test_a_shard_that_is_deleted_while_it_is_read(tmp_path):
    """Its index was read, so it was there: the rest of its names are not those of a shard that was never written."""
    path = _plain(tmp_path)
    pieces = ng.ZarrArray(_Told(path, lambda meta, config: None), os.path.join(path, "obs", "_index")).pieces(ng.Budget(ng.READ_LIMIT))
    assert next(pieces) == VLEN["barcodes"][:200]
    os.remove(_shard(path))
    with pytest.raises(ng.NotRead, match="changed while"):
        next(pieces)


@pytest.mark.parametrize("change", ["replaced", "deleted"])
def test_a_store_changed_during_the_read_says_so_and_is_read_at_once_afterwards(tmp_path, monkeypatch, change):
    from annzarro.agent import names_cache
    path, other, real = _plain(tmp_path), _plain(tmp_path, "other.zarr"), ng._Shards.fetch
    kept = _stored(path)

    def changing(self, where, k, budget):
        if k == 1:
            os.remove(_shard(path)) if change == "deleted" else os.replace(_shard(other), _shard(path))
        return real(self, where, k, budget)
    with monkeypatch.context() as patch:
        patch.setattr(ng._Shards, "fetch", changing)
        with pytest.raises(ng.NotRead) as refused:
            names_cache.names(path, "cells")
    assert "changed while they were read. Ask again" in refused.value.cause.value
    with open(_shard(path), "wb") as fh:
        fh.write(kept)
    assert set(names_cache.names(path, "cells")) == set(VLEN["barcodes"][:1000])


@pytest.mark.parametrize("caller", ["names", "read_set", "listed", "reader"])
@pytest.mark.parametrize("sharded", [True, False], ids=["shards", "chunks"])
@pytest.mark.parametrize("kind", ["default", "categorical"])
def test_a_store_that_goes_away_between_two_of_its_arrays_gives_no_names(tmp_path, monkeypatch, kind, sharded, caller):
    """anndata keeps an index in two arrays. A file that is not there was never written only while nothing beside it was made or removed."""
    import shutil

    import anndata
    import pandas as pd
    from annzarro.agent import names_cache
    from annzarro.core import get_reader
    path, barcodes, real, read = str(tmp_path / "s.zarr"), VLEN["barcodes"][:1000], ng.ZarrArray._fetch, []
    adata = anndata.AnnData(X=np.zeros((1000, 2), "f4"), obs=pd.DataFrame(index=barcodes), var=pd.DataFrame(index=["a", "b"]))
    if kind == "categorical":
        adata.obs.index = pd.CategoricalIndex(barcodes)
    with anndata.settings.override(zarr_write_format=3, auto_shard_zarr_v3=sharded):
        adata.write_zarr(path)
    if kind == "default" and not os.path.exists(os.path.join(path, "obs", "_index", "mask")):
        pytest.skip("the installed anndata keeps a string index in one array")

    def fetch(self, *args):
        got = real(self, *args)
        read.append(1)
        if len(read) == 1:
            shutil.rmtree(os.path.join(path, "obs"))
        return got
    monkeypatch.setattr(ng.ZarrArray, "_fetch", fetch)
    with pytest.raises(ng.NotRead) as refused:
        if caller == "reader":
            with ng.bounded():
                get_reader(path).get_cell_gene_names(path, "cells", disable_caching=True)
        else:
            getattr(names_cache, caller)(path, "cells")
    assert refused.value.cause.name == "CHANGED" and read


@pytest.mark.parametrize("cut", [1, 2], ids=["its index", "a chunk"])
def test_a_shard_that_is_cut_while_it_is_read_says_that_the_dataset_changed(tmp_path, monkeypatch, cut):
    path, real, reads = _plain(tmp_path), os.pread, []

    def pread(fd, size, at):
        reads.append(1)
        if len(reads) == cut:
            os.truncate(_shard(path), 10)
        return real(fd, size, at)
    monkeypatch.setattr(os, "pread", pread)
    with pytest.raises(ng.NotRead) as refused:
        _read(path)
    assert refused.value.cause.name == "CHANGED" and len(reads) == cut


def test_a_changed_byte_in_a_shard_is_never_a_wrong_name(tmp_path):
    """gzip keeps a checksum of what it holds and the index has its own: the names, or none."""
    from zarr import codecs as zc
    path = _plain(tmp_path, codecs=[zc.GzipCodec()])
    good, rng, refused = _stored(path), np.random.default_rng(5), 0
    assert _read(path) == VLEN["barcodes"][:1000], "control: nothing changed"
    for at in rng.integers(0, len(good), size=120).tolist():
        with open(_shard(path), "wb") as fh:
            fh.write(good[:at] + bytes([good[at] ^ 64]) + good[at + 1:])
        try:
            assert _read(path) == VLEN["barcodes"][:1000], at
        except ng.NotRead:
            refused += 1
    assert refused > 60, "control: the bytes matter"
    for size in rng.integers(0, len(good), size=20).tolist():
        with open(_shard(path), "wb") as fh:
            fh.write(good[:size])
        _refused(path)


# ------------------------------------------------------------------------------------------------ the memory and the work

def _huge(path, per, size=None):
    """One shard of ``per`` chunks of one row for an axis of 1,000 rows; the file is as long as its index needs without holding it."""
    _array(_frame(path, 3)["obs"], "_index", np.array(["a"] * 1000, dtype=object), 1000, None, 3)

    def change(meta):
        meta["chunk_grid"]["configuration"]["chunk_shape"] = [per]
        meta["codecs"] = [{"name": "sharding_indexed", "configuration": {"chunk_shape": [1], "codecs": meta["codecs"], "index_location": "end",
                                                                        "index_codecs": [{"name": "bytes", "configuration": {"endian": "little"}}]}}]
    _meta(path, change)
    with open(_shard(path), "r+b") as fh:
        fh.truncate(size or 16 * per + 100)
    return path


def _many_chunks(path):
    """Shards of 1,000 chunks for 10 million names, no file: every chunk counts for the work of a read."""
    _array(_frame(path, 3)["obs"], "_index", np.array(["a"] * 10, dtype=object), 10, None, 3)

    def change(meta):
        meta["shape"] = [10_000_000]
        meta["chunk_grid"]["configuration"]["chunk_shape"] = [1000]
        meta["codecs"] = [{"name": "sharding_indexed", "configuration": {"chunk_shape": [1], "codecs": meta["codecs"], "index_location": "end",
                                                                        "index_codecs": [{"name": "bytes", "configuration": {"endian": "little"}}]}}]
    _meta(path, change)
    os.remove(_shard(path))
    return path


def _grown(path, stored, codec=None):
    """A shard of one chunk whose bytes are ``stored``, for two names."""
    from zarr import codecs as zc
    _sharded(_frame(path, 3)["obs"], "_index", np.array(["a", "b"], dtype=object), 2, 2, codecs=[codec or zc.GzipCodec()])
    _write(path, stored, [[0, len(stored)]])
    return path


def hostile(case, path):
    import gzip
    if case == "index_of_2_gb":
        return _huge(path, 1 << 27)
    if case == "index_the_room_holds_once":
        return _huge(path, 25 << 20)
    if case == "index_longer_than_the_file":
        return _huge(path, 1 << 20, 1000)
    if case == "many_chunks":
        return _many_chunks(path)
    if case == "chunk_of_600_mb_of_zeros":
        return _grown(path, b"".join([gzip.compress(bytes(60 << 20), 9)] * 10))
    if case == "stored_chunk_of_2_gb":
        _grown(path, b"x")
        index = np.array([[0, 2 << 30]], dtype="<u8").tobytes()
        with open(_shard(path), "wb") as fh:
            fh.truncate(2 << 30)
            fh.seek(2 << 30)
            fh.write(index + _crc(index))
        return path
    raise KeyError(case)


HOSTILE = {"index_of_2_gb": "the index of a shard would hold", "index_the_room_holds_once": "the index of a shard would hold", "index_longer_than_the_file": "shorter than its index",
           "many_chunks": "decode to more than", "chunk_of_600_mb_of_zeros": "decodes to more than", "stored_chunk_of_2_gb": "a stored chunk would hold"}


def measured(case, path):
    """``(why the names are not read, the most memory the process took for it in MB, seconds)``, in a process of its own."""
    def status(key):
        return next(int(line.split()[1]) / 1024 for line in open("/proc/self/status") if line.startswith(key))
    from annzarro.core import get_reader
    stream = get_reader(path).name_stream(path, "cells")
    before, start = status("VmRSS"), time.perf_counter()
    try:
        why = sum(map(len, stream.pieces(ng.Budget(ng.READ_LIMIT))))
    except ng.NotRead as exc:
        why = str(exc)
    return why, status("VmHWM") - before, time.perf_counter() - start


def _in_a_process(call):
    """What ``call``, of this module, returns in a process of its own: nothing an earlier test left running is counted there."""
    code = f"import json; from annzarro.tests.core import test_names_shards as t; print('RESULT ' + json.dumps(t.{call}))"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=300, env=dict(os.environ))
    line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, done.stderr[-3000:]
    return json.loads(line[7:])


@pytest.mark.parametrize("case", list(HOSTILE))
def test_what_a_shard_that_lies_makes_the_process_hold(case, tmp_path):
    """The memory of the whole process, decoders included: inside the room of a read, whatever the shard says."""
    path = hostile(case, str(tmp_path / "s.zarr"))
    why, held, seconds = _in_a_process(f"measured({case!r}, {path!r})")
    print(f"\nSHARDS {case}: {held:.0f} MB, {seconds:.2f} s: {why}")
    assert HOSTILE[case] in str(why), why
    assert held < (ng.READ_LIMIT >> 20) + 60 and seconds < 60


def test_the_index_counts_in_the_room(tmp_path):
    """A shard of 2,500 chunks: what the read holds in fact is less than the smallest room that reads it."""
    path = str(tmp_path / "s.zarr")
    _sharded(_frame(path, 3)["obs"], "_index", np.array(VLEN["barcodes"], dtype=object), 1, 2500)
    assert _read(path, limit=ng.WORKSPACE + 5 * 40_004 + 200) == VLEN["barcodes"]
    with pytest.raises(ng.NotRead, match="the index of a shard would hold"):
        _read(path, limit=ng.WORKSPACE + 40_000)
    with pytest.raises(ng.NotRead, match="the index of a shard would hold"):
        _read(path, limit=ng.WORKSPACE + 3 * 40_000)


@pytest.mark.parametrize("entries", [1 << 16, 1 << 20])
def test_what_checking_an_index_holds_is_what_was_set_aside_for_it(entries, tmp_path):
    """Chunks of one byte, in any order: the most the check holds at a time."""
    path = _huge(str(tmp_path / "s.zarr"), entries, 17 * entries)
    index = np.ones((entries, 2), dtype="<u8")
    index[:, 0] = np.random.default_rng(1).permutation(entries)
    with open(_shard(path), "r+b") as fh:
        fh.seek(entries)
        fh.write(index.tobytes())
    got, peak = _in_a_process(f"_peak({path!r})")
    assert isinstance(got, str) and "does not hold its rows" in got, "control: the index is in order, the chunks are not"
    assert peak < 5 * 16 * entries + (2 << 20), f"{peak / (16 * entries):.1f} times the index"


def test_the_index_is_read_once_for_a_shard(tmp_path, monkeypatch):
    read, real = [], os.pread
    path = str(tmp_path / "s.zarr")
    _sharded(_frame(path, 3)["obs"], "_index", np.array(VLEN["barcodes"], dtype=object))
    monkeypatch.setattr(os, "pread", lambda fd, size, at: read.append(size) or real(fd, size, at))
    assert _read(path) == VLEN["barcodes"]
    assert read.count(84) == 3 and len(read) == 3 + 13, "three shards, 13 chunks"
