"""The cost of redacting without Values: one table and one redactor for a call, and the names read once while the store is unchanged.
Synthetic data only. The 3,000,000-name case is ``test_redact_scale.py``."""
import logging
import os
import time

import pytest

import annzarro.core as core_module
from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec import redact as redact_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

REAL = "cell_0042"


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture
def store(tmp_path):
    return store_module.make_store(tmp_path / "plot.zarr")


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


@pytest.fixture
def steps(monkeypatch):
    """How many times the table of a redaction and the scan of the stored document are built."""
    calls = {"table": 0, "scan": 0}
    table, scan = redact_module._table, redact_module.stored_table

    def counted_table(*args, **kwargs):
        calls["table"] += 1
        return table(*args, **kwargs)

    def counted_scan(*args, **kwargs):
        calls["scan"] += 1
        return scan(*args, **kwargs)
    monkeypatch.setattr(redact_module, "_table", counted_table)
    monkeypatch.setattr(redact_module, "stored_table", counted_scan)
    return calls


@pytest.fixture
def reads(monkeypatch):
    """The cell-name reads of the dataset's reader (a spy on ``get_reader``'s result)."""
    seen = []
    real = core_module.get_reader

    class Spy:
        def __init__(self, reader):
            self._reader = reader

        def __getattr__(self, name):
            return getattr(self._reader, name)

        def name_stream(self, path, entity):
            stream = self._reader.name_stream(path, entity)
            real_pieces = stream.pieces

            def pieces(budget=None):                                  # a read of the names begins when its pieces are asked for (the count alone is not one)
                seen.append(entity)
                return real_pieces(budget)
            stream.pieces = pieces
            return stream
    monkeypatch.setattr(core_module, "get_reader", lambda *a, **k: Spy(real(*a, **k)))
    return seen


def test_one_plot_spec_builds_the_scan_and_the_table_once(store, steps):
    ref = store_module.store_set(store, _doc(title=REAL))
    answer = plot_spec(store, ref, values=False)
    assert REAL not in str(answer)
    assert steps == {"table": 1, "scan": 1}, "the table was built for each redaction of the call (as_dict, then each round of the final boundary)"


def test_one_check_builds_the_scan_and_the_table_once_however_often_it_is_asked(store, steps):
    ref = store_module.store_set(store, _doc(title=REAL))
    checked = check_panel_set(store, ref, values=False)
    for _ in range(3):
        assert REAL not in str(checked.as_dict())
    assert steps == {"table": 1, "scan": 1}


def test_the_names_are_read_once_while_the_store_is_unchanged(store, reads):
    ref = store_module.store_set(store, _doc(title=REAL))
    for _ in range(3):
        assert REAL not in str(check_panel_set(store, ref, values=False).as_dict())
    assert reads.count("cells") == 1, reads


def test_a_store_whose_names_file_is_touched_is_read_again(store, reads):
    ref = store_module.store_set(store, _doc(title=[REAL]))
    check_panel_set(store, ref, values=False)
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 1, "unchanged: read once"
    files = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(store, "obs")) for f in fs]
    assert files, "the fixture store has files under obs"
    later = time.time_ns() + 10 * 10 ** 9                       # chosen: ten seconds on, so a coarse clock tells it from the first read
    for path in files:
        os.utime(path, ns=(later, later))
    again = check_panel_set(store, ref, values=False).as_dict()
    assert reads.count("cells") == 2, reads
    assert REAL not in str(again) and "<cell name>" in str(again), "read again, and the name is still a cell name in the answer"


def test_a_store_that_is_rewritten_is_read_again(store, reads):
    """A refresh of the dataset (``core.freshness.bump``) starts a new generation: the names are read again."""
    from annzarro.core import freshness
    ref = store_module.store_set(store, _doc(title=[REAL]))
    check_panel_set(store, ref, values=False)
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 1, "unchanged: read once"
    freshness.bump(store)
    again = check_panel_set(store, ref, values=False).as_dict()
    assert reads.count("cells") == 2, reads
    assert REAL not in str(again) and "<cell name>" in str(again)


# ------------------------------------------------------------------------------------------------ the names cache under the name-index budget

@pytest.fixture
def budget(monkeypatch):
    """The name-index budget in bytes, settable by a test; the names cache starts and ends empty."""
    from annzarro.agent import names_cache
    from annzarro.core import name_index
    names_cache.clear()
    monkeypatch.setattr(name_index, "_budget", 512 * 2 ** 20)
    yield lambda mb: monkeypatch.setattr(name_index, "_budget", int(mb * 2 ** 20))
    names_cache.clear()


def test_the_cached_names_count_in_the_name_index_bytes(store, budget):
    from annzarro.core import name_index
    ref = store_module.store_set(store, _doc(title=REAL))
    before = name_index.cached_bytes()
    check_panel_set(store, ref, values=False)
    assert name_index.cached_bytes() > before, "the health page's name_index_bytes holds the cached names"


def test_a_reset_clears_the_cached_names(store, budget, reads):
    from annzarro.agent import names_cache
    from annzarro.server import cache_reset
    ref = store_module.store_set(store, _doc(title=REAL))
    check_panel_set(store, ref, values=False)
    assert names_cache.nbytes() > 0
    cache_reset.reset_all(store)
    assert names_cache.nbytes() == 0
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 2, reads


