"""The cell names of a long axis kept as 64-bit hashes (``agent.name_set.NameSet``) and read under a memory guard (``names_cache.read_set``)."""
import json
import random

import numpy as np
import pytest

from annzarro.agent import name_set, names_cache
from annzarro.agent.plotspec import redact
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec import test_review_probe_tool8_cost as probe8
from annzarro.tests import zarr_compat

ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789_-"


def _built(names, pieces=3):
    builder = name_set.Builder()
    names = list(names)
    for k in range(pieces):
        builder.add(names[k::pieces])
        builder.commit()
    return builder.finish()


def _random_names(rng, n, lengths):
    return {"".join(rng.choices(ALPHABET, k=rng.choice(lengths))) for _ in range(n)}


def test_a_name_set_holds_its_names_and_nothing_else():
    names = {"cell_0001", "cell_0002", "AAACCC-1", "é猫é猫"}
    held = _built(names)
    assert all(n in held for n in names) and len(held) == 4
    assert not any(x in held for x in ("cell_0003", "cell_000", "", "AAACCC-2", "é猫é猪", 5, None, b"cell_0001"))
    with pytest.raises(TypeError):
        iter(held)
    assert held.nbytes() < 20 * 2 ** 20 + 1000, "a few names: the head filter's 16 MB and the buckets"


def test_pieces_that_were_not_committed_are_not_names():
    builder = name_set.Builder()
    builder.add(["kept_one", "kept_two"])
    builder.commit()
    builder.add(["voided_name"])
    builder.restart()
    builder.add(["redone_name"])
    held = builder.finish()
    assert "kept_one" in held and "redone_name" in held and "voided_name" not in held and len(held) == 3


def test_a_piece_with_a_newline_inside_a_name_is_cut_by_the_lengths():
    items = ["a\nb", "cdef", "g\n\nh"]
    joined = "\n".join(items).encode()
    builder = name_set.Builder()
    builder.add((joined, np.array([len(i.encode()) for i in items])))
    held = builder.finish()
    assert all(i in held for i in items) and "a" not in held and len(held) == 3


def test_a_collision_makes_a_string_a_name_never_a_name_a_stranger(monkeypatch):
    """Documented: two strings of one hash (and a length the set has) are one entry. The set never misses a name it holds."""
    monkeypatch.setattr(name_set, "hash", lambda s: 7, raising=False)
    held = _built(["abcdef", "ghijkl"])
    assert "abcdef" in held and "ghijkl" in held and len(held) == 1
    assert "zzzzzz" in held, "the over-redaction a collision costs"
    assert "zzzzz" not in held, "a length no name has is never one"


def test_the_set_finds_what_a_set_of_strings_finds_in_any_text():
    """``redact.find_names`` (the scan with the length index and the head filter) on a NameSet equals the one on the set, for many and few lengths."""
    rng = random.Random(5)
    for lengths in (list(range(4, 12)), list(range(4, 80))):
        names = _random_names(rng, 3000, lengths)
        held = _built(names)
        texts = []
        for _ in range(60):
            picks = rng.sample(sorted(names), 3)
            texts.append("".join(rng.choices(ALPHABET + " ", k=rng.randint(0, 20))) + picks[0] + "xx" + picks[1] + "_" + picks[2] + "".join(rng.choices(ALPHABET, k=9)))
        assert redact.find_names(texts, held) == redact.find_names(texts, names)
        assert redact.find_names(texts, held), "the texts hold names"


def test_the_length_index_of_a_name_set_is_the_sets_own_and_adds_no_memory():
    names = {"x" * k for k in range(4, 12)}
    held = _built(names)
    index = redact.LengthIndex(held)
    assert index.lengths == sorted({len(n) for n in names}, reverse=True)
    assert index.heads is held.heads and index.nbytes() < 1000


# ------------------------------------------------------------------------------------------------ read from a store

@pytest.fixture
def small_axis(monkeypatch):
    """A short axis counts as long: CHUNKED_FROM is lowered, the store holds 3,000 names in 1,000-name chunks."""
    names_cache.clear()
    monkeypatch.setattr(names_cache, "CHUNKED_FROM", 1000)
    yield
    names_cache.clear()


def _store(tmp_path, n=3000, chunks=1000, compressor="default"):
    from annzarro.tests.core.grouping_store import _enc
    store = store_module.make_store(tmp_path / "plot.zarr")
    names = [f"CELL{i:06d}_x{i % 17}-1" for i in range(n)]
    root = zarr_compat.open_group(str(store), mode="r+")
    del root["obs"]["_index"]
    kw = {} if compressor == "default" else {"compressor": compressor}
    _enc(zarr_compat.write_strings(root["obs"], "_index", names, chunks=(chunks,), **kw), "string-array", "0.2.0")
    zarr_compat.consolidate(str(store))
    planted = (names[1234], names[2345])
    store_module.store_set(store, probe8._doc(planted))
    return str(store), names, planted


