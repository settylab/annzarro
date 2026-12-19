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


def test_a_piece_with_a_newline_inside_a_name_is_cut_by_the_lengths():
    from annzarro.core import names_gateway
    items = ["a\nb", "cdef", "g\n\nh"]
    joined = "\n".join(items).encode()
    builder = name_set.Builder()
    builder.add(names_gateway._split(joined, np.array([len(i.encode()) for i in items])))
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


def test_a_read_that_cannot_fit_the_limit_is_not_started_and_the_names_are_unreadable(small_axis, tmp_path, monkeypatch):
    path, names, _ = _store(tmp_path)
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 1 << 20)           # the fixed part of a hashed read alone is 40 MB
    started = []
    from annzarro.core import names_gateway
    real = names_gateway.ZarrArray.pieces
    monkeypatch.setattr(names_gateway.ZarrArray, "pieces", lambda *a, **k: started.append(1) or real(*a, **k))
    assert names_cache.read_set(path, "cells", len(names)) is None
    assert not started, "the hashes alone would not fit: nothing is read"
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", names_gateway.READ_LIMIT)
    assert names_cache.read_set(path, "cells", len(names)) is not None and started, "control: the spy sees a read"


def _hold(path):
    """The most a read of the cell names holds beside what it keeps."""
    from annzarro.core import get_reader
    from annzarro.tests.core.test_name_pieces import Recorder
    budget = Recorder()
    for _ in get_reader(path).name_stream(path, "cells").pieces(budget):
        pass
    return budget.peak


def test_the_bytes_a_chunk_holds_are_the_chunks_not_the_axis(small_axis, tmp_path, monkeypatch):
    """Same names, one chunk of all of them: the chunk holds more, and a limit that fits the small chunks does not fit it (a running measure: what the sink
    holds, and what the chunk about to be decoded holds)."""
    path_small, names, _ = _store(tmp_path / "a", chunks=500)
    path_big, _, _ = _store(tmp_path / "b", chunks=3000)
    from annzarro.agent.name_set import Builder
    holds = [_hold(path_small), _hold(path_big)]
    assert 0 < holds[0] < holds[1]
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", (holds[0] + holds[1]) // 2 + Builder().nbytes() + 8 * len(names))
    assert names_cache.read_set(path_small, "cells", len(names)) is not None
    assert names_cache.read_set(path_big, "cells", len(names)) is None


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


def test_a_chunk_of_long_names_is_refused_where_the_same_count_of_short_ones_is_read(tmp_path, monkeypatch):
    """A categorical index (read through its categories): no length is assumed, the decoded size of the chunk is told from its file."""
    from annzarro.tests.core.grouping_store import _enc
    stores = {}
    for label, width in (("short", 10), ("long", 4000)):
        store = store_module.make_store(tmp_path / label / "plot.zarr")
        names = [f"{i:06d}".ljust(width, "x") for i in range(3000)]
        root = zarr_compat.open_group(str(store), mode="r+")
        del root["obs"]["_index"]
        g = _enc(root["obs"].create_group("_index"), "categorical", "0.2.0")
        _enc(zarr_compat.write_strings(g, "categories", names, chunks=(3000,)), "string-array", "0.2.0")
        _enc(zarr_compat.write_array(g, "codes", np.arange(3000, dtype=np.int32)), "array", "0.2.0")
        zarr_compat.consolidate(str(store))
        stores[label] = str(store)
    holds = {k: _hold(v) for k, v in stores.items()}
    assert holds["long"] > holds["short"] + 8_000_000, holds
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", (holds["short"] + holds["long"]) // 2 + names_cache._Strings().nbytes())
    got = names_cache.read_set(stores["short"], "cells", 3000)
    assert isinstance(got, set) and len(got) == 3000
    assert names_cache.read_set(stores["long"], "cells", 3000) is None


def test_an_h5ad_index_is_read_in_slices_and_measured(tmp_path, monkeypatch):
    import anndata
    import pandas as pd
    import scipy.sparse as sp
    from annzarro.core import names_gateway
    names = [f"SAMPLE03_PATIENT12_{i:08d}" + "x" * (i % 7) for i in range(3000)]          # 27 to 33 characters
    ad = anndata.AnnData(X=sp.csr_matrix((3000, 3), dtype=np.float32), obs=pd.DataFrame(index=pd.Index(names)),
                         var=pd.DataFrame(index=["g1", "g2", "g3"]))
    path = str(tmp_path / "n.h5ad")
    ad.write_h5ad(path)
    monkeypatch.setattr(names_gateway, "PIECE_ROWS", 500)
    assert names_cache.read_set(path, "cells") == set(names)
    assert names_cache.axis_count(path, "cells") == 3000
    room = names_gateway.WORKSPACE + names_cache._Strings().nbytes()
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", room + 1_000_000)
    assert names_cache.read_set(path, "cells") == set(names), "control: the names take less than 1 MB"
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", room + 100 * 500)                # under what the first 500 names take
    assert names_cache.read_set(path, "cells") is None


@pytest.mark.parametrize("kind", ["categorical", "nullable"])
def test_a_group_index_is_counted_by_its_own_arrays_not_by_x(tmp_path, kind):
    """X has 9,000 rows (the fixture's), the index 3,000 names: the count is the index's."""
    from annzarro.tests.core.grouping_store import _enc
    store = store_module.make_store(tmp_path / "plot.zarr")
    names = [f"CELL{i:06d}" for i in range(3000)]
    root = zarr_compat.open_group(str(store), mode="r+")
    del root["obs"]["_index"]
    if kind == "categorical":
        g = _enc(root["obs"].create_group("_index"), "categorical", "0.2.0")
        _enc(zarr_compat.write_strings(g, "categories", names[::-1], chunks=(1000,)), "string-array", "0.2.0")
        _enc(zarr_compat.write_array(g, "codes", np.arange(3000, dtype=np.int32)), "array", "0.2.0")
    else:
        g = _enc(root["obs"].create_group("_index"), "nullable-string-array", "0.1.0")
        zarr_compat.write_strings(g, "values", names[::-1], chunks=(1000,))
        zarr_compat.write_array(g, "mask", np.zeros(3000, dtype=bool))
    zarr_compat.consolidate(str(store))
    assert names_cache.axis_count(str(store), "cells") == 3000
    assert names_cache.read_set(str(store), "cells") == set(names)