def test_a_set_larger_than_the_whole_budget_is_not_kept_and_drops_nothing(tmp_path, budget, reads):
    from annzarro.agent import names_cache
    small = store_module.make_store(tmp_path / "a" / "plot.zarr")
    ref = store_module.store_set(small, _doc(title=REAL))
    check_panel_set(small, ref, values=False)
    kept = names_cache.nbytes()
    assert kept > 0
    big = store_module.make_store(tmp_path / "b" / "plot.zarr")
    ref_b = store_module.store_set(big, _doc(title=REAL))
    budget(0.0001)                                      # chosen: far under one set
    for _ in range(2):
        assert REAL not in str(check_panel_set(big, ref_b, values=False).as_dict())
    assert reads.count("cells") == 3, "the larger set is read each time, not kept"
    assert names_cache.nbytes() == kept, "and the set that was kept stayed"
    assert names_cache.index(object()) is None
    assert redact_module.name_index({"x" * 5}) is not names_cache.index({"x" * 5}), "an index for a set that is not kept is built for the call"


def test_room_is_made_before_the_names_are_read(tmp_path, budget, monkeypatch):
    """With room for one set, the first is dropped before the second is read: two never stand together."""
    from annzarro.agent import names_cache
    a = store_module.make_store(tmp_path / "a" / "plot.zarr")
    b = store_module.make_store(tmp_path / "b" / "plot.zarr")
    ra, rb = store_module.store_set(a, _doc(title=REAL)), store_module.store_set(b, _doc(title=REAL))
    check_panel_set(a, ra, values=False)
    one = names_cache.nbytes()
    budget((one * 1.5) / 2 ** 20)
    held_at_read = []
    real = core_module.get_reader

    class Spy:
        def __init__(self, reader):
            self._reader = reader

        def __getattr__(self, name):
            return getattr(self._reader, name)

        def name_stream(self, path, entity):
            stream = self._reader.name_stream(path, entity)
            real_pieces = stream.pieces

            def pieces(budget=None):
                held_at_read.append(names_cache.nbytes())
                return real_pieces(budget)
            stream.pieces = pieces
            return stream
    monkeypatch.setattr(core_module, "get_reader", lambda *x, **k: Spy(real(*x, **k)))
    check_panel_set(b, rb, values=False)
    assert held_at_read == [0], f"the set of a was still held ({held_at_read}) when the names of b were read"
    assert len(names_cache._entries) == 1


def test_a_name_rewritten_in_place_with_its_times_restored_is_read_again(tmp_path, budget, reads):
    """The signature holds the change time and the inode, which ``os.utime`` cannot put back."""
    from annzarro.agent import names_cache
    store = store_module.make_store(tmp_path / "plot.zarr")
    files = sorted(os.path.join(d, f) for d, _, fs in os.walk(os.path.join(store, "obs")) for f in fs)
    first = names_cache.signature(store, "cells")
    stat = os.stat(files[0])
    with open(files[0], "r+b") as f:
        data = f.read()
        f.seek(0)
        f.write(data)
    os.utime(files[0], ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert names_cache.signature(store, "cells") != first


@pytest.mark.parametrize("odd", [False, True])
def test_the_names_read_chunk_by_chunk_are_the_names_the_reader_lists(tmp_path, odd, monkeypatch):
    """Past ``CHUNKED_FROM`` names the cell names are read in pieces and kept as hashes (``name_set.NameSet``); it must hold exactly the names
    ``get_cell_gene_names`` lists (same count, every one a member, a stranger not), for names with a newline (the lengths delimit the items), a
    non-ASCII name and a repeated one too. (It compared the two sets of strings before the cell names were kept as hashes.)"""
    from annzarro.agent import name_set, names_cache
    from annzarro.tests.agent.plotspec import test_review_probe_tool8_cost as probe
    store = store_module.make_store(tmp_path / "plot.zarr")
    names = [f"cell_{i:04d}" for i in range(store_module.N_OBS)]
    if odd:
        names[3], names[5], names[7] = "two\nlines", "caf\u00e9_\u00fc", names[9]
    probe._replace_index(store, names)
    expected = set(core_module.get_reader(store).get_cell_gene_names(store, "cells", disable_caching=True))
    from annzarro.tests.agent.plotspec.test_names_read_piece_wise import _spy
    calls, budget_class = _spy(monkeypatch)                   # the pair that stood here as seen / not seen: the names come in pieces under a Budget, never whole
    below = names_cache.read_set(store, "cells", count=len(names))
    assert below == expected and isinstance(below, set), "below CHUNKED_FROM: a set of the names the reader lists"
    monkeypatch.setattr(names_cache, "CHUNKED_FROM", 1)
    got = names_cache.read_set(store, "cells", count=len(names))
    assert calls["whole"] == [], f"the names were read whole: {calls['whole']}"
    assert len(calls["budgets"]) == 2 and all(isinstance(b, budget_class) for b in calls["budgets"]), "each read is one piece-wise read under a Budget"
    assert isinstance(got, name_set.NameSet) and len(got) == len(expected) == len(set(names))
    assert all(n in got for n in expected) and "cell_9999" not in got and "two" not in got
    if odd:
        assert "two\nlines" in got and "caf\u00e9_\u00fc" in got


def test_the_gene_names_of_a_long_axis_read_chunk_by_chunk_are_the_names_the_reader_lists(tmp_path, monkeypatch):
    """The genes stay a set of strings (the free-text mode takes them as structure names): the chunked read of before, compared as before."""
    from annzarro.agent import names_cache
    store = store_module.make_store(tmp_path / "plot.zarr")
    expected = set(core_module.get_reader(store).get_cell_gene_names(store, "genes", disable_caching=True))
    seen = []
    from annzarro.core import names_gateway
    real = names_gateway.ZarrArray.pieces
    monkeypatch.setattr(names_gateway.ZarrArray, "pieces", lambda *a, **k: (seen.append(1), real(*a, **k))[1])
    monkeypatch.setattr(names_cache, "CHUNKED_FROM", 1)
    got = names_cache.read_set(store, "genes", count=len(expected))
    assert seen, "the piece-wise path ran"
    assert got == expected
