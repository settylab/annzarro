"""The names read is bounded where its bytes are MADE (round 13, ruling R1b): a decode writes into a buffer of the size that was told, the sink's growth is
counted inside a chunk, an .h5ad slice is sized before it is read, and the sizes come from the metadata zarr decodes with. Synthetic names only."""
import gzip
import os
import zlib

import numcodecs
import numpy as np
import pytest

from annzarro.core import string_chunks as sc
from annzarro.tests import zarr_compat

# ------------------------------------------------------------------------------------------------ decoding into a buffer of the told size


@pytest.mark.parametrize("wbits,pack", [(31, gzip.compress), (15, zlib.compress)])
def test_inflate_into_gives_exactly_the_told_bytes(wbits, pack):
    raw = bytes(range(256)) * 5000
    assert bytes(sc._inflate_into(pack(raw), wbits, len(raw))) == raw


@pytest.mark.parametrize("wbits,pack", [(31, gzip.compress), (15, zlib.compress)])
@pytest.mark.parametrize("told", [1, 4999, 1_279_999])
def test_inflate_into_refuses_a_stream_that_inflates_to_more(wbits, pack, told):
    raw = bytes(range(256)) * 5000                            # 1,280,000 bytes
    with pytest.raises(sc.Overrun):
        sc._inflate_into(pack(raw), wbits, told)


def test_inflate_into_refuses_a_stream_that_inflates_to_less():
    with pytest.raises(sc.Overrun):
        sc._inflate_into(gzip.compress(b"abc" * 100), 31, 301)


def test_inflate_into_refuses_a_second_gzip_member_and_trailing_bytes():
    one = gzip.compress(b"B" * 1000)
    with pytest.raises(sc.Overrun):
        sc._inflate_into(one + gzip.compress(b"A" * 5000), 31, 1000)         # told the first member's size, as the old count did
    with pytest.raises(sc.Overrun):
        sc._inflate_into(one + b"\0\0\0\0", 31, 1000)


@pytest.mark.parametrize("codec", [numcodecs.Blosc(cname="lz4"), numcodecs.Blosc(cname="zstd"), numcodecs.Zstd()], ids=["blosc-lz4", "blosc-zstd", "zstd"])
def test_decode_into_refuses_a_chunk_bigger_than_told(codec):
    raw = b"x" * 200_000
    enc = bytes(codec.encode(raw))
    assert bytes(sc.decode_into(codec, enc, len(raw))) == raw
    with pytest.raises(sc.Overrun):
        sc.decode_into(codec, enc, len(raw) - 1)


def test_decode_into_refuses_a_codec_whose_output_it_cannot_bound():
    with pytest.raises(sc.Overrun):
        sc.decode_into(numcodecs.Delta(dtype="u1"), b"abc", 3)


def test_a_zstd_file_of_two_frames_is_refused_by_the_raw_decode():
    z = numcodecs.Zstd()
    two = bytes(z.encode(b"B" * 1000)) + bytes(z.encode(b"A" * 50_000))
    with pytest.raises(sc.Overrun):
        sc.decode_into(z, two, 1000)                          # numcodecs 0.17 would decode both; 0.15 refuses: either way not made


def test_the_raw_reader_decodes_into_the_told_size(tmp_path):
    raw = sc._LocalVlenArray(str(tmp_path), {"chunks": [10], "compressor": {"id": "gzip", "level": 1}})
    enc = gzip.compress(b"q" * 4000)
    assert bytes(raw.decode(enc, 4000)) == b"q" * 4000
    with pytest.raises(sc.Overrun):
        raw.decode(enc, 3999)
    assert bytes(raw.decode(enc)) == b"q" * 4000              # no told size (take, iter_chunks): as before


# ------------------------------------------------------------------------------------------------ the size a file is told to have


def _frames(path, *payloads, checksum=False):
    z = numcodecs.Zstd(level=3, checksum=checksum) if checksum else numcodecs.Zstd(level=3)
    path.write_bytes(b"".join(bytes(z.encode(p)) for p in payloads))
    return path.stat().st_size


