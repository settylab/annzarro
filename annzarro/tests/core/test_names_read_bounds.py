"""The names read is bounded where its bytes are MADE: a decoder writes into a buffer of the size that was told or of the room there is, the sink's growth is
counted inside a chunk, an .h5ad slice is sized before it is read, and the sizes come from the metadata zarr decodes with. Synthetic names only."""
import gzip
import os
import zlib

import numcodecs
import numpy as np
import pytest

from annzarro.core import names_gateway as ng
from annzarro.core import string_chunks as sc
from annzarro.tests import zarr_compat

ROOM = 1 << 40


def _inflate(data, wbits, told):
    return bytes(ng._inflate(data, wbits, told, ng.Budget(ROOM)))


def _decompress(name, data, told, room=ROOM):
    return bytes(ng._decompress(name, data, told, ng.Budget(room)))


# ------------------------------------------------------------------------------------------------ decoding into a buffer of the told size


@pytest.mark.parametrize("wbits,pack", [(31, gzip.compress), (15, zlib.compress)])
def test_inflate_gives_exactly_the_told_bytes(wbits, pack):
    raw = bytes(range(256)) * 5000
    assert _inflate(pack(raw), wbits, len(raw)) == raw


@pytest.mark.parametrize("wbits,pack", [(31, gzip.compress), (15, zlib.compress)])
@pytest.mark.parametrize("told", [1, 4999, 1_279_999])
def test_inflate_refuses_a_stream_that_inflates_to_more(wbits, pack, told):
    raw = bytes(range(256)) * 5000                            # 1,280,000 bytes
    with pytest.raises(ng.NotRead):
        _inflate(pack(raw), wbits, told)


def test_inflate_refuses_a_stream_that_inflates_to_less():
    with pytest.raises(ng.NotRead):
        _inflate(gzip.compress(b"abc" * 100), 31, 301)


def test_inflate_refuses_a_second_gzip_member_past_the_told_size_and_trailing_bytes():
    one = gzip.compress(b"B" * 1000)
    with pytest.raises(ng.NotRead):
        _inflate(one + gzip.compress(b"A" * 5000), 31, 1000)                 # told the first member's size
    with pytest.raises(ng.NotRead):
        _inflate(one + b"\0\0\0\0", 31, 1000)


def test_the_members_of_a_gzip_chunk_are_counted_together_and_their_number_is_bounded(monkeypatch):
    two = gzip.compress(b"B" * 5000) + gzip.compress(b"A" * 7)
    assert _decompress("gzip", two, None, 5007) == b"B" * 5000 + b"A" * 7
    with pytest.raises(ng.NotRead):
        _decompress("gzip", two, None, 5006)
    monkeypatch.setattr(ng, "GZIP_MEMBERS", 5)
    assert _decompress("gzip", gzip.compress(b"") * 5, None) == b""
    with pytest.raises(ng.NotRead):
        _decompress("gzip", gzip.compress(b"") * 6, None)


@pytest.mark.parametrize("codec", [numcodecs.Blosc(cname="lz4"), numcodecs.Blosc(cname="zstd"), numcodecs.Zstd(), numcodecs.LZ4()], ids=["blosc-lz4", "blosc-zstd", "zstd", "lz4"])
def test_a_chunk_bigger_than_told_is_refused(codec):
    raw = b"x" * 200_000
    enc = bytes(codec.encode(raw))
    assert _decompress(codec.codec_id, enc, len(raw)) == raw
    with pytest.raises(ng.NotRead):
        _decompress(codec.codec_id, enc, len(raw) - 1)
    with pytest.raises(ng.NotRead):
        _decompress(codec.codec_id, enc, None, len(raw) - 1)                 # no told size: the one in its header does not fit the room


def test_a_codec_whose_output_cannot_be_bounded_is_refused():
    with pytest.raises(ng.NotRead):
        _decompress("delta", b"abc", 3)


