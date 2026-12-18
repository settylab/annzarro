"""The names of a long axis are read a window of a chunk at a time (``string_chunks.vlen_pieces`` / ``iter_pieces``), also for zarr format 3, so the
transient memory is the chunk's bytes and a few windows, not about 146 bytes a row. A piece is exact or the parse is void (``Unparsable``): never a
wrong name."""
import json
import os
import tracemalloc

import numcodecs
import numpy as np
import pytest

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
WINDOWS = [64, 1000, 4 << 20]                      # chosen: a window smaller than an item, a few items, the default


def _encoded(items, pad=0):
    out = [np.uint32(len(items) + pad).tobytes()]
    for s in items:
        b = s.encode()
        out += [np.uint32(len(b)).tobytes(), b]
    return b"".join(out) + b"\0\0\0\0" * pad


def _names(pieces):
    out = []
    for joined, lengths in pieces:
        at = 0
        for size in lengths.tolist():                  # by the lengths, as a piece with a newline inside must be
            out.append(joined[at:at + size].decode("utf-8"))
            at += size + 1
    return out


@pytest.mark.parametrize("window", WINDOWS)
@pytest.mark.parametrize("name", sorted(CASES))
def test_pieces_hold_the_items_in_order_whatever_the_window(name, window, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    items = CASES[name]
    assert _names(sc.vlen_pieces(numcodecs.VLenUTF8().encode(np.array(items, dtype=object)))) == items


@pytest.mark.parametrize("window", WINDOWS)
def test_pieces_of_a_padded_last_chunk_stop_at_the_valid_items(window, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    items = ["x%d" % i * (1 + i % 7) for i in range(90)]
    assert _names(sc.vlen_pieces(_encoded(items, pad=10), 90)) == items
    fixed = [f"AAAC{i:06d}-1" for i in range(90)]
    assert _names(sc.vlen_pieces(_encoded(fixed, pad=10), 90)) == fixed


@pytest.mark.parametrize("window", [64, 4 << 20])
def test_pieces_are_exact_or_void_on_random_layouts(window, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    rng = np.random.default_rng(11)
    alphabet = list("abcxyz-_0123456789é漢")
    exact = 0
    for _ in range(300):
        n = int(rng.integers(1, 40))
        lengths = rng.choice([0, 1, 3, 255, 256, 257], size=n, p=[.1, .3, .3, .1, .1, .1])
        items = ["".join(rng.choice(alphabet, size=int(k))) for k in lengths]
        try:
            got = _names(sc.vlen_pieces(_encoded(items)))
        except sc.Unparsable:
            continue
        assert got == items
        exact += 1
    assert exact > 100, "the fuzz has to reach the parse"


def test_a_chunk_whose_boundaries_do_not_chain_is_void():
    data = bytearray(_encoded(["abc", "defg", "hi"] * 3))
    data[4 + 4 + 3] = 9                                 # the second item's header (after the count, the first header and "abc") says 9 bytes: the chain breaks
    with pytest.raises(sc.Unparsable):
        list(sc.vlen_pieces(bytes(data)))


def test_the_pieces_hold_a_window_of_transient_memory_not_a_chunk_of_it():
    """Control: ``joined_items`` (the whole-chunk parse) takes over 100 bytes a row at its peak and grows with the chunk; the pieces' peak is the same for
    a chunk four times as long (a few windows of 4 MB)."""
    rng = np.random.default_rng(3)
    letters = np.array(list("abcdefghij"))
    items = ["".join(letters[rng.integers(0, 10, size=int(k))]) for k in rng.integers(20, 90, size=600_000)]
    small, large = _encoded(items[:150_000]), _encoded(items)

    def peak(f):
        tracemalloc.start()
        try:
            f()
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    whole = peak(lambda: sc.joined_items(large))
    pieces_small = peak(lambda: [len(j) for j, _ in sc.vlen_pieces(small)])
    pieces_large = peak(lambda: [len(j) for j, _ in sc.vlen_pieces(large)])
    assert whole / len(items) > 80, f"control: the whole-chunk parse took {whole / len(items):.0f} bytes a row"
    assert pieces_large < 1.3 * pieces_small, f"the pieces' peak grew with the chunk: {pieces_small} -> {pieces_large}"
    assert pieces_large / len(items) < 0.4 * whole / len(items), f"the pieces took {pieces_large / len(items):.0f} bytes a row, the whole parse {whole / len(items):.0f}"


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
        g = zarr_compat.open_group(path, mode="w")
        kw = {} if compressor == "default" else {"compressor": compressor}
        arr = zarr_compat.write_strings(g, "n", items, chunks=(chunks,), **kw)
    return zarr_compat.open_group(path, mode="r")["n"], os.path.join(path, "n")


def _collect(pieces):
    out, pending, restarts = [], [], 0
    for p in pieces:
        if p is sc.COMMIT:
            out += pending
            pending = []
        elif p is sc.RESTART:
            pending, restarts = [], restarts + 1
        elif isinstance(p, tuple):
            pending += _names([p])
        else:
            pending += p
    return out, restarts


@pytest.mark.parametrize("fmt", [2, 3])
@pytest.mark.parametrize("compressor", ["default", None])
def test_iter_pieces_reads_both_formats_raw(fmt, compressor, tmp_path):
    items = [f"cell_{i:05d}_" + "x" * (i % 13) for i in range(2500)]           # 3 chunks, the last one padded
    array, directory = _store_array(tmp_path, items, 1000, fmt, compressor)
    raw = sc._LocalVlenArray.open(directory, None, v3=True)
    assert raw is not None, "the array is read raw"
    got, restarts = _collect(sc.iter_pieces(array, directory, None))
    assert got == items and restarts == 0, "every name, no chunk read through zarr"


def test_a_format_3_array_is_not_read_raw_by_the_name_subset_reader(tmp_path):
    """take() and iter_chunks() keep to zarr format 2 (``v3`` is asked for by iter_pieces only)."""
    array, directory = _store_array(tmp_path, ["a%d" % i for i in range(50)], 20, 3)
    assert sc._LocalVlenArray.open(directory, None) is None
    assert sc._LocalVlenArray.open(directory, None, v3=True) is not None


def test_a_raw_parse_that_fails_halfway_is_void_and_the_chunk_is_read_through_zarr(tmp_path, monkeypatch):
    items = [f"cell_{i:05d}" for i in range(2500)]
    array, directory = _store_array(tmp_path, items, 1000, 2)
    real = sc.vlen_pieces

    def broken(data, valid=None):
        pieces = real(data, valid)
        yield next(pieces)
        raise sc.Unparsable("test")
    monkeypatch.setattr(sc, "vlen_pieces", broken)
    got, restarts = _collect(sc.iter_pieces(array, directory, None))
    assert got == items and restarts == 3, "the half chunk is dropped and the chunk read again, for each of the 3 chunks"


def test_a_chunk_read_through_zarr_over_the_limit_is_refused_before_it_is_read(tmp_path, monkeypatch):
    items = [f"cell_{i:05d}" for i in range(2500)]
    array, directory = _store_array(tmp_path, items, 1000, 2)
    monkeypatch.setattr(sc, "vlen_pieces", lambda data, valid=None: (_ for _ in ()).throw(sc.Unparsable("test")))
    row = sc.through_zarr_row(array, directory, sc._LocalVlenArray.open(directory, None, v3=True))      # the row is by the names' length now (it was a constant 200)
    assert row < sc.THROUGH_ZARR_ROW, "10-character names take less than a name of unknown length"
    with pytest.raises(sc.TooLarge):
        list(sc.iter_pieces(array, directory, None, limit=1000 * row - 1))
    got, _ = _collect(sc.iter_pieces(array, directory, None, limit=1000 * row))
    assert got == items, "at the limit it is read"


def test_the_row_through_zarr_grows_with_the_length_of_the_names(tmp_path):
    short, long = ["c%05d" % i for i in range(1000)], ["c%05d" % i + "x" * 90 for i in range(1000)]
    rows = []
    for name, items in (("a", short), ("b", long)):
        folder = tmp_path / name
        folder.mkdir()
        array, directory = _store_array(folder, items, 1000, 2)
        rows.append(sc.through_zarr_row(array, directory, sc._LocalVlenArray.open(directory, None, v3=True)))
    assert rows[1] - rows[0] >= 80 * sc.THROUGH_ROW_PER_CHAR * 0.9, f"rows {rows}"


@pytest.mark.parametrize("fmt", [2, 3])
def test_the_footprint_of_a_raw_array_is_the_file_and_its_decompressed_bytes(fmt, tmp_path):
    items = ["ACGT" * 5 + str(i) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, fmt)
    raw = sc._LocalVlenArray.open(directory, None, v3=True)
    path = raw.chunk_file(0)
    stored, decoded = os.path.getsize(path), len(raw.decode(open(path, "rb").read()))
    assert decoded > stored, "precondition: the names compress"
    foot = sc.pieces_footprint(array, directory, None)
    assert foot == stored + decoded + 8 * sc.WINDOW_BYTES, f"the decompressed size is read off the file's header: {foot} vs {stored}+{decoded}"


def test_the_footprint_of_a_chunk_read_through_zarr_is_by_rows(tmp_path):
    items = [f"cell_{i:05d}" for i in range(2000)]
    array, _ = _store_array(tmp_path, items, 1000, 2)
    assert sc.pieces_footprint(array, None, None) == 1000 * sc.THROUGH_ZARR_ROW, "no local directory: through zarr"


def test_the_json_of_the_chunk_layout_is_what_the_raw_reader_expects(tmp_path):
    """The format 3 reader names the codecs it undoes; an array with a codec it does not know (sharding) is read through zarr."""
    array, directory = _store_array(tmp_path, ["a%d" % i for i in range(50)], 20, 3)
    meta = json.load(open(os.path.join(directory, "zarr.json")))
    meta["codecs"].append({"name": "unknown-codec", "configuration": {}})
    json.dump(meta, open(os.path.join(directory, "zarr.json"), "w"))
    assert sc._LocalVlenArray.open(directory, None, v3=True) is None


def test_the_names_length_of_a_gzip_array_read_through_zarr_comes_from_the_gzip_trailer(tmp_path):
    import numcodecs
    items = ["SAMPLE03_PATIENT12_" + "ACGT" * 4 + "-%d" % (i % 10) for i in range(5000)]       # 37 characters, a shared prefix
    array, directory = _store_array(tmp_path, items, 5000, 2, compressor=numcodecs.GZip(level=5))
    assert sc._LocalVlenArray.open(directory, None, v3=True) is None, "precondition: the raw reader does not take gzip in format 2: it is read through zarr"
    chars = sc._item_chars(array, directory)
    assert chars is not None and 37 <= chars < 38, f"the decoded size over the rows, less the item's header: {chars}"
    assert sc.through_zarr_row(array, directory) < sc.THROUGH_ZARR_ROW


def test_the_decoded_size_of_a_gzip_chunk_in_format_3_is_its_trailer_and_the_footprint_counts_it_twice(tmp_path):
    from annzarro.tests import zarr_compat as zc
    if not zc.ZARR_V3:
        pytest.skip("zarr format 3 needs zarr 3")
    from zarr.codecs import GzipCodec
    items = ["SAMPLE03_PATIENT12_" + "ACGT" * 4 + "-%d" % (i % 10) for i in range(5000)]
    array, directory = _store_array(tmp_path, items, 5000, 3, compressor=[GzipCodec(level=5)])
    raw = sc._LocalVlenArray.open(directory, None, v3=True)
    path = raw.chunk_file(0)
    data = open(path, "rb").read()
    decoded = len(raw.decode(data))
    assert sc._decoded_size(raw, data[:32], len(data), 5000, data[-8:]) == decoded, "exact from the trailer"
    assert sc.pieces_footprint(array, directory, None) == len(data) + sc.GZIP_COPIES * decoded + 8 * sc.WINDOW_BYTES


def test_an_unknown_decoded_size_is_at_least_the_rows_at_the_unknown_name_length(tmp_path):
    array, directory = _store_array(tmp_path, ["c%d" % i for i in range(100)], 100, 2)
    raw = sc._LocalVlenArray.open(directory, None, v3=True)
    raw.codec = type("Codec", (), {"codec_id": "lz4"})()                  # a codec that states no size
    assert sc._decoded_size(raw, b"\0" * 32, 10, 1000) == 1000 * (4 + sc.UNKNOWN_ITEM_CHARS)
    assert sc._decoded_size(raw, b"\0" * 32, 10_000_000, 1000) == 40_000_000, "four times the file when that is more"