@pytest.mark.parametrize("checksum", [False, True])
def test_a_zstd_file_is_told_by_its_one_frame(tmp_path, checksum):
    path = tmp_path / "s"
    end = _frames(path, bytes(range(256)) * 3000, checksum=checksum)
    with open(path, "rb") as fh:
        assert sc._zstd_single_frame(fh, end) == 256 * 3000


def test_a_zstd_file_of_several_frames_or_with_trailing_bytes_is_not_told(tmp_path):
    path = tmp_path / "s"
    end = _frames(path, b"B" * 1000, b"A" * 50_000)
    with open(path, "rb") as fh:
        assert sc._zstd_single_frame(fh, end) is None
    end = _frames(path, b"B" * 1000)
    path.write_bytes(path.read_bytes() + b"\0\0\0\0")
    with open(path, "rb") as fh:
        assert sc._zstd_single_frame(fh, end + 4) is None
        assert sc._zstd_single_frame(fh, end) == 1000        # ``end`` is where the frame is meant to end (a checksum step strips its own 4 bytes first)
    path.write_bytes(path.read_bytes()[: end - 3])
    with open(path, "rb") as fh:
        assert sc._zstd_single_frame(fh, end - 3) is None    # cut short


def test_a_gzip_file_is_counted_whole_and_refused_when_it_does_not_end_with_its_member(tmp_path):
    path = tmp_path / "g"
    path.write_bytes(gzip.compress(b"B" * 5000))
    assert sc._stage_size("gzip", str(path), path.stat().st_size, None) == 5000
    path.write_bytes(gzip.compress(b"B" * 5000) + gzip.compress(b"A" * 7))
    assert sc._stage_size("gzip", str(path), path.stat().st_size, None) is None


# ------------------------------------------------------------------------------------------------ the layout zarr decodes with


def test_the_layout_is_the_opened_arrays_not_the_file_on_disk(tmp_path):
    """A consolidated store: ``.zmetadata`` says gzip vlen-utf8, the array's own ``.zarray`` on disk was rewritten to a fixed-width ``<U2`` with no compressor.
    zarr opens through the consolidated metadata and decodes with that."""
    import json
    import zarr
    root = str(tmp_path / "s.zarr")
    group = zarr_compat.open_group(root, zarr_format=2)
    zarr_compat.write_strings(group, "names", [f"CELL{i:05d}" for i in range(50)], chunks=50, compressor=numcodecs.GZip())
    zarr_compat.consolidate(root)
    path = os.path.join(root, "names", ".zarray")
    meta = json.load(open(path))
    meta.update(dtype="<U2", compressor=None, filters=None, fill_value="")
    json.dump(meta, open(path, "w"))
    array = zarr.open_consolidated(root)["names"]
    told = sc.Layout(os.path.join(root, "names"), array)
    assert told.ok and told.stages == ["gzip"] and told.fixed is None
    disk = sc.Layout(os.path.join(root, "names"))
    assert disk.stages == [] and disk.fixed == 8                  # the file says another thing: it is not what zarr decodes with


# ------------------------------------------------------------------------------------------------ the sink's growth, inside a chunk


def test_budget_growth_counts_the_sink_beside_what_the_chunk_holds():
    held = [0]
    budget = sc.Budget(1000, lambda: held[0], fixed=100)
    budget.hold(600)
    held[0] = 300
    budget.growth()                                           # 300 + 600 + 100 = 1000: at the limit
    held[0] = 301
    with pytest.raises(sc.TooLarge):
        budget.growth()
    budget.release()
    budget.growth()
    with pytest.raises(sc.TooLarge):
        budget.hold(700)                                      # 700 > 1000 - 100 - 301


class _Reader:
    def __init__(self, stream):
        self._stream = stream

    def name_stream(self, path, entity):
        return self._stream


def _read(monkeypatch, make, count, entity="genes"):
    from annzarro.agent import names_cache
    monkeypatch.setattr("annzarro.core.get_reader", lambda path: _Reader(sc.Stream(count, make)))
    return names_cache.read_set("/data/proj-x/s.zarr", entity)