def test_the_subset_reader_decodes_as_before(tmp_path):
    """``take`` and ``iter_chunks`` have no told size."""
    raw = sc._LocalVlenArray(str(tmp_path), {"chunks": [10], "compressor": {"id": "gzip", "level": 1}})
    assert bytes(raw.decode(gzip.compress(b"q" * 4000))) == b"q" * 4000


@pytest.mark.parametrize("checksum", [False, True])
def test_a_zstd_chunk_of_one_frame_is_read(checksum):
    z = numcodecs.Zstd(level=3, checksum=True) if checksum else numcodecs.Zstd(level=3)
    raw = bytes(range(256)) * 3000
    assert _decompress("zstd", bytes(z.encode(raw)), None) == raw


def test_a_zstd_chunk_of_several_frames_with_trailing_bytes_or_cut_short_is_refused():
    z = numcodecs.Zstd(level=3)
    one = bytes(z.encode(b"B" * 1000))
    for data in (one + bytes(z.encode(b"A" * 50_000)), one + b"\0\0\0\0", one[:-3]):
        for told in (1000, None):
            with pytest.raises(ng.NotRead):
                _decompress("zstd", data, told)


# ------------------------------------------------------------------------------------------------ the layout zarr decodes with


def test_the_layout_is_the_opened_arrays_not_the_file_on_disk(tmp_path):
    """A consolidated store: ``.zmetadata`` says gzip vlen-utf8, the array's own ``.zarray`` on disk was rewritten to a fixed-width ``<U2`` with no compressor.
    zarr opens through the consolidated metadata and decodes with that."""
    import json
    import zarr
    root = str(tmp_path / "s.zarr")
    group = zarr_compat.open_group(root, zarr_format=2)
    names = [f"CELL{i:05d}" for i in range(50)]
    zarr_compat.write_strings(group, "names", names, chunks=50, compressor=numcodecs.GZip())
    zarr_compat.consolidate(root)
    path = os.path.join(root, "names", ".zarray")
    meta = json.load(open(path))
    meta.update(dtype="<U2", compressor=None, filters=None, fill_value="")
    json.dump(meta, open(path, "w"))
    told = ng.ZarrArray(zarr.open_consolidated(root)["names"], os.path.join(root, "names"))
    assert told.dtype is None and told._layout(ng.Budget(ROOM)) == (50, [("gzip", None)])
    assert [n for piece in told.pieces(ng.Budget(ROOM)) for n in piece] == names
    disk = ng.ZarrArray(zarr.open_array(os.path.join(root, "names"), mode="r"), os.path.join(root, "names"))
    assert disk.dtype == "<U2" and disk._layout(ng.Budget(ROOM)) == (50, [])         # the file says another thing: it is not what zarr decodes with


# ------------------------------------------------------------------------------------------------ the sink's growth, inside a chunk


def test_the_budget_counts_the_sink_beside_what_the_chunk_holds():
    held = [0]
    budget = ng.Budget(1000, lambda: held[0])
    budget.hold(100, "fixed")
    with budget.frame():
        budget.hold(600, "a chunk")
        held[0] = 300
        budget.hold(0, "the names")                               # 300 + 600 + 100 = 1000: at the limit
        held[0] = 301
        with pytest.raises(ng.NotRead):
            budget.hold(0, "the names")
    budget.hold(0, "the names")
    with pytest.raises(ng.NotRead):
        budget.hold(700, "a chunk")                               # 700 > 1000 - 100 - 301


class _Reader:
    """A reader whose names are the pieces ``make(budget)`` gives."""

    def __init__(self, make, count):
        self.pieces, self.count = make, count

    def name_stream(self, path, entity):
        return self


def _read(monkeypatch, make, count, entity="genes"):
    from annzarro.agent import names_cache
    monkeypatch.setattr("annzarro.core.get_reader", lambda path: _Reader(make, count))
    return names_cache.read_set("/data/proj-x/s.zarr", entity)


