"""Review probe, lane 11 round 10, area hash: the hashed cell-name set (``agent.name_set``), ``names_cache.read_set`` at a long axis and the
piece-wise vlen-utf8 parse (``core.string_chunks``). The redaction must never under-redact: every string the reader knows as a cell name must be a
member. ``test_defect_*`` assert the correct behaviour and fail on 52d43c29c; the others are controls.

Stores are built with zarr 3 (format 2 and 3 arrays); ``names_cache.CHUNKED_FROM`` is lowered to 10 so a 30-name axis takes the hashed path."""
import os
import random
import struct
import tracemalloc

import numcodecs
import numpy as np
import pytest

from annzarro.agent import name_set, names_cache
from annzarro.agent.plotspec import redact
from annzarro.core import string_chunks as sc
from annzarro.tests import zarr_compat

CODEC = numcodecs.VLenUTF8()
ALPH = ["a", "Z", "\n", "\r", "\x00", " ", "é", "漢", "😀", "\x01", "\u2028", "-", "1"]


def _parse(data, valid):
    out = []
    for joined, lengths in sc.vlen_pieces(data, valid):
        at = 0
        for size in lengths.tolist():
            out.append(joined[at:at + size].decode("utf-8"))
            at += size + 1
    return out


def _item(r):
    k = r.choice([0, 0, 1, 2, 3, 4, 8, 16, 255, 256, 257, 512, 1000, 65536, r.randint(0, 40)])
    return "".join(r.choice(ALPH) for _ in range(k))


# ------------------------------------------------------------------------------------------------ parser: differential against numcodecs