def test_read_set_stops_inside_a_chunk_when_the_sink_and_the_chunk_together_pass_the_limit(monkeypatch):
    """A chunk is approved at 300 MB held (limit 400 MB, chosen); the sink's size (faked) is 120 MB from the third piece on, and 120 + 300 passes the limit:
    the read ends at that piece, not after the chunk (as it did)."""
    from annzarro.agent import names_cache
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 400 << 20)
    added = []

    def make(stream, budget):
        budget.hold(300 << 20, "a chunk")
        for i in range(20):
            added.append(i)
            yield ["x" * 100] * 2                             # a few strings: the sink's size is faked below
        budget.release()
        yield sc.COMMIT
    monkeypatch.setattr(names_cache._Strings, "nbytes", lambda self: 120 << 20 if len(added) >= 3 else 0)
    assert _read(monkeypatch, make, 40) is None
    assert len(added) == 3                                    # it stopped at the piece that took the sink over, 17 pieces were never made


def test_read_set_keeps_a_chunk_whose_sink_and_hold_fit(monkeypatch):
    from annzarro.agent import names_cache

    def make(stream, budget):
        budget.hold(10 << 20, "a chunk")
        for i in range(5):
            yield [f"G{i}_{j}" for j in range(100)]
        budget.release()
        yield sc.COMMIT
    got = _read(monkeypatch, make, 500)
    assert got is not None and len(got) == 500


# ------------------------------------------------------------------------------------------------ an .h5ad slice, sized before it is read


def _h5_dataset(tmp_path, names, **kw):
    import h5py
    f = h5py.File(str(tmp_path / "t.h5"), "w")
    return f, f.create_dataset("n", data=names, **kw)


class _Spy:
    """A dataset that records the length of every slice read from it."""

    def __init__(self, ds):
        self._ds, self.slices = ds, []
        self.shape, self.dtype, self.chunks, self.id = ds.shape, ds.dtype, None, ds.id

    def __getitem__(self, key):
        self.slices.append(key.stop - key.start)
        return self._ds[key]


def test_a_fixed_width_slice_is_sized_by_its_itemsize_before_it_is_read(tmp_path, monkeypatch):
    from annzarro.core import h5ad_reader
    f, ds = _h5_dataset(tmp_path, np.array([f"CELL{i:05d}".encode() for i in range(300)], dtype="S4096"))
    try:
        spy = _Spy(ds)
        row = 3 * 4096 + 120
        budget = sc.Budget(10 * row)                              # room for ten rows of the worst case
        names = [n for piece in h5ad_reader._h5_pieces(spy, budget) if piece is not sc.COMMIT for n in piece]
        assert names == [f"CELL{i:05d}" for i in range(300)]
        assert max(spy.slices) <= 10 and sum(spy.slices) == 300
        with pytest.raises(sc.TooLarge):
            list(h5ad_reader._h5_pieces(_Spy(ds), sc.Budget(row - 1)))        # not even one row fits: refused before anything is read
        assert _Spy(ds).slices == []
    finally:
        f.close()


def test_a_variable_length_dataset_starts_small_and_grows_only_while_the_largest_row_fits(tmp_path):
    import h5py
    from annzarro.core import h5ad_reader
    names = ["a" * 5] * 100 + ["b" * 3000] * 400                 # short, then long
    f, ds = _h5_dataset(tmp_path, np.array(names, dtype=object), dtype=h5py.string_dtype("utf-8"))
    try:
        spy = _Spy(ds)
        long_row = 98 + 2 * 3000
        budget = sc.Budget(64 * long_row)
        got = [n for piece in h5ad_reader._h5_pieces(spy, budget) if piece is not sc.COMMIT for n in piece]
        assert got == names
        assert spy.slices[0] == sc.H5_START and spy.slices[:3] == [16, 32, 64]
        long_slices = spy.slices[3:]
        assert max(long_slices[1:]) <= 64                          # after the first long slice, no slice holds more rows than the room has for the largest row seen
    finally:
        f.close()
