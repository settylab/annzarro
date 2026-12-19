"""The names of a long axis are read a window of a chunk at a time (``names_gateway.vlen_names``), in both zarr formats, so the transient memory is the
chunk's bytes and a few windows, not about 146 bytes a row; and a chunk is decoded by the gateway, never by zarr. A piece is exact or the names are not
read (``NotRead``): never a wrong name."""
import os
import tracemalloc

import numcodecs
import numpy as np
import pytest

from annzarro.core import names_gateway as ng
from annzarro.core import string_chunks as sc
from annzarro.tests import zarr_compat

CASES = {
    "fixed width": [f"AAAC{i:06d}-1" for i in range(300)],
    "variable": ["a", "bb", "cccc", "ddddddddd", "e"] * 40,
    "multibyte": ["é", "漢字", "naïve", "😀x"] * 30,
    "long": ["q" * 70000, "r", "s" * 5000],
    "single": ["only"],
    "newline inside": ["a\nb", "c", "d\n\ne"] * 5,
}
WINDOWS = [64, 1000, 4 << 20]                      # chosen: a window smaller than an item, a few items, more than a chunk


class Recorder(ng.Budget):
    """A budget that remembers the most it was told is held."""

    def __init__(self, limit=1 << 40, sink=None):
        super().__init__(limit, sink)
        self.peak = 0

    def hold(self, size, what):
        super().hold(size, what)
        self.peak = max(self.peak, self.used)


def _encoded(items, pad=0):
    out = [np.uint32(len(items) + pad).tobytes()]
    for s in items:
        b = s.encode()
        out += [np.uint32(len(b)).tobytes(), b]
    return b"".join(out) + b"\0\0\0\0" * pad


def _parsed(data, rows, valid=None):
    data = np.frombuffer(bytes(data), dtype=np.uint8)
    return [n for piece in ng.vlen_names(data, rows, rows if valid is None else valid, ng.Budget(1 << 40)) for n in piece]


@pytest.mark.parametrize("window", WINDOWS)
@pytest.mark.parametrize("name", sorted(CASES))
def test_pieces_hold_the_items_in_order_whatever_the_window(name, window, monkeypatch):
    monkeypatch.setattr(ng, "PIECE_BYTES", window)
    items = CASES[name]
    assert _parsed(numcodecs.VLenUTF8().encode(np.array(items, dtype=object)), len(items)) == items


@pytest.mark.parametrize("window", WINDOWS)
def test_pieces_of_a_padded_last_chunk_stop_at_the_valid_items(window, monkeypatch):
    monkeypatch.setattr(ng, "PIECE_BYTES", window)
    items = ["x%d" % i * (1 + i % 7) for i in range(90)]
    assert _parsed(_encoded(items, pad=10), 100, 90) == items
    fixed = [f"AAAC{i:06d}-1" for i in range(90)]
    assert _parsed(_encoded(fixed, pad=10), 100, 90) == fixed


@pytest.mark.parametrize("window", [64, 4 << 20])
def test_pieces_are_exact_on_random_layouts(window, monkeypatch):
    monkeypatch.setattr(ng, "PIECE_BYTES", window)
    rng = np.random.default_rng(11)
    alphabet = list("abcxyz-_0123456789é漢")
    for _ in range(300):
        n = int(rng.integers(1, 40))
        lengths = rng.choice([0, 1, 3, 255, 256, 257], size=n, p=[.1, .3, .3, .1, .1, .1])
        items = ["".join(rng.choice(alphabet, size=int(k))) for k in lengths]
        assert _parsed(_encoded(items), n) == items


def test_a_chunk_whose_boundaries_do_not_chain_is_not_read():
    data = bytearray(_encoded(["abc", "defg", "hi"] * 3))
    data[4 + 4 + 3] = 9                                 # the second item's header (after the count, the first header and "abc") says 9 bytes: the chain breaks
    with pytest.raises(ng.NotRead):
        _parsed(data, 9)