@pytest.mark.parametrize("window", [64, 1000, 4 << 20])
def test_vlen_pieces_of_random_chunks_are_numcodecs_decode_or_unparsable(window, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    r = random.Random(window)
    accepted = 0
    for _ in range(300):
        n = r.choice([1, 2, 3, 5, 10, 50])
        if r.random() < 0.3:
            w = r.choice([1, 4, 10, 256])
            items = ["".join(r.choice("ACGT") for _ in range(w)) for _ in range(n)]
        else:
            items = [_item(r) for _ in range(n)]
        pad = r.choice([0, 0, 1, 3])
        enc = CODEC.encode(np.array(items + [""] * pad, dtype=object))
        valid = n if pad else r.choice([None, n])
        want = CODEC.decode(enc).tolist()[:valid]
        try:
            got = _parse(enc, valid)
        except sc.Unparsable:
            continue
        accepted += 1
        assert got == want, f"accepted parse differs from numcodecs: items={items!r} pad={pad} valid={valid} got={got!r}"
    assert accepted > 100, f"the fuzz exercised the accepting paths ({accepted} accepted)"


@pytest.mark.parametrize("window", [64, 1000, 4 << 20])
def test_vlen_pieces_of_mutated_chunks_are_void_or_exactly_numcodecs(window, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    r = random.Random(1000 + window)
    for _ in range(300):
        n = r.choice([1, 2, 3, 5, 10])
        items = [_item(r) if r.random() < 0.5 else f"cell_{r.randrange(10**4):04d}" for _ in range(n)]
        valid = r.choice([None, n])
        enc = bytearray(CODEC.encode(np.array(items, dtype=object)))
        for _ in range(3):
            b = bytearray(enc)
            op = r.random()
            if op < 0.4:
                i = r.randrange(len(b))
                b[i] = r.randrange(256)
            elif op < 0.6:
                b = b[:r.randrange(len(b) + 1)]
            elif op < 0.8:
                b += bytes(r.randrange(256) for _ in range(r.randint(1, 8)))
            else:
                i = r.randrange(len(b) + 1)
                b[i:i] = bytes(r.randint(1, 4))
            try:
                ref, err = CODEC.decode(bytes(b)).tolist(), None
            except Exception as exc:
                ref, err = None, exc
            try:
                got = _parse(bytes(b), valid)
            except (sc.Unparsable, UnicodeDecodeError):
                continue
            assert ref is not None, f"accepted a chunk numcodecs refuses ({err!r}): {bytes(b)!r} -> {got!r}"
            assert got == ref[:valid], f"accepted parse differs from numcodecs: {bytes(b)!r} got={got!r} want={ref[:valid]!r}"


def _chunk(items_bytes, count=None):
    count = len(items_bytes) if count is None else count
    return struct.pack("<I", count) + b"".join(struct.pack("<I", len(i)) + i for i in items_bytes)


ADVERSARIAL = {
    "length 2**32-1": struct.pack("<I", 1) + struct.pack("<I", 2 ** 32 - 1) + b"abc",
    "length 2**24": struct.pack("<I", 1) + struct.pack("<I", 2 ** 24) + b"a" * 10,
    "header past the end": struct.pack("<I", 2) + struct.pack("<I", 3) + b"abc" + b"\x05\x00",
    "length past the end": struct.pack("<I", 2) + struct.pack("<I", 3) + b"abc" + struct.pack("<I", 9) + b"xy",
    "count larger": _chunk([b"cell_1", b"cell_22"], count=3),
    "count smaller, bytes follow": _chunk([b"cell_1", b"cell_22", b"cell_333"], count=2),
    "NUL inside": _chunk([b"ce\x00ll", b"cell_2"]),
    "empty item": _chunk([b"cell_1", b"", b"cell_22"]),
    "length 256": _chunk([b"q" * 256, b"cell_1"]),
    "length 512 then 3": _chunk([b"cell_1", b"r" * 512, b"abc"]),
    "truncated": _chunk([b"cell_1", b"cell_22"])[:-3],
    "invalid utf-8": _chunk([b"cell_1", b"\xff\xfe"]),
}


@pytest.mark.parametrize("case", sorted(ADVERSARIAL))
def test_an_adversarial_chunk_is_unparsable_or_exactly_numcodecs(case):
    data = ADVERSARIAL[case]
    try:
        ref = CODEC.decode(data).tolist()
    except Exception:
        ref = None
    try:
        got = _parse(data, None)
    except (sc.Unparsable, UnicodeDecodeError):
        return
    assert ref is not None and got == ref, f"{case}: accepted {got!r}, numcodecs {ref!r}"


def test_defect_a_chunk_holding_fewer_items_than_its_rows_is_not_accepted():
    """iter_chunks drops a raw chunk whose item count is not the rows it covers (``got[1].size != valid``); iter_pieces does not: a chunk that
    numcodecs decodes to 3 items where the array has 5 rows (zarr cannot reshape it: the reader raises) is taken as 3 names, and read_set builds a
    NameSet where the round-9 path left the names unreadable (free-text mode)."""
    data = _chunk([b"cell_1", b"cell_2", b"cell_3"])
    got = []
    try:
        got = _parse(data, 5)
    except sc.Unparsable:
        return
    assert len(got) == 5, f"vlen_pieces(valid=5) accepted a chunk of {len(got)} items: {got!r}"


# ------------------------------------------------------------------------------------------------ parser: memory


def test_defect_the_zero_run_window_never_holds_more_than_the_footprint_counts():
    """``raw_hold`` counts 8 * WINDOW_BYTES (32 MiB) for the parse; an item of 16 MiB - 1 (header ff ff ff 00, no zero byte for 16 MiB) makes
    the window double to 32 MiB and the masks of that window (zero, ~zero[1:], np.append, &) hold about 5 times the chunk."""
    items = [b"cell_0001", b"x" * ((1 << 24) - 1), b"cell_0002"]
    data = _chunk(items)
    tracemalloc.start()
    try:
        base = tracemalloc.get_traced_memory()[0]
        got = sum(len(lengths) for _, lengths in sc.vlen_pieces(data, len(items)))
        peak = tracemalloc.get_traced_memory()[1] - base
    finally:
        tracemalloc.stop()
    assert got == 3
    assert peak <= 8 * sc.WINDOW_BYTES, (f"transient {peak / 2**20:.0f} MiB for a {len(data) / 2**20:.0f} MiB chunk, over the "
                                         f"{8 * sc.WINDOW_BYTES / 2**20:.0f} MiB the footprint counts")


def _zarr3():
    if not zarr_compat.ZARR_V3:
        pytest.skip("needs zarr 3")
    import zarr
    return zarr


def test_defect_the_decoded_size_of_a_gzip_format_3_chunk_is_not_underestimated(tmp_path):
    """Round 10: the decoded size of a gzip chunk was taken as 4 times the file; names with a shared prefix compress about 6 times, so the guard's
    estimate was below what the parse holds (8.2 MB decoded, 5.2 MB estimated at 200,000 names). Round 12: the size is counted by inflating the file."""
    zarr = _zarr3()
    from zarr.codecs import GzipCodec
    r = random.Random(0)
    n = 200_000
    items = [f"SAMPLE03_PATIENT12_{''.join(r.choice('ACGT') for _ in range(16))}-1" for _ in range(n)]
    path = str(tmp_path / "gz.zarr")
    a = zarr.create_array(path, shape=(n,), dtype=str, chunks=(n,), compressors=[GzipCodec()], zarr_format=3)
    a[...] = np.array(items, dtype=object).astype(str)
    raw = sc._LocalVlenArray.open(path, None, v3=True)
    assert raw is not None
    with open(raw.chunk_file(0), "rb") as fh:
        data = fh.read()
    decoded = len(raw.decode(data))
    estimate = sc.Layout(path).sizes(0, n)[1]
    assert estimate >= decoded, f"estimate {estimate:,} bytes < decoded {decoded:,} bytes (file {len(data):,})"


# ------------------------------------------------------------------------------------------------ NameSet against a set of strings


def test_find_names_with_a_name_set_is_find_names_with_the_strings():
    r = random.Random(7)
    alph = "ACGTacgt_-1é漢😀\n \r\x00"
    for trial in range(40):
        nlen = r.choice([3, 10, 80, 200])                       # 80 and 200: more distinct lengths than PREFIX_INDEX_LENGTHS
        names = sorted({"".join(r.choice(alph) for _ in range(r.randint(1, nlen + 3))) for _ in range(r.choice([50, 500, 3000]))})
        b = name_set.Builder()
        for i in range(0, len(names), 97):
            part = names[i:i + 97]
            if r.random() < 0.5:
                b.add(part)
            else:
                b.add(("\n".join(part).encode(), [len(x.encode()) for x in part]))
            if r.random() < 0.2:
                b.restart()
                b.add(part)
            b.commit()
        held = b.finish()
        assert all(x in held for x in names), "a name the builder was given is not a member"
        strings = ["".join(r.choice(names) if r.random() < 0.6 else "".join(r.choice(alph) for _ in range(r.randint(0, 20)))
                           for _ in range(r.randint(0, 6))) for _ in range(300)]
        a, c = redact.find_names(strings, held), redact.find_names(strings, set(names))
        assert a == c, f"trial {trial}: missed {sorted(c - a)[:3]!r}, extra {sorted(a - c)[:3]!r}"


# ------------------------------------------------------------------------------------------------ read_set on store layouts

TRICKY = ["cell_%02d" % i for i in range(20)] + ["a\nb", "c\rd", "e\x00f", " lead", "trail ", "é漢", "😀x", "", "x\x00",
                                                 "SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1"]
ASCII = ["cell_%04d" % i for i in range(30)]


@pytest.fixture
def long_axis(monkeypatch):
    monkeypatch.setattr(names_cache, "CHUNKED_FROM", 10)
    yield


def _base(tmp_path, fmt):
    zarr = _zarr3()
    p = str(tmp_path / f"s{fmt}.zarr")
    g = zarr.open_group(p, mode="w", zarr_format=fmt)
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    obs = g.create_group("obs")
    obs.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    return zarr, p, obs


def _plain(tmp_path, fmt, items, dtype=str, fill=None, kill=()):
    zarr, p, obs = _base(tmp_path, fmt)
    kw = {} if fill is None else {"fill_value": fill}
    a = obs.create_array("_index", shape=(len(items),), dtype=dtype, chunks=(7,), **kw)
    a[...] = np.array(items, dtype=object if dtype is str else dtype)
    a.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    for k in kill:
        for f in (os.path.join(p, "obs", "_index", str(k)), os.path.join(p, "obs", "_index", "c", str(k))):
            if os.path.exists(f):
                os.remove(f)
    zarr.consolidate_metadata(p, zarr_format=fmt)
    return p


def _group(tmp_path, fmt, items, kind):
    zarr, p, obs = _base(tmp_path, fmt)
    g = obs.create_group("_index")
    if kind == "categorical":
        g.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
        cats = sorted(set(items))
        c = g.create_array("categories", shape=(len(cats),), dtype=str, chunks=(7,))
        c[...] = np.array(cats, dtype=object)
        k = g.create_array("codes", shape=(len(items),), dtype=np.int32, chunks=(7,))
        k[...] = np.array([cats.index(x) for x in items], dtype=np.int32)
    else:
        g.attrs.update({"encoding-type": "nullable-string-array", "encoding-version": "0.1.0"})
        v = g.create_array("values", shape=(len(items),), dtype=str, chunks=(7,))
        v[...] = np.array(items, dtype=object)
        m = g.create_array("mask", shape=(len(items),), dtype=bool, chunks=(7,))
        m[...] = np.zeros(len(items), bool)
    zarr.consolidate_metadata(p, zarr_format=fmt)
    return p


LAYOUTS = {
    "v2 vlen tricky": lambda t: _plain(t, 2, TRICKY),
    "v3 string tricky": lambda t: _plain(t, 3, TRICKY),
    "v2 <U16": lambda t: _plain(t, 2, ASCII, dtype="<U16"),
    "v3 <U16": lambda t: _plain(t, 3, ASCII, dtype="<U16"),
    "v3 fill cell_9999 partial last chunk": lambda t: _plain(t, 3, ASCII[:29], fill="cell_9999"),
    "v3 fill zz partial last chunk": lambda t: _plain(t, 3, ASCII[:29], fill="zz"),
    "v2 missing chunk": lambda t: _plain(t, 2, ASCII, kill=(1,)),
    "v3 missing chunk": lambda t: _plain(t, 3, ASCII, kill=(1,)),
    "v3 missing chunk non-empty fill": lambda t: _plain(t, 3, ASCII, kill=(1,), fill="cell_FILL"),
    "v2 categorical": lambda t: _group(t, 2, TRICKY, "categorical"),
    "v3 categorical": lambda t: _group(t, 3, TRICKY, "categorical"),
    "v2 nullable": lambda t: _group(t, 2, TRICKY, "nullable"),
    "v3 nullable": lambda t: _group(t, 3, TRICKY, "nullable"),
}


@pytest.mark.parametrize("case", sorted(LAYOUTS))
def test_every_name_the_reader_lists_is_a_member_of_the_long_axis_set(case, long_axis, tmp_path):
    from annzarro.core import get_reader
    path = LAYOUTS[case](tmp_path)
    listed = get_reader(path).get_cell_gene_names(path, "cells", disable_caching=True)
    held = names_cache.read_set(path, "cells", len(listed))
    assert held is not None
    missed = [x for x in listed if x not in held]
    assert not missed, f"{case}: {type(held).__name__} misses {missed!r}"


@pytest.mark.parametrize("fmt", [2, 3])
def test_defect_a_bytes_index_is_held_as_the_names_not_as_their_repr(fmt, long_axis, tmp_path):
    """A ``|S`` index: the pieces read through zarr are ``str(v)``, so the set holds ``"b'cell_0000'"`` and not ``cell_0000`` (pre-existing: the
    round-9 path iter_chunks does the same; the short-axis path holds bytes, which no document string equals either)."""
    path = _plain(tmp_path, fmt, ASCII, dtype="|S16")
    held = names_cache.read_set(path, "cells", len(ASCII))
    missed = [x for x in ASCII if x not in held]
    assert not missed, f"{type(held).__name__} misses {len(missed)} decoded names, e.g. {missed[:2]!r}; holds repr form: {repr(str(ASCII[0].encode())) and str(ASCII[0].encode()) in held}"


def test_a_raw_piece_voided_by_a_restart_is_not_a_member(long_axis, tmp_path, monkeypatch):
    """A raw parse that yields a piece and then fails: the piece is void (RESTART), the chunk is read through zarr; the NameSet holds every
    name and not the void piece's."""
    path = _plain(tmp_path, 2, ASCII)

    def broken(data, valid=None):
        yield b"VOID_cell_bogus\nVOID_cell_other", np.array([15, 15])
        raise sc.Unparsable("probe")
    monkeypatch.setattr(sc, "vlen_pieces", broken)
    held = names_cache.read_set(path, "cells", len(ASCII))
    assert isinstance(held, name_set.NameSet)
    assert all(x in held for x in ASCII), "a name of a chunk read again through zarr is missing"
    assert "VOID_cell_bogus" not in held and "VOID_cell_other" not in held, "a void piece stands"
    assert len(held) == len(ASCII)


def test_the_server_code_does_not_fix_the_hash_seed():
    """hash(str) is salted per process unless PYTHONHASHSEED is set: no product file (outside tests) sets it."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    hits = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("tests", "node_modules", "vendor", "__pycache__", ".git")]
        for f in files:
            if f.endswith((".py", ".js", ".sh", ".cfg", ".toml", ".json", ".conf")):
                try:
                    with open(os.path.join(folder, f), encoding="utf-8", errors="ignore") as fh:
                        if "PYTHONHASHSEED" in fh.read():
                            hits.append(os.path.join(folder, f))
                except OSError:
                    pass
    assert not hits, f"PYTHONHASHSEED set in {hits}"