@pytest.mark.parametrize("compressor", ["default", None])
def test_the_cell_names_of_a_long_axis_are_read_as_a_name_set(small_axis, tmp_path, compressor):
    path, names, _ = _store(tmp_path, compressor=compressor)
    held = names_cache.read_set(path, "cells", len(names))
    assert isinstance(held, name_set.NameSet) and len(held) == len(names)
    assert all(n in held for n in names[::97]) and "CELL999999_x1-1" not in held


def test_the_gene_names_of_a_long_axis_stay_strings(small_axis, tmp_path):
    """The genes are small, never hashed (the free-text mode takes them as structure names, which needs the strings)."""
    path, names, _ = _store(tmp_path)
    got = names_cache.read_set(path, "genes", 2000)               # the count says the axis is long: the branch of a long axis
    assert isinstance(got, set) and "gene_01" in got


def test_a_read_estimated_above_the_limit_is_not_started_and_the_names_are_unreadable(small_axis, tmp_path, monkeypatch):
    path, names, _ = _store(tmp_path)
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 1 << 20)           # the fixed part of a hashed read alone is 40 MB
    started = []
    from annzarro.core.zarr_reader import ZarrReader
    real = ZarrReader.iter_cell_gene_name_pieces
    monkeypatch.setattr(ZarrReader, "iter_cell_gene_name_pieces", lambda *a, **k: started.append(1) or real(*a, **k))
    assert names_cache.read_set(path, "cells", len(names)) is None
    assert not started, "the guard comes before the read"


def test_the_estimate_counts_the_chunk_of_a_store_laid_out_in_one_big_chunk(small_axis, tmp_path, monkeypatch):
    """Same names, one chunk of all of them: the estimate is the chunk's, and a limit that fits the small chunks does not fit it."""
    path_small, names, _ = _store(tmp_path / "a", chunks=500)
    path_big, _, _ = _store(tmp_path / "b", chunks=3000)
    from annzarro.core import get_reader
    foot_small = get_reader(path_small).name_pieces_footprint(path_small, "cells")
    foot_big = get_reader(path_big).name_pieces_footprint(path_big, "cells")
    assert foot_big > 0 and foot_small > 0
    limit = (foot_small + foot_big) // 2 + names_cache.hashed_peak(len(names))
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", limit)
    # the window part of the footprint is the same, the file and its decompressed bytes grow with the chunk
    assert (names_cache.read_set(path_small, "cells", len(names)) is not None) == (foot_small + names_cache.hashed_peak(len(names)) <= limit)
    assert (names_cache.read_set(path_big, "cells", len(names)) is None) == (foot_big + names_cache.hashed_peak(len(names)) > limit)


def _answer(path):
    from annzarro.agent.plotspec.answer import plot_spec
    return plot_spec(path, "dataset:stored", values=False)


def test_with_names_kept_as_hashes_a_stored_name_is_redacted(small_axis, tmp_path):
    path, names, planted = _store(tmp_path)
    text = json.dumps(_answer(path), ensure_ascii=False)
    assert not [p for p in planted if p in text], "a planted name stands in the answer"
    assert any(isinstance(e[1], name_set.NameSet) for e in names_cache._entries.values()), "the names were kept (the redaction was by name)"


def test_with_the_names_unreadable_the_free_text_mode_is_used_and_no_name_leaks(small_axis, tmp_path, monkeypatch):
    path, names, planted = _store(tmp_path)
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 1 << 20)
    answer = _answer(path)
    text = json.dumps(answer, ensure_ascii=False)
    assert not [p for p in planted if p in text], "a planted name stands in the answer (fallback)"
    assert "free text" in text, "the free-text mode says so"
    assert not [k for k in names_cache._entries if k[1] == "cells"], "no cell names were kept"


def test_the_whole_read_estimate_follows_the_length_of_the_names():
    class Reader:
        def __init__(self, chars):
            self.chars = chars

        def name_item_chars(self, path, entity):
            return self.chars
    short, long, unknown = (names_cache.whole_read_bytes(Reader(c), "p", "cells", 1_000_000) for c in (40, 104, None))
    assert short < long == unknown, (short, long, unknown)
    assert long - short >= 64 * names_cache.WHOLE_READ_PER_CHAR * 1_000_000 * 0.99


def test_an_h5ad_says_how_long_its_names_are(tmp_path):
    import anndata
    import numpy as np
    import pandas as pd
    import scipy.sparse as sp
    from annzarro.core import get_reader
    names = [f"SAMPLE03_PATIENT12_{i:08d}" + "x" * (i % 7) for i in range(3000)]          # 27 to 33 characters
    ad = anndata.AnnData(X=sp.csr_matrix((3000, 3), dtype=np.float32), obs=pd.DataFrame(index=pd.Index(names)),
                         var=pd.DataFrame(index=["g1", "g2", "g3"]))
    path = str(tmp_path / "n.h5ad")
    ad.write_h5ad(path)
    chars = get_reader(path).name_item_chars(path, "cells")
    assert chars is not None and 27 <= chars <= 36, chars