def test_the_pieces_hold_a_window_of_transient_memory_not_a_chunk_of_it():
    """Control: ``joined_items`` (the whole-chunk parse) takes over 80 bytes a row at its peak and grows with the chunk; the pieces' peak is the same for
    a chunk four times as long (a few windows), and under what the gateway sets aside for it (WORKSPACE)."""
    rng = np.random.default_rng(3)
    letters = np.array(list("abcdefghij"))
    items = ["".join(letters[rng.integers(0, 10, size=int(k))]) for k in rng.integers(20, 90, size=600_000)]
    small, large = (np.frombuffer(_encoded(x), dtype=np.uint8) for x in (items[:150_000], items))

    def peak(f):
        tracemalloc.start()
        try:
            f()
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    whole = peak(lambda: sc.joined_items(large.tobytes()))
    pieces_small = peak(lambda: [len(p) for p in ng.vlen_names(small, 150_000, 150_000, ng.Budget(1 << 40))])
    pieces_large = peak(lambda: [len(p) for p in ng.vlen_names(large, 600_000, 600_000, ng.Budget(1 << 40))])
    assert whole / len(items) > 80, f"control: the whole-chunk parse took {whole / len(items):.0f} bytes a row"
    assert pieces_large < 1.3 * pieces_small, f"the pieces' peak grew with the chunk: {pieces_small} -> {pieces_large}"
    assert pieces_large / len(items) < 0.4 * whole / len(items), f"the pieces took {pieces_large / len(items):.0f} bytes a row, the whole parse {whole / len(items):.0f}"
    assert pieces_large < ng.WORKSPACE


# ------------------------------------------------------------------------------------------------ from a store, both formats

def _store_array(tmp_path, items, chunks, fmt, compressor="default"):
    """A 1-D string array of ``items`` under ``tmp_path``; ``(array, its directory)``."""
    import zarr
    path = str(tmp_path / f"s{fmt}.zarr")
    if fmt == 3:
        if not zarr_compat.ZARR_V3:
            pytest.skip("zarr format 3 needs zarr 3")
        g = zarr.open_group(path, mode="w", zarr_format=3)
        kw = {} if compressor == "default" else {"compressors": compressor}
        arr = g.create_array("n", shape=(len(items),), dtype=str, chunks=(chunks,), **kw)
        arr[...] = np.array(items, dtype=object).astype(str)
    else:
        g = zarr_compat.open_group(path, mode="w", zarr_format=2)
        kw = {} if compressor == "default" else {"compressor": compressor}
        arr = zarr_compat.write_strings(g, "n", items, chunks=(chunks,), **kw)
    return zarr_compat.open_group(path, mode="r")["n"], os.path.join(path, "n")


def _read(array, directory, budget=None):
    return [n for piece in ng.ZarrArray(array, directory).pieces(budget or ng.Budget(1 << 40)) for n in piece]


def _sizes(array, directory, items, rows):
    """``(stored, decoded)`` bytes of the first chunk, ``rows`` items long."""
    a = ng.ZarrArray(array, directory)
    a._layout(ng.Budget(1 << 40))
    return os.path.getsize(os.path.join(directory, a.key(0))), len(_encoded(items[:rows]))


@pytest.mark.parametrize("fmt", [2, 3])
@pytest.mark.parametrize("compressor", ["default", None])
def test_both_formats_are_read_without_zarr_decoding_a_chunk(fmt, compressor, tmp_path, monkeypatch):
    import zarr
    items = [f"cell_{i:05d}_" + "x" * (i % 13) for i in range(2500)]           # 3 chunks, the last one padded
    array, directory = _store_array(tmp_path, items, 1000, fmt, compressor)

    def refuse(*a, **k):
        raise AssertionError("zarr decoded a chunk")
    monkeypatch.setattr(type(array), "__getitem__", refuse)
    monkeypatch.setattr(zarr.Array, "__getitem__", refuse)
    with pytest.raises(AssertionError):
        array[:1]                                                              # control: the trap works
    assert _read(array, directory) == items


def test_a_format_3_array_is_not_read_raw_by_the_name_subset_reader(tmp_path):
    """take() and iter_chunks() keep to zarr format 2; the gateway reads format 3."""
    items = ["a%d" % i for i in range(50)]
    array, directory = _store_array(tmp_path, items, 20, 3)
    assert sc._LocalVlenArray.open(directory, None) is None
    assert _read(array, directory) == items