def test_read_set_stops_inside_a_chunk_when_the_sink_and_the_chunk_together_pass_the_limit(monkeypatch):
    """A chunk is approved at 300 MB held (limit 400 MB, chosen); the sink's size (faked) is 120 MB from the third piece on, and 120 + 300 passes the limit:
    the read ends at that piece, not after the chunk (as it did)."""
    from annzarro.agent import names_cache
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 400 << 20)
    added = []

    def make(budget):
        with budget.frame():
            budget.hold(300 << 20, "a chunk")
            for i in range(20):
                added.append(i)
                yield ["x" * 100] * 2                             # a few strings: the sink's size is faked below
    monkeypatch.setattr(names_cache._Strings, "nbytes", lambda self: 120 << 20 if len(added) >= 3 else 0)
    with pytest.raises(ng.NotRead):
        _read(monkeypatch, make, 40)
    assert len(added) == 3                                        # it stopped at the piece that took the sink over, 17 pieces were never made


def test_read_set_keeps_a_chunk_whose_sink_and_hold_fit(monkeypatch):
    def make(budget):
        with budget.frame():
            budget.hold(10 << 20, "a chunk")
            for i in range(5):
                yield [f"G{i}_{j}" for j in range(100)]
    got = _read(monkeypatch, make, 500)
    assert got is not None and len(got) == 500


# ------------------------------------------------------------------------------------------------ an .h5ad slice, sized before it is read


class _Spy:
    """A dataset that records the length of every slice read from it."""

    def __init__(self, ds):
        self._ds, self.slices = ds, []

    def __getattr__(self, name):
        return getattr(self._ds, name)

    def __getitem__(self, key):
        self.slices.append(key.stop - key.start)
        return self._ds[key]


def _h5(tmp_path, names, **kw):
    import h5py
    with h5py.File(str(tmp_path / "t.h5"), "w") as f:
        f.create_dataset("n", data=names, **kw)
    return h5py.File(str(tmp_path / "t.h5"), "r", driver="sec2")


def test_a_fixed_width_slice_is_sized_by_its_itemsize_before_it_is_read(tmp_path):
    names = [f"CELL{i:05d}" for i in range(300)]
    with _h5(tmp_path, np.array([n.encode() for n in names], dtype="S65536")) as f:
        source = ng.H5Dataset(f["n"])
        source.ds = _Spy(f["n"])
        assert [n for piece in source.pieces(ng.Budget(ROOM)) for n in piece] == names
        assert max(source.ds.slices) * 65536 <= ng.PIECE_BYTES and sum(source.ds.slices) == 300
    with _h5(tmp_path, np.array([b"a", b"b"], dtype="S2000000")) as f:            # longer than a piece: alone, and only when the room holds it
        source = ng.H5Dataset(f["n"])
        source.ds = _Spy(f["n"])
        with pytest.raises(ng.NotRead):
            list(source.pieces(ng.Budget(2_000_000)))
        assert source.ds.slices == [], "refused before anything is read"
        assert list(source.pieces(ng.Budget(20_000_000))) == [["a"], ["b"]] and source.ds.slices == [1, 1]


def test_the_lengths_of_variable_length_names_are_summed_before_one_is_made(tmp_path, monkeypatch):
    """Short names, then long ones, then one of 20 MB: no piece is made of more text than PIECE_BYTES, and a name the room does not hold is refused from its
    reference, before the bytes of it are fetched."""
    import h5py
    names = ["a" * 5] * 100 + ["b" * 3000] * 4000 + ["c" * 20_000_000]
    made = []
    real = ng.H5Dataset._strings
    monkeypatch.setattr(ng.H5Dataset, "_strings", lambda self, refs, budget: made.append(int(refs["length"].sum())) or real(self, refs, budget))
    with _h5(tmp_path, np.array(names, dtype=object), dtype=h5py.string_dtype("utf-8")) as f:
        with pytest.raises(ng.NotRead):
            list(ng.H5Dataset(f["n"]).pieces(ng.Budget(60_000_000)))
        assert len(made) > 5 and max(made) <= ng.PIECE_BYTES
        assert [n for piece in ng.H5Dataset(f["n"]).pieces(ng.Budget(ROOM)) for n in piece] == names