def test_a_chunk_that_breaks_halfway_is_refused_and_not_read_through_zarr(tmp_path, monkeypatch):
    """Uncompressed, so one byte in the middle (a length) can be changed: the pieces before it were right, the read ends there."""
    import zarr
    items = [f"cell_{i:05d}" for i in range(100_000)]
    array, directory = _store_array(tmp_path, items, 100_000, 2, None)
    path = os.path.join(directory, "0")
    data = bytearray(open(path, "rb").read())
    data[4 + 14 * 80_000 + 2] = 255                                            # item 80,000 says 16 MB
    open(path, "wb").write(data)
    monkeypatch.setattr(zarr.Array, "__getitem__", lambda *a, **k: pytest.fail("read through zarr"))
    got = []
    with pytest.raises(ng.NotRead):
        for piece in ng.ZarrArray(array, directory).pieces(ng.Budget(1 << 40)):
            got += piece
    assert got and got == items[:len(got)], "what came before the break is right"


@pytest.mark.parametrize("name", ["gzip", "zlib"])
def test_a_gzip_or_zlib_chunk_is_read_at_the_budget_and_refused_a_byte_below_it(name, tmp_path):
    """Nothing states the decoded size of these: the chunk is inflated into the room there is."""
    items = ["SAMPLE03_PATIENT12_" + "ACGT" * 4 + "-%d" % (i % 10) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, 2, compressor=getattr(numcodecs, "GZip" if name == "gzip" else "Zlib")(level=5))
    stored, decoded = _sizes(array, directory, items, 5000)
    assert decoded > stored, "precondition: the names compress"
    assert _read(array, directory, ng.Budget(stored + decoded)) == items, "at the budget it is read"
    with pytest.raises(ng.NotRead):
        _read(array, directory, ng.Budget(stored + decoded - 1))


def test_what_a_chunk_holds_grows_with_the_length_of_the_names(tmp_path):
    short, long = ["c%05d" % i for i in range(1000)], ["c%05d" % i + "x" * 90 for i in range(1000)]
    holds = []
    for name, items in (("a", short), ("b", long)):
        folder = tmp_path / name
        folder.mkdir()
        budget = Recorder()
        assert _read(*_store_array(folder, items, 1000, 2, numcodecs.GZip(5)), budget) == items
        holds.append(budget.peak)
    assert holds[1] - holds[0] >= 90 * 1000, f"holds {holds}: the decoded bytes count"


@pytest.mark.parametrize("fmt", [2, 3])
def test_a_raw_array_holds_the_file_and_its_decompressed_bytes(fmt, tmp_path):
    items = ["ACGT" * 5 + str(i) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, fmt)
    stored, decoded = _sizes(array, directory, items, 5000)
    assert decoded > stored, "precondition: the names compress"
    budget = Recorder()
    assert _read(array, directory, budget) == items
    scratch = ng._stated("blosc", open(os.path.join(directory, "0"), "rb").read())[1] if fmt == 2 else 0
    assert budget.peak == stored + decoded + scratch and (scratch > 0) == (fmt == 2), "the file, the decoded chunk and what blosc's threads work in"
    assert budget.used == 0, "all of it is given back"


def test_an_array_with_no_local_directory_is_not_read(tmp_path):
    """A remote store: nothing says how many bytes a chunk is before it is fetched."""
    array, _ = _store_array(tmp_path, [f"cell_{i:05d}" for i in range(2000)], 1000, 2)
    with pytest.raises(ng.NotRead):
        _read(array, None)


def test_a_fixed_width_chunk_has_its_decoded_size_from_its_dtype(tmp_path):
    path = str(tmp_path / "u.zarr")
    g = zarr_compat.open_group(path, mode="w", zarr_format=2)
    arr = zarr_compat.new_array(g, "n", shape=(2000,), chunks=(1000,), dtype="<U12", compressor=None)
    arr[...] = np.array([f"cell_{i:05d}" for i in range(2000)], dtype="<U12")
    array = zarr_compat.open_group(path, mode="r")["n"]
    assert _read(array, os.path.join(path, "n"), ng.Budget(2 * 1000 * 48)) == [f"cell_{i:05d}" for i in range(2000)], "the file and the chunk"
    for name in ("0", "1"):
        os.remove(os.path.join(path, "n", name))
    with pytest.raises(ng.NotRead):                                             # refused by rows times item size: there is not even a file to look at
        _read(array, os.path.join(path, "n"), ng.Budget(1000 * 48 - 1))


@pytest.mark.parametrize("codec", ["unknown-codec", "sharding_indexed", "transpose", "gzip"])
def test_a_codec_the_gateway_does_not_undo_is_not_read(codec, tmp_path):
    array, directory = _store_array(tmp_path, ["a%d" % i for i in range(50)], 20, 3)
    source = ng.ZarrArray(array, directory)
    source.meta = {**source.meta, "codecs": [*source.meta["codecs"], {"name": codec, "configuration": {}}]}         # gzip: a second compressor
    with pytest.raises(ng.NotRead):
        list(source.pieces(ng.Budget(1 << 40)))


def test_a_gzip_trailer_that_lies_is_not_believed(tmp_path):
    """A trailer (the size modulo 2**32, writable by anyone) says nothing: a stream whose trailer is not what it inflates to is not read."""
    items = ["SAMPLE03_PATIENT12_" + "ACGT" * 4 + "-%d" % (i % 10) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, 2, compressor=numcodecs.GZip(level=5))
    path = os.path.join(directory, "0")
    data = bytearray(open(path, "rb").read())
    assert int.from_bytes(data[-4:], "little") == len(_encoded(items)), "precondition: the trailer is right"
    data[-4:] = (1000).to_bytes(4, "little")
    open(path, "wb").write(bytes(data))
    with pytest.raises(ng.NotRead):
        _read(array, directory)


@pytest.mark.parametrize("checksum", [False, True], ids=["gzip", "gzip_crc32c"])
def test_a_gzip_chunk_in_format_3_is_counted_and_its_checksum_is_looked_at(checksum, tmp_path):
    if not zarr_compat.ZARR_V3:
        pytest.skip("zarr format 3 needs zarr 3")
    from zarr.codecs import Crc32cCodec, GzipCodec
    items = ["SAMPLE03_PATIENT12_" + "ACGT" * 4 + "-%d" % (i % 10) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, 3, compressor=[GzipCodec(level=5)] + ([Crc32cCodec()] if checksum else []))
    stored, decoded = _sizes(array, directory, items, 5000)
    budget = Recorder()
    assert _read(array, directory, budget) == items and budget.peak >= max(stored, decoded)
    with pytest.raises(ng.NotRead):
        _read(array, directory, ng.Budget(stored + decoded - 8))
    if checksum:
        path = os.path.join(directory, "c", "0")
        data = bytearray(open(path, "rb").read())
        data[-1] ^= 1
        open(path, "wb").write(data)
        with pytest.raises(ng.NotRead):
            _read(array, directory)


def test_a_codec_with_no_size_in_its_header_is_refused_not_assumed(tmp_path):
    """bz2 and a zstd frame with no content size state no decoded size: the names are not read; no length of a name is taken in its place."""
    array, directory = _store_array(tmp_path, ["c%d" % i for i in range(100)], 100, 2, compressor=numcodecs.BZ2())
    with pytest.raises(ng.NotRead):
        _read(array, directory)
    assert ng._zstd_content_size(b"\x28\xb5\x2f\xfd\x00\x00" + b"\0" * 26) is None
    assert ng._zstd_content_size(b"\x28\xb5\x2f\xfd\x20\x64") == 100, "a single-segment frame states its size"


def test_lz4_states_its_size_in_its_first_four_bytes(tmp_path):
    items = ["SAMPLE03_PATIENT12_" + "ACGT" * 4 + "-%d" % (i % 10) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, 2, compressor=numcodecs.LZ4())
    stored, decoded = _sizes(array, directory, items, 5000)
    budget = Recorder()
    assert _read(array, directory, budget) == items and budget.peak == stored + decoded
